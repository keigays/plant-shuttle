"""Synchronous mock-only controller; system owns all motion permits."""
from dataclasses import dataclass
import math
from threading import Lock, Event
from time import monotonic

from arm.models import (Pose, MotionPath, MotionSegment, PathDecision, PathStatus,
                        MotionOutcome, MotionStatus, OperationResult, ArmState,
                        MotionPhase, DeviceMotion, StopConfirmation)
from arm.communication_backend import CommunicationError
from arm.arm_communication import ArmCommunication
from arm.safety_manager import SafetyManager
from arm.workspace import WorkspaceChecker, SegmentAuthorizationIssuer
from system.motion_interlock import MotionInterlock, MotionOwner, OperationKind, CommandKind, PermitTicket


def _finite_positive(value, name):
    if type(value) not in (int, float):
        raise TypeError(f"{name} must be a number")
    try:
        result = float(value)
    except OverflowError as exc:
        raise ValueError(f"{name} must be finite") from exc
    if not math.isfinite(result) or result <= 0:
        raise ValueError(f"{name} must be finite and positive")
    return result


@dataclass(frozen=True)
class ControllerPolicy:
    mock_only: bool
    standby_pose: Pose
    standby_speed: float
    operation_timeout: float
    poll_interval: float
    standby_proof_ttl: float
    max_polls: int

    def __post_init__(self):
        if type(self.mock_only) is not bool or type(self.standby_pose) is not Pose:
            raise TypeError("mock_only and standby_pose types invalid")
        if self.mock_only is not True:
            raise ValueError("mock-only policy required")
        for name in ("standby_speed", "operation_timeout", "poll_interval", "standby_proof_ttl"):
            object.__setattr__(self, name, _finite_positive(getattr(self, name), name))
        if type(self.max_polls) is not int:
            raise TypeError("max_polls must be int")
        if self.poll_interval >= self.operation_timeout or self.max_polls <= 0:
            raise ValueError("invalid polling policy")


@dataclass(frozen=True)
class SegmentExecution:
    decision: PathDecision
    outcome: MotionOutcome
    acceptance_may_have_occurred: bool

    def __post_init__(self):
        if (type(self.decision) is not PathDecision or type(self.outcome) is not MotionOutcome or
                type(self.acceptance_may_have_occurred) is not bool):
            raise TypeError("invalid segment result")
        status, decision = self.outcome.status, self.decision.status
        if status is MotionStatus.PENDING:
            raise ValueError("PENDING is not terminal")
        if decision is not PathStatus.ALLOWED:
            expected = MotionStatus.UNKNOWN if decision is PathStatus.UNKNOWN else MotionStatus.FAILED
            if self.acceptance_may_have_occurred or status is not expected:
                raise ValueError("invalid rejected segment result")
        if status is MotionStatus.COMPLETED and not self.acceptance_may_have_occurred:
            raise ValueError("completed movement must have been accepted")


@dataclass(frozen=True)
class PathExecution:
    preflight: PathDecision
    requested_count: int
    results: tuple[SegmentExecution, ...]
    completed: bool
    reason: str

    def __post_init__(self):
        if (type(self.preflight) is not PathDecision or type(self.requested_count) is not int or
                type(self.results) is not tuple or any(type(x) is not SegmentExecution for x in self.results) or
                type(self.completed) is not bool or type(self.reason) is not str):
            raise TypeError("invalid path result type")
        if self.requested_count <= 0 or len(self.results) > self.requested_count:
            raise ValueError("invalid requested or result count")
        if self.preflight.status is not PathStatus.ALLOWED and self.results:
            raise ValueError("preflight rejection must have no results")
        if any(x.outcome.status is not MotionStatus.COMPLETED for x in self.results[:-1]):
            raise ValueError("results must be a completed prefix and at most one terminal failure")
        all_done = (self.preflight.status is PathStatus.ALLOWED and len(self.results) == self.requested_count and
                    all(x.outcome.status is MotionStatus.COMPLETED for x in self.results))
        if self.completed != all_done or (not self.completed and not self.reason.strip()):
            raise ValueError("invalid path completion or reason")


@dataclass
class _Budget:
    logical: float
    real: float
    polls: int = 0


class ArmController:
    def __init__(self, communication, workspace, safety, interlock, *, policy, clock, wait_interval=None):
        if (type(interlock) is not MotionInterlock or type(communication) is not ArmCommunication or
                type(safety) is not SafetyManager or type(workspace) is not WorkspaceChecker or
                type(policy) is not ControllerPolicy or not callable(clock)):
            raise TypeError("invalid controller dependencies")
        if (communication.interlock is not interlock or safety.interlock is not interlock or
                safety.communication is not communication or communication.sync_lock is not interlock.sync_lock or
                clock is not interlock.clock or clock is not communication.clock or clock is not safety.clock):
            raise ValueError("components must share interlock, lock and clock")
        if workspace.policy is None or workspace.policy.mock_only is not True or workspace.policy.revision != interlock.policy_revision:
            raise ValueError("current mock workspace policy required")
        if wait_interval is not None and not callable(wait_interval):
            raise TypeError("mock wait callback must be callable")
        self.communication, self.workspace, self.safety, self.interlock = communication, workspace, safety, interlock
        self.policy, self.clock = policy, clock
        self.issuer = SegmentAuthorizationIssuer(interlock, workspace)
        interlock.configure_arm_standby(policy.standby_pose, policy.standby_proof_ttl)
        self._gate = Lock()
        self._closed = False
        self._close_failed = False
        self._stop = Event()
        self._wait = wait_interval
        # Notification does not perform I/O or acquire the operation gate.
        interlock.subscribe_stop_event(self._stop)

    def _budget(self):
        return _Budget(self.clock()+self.policy.operation_timeout, monotonic()+self.policy.operation_timeout)

    def _check_time(self, budget):
        if self.clock() >= budget.logical or monotonic() >= budget.real:
            raise TimeoutError("controller operation deadline expired")

    def _io(self, budget):
        self._check_time(budget)
        return {"deadline": budget.logical, "real_deadline": budget.real}

    def _current(self, ticket, operation):
        return (type(ticket) is PermitTicket and ticket.owner is MotionOwner.ARM and
                self.interlock.validate(ticket, operation))

    def _require(self, ticket, operation, budget):
        self._check_time(budget)
        if self._stop.is_set() or not self._current(ticket, operation):
            raise CommunicationError("controller permit lost or stopped", False)

    def _unavailable(self):
        return self._closed or self._close_failed or self.interlock.arm_closing

    def _stop_failure(self, ticket, reason):
        """Do not let an obsolete caller revoke a healthy replacement owner."""
        with self.interlock.sync_lock:
            current = self.interlock.current_ticket()
            if self.interlock.fault_reason is None:
                if type(ticket) is not PermitTicket or ticket.owner is not MotionOwner.ARM or current != ticket:
                    return ArmState.FAULT
                # Atomic ownership check and revoke; callback only schedules work.
                self.interlock.revoke(reason)
        stop = self.safety.request_stop(reason)
        with self.interlock.sync_lock:
            snap = self.interlock.snapshot()
            return (ArmState.STOPPED if stop.confirmation is StopConfirmation.CONFIRMED and
                    not (snap.reservations or snap.accepted or snap.unresolved or
                         self.communication.quarantined or self.communication.active_command is not None or
                         self.communication.worker_busy) else ArmState.FAULT)

    def _failed_operation(self, ticket, reason):
        return OperationResult(False, self._stop_failure(ticket, reason), reason)

    def _pose(self, ticket, budget):
        self._require(ticket, CommandKind.READ_POSE, budget)
        return self.communication.read_pose_evidence(ticket=ticket, **self._io(budget))

    def _decision(self, path, pose):
        decision = self.workspace.check_path(path, pose)
        if type(decision) is not PathDecision:
            raise CommunicationError("invalid workspace decision", False)
        return decision

    def _match(self, target, observed):
        match = self.communication.pose_matches(target, observed)
        if type(match) is not bool:
            raise CommunicationError("invalid pose predicate", False)
        return match

    def _stopped_observations(self, ticket, budget, target=None):
        p = self._pose(ticket, budget)
        if not self.safety.monitor(ticket=ticket, **self._io(budget)):
            raise CommunicationError("safety monitor failed after stopped pose", False)
        remaining = min(budget.logical-self.clock(),budget.real-monotonic())
        if remaining <= 0 or not self.communication.wait_until_idle(remaining):
            raise CommunicationError("observation worker not idle before deadline",False)
        q = self.interlock.latest_status_evidence()
        if (q is None or q.status.motion is not DeviceMotion.STOPPED or
                q.status.fault is not False or q.status.pose is None):
            raise CommunicationError("stopped status not established", False)
        snap = self.interlock.snapshot()
        if target is not None and not (self._match(target,p.pose) and self._match(target,q.status.pose)):
            raise CommunicationError("stopped target mismatch", False)
        with self.interlock.sync_lock:
            self._require(ticket, CommandKind.READ_STATUS, budget)
            now = self.clock()
            if (snap != self.interlock.snapshot() or p is not self.interlock.latest_pose_evidence() or
                    q is not self.interlock.latest_status_evidence() or q.ticket != ticket or
                    p.session_id != self.interlock.session_id() or q.session_id != p.session_id or
                    not p.observed_at <= q.observed_at <= now < min(p.valid_until,q.valid_until) or
                    snap.reservations or snap.accepted or snap.unresolved or self.communication.worker_busy or
                    self.communication.quarantined or self.communication.fault_latched):
                raise CommunicationError("stopped observation changed or expired", False)
        return p,q,snap

    @staticmethod
    def _rejected(reason):
        d = PathDecision(PathStatus.UNKNOWN, reason)
        return SegmentExecution(d, MotionOutcome(MotionStatus.UNKNOWN, reason), False)

    @staticmethod
    def _geometric(decision):
        return decision.status in (PathStatus.UNREACHABLE, PathStatus.UNSAFE)

    @staticmethod
    def _reason(exc):
        return getattr(exc,"reason",None) or str(exc) or "controller operation failed"

    def get_pose(self, *, ticket):
        if not self._gate.acquire(False):
            raise CommunicationError("controller busy", False)
        try:
            if self._unavailable() or not self._current(ticket,CommandKind.READ_POSE):
                raise CommunicationError("pose request refused", False)
            budget = self._budget()
            p = self._pose(ticket,budget)
            with self.interlock.sync_lock:
                self._require(ticket,CommandKind.READ_POSE,budget)
                if p is not self.interlock.latest_pose_evidence() or self.clock() >= p.valid_until:
                    raise CommunicationError("pose evidence stale",False)
                return p.pose
        except Exception as exc:
            if not self._unavailable() and (self.interlock.current_ticket() == ticket or self.interlock.fault_reason is not None):
                self._stop_failure(ticket,self._reason(exc))
            raise CommunicationError(self._reason(exc),False) from exc
        finally:
            self._gate.release()

    def check_skip_safe(self, pose, *, ticket):
        """Mock-only stationary proof before skipping a flower without movement."""
        if not self._gate.acquire(False):
            return False
        try:
            if self._unavailable() or not self._current(ticket, CommandKind.MOVE):
                return False
            budget = self._budget()
            p, q, snap = self._stopped_observations(ticket, budget, pose)
            stationary = MotionSegment(p.pose, self.policy.standby_speed, MotionPhase.TRANSFER)
            decision = self._decision(MotionPath((stationary,)), p.pose)
            with self.interlock.sync_lock:
                self._require(ticket, CommandKind.MOVE, budget)
                return (decision.status is PathStatus.ALLOWED and snap == self.interlock.snapshot()
                        and p is self.interlock.latest_pose_evidence()
                        and q is self.interlock.latest_status_evidence()
                        and self.clock() < min(p.valid_until, q.valid_until))
        except Exception:
            return False
        finally:
            self._gate.release()

    def check_path(self, path, *, ticket):
        if not self._gate.acquire(False):
            return PathDecision(PathStatus.UNKNOWN,"controller busy")
        try:
            if type(path) is not MotionPath or self._unavailable() or not self._current(ticket,CommandKind.READ_POSE):
                return PathDecision(PathStatus.UNKNOWN,"path request refused")
            budget = self._budget()
            p = self._pose(ticket,budget)
            snap = self.interlock.snapshot()
            d = self._decision(path,p.pose)
            with self.interlock.sync_lock:
                self._require(ticket,CommandKind.READ_POSE,budget)
                if snap != self.interlock.snapshot() or self.clock() >= p.valid_until or p is not self.interlock.latest_pose_evidence():
                    raise CommunicationError("diagnostic proof changed",False)
            if d.status is PathStatus.UNKNOWN:
                self._stop_failure(ticket,d.reason)
            return d
        except Exception as exc:
            self._stop_failure(ticket,self._reason(exc))
            return PathDecision(PathStatus.UNKNOWN,self._reason(exc))
        finally:
            self._gate.release()

    def _wait_once(self, ticket, budget):
        self._require(ticket,CommandKind.COMPLETION,budget)
        duration = min(self.policy.poll_interval,budget.logical-self.clock(),budget.real-monotonic())
        if duration <= 0:
            raise TimeoutError("controller operation deadline expired")
        if self._wait is None:
            self._stop.wait(duration)
        else:
            # Explicit, finite, mock-only test hook (never a real-device callback).
            self._wait(duration,self._stop)
        self._require(ticket,CommandKind.COMPLETION,budget)

    def _poll(self, token, ticket, budget):
        while True:
            self._require(ticket,CommandKind.COMPLETION,budget)
            if budget.polls >= self.policy.max_polls:
                raise TimeoutError("controller poll budget exhausted")
            budget.polls += 1
            if not self.safety.monitor(ticket=ticket,**self._io(budget)):
                raise CommunicationError("safety monitor failed",True)
            outcome = self.communication.read_completion(token,ticket=ticket,**self._io(budget))
            if type(outcome) is not MotionOutcome:
                raise CommunicationError("invalid completion result",True)
            if outcome.status is not MotionStatus.PENDING:
                return outcome
            self._wait_once(ticket,budget)

    def _move(self, segment, ticket, budget):
        decision = PathDecision(PathStatus.UNKNOWN,"movement not evaluated")
        submitted = False
        accepted = False
        try:
            self._require(ticket,CommandKind.MOVE,budget)
            start = self._pose(ticket,budget)
            snap = self.interlock.snapshot()
            decision = self._decision(MotionPath((segment,)),start.pose)
            with self.interlock.sync_lock:
                self._require(ticket,CommandKind.MOVE,budget)
                if snap != self.interlock.snapshot() or self.clock() >= start.valid_until or start is not self.interlock.latest_pose_evidence():
                    decision = PathDecision(PathStatus.UNKNOWN,"geometry proof changed")
            if decision.status is not PathStatus.ALLOWED:
                if decision.status is PathStatus.UNKNOWN:
                    self._stop_failure(ticket,decision.reason)
                return SegmentExecution(decision,MotionOutcome(
                    MotionStatus.FAILED if self._geometric(decision) else MotionStatus.UNKNOWN,
                    decision.reason),False)
            auth = self.issuer.issue(ticket,start,segment,valid_until=min(budget.logical,start.valid_until))
            if auth is None:
                raise CommunicationError("segment authorization unavailable",False)
            self._require(ticket,CommandKind.MOVE,budget)
            kwargs = self._io(budget)
            submitted = True
            token = self.communication.send_move(segment,ticket=ticket,segment_authorization=auth,**kwargs)
            accepted = True
            outcome = self._poll(token,ticket,budget)
            if outcome.status is not MotionStatus.COMPLETED:
                self._stop_failure(ticket,outcome.reason)
                return SegmentExecution(decision,outcome,True)
            p,q,snap = self._stopped_observations(ticket,budget,segment.command_pose)
            with self.interlock.sync_lock:
                self._require(ticket,CommandKind.MOVE,budget)
                if snap != self.interlock.snapshot() or self.clock() >= min(p.valid_until,q.valid_until):
                    raise CommunicationError("completion publication proof changed",True)
                return SegmentExecution(decision,outcome,True)
        except Exception as exc:
            reason = self._reason(exc)
            unknown = accepted or (submitted and (not isinstance(exc,CommunicationError) or exc.acceptance_unknown))
            self._stop_failure(ticket,reason)
            if decision.status is not PathStatus.ALLOWED:
                decision = PathDecision(PathStatus.UNKNOWN,reason)
            status = (MotionStatus.UNKNOWN if decision.status is PathStatus.UNKNOWN or unknown or not submitted
                      else MotionStatus.FAILED)
            return SegmentExecution(decision,MotionOutcome(status,reason),unknown)

    def move_to(self, segment, *, ticket):
        if type(segment) is not MotionSegment:
            raise TypeError("segment must be MotionSegment")
        if not self._gate.acquire(False):
            return self._rejected("controller busy")
        try:
            if self._unavailable() or not self._current(ticket,CommandKind.MOVE):
                if not self._unavailable() and type(ticket) is PermitTicket and self.interlock.current_ticket() == ticket and ticket.owner is MotionOwner.ARM:
                    self._stop_failure(ticket,"current movement proof invalid")
                return self._rejected("movement request refused")
            return self._move(segment,ticket,self._budget())
        finally:
            self._gate.release()

    def execute_path(self, path, *, ticket):
        if type(path) is not MotionPath:
            raise TypeError("path must be MotionPath")
        count = len(path.segments)
        if not self._gate.acquire(False):
            d = PathDecision(PathStatus.UNKNOWN,"controller busy")
            return PathExecution(d,count,(),False,d.reason)
        pre = PathDecision(PathStatus.UNKNOWN,"path not evaluated")
        results = []
        try:
            if self._unavailable() or not self._current(ticket,CommandKind.MOVE):
                if not self._unavailable() and type(ticket) is PermitTicket and self.interlock.current_ticket() == ticket and ticket.owner is MotionOwner.ARM:
                    self._stop_failure(ticket,"current path proof invalid")
                return PathExecution(pre,count,(),False,"path request refused")
            budget = self._budget()
            start = self._pose(ticket,budget)
            snap = self.interlock.snapshot()
            pre = self._decision(path,start.pose)
            with self.interlock.sync_lock:
                self._require(ticket,CommandKind.MOVE,budget)
                if snap != self.interlock.snapshot() or self.clock() >= start.valid_until or start is not self.interlock.latest_pose_evidence():
                    pre = PathDecision(PathStatus.UNKNOWN,"preflight proof changed")
            if pre.status is not PathStatus.ALLOWED:
                if pre.status is PathStatus.UNKNOWN:
                    self._stop_failure(ticket,pre.reason)
                return PathExecution(pre,count,(),False,pre.reason)
            for segment in path.segments:
                self._require(ticket,CommandKind.MOVE,budget)
                result = self._move(segment,ticket,budget)
                if result.outcome.status is not MotionStatus.COMPLETED:
                    results.append(result)
                    return PathExecution(pre,count,tuple(results),False,result.outcome.reason)
                with self.interlock.sync_lock:
                    # If final publication loses the race, keep earlier results,
                    # but the just-finished segment is not certified completed.
                    try:
                        self._require(ticket,CommandKind.MOVE,budget)
                    except Exception as exc:
                        result = SegmentExecution(result.decision,MotionOutcome(MotionStatus.UNKNOWN,self._reason(exc)),True)
                    results.append(result)
                    if result.outcome.status is MotionStatus.COMPLETED and len(results)==count:
                        return PathExecution(pre,count,tuple(results),True,"")
                if result.outcome.status is not MotionStatus.COMPLETED:
                    self._stop_failure(ticket,result.outcome.reason)
                    return PathExecution(pre,count,tuple(results),False,result.outcome.reason)
        except Exception as exc:
            reason = self._reason(exc)
            self._stop_failure(ticket,reason)
            if not results:
                pre = PathDecision(PathStatus.UNKNOWN,reason)
            return PathExecution(pre,count,tuple(results),False,reason)
        finally:
            self._gate.release()

    def initialize(self, *, ticket):
        if not self._gate.acquire(False):
            return OperationResult(False,ArmState.BUSY,"controller busy")
        try:
            if (self._unavailable() or type(ticket) is not PermitTicket or
                    ticket.kind is not OperationKind.INITIALIZE or not self._current(ticket,CommandKind.CONNECT)):
                if (not self._unavailable() and type(ticket) is PermitTicket and ticket.kind is OperationKind.INITIALIZE and
                        self.interlock.current_ticket() == ticket and ticket.owner is MotionOwner.ARM):
                    return self._failed_operation(ticket,"current initialization proof invalid")
                return OperationResult(False,ArmState.FAULT,"initialization request refused")
            if self.interlock.connected:
                return OperationResult(False,ArmState.READY,"already connected")
            budget = self._budget()
            if not self._current(ticket,CommandKind.MOVE):
                return self._failed_operation(ticket,"position reference or route proof missing")
            if not self.communication.connect(ticket=ticket,**self._io(budget)):
                error = self.communication.last_error()
                return self._failed_operation(ticket,error.reason if error else "connection failed")
            token = self.communication.send_mock_setting(ticket=ticket,**self._io(budget))
            outcome = self._poll(token,ticket,budget)
            if outcome.status is not MotionStatus.COMPLETED:
                return self._failed_operation(ticket,outcome.reason)
            return self._move_standby(ticket,budget)
        except Exception as exc:
            return self._failed_operation(ticket,self._reason(exc))
        finally:
            self._gate.release()

    def _move_standby(self, ticket, budget):
        self._require(ticket,CommandKind.MOVE,budget)
        p = self._pose(ticket,budget)
        segment = MotionSegment(self.policy.standby_pose,self.policy.standby_speed,MotionPhase.STANDBY)
        snap = self.interlock.snapshot()
        decision = self._decision(MotionPath((segment,)),p.pose)
        already_there = self._match(segment.command_pose,p.pose)
        with self.interlock.sync_lock:
            self._require(ticket,CommandKind.MOVE,budget)
            if snap != self.interlock.snapshot() or self.clock() >= p.valid_until or p is not self.interlock.latest_pose_evidence():
                raise CommunicationError("standby plan proof changed",False)
        if decision.status is not PathStatus.ALLOWED:
            return self._failed_operation(ticket,decision.reason)
        if not already_there:
            result = self._move(segment,ticket,budget)
            if result.outcome.status is not MotionStatus.COMPLETED:
                return self._failed_operation(ticket,result.outcome.reason)
        p,q,snap = self._stopped_observations(ticket,budget,segment.command_pose)
        # Pose predicate runs outside the shared lock inside the publisher.
        if not self.interlock.publish_arm_standby(ticket,p,q,
                valid_until=min(budget.logical,self.clock()+max(0,budget.real-monotonic())),
                expected_snapshot=snap,real_deadline=budget.real):
            raise CommunicationError("standby proof publication refused",False)
        with self.interlock.sync_lock:
            self._require(ticket,CommandKind.MOVE,budget)
            if not self.interlock.standby_confirmed():
                raise CommunicationError("standby proof invalidated",False)
            return OperationResult(True,ArmState.STANDBY)

    def move_to_standby(self, *, ticket):
        if not self._gate.acquire(False):
            return OperationResult(False,ArmState.BUSY,"controller busy")
        try:
            if self._unavailable() or not self._current(ticket,CommandKind.MOVE):
                if not self._unavailable() and type(ticket) is PermitTicket and self.interlock.current_ticket() == ticket and ticket.owner is MotionOwner.ARM:
                    return self._failed_operation(ticket,"current standby proof invalid")
                return OperationResult(False,ArmState.FAULT,"standby request refused")
            return self._move_standby(ticket,self._budget())
        except Exception as exc:
            return self._failed_operation(ticket,self._reason(exc))
        finally:
            self._gate.release()

    def is_standby_confirmed(self):
        return self.interlock.standby_confirmed()

    def close(self, *, ticket=None):
        if not self._gate.acquire(False):
            return OperationResult(False, ArmState.BUSY, "controller busy")
        try:
            if self._closed:
                return OperationResult(True, ArmState.DISCONNECTED)
            if self._close_failed:
                return OperationResult(False, ArmState.FAULT, "previous authorized close failed")
            if not self.interlock.begin_arm_close(ticket=ticket):
                # Pure refusal: do not revoke, stop, or mark this controller closed.
                return OperationResult(False, ArmState.READY, "close ownership refused")
            self._stop.set()
            try:
                if not self.communication.close_without_stop_allowed():
                    stop = self.safety.request_close_stop()
                    if stop.confirmation is not StopConfirmation.CONFIRMED:
                        raise CommunicationError(stop.reason or "stop not confirmed", True)
                    if not self.communication.wait_until_idle(self.communication.deadlines.communication):
                        raise CommunicationError("worker not idle after stop", True)
                    with self.interlock.sync_lock:
                        snap = self.interlock.snapshot()
                        if (snap.unresolved or snap.accepted or snap.reservations or
                                self.communication.quarantined or self.communication.active_command is not None):
                            raise CommunicationError("unresolved work after stop", True)
                    self.communication.disconnect()
                self.communication.shutdown(timeout=self.policy.operation_timeout)
            except Exception as exc:
                self._close_failed = True
                self.communication.seal_failed_close()
                return OperationResult(False, ArmState.FAULT, str(exc) or "authorized close failed")
            self._closed = True
            return OperationResult(True, ArmState.DISCONNECTED)
        finally:
            self._gate.release()
