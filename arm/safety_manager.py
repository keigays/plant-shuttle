"""Mock-only safety orchestration; never controls physical hardware."""
from dataclasses import dataclass
import math
from threading import Condition
from time import monotonic

from .communication_backend import CommunicationError
from .models import StopConfirmation, StopOutcome, StopSendStatus
from system.motion_interlock import MotionOwner, OperationKind, CommandKind


@dataclass(frozen=True)
class SafetyPolicy:
    monitor_timeout: float = 2.0

    def __post_init__(self):
        if (type(self.monitor_timeout) not in (int, float) or
                not math.isfinite(self.monitor_timeout) or self.monitor_timeout <= 0):
            raise ValueError("monitor_timeout must be finite and positive")


class SafetyManager:
    """Coordinates a single monitor and stop result on MotionInterlock's lock."""

    def __init__(self, interlock, communication, *, clock, policy=None):
        from .arm_communication import ArmCommunication
        from system.motion_interlock import MotionInterlock
        if type(interlock) is not MotionInterlock or type(communication) is not ArmCommunication:
            raise TypeError("interlock and communication are required")
        if communication.interlock is not interlock or communication.sync_lock is not interlock.sync_lock:
            raise ValueError("communication and safety manager must share the interlock lock")
        if clock is not interlock.clock or clock is not communication.clock or not callable(clock):
            raise ValueError("safety, communication, and interlock must share one monotonic clock")
        self.interlock, self.communication, self.clock = interlock, communication, clock
        self.policy = policy or SafetyPolicy()
        self._cv = Condition(interlock.sync_lock)
        self._monitor_state = None
        self._stop = None
        self._stop_pending = False

    def motion_allowed(self):
        with self.interlock.sync_lock:
            ticket = self.interlock.current_ticket()
            if ticket is None or ticket.owner is not MotionOwner.ARM:
                return False
            if (self.communication.fault_latched or self.communication.quarantined or
                    self.communication.closing or self.interlock.fault_reason is not None):
                if self.interlock.current_ticket() == ticket:
                    self.interlock.revoke("communication unavailable or latched")
                return False
            if not self.interlock.validate(ticket, CommandKind.READ_STATUS):
                if self.interlock.current_ticket() == ticket:
                    self.interlock.revoke("required permission or evidence expired")
                return False
            if self.interlock.session_id() is None:
                return False
            evidence = self.interlock.latest_status_evidence()
            pose = self.interlock.latest_pose_evidence()
            unresolved_move = self.interlock.has_unresolved_move(ticket)
            pose_ok = (pose is not None and pose.session_id == self.interlock.session_id() and
                       pose.environment_revision == self.interlock.environment_revision and
                       pose.observed_at <= self.clock() < pose.valid_until)
            status_ok = (evidence is not None and evidence.ticket == ticket and
                         evidence.session_id == self.interlock.session_id() and
                         evidence.status.connected is True and evidence.status.fault is False and
                         evidence.status.motion.value != "unknown" and
                         evidence.observed_at <= self.clock() < evidence.valid_until)
            if not status_ok:
                return False
            if evidence.status.motion.value == "moving" and not unresolved_move:
                return False
            if not pose_ok and not unresolved_move and ticket.kind is not OperationKind.INITIALIZE:
                return False
            return True

    @property
    def monitor_waiter_count(self):
        with self.interlock.sync_lock:
            return self._monitor_state["waiters"] if self._monitor_state is not None else 0

    def _finish_monitor_locked(self, state, result, *, cancel=True):
        if state["done"]:
            return state["result"]
        state["done"] = True
        state["result"] = bool(result)
        context = state["context"]
        if cancel:
            self.interlock.cancel_monitor(context)
        if self._monitor_state is state:
            self._monitor_state = None
        self._cv.notify_all()
        return state["result"]

    def _expire_monitor_locked(self, state):
        context = state["context"]
        if context.ticket is not None and self.interlock.current_ticket() == context.ticket:
            self.interlock.revoke("monitor real-time deadline expired")
        return self._finish_monitor_locked(state, False)

    def monitor(self, *, deadline=None, real_deadline=None, ticket=None):
        # A controller supplies its original ticket and both absolute deadlines.
        # Legacy callers retain the one-monitor shared-result contract.
        for value in (deadline, real_deadline):
            if value is not None and (type(value) not in (int, float) or not math.isfinite(value)):
                raise ValueError("monitor deadline must be finite")
        caller_real = monotonic() + self.policy.monitor_timeout
        if real_deadline is not None:
            caller_real = min(caller_real, real_deadline)
        if deadline is not None:
            caller_real = min(caller_real, monotonic() + max(0, deadline-self.clock()))
        with self._cv:
            if ticket is not None and self.interlock.current_ticket() != ticket:
                return False
            if monotonic() >= caller_real:
                return False
            state = self._monitor_state
            if state is not None:
                state["waiters"] += 1
                self._cv.notify_all()
                try:
                    while not state["done"]:
                        remaining = min(state["real_deadline"], caller_real) - monotonic()
                        if remaining <= 0:
                            if monotonic() >= state["real_deadline"]:
                                self._expire_monitor_locked(state)
                            return False
                        self._cv.wait(timeout=remaining)
                    return bool(state["result"] and monotonic() < caller_real and
                                (deadline is None or self.clock() < deadline) and
                                (ticket is None or self.interlock.current_ticket() == ticket))
                finally:
                    state["waiters"] -= 1
                    self._cv.notify_all()
            real_deadline = caller_real
            logical_deadline = self.clock() + min(self.policy.monitor_timeout, max(0, real_deadline-monotonic()))
            if deadline is not None:
                logical_deadline = min(logical_deadline, deadline)
            try:
                context = self.interlock.begin_monitor(deadline=logical_deadline)
            except Exception:
                ticket = self.interlock.current_ticket()
                if ticket is not None and ticket.owner is MotionOwner.ARM and self.interlock.fault_reason is None:
                    self.interlock.revoke("monitor prerequisites missing or expired")
                return False
            state = {"context": context, "real_deadline": real_deadline,
                     "done": False, "result": False, "waiters": 0}
            self._monitor_state = state

        result = False
        try:
            context = state["context"]
            if context.session_id == "none":
                with self.interlock.sync_lock:
                    if self.interlock.fault_reason is not None:
                        result = False
                    elif self.interlock.owner is MotionOwner.NONE:
                        result = True
                    else:
                        result = bool(context.ticket is not None and
                                      context.ticket.kind is OperationKind.INITIALIZE and
                                      self.interlock.current_ticket() == context.ticket and
                                      self.interlock.validate(context.ticket, CommandKind.CONNECT))
                        if not result and context.ticket is not None and self.interlock.current_ticket() == context.ticket:
                            self.interlock.revoke("initialization monitor conditions invalid")
            else:
                evidence = self.communication.read_status_evidence(ticket=context.ticket, context=context,
                    deadline=context.deadline, real_deadline=real_deadline)
                with self.interlock.sync_lock:
                    accepted = (monotonic() < real_deadline and self.clock() < context.deadline and
                                self.interlock.accept_status_evidence(context, evidence))
                    result = bool(accepted and evidence.status.connected is True and
                                  evidence.status.fault is False and
                                  evidence.status.motion.value != "unknown")
                    if result and context.ticket is not None:
                        result = self.motion_allowed()
                    if not result and context.ticket is not None and self.interlock.current_ticket() == context.ticket:
                        self.interlock.revoke("monitor status invalid")
        except Exception as exc:
            with self.interlock.sync_lock:
                if state["context"].ticket is not None and self.interlock.current_ticket() == state["context"].ticket:
                    self.interlock.revoke(getattr(exc, "reason", "monitor failed"))
                self.interlock.cancel_monitor(state["context"])
            result = False

        with self._cv:
            if not state["done"] and (monotonic() >= state["real_deadline"] or self.clock() >= state["context"].deadline):
                return self._expire_monitor_locked(state)
            if state["done"]:
                return state["result"]
            return self._finish_monitor_locked(state, result, cancel=True)

    def request_close_stop(self):
        """Share the stop already fenced by begin_arm_close, without re-revoking."""
        with self._cv:
            if not self.interlock.arm_closing or self.interlock.fault_reason is None:
                raise CommunicationError("close not authorized", False)
        return self._request_stop("controller close", already_fenced=True)

    def request_stop(self, reason):
        return self._request_stop(reason, already_fenced=False)

    def _request_stop(self, reason, *, already_fenced):
        if type(reason) is not str or not reason.strip():
            raise ValueError("stop reason is required")
        with self._cv:
            if self._stop_pending:
                real_deadline = monotonic() + self.communication.deadlines.stop
                while self._stop_pending:
                    remaining = real_deadline - monotonic()
                    if remaining <= 0:
                        self._stop = StopOutcome(True, StopSendStatus.UNKNOWN,
                                                 StopConfirmation.UNKNOWN, "stop real-time deadline expired")
                        self._stop_pending = False
                        self._cv.notify_all()
                        break
                    self._cv.wait(timeout=remaining)
                return self._stop
            if self._stop is not None:
                return self._stop
            if not already_fenced and not self.interlock.arm_closing and self.interlock.fault_reason is None:
                self.interlock.revoke(reason)
            self._stop = StopOutcome(True, StopSendStatus.NOT_ATTEMPTED,
                                     StopConfirmation.UNKNOWN, "stop confirmation pending")
            self._stop_pending = True
        try:
            outcome = self.communication.request_stop()
            if type(outcome) is not StopOutcome:
                raise TypeError("invalid stop result")
        except Exception as exc:
            outcome = StopOutcome(True, StopSendStatus.UNKNOWN, StopConfirmation.UNKNOWN,
                                  getattr(exc, "reason", "stop request failed"))
        if outcome.confirmation is StopConfirmation.CONFIRMED:
            idle = self.communication.wait_until_idle(self.communication.deadlines.communication)
            lower_clear = (idle and not self.communication.quarantined and
                           self.communication.active_command is None)
            self.interlock.resolve_after_stop(confirmed=True, lower_layer_clear=lower_clear)
        with self._cv:
            if not self._stop_pending:
                return self._stop
            self._stop = outcome
            self._stop_pending = False
            self._cv.notify_all()
            return outcome
