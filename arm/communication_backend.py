"""T04 logical communication contracts. No serial or hardware implementation."""
from dataclasses import dataclass
from enum import Enum
from threading import RLock
from typing import Protocol
from .models import CommandToken, MotionStatus, MotionSegment, Pose, DeviceStatus, StopSendStatus

class CommunicationError(RuntimeError):
    def __init__(self, reason: str, acceptance_unknown: bool = False):
        super().__init__(reason)
        self.reason = reason
        self.acceptance_unknown = acceptance_unknown

@dataclass(frozen=True)
class Evidence:
    token: CommandToken
    observed_at: float
    status: MotionStatus

@dataclass(frozen=True)
class Observation:
    session_id: str
    observed_at: float
    status: DeviceStatus

@dataclass(frozen=True)
class StopEvidence:
    session_id: str
    observed_at: float
    send_status: StopSendStatus
    independently_stopped: bool
    unresolved: bool

class CommunicationBackend(Protocol):
    """Calls are confined to one worker. Deadline is an absolute monotonic time."""
    def connect(self, session_id: str, deadline: float) -> bool: ...
    def observe(self, session_id: str, deadline: float) -> Observation: ...
    def submit(self, token: CommandToken, segment: MotionSegment | None, deadline: float) -> bool: ...
    def completion(self, token: CommandToken, deadline: float) -> Evidence: ...
    def stop(self, session_id: str, deadline: float) -> StopEvidence: ...
    def disconnect(self, deadline: float) -> bool: ...

class MockPermit:
    """Test-only shared gate. Not a production AGV interlock."""
    def __init__(self):
        self.lock = RLock()
        self.generation = 0
        self.allowed = False
        self.blocked = False
        self._listeners = []

    def grant(self):
        with self.lock:
            if self.blocked:
                raise RuntimeError("fault latched")
            self.generation += 1
            self.allowed = True
            return self.generation

    def valid(self, generation):
        with self.lock:
            return self.allowed and not self.blocked and generation == self.generation

    def subscribe(self, listener):
        with self.lock:
            self._listeners.append(listener)

    def revoke(self):
        with self.lock:
            self.generation += 1
            self.allowed = False
            self.blocked = True
            for listener in tuple(self._listeners):
                listener()

    def prohibit(self):
        with self.lock:
            self.allowed = False
            self.blocked = True
            self.generation += 1
