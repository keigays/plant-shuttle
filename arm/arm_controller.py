"""Synchronous, mock-only arm operation coordinator (T06)."""
from dataclasses import dataclass
import math
from threading import Lock, Event
from time import monotonic

from arm.models import (Pose, MotionPath, MotionSegment, PathDecision, PathStatus,
                        MotionOutcome, MotionStatus, OperationResult, ArmState,
                        DeviceMotion, StopConfirmation)
from arm.communication_backend import CommunicationError
from arm.workspace import SegmentAuthorizationIssuer
from system.motion_interlock import (MotionInterlock, MotionOwner, OperationKind,
                                     CommandKind, PermitTicket)


def _finite_positive(value, name):
    if isinstance(value, bool) or not isinstance(value, (float, int)) or not math.isfinite(value) or value <= 0:
        raise ValueError(f"{name} must be finite and positive")
    return float(value)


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
        if self.mock_only is not True or type(self.standby_pose) is not Pose:
            raise ValueError("mock-only policy and standby Pose required")
        for n in ("standby_speed", "operation_timeout", "poll_interval", "standby_proof_ttl"):
            object.__setattr__(self, n, _finite_positive(getattr(self, n), n))
        if self.poll_interval >= self.operation_timeout or type(self.max_polls) is not int or self.max_polls <= 0:
            raise ValueError("invalid polling policy")


@dataclass(frozen=True)
class SegmentExecution:
    decision: PathDecision
    outcome: MotionOutcome
    acceptance_may_have_occurred: bool

    def __post_init__(self):
        if type(self.decision) is not PathDecision or type(self.outcome) is not MotionOutcome or type(self.acceptance_may_have_occurred) is not bool:
            raise TypeError("invalid segment result")
        if self.outcome.status is MotionStatus.PENDING:
            raise ValueError("PENDING is not a terminal result")
        if self.decision.status is not PathStatus.ALLOWED and self.acceptance_may_have_occurred:
            raise ValueError("rejected path cannot have been accepted")
        if self.outcome.status is MotionStatus.COMPLETED and (self.decision.status is not PathStatus.ALLOWED or not self.acceptance_may_have_occurred):
            raise ValueError("completed movement must have been accepted")


@dataclass(frozen=True)
class PathExecution:
    preflight: PathDecision
    requested_count: int
    results: tuple
    completed: bool
    reason: str

    def __post_init__(self):
        if type(self.preflight) is not PathDecision or type(self.requested_count) is not int or self.requested_count <= 0:
            raise ValueError("invalid path result")
        if type(self.results) is not tuple or any(type(x) is not SegmentExecution for x in self.results):
            raise TypeError("results must be a tuple of SegmentExecution")
        if len(self.results) > self.requested_count or type(self.completed) is not bool or type(self.reason) is not str:
            raise ValueError("invalid path result fields")
        all_done = (self.preflight.status is PathStatus.ALLOWED and len(self.results) == self.requested_count and
                    all(x.outcome.status is MotionStatus.COMPLETED for x in self.results))
        if self.completed != all_done:
            raise ValueError("completed must mean every requested segment completed")
        if self.preflight.status is not PathStatus.ALLOWED and self.results:
            raise ValueError("preflight rejection must have no results")
        if not self.completed and not self.reason.strip():
            raise ValueError("incomplete path requires reason")


class ArmController:
    def __init__(self, communication, workspace, safety, interlock, *, policy, clock, wait_interval=None):
        if type(interlock) is not MotionInterlock or communication.interlock is not interlock or safety.interlock is not interlock:
            raise ValueError("components must share MotionInterlock")
        if communication.sync_lock is not interlock.sync_lock or safety.communication is not communication:
            raise ValueError("components must share communication lock")
        if type(policy) is not ControllerPolicy or not callable(clock):
            raise TypeError("policy and clock required")
        self.communication, self.workspace, self.safety, self.interlock = communication, workspace, safety, interlock
        self.policy, self.clock = policy, clock
        if clock is not interlock.clock or clock is not communication.clock or clock is not safety.clock:
            raise ValueError("components must share one monotonic clock")
        interlock.configure_arm_standby(policy.standby_pose, policy.standby_proof_ttl)
        self.issuer = SegmentAuthorizationIssuer(interlock, workspace)
        self._gate = Lock()
        self._closed = False
        self._close_failed = False
        self._stop = Event()
        self._wait = wait_interval

    def _deadline(self):
        return self.clock() + self.policy.operation_timeout, monotonic() + self.policy.operation_timeout

    def _check_time(self, deadline, real_deadline, polls):
        if polls >= self.policy.max_polls or self.clock() >= deadline or monotonic() >= real_deadline:
            raise TimeoutError("controller operation deadline expired")

    def _pose(self, ticket, deadline):
        return self.communication.read_pose_evidence(ticket=ticket, deadline=deadline)

    def get_pose(self, *, ticket):
        if self._closed or self._close_failed:
            raise CommunicationError("controller closed or close failed", False)
        if not self.interlock.validate(ticket, CommandKind.READ_POSE):
            raise CommunicationError("pose ticket invalid", False)
        return self._pose(ticket, self.clock()+self.policy.operation_timeout).pose

    def check_path(self, path, *, ticket):
        if self._closed or self._close_failed:
            return PathDecision(PathStatus.UNKNOWN, "controller closed or close failed")
        if type(path) is not MotionPath or not self.interlock.validate(ticket, CommandKind.READ_POSE):
            return PathDecision(PathStatus.UNKNOWN, "invalid path or ticket")
        return self.workspace.check_path(path, self.get_pose(ticket=ticket))

    def _move(self, segment, ticket, deadline, real_deadline):
        polls = 0
        try:
            start = self._pose(ticket, deadline)
            decision = self.workspace.check_path(MotionPath((segment,)), start.pose)
            if decision.status is not PathStatus.ALLOWED:
                return SegmentExecution(decision, MotionOutcome(MotionStatus.FAILED, decision.reason or decision.status.value), False)
            auth = self.issuer.issue(ticket, start, segment, valid_until=min(deadline, start.valid_until))
            if auth is None:
                return SegmentExecution(PathDecision(PathStatus.UNKNOWN, "segment authorization unavailable"), MotionOutcome(MotionStatus.UNKNOWN, "segment authorization unavailable"), False)
            token = self.communication.send_move(segment, ticket=ticket, segment_authorization=auth, deadline=deadline)
            while True:
                self._check_time(deadline, real_deadline, polls)
                if not self.safety.monitor(deadline=deadline):
                    raise CommunicationError("safety monitor failed", True)
                outcome = self.communication.read_completion(token, ticket=ticket, deadline=deadline)
                polls += 1
                if outcome.status is MotionStatus.COMPLETED:
                    final = self._pose(ticket, deadline)
                    if final.pose != segment.command_pose:
                        raise CommunicationError("completed pose mismatch", True)
                    return SegmentExecution(decision, outcome, True)
                if outcome.status in (MotionStatus.FAILED, MotionStatus.UNKNOWN):
                    return SegmentExecution(decision, outcome, True)
                self._wait_once(deadline, real_deadline)
        except Exception as exc:
            self.safety.request_stop(getattr(exc, "reason", str(exc)) or "controller operation failed")
            unknown = bool(getattr(exc, "acceptance_unknown", False)) or 'token' in locals()
            status = MotionStatus.UNKNOWN if unknown else MotionStatus.FAILED
            return SegmentExecution(locals().get("decision", PathDecision(PathStatus.UNKNOWN, "execution failed")),
                                    MotionOutcome(status, str(exc) or "execution failed"), unknown)

    def _wait_once(self, deadline, real_deadline):
        if self._stop.is_set():
            raise CommunicationError("stop requested", True)
        duration = min(self.policy.poll_interval, max(0, deadline-self.clock()), max(0, real_deadline-monotonic()))
        if self._wait:
            self._wait(duration, self._stop)
        else:
            self._stop.wait(duration)
        if self._stop.is_set():
            raise CommunicationError("stop requested", True)

    def move_to(self, segment, *, ticket):
        if self._closed or self._close_failed:
            d = PathDecision(PathStatus.UNKNOWN, "controller closed or close failed")
            return SegmentExecution(d, MotionOutcome(MotionStatus.UNKNOWN, d.reason), False)
        if not self._gate.acquire(False):
            d=PathDecision(PathStatus.UNKNOWN,"controller busy")
            return SegmentExecution(d,MotionOutcome(MotionStatus.UNKNOWN,"controller busy"),False)
        try:
            dl, rd=self._deadline(); return self._move(segment,ticket,dl,rd)
        finally: self._gate.release()

    def execute_path(self, path, *, ticket):
        if type(path) is not MotionPath:
            raise TypeError("path must be MotionPath")
        if self._closed or self._close_failed:
            d = PathDecision(PathStatus.UNKNOWN, "controller closed or close failed")
            return PathExecution(d, len(path.segments), (), False, d.reason)
        if not self._gate.acquire(False):
            d=PathDecision(PathStatus.UNKNOWN,"controller busy"); return PathExecution(d,len(path.segments),(),False,d.reason)
        try:
            dl,rd=self._deadline(); start=self._pose(ticket,dl)
            pre=self.workspace.check_path(path,start.pose)
            if pre.status is not PathStatus.ALLOWED: return PathExecution(pre,len(path.segments),(),False,pre.reason or pre.status.value)
            results=[]
            for seg in path.segments:
                self._check_time(dl,rd,len(results))
                result=self._move(seg,ticket,dl,rd); results.append(result)
                if result.outcome.status is not MotionStatus.COMPLETED:
                    return PathExecution(pre,len(path.segments),tuple(results),False,result.outcome.reason)
            return PathExecution(pre,len(path.segments),tuple(results),True,"")
        except Exception as exc:
            d=PathDecision(PathStatus.UNKNOWN,"preflight failed")
            return PathExecution(d,len(path.segments),(),False,str(exc) or "preflight failed")
        finally: self._gate.release()

    def initialize(self, *, ticket):
        if self._closed or self._close_failed:
            return OperationResult(False, ArmState.DISCONNECTED if self._closed else ArmState.FAULT, "controller closed or close failed")
        if not self._gate.acquire(False): return OperationResult(False,ArmState.FAULT,"controller busy")
        try:
            dl,rd=self._deadline()
            if ticket.kind is not OperationKind.INITIALIZE or not self.communication.connect(ticket=ticket,deadline=dl):
                return OperationResult(False,ArmState.FAULT,self.communication.last_error().reason if self.communication.last_error() else "initialize rejected")
            tok=self.communication.send_mock_setting(ticket=ticket,deadline=dl)
            for n in range(self.policy.max_polls):
                self._check_time(dl,rd,n)
                if not self.safety.monitor(deadline=dl): raise CommunicationError("initialization monitor failed",True)
                out=self.communication.read_completion(tok,ticket=ticket,deadline=dl)
                if out.status is MotionStatus.COMPLETED: break
                if out.status is not MotionStatus.PENDING: raise CommunicationError(out.reason or "setting failed",True)
                self._wait_once(dl,rd)
            else: raise TimeoutError("setting poll limit reached")
            result=self._move_standby(ticket,dl,rd)
            return OperationResult(result.ok, ArmState.STANDBY if result.ok else ArmState.FAULT,result.reason)
        except Exception as exc:
            stop=self.safety.request_stop(str(exc) or "initialize failed")
            return OperationResult(False,ArmState.STOPPED if stop.confirmation is StopConfirmation.CONFIRMED else ArmState.FAULT,str(exc))
        finally: self._gate.release()

    def _move_standby(self,ticket,dl,rd):
        current=self._pose(ticket,dl).pose
        segment=MotionSegment(self.policy.standby_pose,self.policy.standby_speed,__import__('arm.models',fromlist=['MotionPhase']).MotionPhase.STANDBY)
        decision=self.workspace.check_path(MotionPath((segment,)),current)
        if decision.status is not PathStatus.ALLOWED: return OperationResult(False,ArmState.FAULT,decision.reason)
        result=self._move(segment,ticket,dl,rd)
        if result.outcome.status is not MotionStatus.COMPLETED: return OperationResult(False,ArmState.FAULT,result.outcome.reason)
        return OperationResult(False,ArmState.FAULT,"standby evidence publisher required")

    def move_to_standby(self, *, ticket):
        if self._closed or self._close_failed:
            return OperationResult(False, ArmState.DISCONNECTED if self._closed else ArmState.FAULT, "controller closed or close failed")
        if not self._gate.acquire(False): return OperationResult(False,ArmState.FAULT,"controller busy")
        try:
            dl,rd=self._deadline(); return self._move_standby(ticket,dl,rd)
        finally: self._gate.release()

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
