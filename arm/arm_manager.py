"""Synchronous manager for the in-process mock pollination station."""
from math import isfinite
from threading import Lock

from arm.models import (ArmState, BatchResult, BatchStatus, FlowerTarget, MotionStatus,
                        OperationResult, PathStatus, PollinationResult, ResultStatus,
                        StopConfirmation, Vector3)
from arm.pollination import FlowerGeometryRejected, Pollination, PollinationPreparationError
from system.motion_interlock import CommandKind, MotionOwner, OperationKind


class ArmManager:
    def __init__(self, pollination: Pollination):
        if type(pollination) is not Pollination:
            raise TypeError("mock Pollination required")
        self.pollination = pollination
        self.controller = pollination.controller
        self.interlock = self.controller.interlock
        self._closed = False
        self._gate = Lock()
        self._state = ArmState.DISCONNECTED

    def get_state(self):
        with self.interlock.sync_lock:
            if self._closed:
                return ArmState.DISCONNECTED
            if self.interlock.fault_reason is not None:
                return ArmState.STOPPED if self._state is ArmState.STOPPED else ArmState.FAULT
            if self._state is ArmState.STANDBY and not self.is_standby_confirmed():
                return ArmState.READY
            return self._state

    def is_standby_confirmed(self):
        return self.controller.is_standby_confirmed()

    def _stop(self, reason):
        detail = self.controller.safety.request_stop(reason)
        with self.interlock.sync_lock:
            ledger = self.interlock.snapshot()
            comm = self.controller.communication
            ok = (detail.requested and detail.confirmation is StopConfirmation.CONFIRMED
                  and not (ledger.reservations or ledger.accepted or ledger.unresolved
                           or comm.worker_busy or comm.quarantined or comm.active_command is not None))
            self._state = ArmState.STOPPED if ok else ArmState.FAULT
            return OperationResult(ok, self._state, detail.reason or reason)

    def stop(self):
        return self._stop("manager stop requested")

    def _grant(self, kind):
        with self.interlock.sync_lock:
            state = self.get_state()
            if self._closed:
                return None
            if kind is OperationKind.INITIALIZE:
                if state is not ArmState.DISCONNECTED:
                    return None
            elif state not in (ArmState.READY, ArmState.STANDBY):
                return None
            ticket = self.interlock.grant_arm(kind)
            if ticket is not None:
                self._state = ArmState.INITIALIZING if kind is OperationKind.INITIALIZE else ArmState.BUSY
            return ticket

    def _finish(self, ticket):
        # Caller holds the shared lock through result construction.
        if not self.is_standby_confirmed() or not self.interlock.release(ticket):
            raise RuntimeError("standby evidence or ticket release failed")
        self._state = ArmState.STANDBY

    def _standby_operation(self, kind, operation):
        if not self._gate.acquire(False):
            return OperationResult(False, self.get_state(), "manager busy")
        try:
            ticket = self._grant(kind)
            if ticket is None:
                return OperationResult(False, self.get_state(), "arm permission unavailable")
            try:
                result = operation(ticket=ticket)
                if not result.ok:
                    raise RuntimeError(result.reason)
                with self.interlock.sync_lock:
                    self._finish(ticket)
                    return OperationResult(True, self._state)
            except Exception as exc:
                reason = str(exc) or "arm operation failed"
                return OperationResult(False, self._stop(reason).state, reason)
        finally:
            self._gate.release()

    def initialize(self):
        return self._standby_operation(OperationKind.INITIALIZE, self.controller.initialize)

    def move_to_standby(self):
        return self._standby_operation(OperationKind.STANDBY, self.controller.move_to_standby)

    def close(self):
        if not self._gate.acquire(False):
            return OperationResult(False, self.get_state(), "manager busy")
        try:
            result = self.controller.close()
            with self.interlock.sync_lock:
                self._closed = self._closed or result.ok
                if result.ok or self.interlock.fault_reason is not None:
                    self._state = result.state
                return OperationResult(result.ok, self.get_state(), result.reason)
        finally:
            self._gate.release()

    def can_pollinate(self, target):
        with self.interlock.sync_lock:
            if (not self._valid(target) or self.get_state() is not ArmState.STANDBY
                    or self.interlock.owner is not MotionOwner.NONE):
                return False
            observation = self.interlock.latest_pose_evidence()
            if observation is None:
                return False
            snapshot = self.interlock.snapshot()
        try:
            path = self.pollination.generate_path(target, observation.pose)
            decision = self.controller.workspace.check_path(path, observation.pose)
        except Exception:
            # A diagnostic cannot establish reachability if the predicate fails.
            return False
        with self.interlock.sync_lock:
            return (decision.status is PathStatus.ALLOWED
                    and snapshot == self.interlock.snapshot()
                    and observation is self.interlock.latest_pose_evidence()
                    and self.interlock.owner is MotionOwner.NONE
                    and self.get_state() is ArmState.STANDBY
                    and self.is_standby_confirmed())

    @staticmethod
    def _valid(target):
        return (type(target) is FlowerTarget and type(target.flower_id) is int
                and type(target.position) is Vector3 and all(type(v) is float and isfinite(v)
                for v in (target.position.x, target.position.y, target.position.z)))

    def _reject(self, targets, reason):
        results = tuple(PollinationResult(t.flower_id, ResultStatus.NOT_EXECUTED, reason) for t in targets)
        state = self.get_state()
        return BatchResult(BatchStatus.REJECTED, results, state, state is ArmState.STANDBY, reason)

    @staticmethod
    def _classify(detail):
        outcome = detail.outcome
        if detail.path_result.completed and outcome.status is MotionStatus.COMPLETED and outcome.retreat_confirmed:
            return ResultStatus.COMPLETED
        if outcome.contact_may_have_started:
            return ResultStatus.UNKNOWN
        path = detail.path_result
        if any(step.acceptance_may_have_occurred for step in path.results):
            return ResultStatus.ABORTED_BEFORE_CONTACT
        decision = path.results[-1].decision if path.results else path.preflight
        return {PathStatus.UNREACHABLE: ResultStatus.UNREACHABLE,
                PathStatus.UNSAFE: ResultStatus.UNSAFE_PATH}.get(decision.status, ResultStatus.ABORTED_BEFORE_CONTACT)

    def pollinate_batch(self, targets):
        items = tuple(targets) if type(targets) is list else ()
        if (not items or not all(self._valid(t) for t in items)
                or len({t.flower_id for t in items}) != len(items)):
            return self._reject((), "invalid or duplicate flower targets")
        if not self._gate.acquire(False):
            return self._reject(items, "manager busy")
        try:
            ticket = self._grant(OperationKind.POLLINATION)
            if ticket is None:
                return self._reject(items, "pollination permission unavailable")
            results = []
            active = None
            try:
                for target in items:
                    if not self.interlock.validate(ticket, CommandKind.MOVE):
                        raise RuntimeError("pollination permission expired")
                    active = target
                    try:
                        detail = self.pollination.execute(target, ticket=ticket)
                    except FlowerGeometryRejected as exc:
                        with self.interlock.sync_lock:
                            if not self.interlock.validate(ticket, CommandKind.MOVE):
                                raise PollinationPreparationError("skip permission lost") from exc
                            results.append(PollinationResult(target.flower_id, ResultStatus.UNREACHABLE, str(exc)))
                            active = None
                        continue
                    status = self._classify(detail)
                    with self.interlock.sync_lock:
                        if status in (ResultStatus.UNREACHABLE, ResultStatus.UNSAFE_PATH) and not self.interlock.validate(ticket, CommandKind.MOVE):
                            status = ResultStatus.ABORTED_BEFORE_CONTACT
                        results.append(PollinationResult(target.flower_id, status, detail.outcome.reason))
                        active = None
                    if status in (ResultStatus.UNKNOWN, ResultStatus.ABORTED_BEFORE_CONTACT):
                        raise RuntimeError(detail.outcome.reason)
                returned = self.controller.move_to_standby(ticket=ticket)
                if not returned.ok:
                    raise RuntimeError(returned.reason)
                with self.interlock.sync_lock:
                    self._finish(ticket)
                    return BatchResult(BatchStatus.FINISHED, tuple(results), self._state, True)
            except Exception as exc:
                reason = str(exc) or "pollination batch interrupted"
                stopped = self._stop(reason)
                if active is not None:
                    status = (ResultStatus.ABORTED_BEFORE_CONTACT if isinstance(exc, PollinationPreparationError)
                              else ResultStatus.UNKNOWN)
                    results.append(PollinationResult(active.flower_id, status, reason))
                results.extend(PollinationResult(t.flower_id, ResultStatus.NOT_EXECUTED, reason)
                               for t in items[len(results):])
                return BatchResult(BatchStatus.ABORTED, tuple(results), stopped.state, False, reason)
        finally:
            self._gate.release()
