"""Mock-only safety orchestration; never controls physical hardware."""
from dataclasses import dataclass
import math
from threading import Condition

from .communication_backend import CommunicationError
from .models import StopConfirmation, StopOutcome, StopSendStatus
from system.motion_interlock import MotionOwner, OperationKind, CommandKind


@dataclass(frozen=True)
class SafetyPolicy:
    monitor_timeout: float = 2.0

    def __post_init__(self):
        if type(self.monitor_timeout) not in (int, float) or not math.isfinite(self.monitor_timeout) or self.monitor_timeout <= 0:
            raise ValueError("monitor_timeout must be finite and positive")


class SafetyManager:
    def __init__(self, interlock, communication, *, clock, policy=None):
        from .arm_communication import ArmCommunication
        from system.motion_interlock import MotionInterlock
        if type(interlock) is not MotionInterlock or type(communication) is not ArmCommunication:
            raise TypeError("interlock and communication are required")
        if communication.interlock is not interlock or communication.sync_lock is not interlock.sync_lock:
            raise ValueError("communication and safety manager must share the interlock lock")
        self.interlock, self.communication, self.clock = interlock, communication, clock
        self.policy = policy or SafetyPolicy()
        self._cv = Condition(interlock.sync_lock)
        self._monitoring = None
        self._stop = None
        self._stop_pending = False

    def motion_allowed(self):
        with self.interlock.sync_lock:
            ticket = self.interlock.current_ticket()
            if ticket is None or ticket.owner is not MotionOwner.ARM:
                return False
            if not self.interlock.validate(ticket, CommandKind.READ_STATUS):
                return False
            if self.interlock.session_id() is None:
                return False
            return self.interlock.required_evidence_deadline(ticket) is not None

    def monitor(self):
        with self._cv:
            if self._monitoring is not None:
                context, future = self._monitoring
                while not future["done"]:
                    remaining = context.deadline - self.clock()
                    if remaining <= 0:
                        self.interlock.revoke("monitor deadline expired")
                        future.update(done=True, result=False)
                        self._cv.notify_all()
                        break
                    self._cv.wait(timeout=remaining)
                return future["result"]
            context = self.interlock.begin_monitor(deadline=self.clock() + self.policy.monitor_timeout)
            state = {"done": False, "result": False}
            self._monitoring = (context, state)
        try:
            if context.session_id == "none":
                with self.interlock.sync_lock:
                    result = (self.interlock.owner is not MotionOwner.ARM or
                              (context.ticket is not None and context.ticket.kind is OperationKind.INITIALIZE and
                              self.interlock.validate(context.ticket, CommandKind.CONNECT)))
            else:
                evidence = self.communication.read_status_evidence(ticket=context.ticket, context=context)
                with self.interlock.sync_lock:
                    accepted = self.interlock.accept_status_evidence(context, evidence)
                    result = bool(accepted and evidence.status.connected and evidence.status.fault is False
                                  and evidence.status.motion.value != "unknown")
                    if result and context.ticket is not None:
                        result = self.motion_allowed()
                    if not result and context.ticket is not None and self.interlock.current_ticket() == context.ticket:
                        self.interlock.revoke("monitor status invalid")
        except Exception as exc:
            with self.interlock.sync_lock:
                if context.ticket is not None and self.interlock.current_ticket() == context.ticket:
                    self.interlock.revoke(getattr(exc, "reason", "monitor failed"))
                self.interlock.cancel_monitor(context)
            result = False
        with self._cv:
            if self._monitoring is not None and self._monitoring[0] == context:
                state["done"], state["result"] = True, bool(result)
                self._monitoring = None
                self._cv.notify_all()
        return bool(result)

    def request_stop(self, reason):
        if type(reason) is not str or not reason.strip():
            raise ValueError("stop reason is required")
        with self._cv:
            if self._stop_pending:
                completed = self._cv.wait_for(lambda: not self._stop_pending,
                                              timeout=self.communication.deadlines.stop)
                if not completed and self._stop_pending:
                    self._stop = StopOutcome(True, StopSendStatus.UNKNOWN,
                                             StopConfirmation.UNKNOWN, "stop deadline expired")
                    self._stop_pending = False
                    self._cv.notify_all()
                return self._stop
            if self._stop is not None:
                return self._stop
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
        with self._cv:
            if not self._stop_pending:
                return self._stop
            self._stop = outcome
            self._stop_pending = False
            self._cv.notify_all()
            return outcome
