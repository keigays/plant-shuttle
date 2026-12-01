"""Offline T09 evidence model. There is no port, transport injection or device API."""
from dataclasses import dataclass
from math import isfinite

from arm.mock_communication import ManualClock
from arm.models import CommandToken, MotionStatus, Pose, StopConfirmation


@dataclass(frozen=True)
class Sample:
    session: str
    time: float
    pose: Pose | None
    stationary: bool | None
    fault: bool | None


class OfflineAdapter:
    """One deterministic simulated worker. An instance represents one session."""

    def __init__(self, session, clock):
        if type(session) is not str or not session or type(clock) is not ManualClock:
            raise ValueError("explicit simulation session and clock required")
        self.session = session
        self.clock = clock
        self.events = []
        self.connected = False
        self.fenced = False
        self.quarantined = False
        self.pending = None
        self.target = None
        self.number = None
        self.last_index = None
        self.sequence = 0
        self.buffer = bytearray()
        self.stop_time = None
        self.confirmation = StopConfirmation.NOT_CONFIRMED

    def connect(self, permitted, expected_identity, simulated_identity):
        if permitted is not True or self.connected or self.fenced:
            return False
        self.events.extend(("open", "identify"))
        self.connected = bool(expected_identity) and expected_identity == simulated_identity
        self.fenced = not self.connected
        return self.connected

    def _fail(self):
        self.fenced = True
        self.quarantined = self.pending is not None
        self.buffer.clear()
        return MotionStatus.UNKNOWN

    def submit(self, target, deadline, *, permitted=True, revoke_after_accept=False,
               partial_write=False, response_id=84, response_ctrl=3):
        if (not self.connected or self.fenced or self.pending is not None or
                permitted is not True or not isfinite(deadline) or self.clock() >= deadline):
            return None
        if target is not None and type(target) is not Pose:
            raise TypeError("mock target must be Pose or setting (None)")
        self.expected_fields = bytes((response_id, response_ctrl))
        self.sequence += 1
        self.pending = CommandToken(self.session, self.sequence)
        self.target = target
        self.deadline = deadline
        self.number = None
        if revoke_after_accept:
            self._fail()
            return None
        self.events.append("partial-write" if partial_write else "write")
        if partial_write:
            self._fail()
        # Logical ledger identity precedes the simulated device acknowledgment.
        return None

    def feed_ack(self, data, *, source_session):
        """Supply one fragment. Source session belongs to the simulated reader."""
        if self.fenced or self.pending is None:
            return None
        if (source_session != self.session or self.clock() >= self.deadline or
                self.number is not None):
            self._fail()
            return None
        self.buffer.extend(data)
        buf = self.buffer
        if len(buf) < 3:
            return None
        if buf[:2] != b'\xaa\xaa' or buf[2] != 10 or len(buf) > 14:
            self._fail()
            return None
        if len(buf) < 14:
            return None
        if buf[3:5] != self.expected_fields or sum(buf[3:]) % 256:
            self._fail()
            return None
        self.number = int.from_bytes(buf[5:13], "little")
        if self.last_index is not None and self.number <= self.last_index:
            self._fail()
            return None
        buf.clear()
        self.events.append("ack")
        return self.pending

    def poll(self, token, index, sample, *, setting_applied=False):
        if (self.fenced or token is None or token != self.pending or self.number is None
                or self.clock() >= self.deadline or type(index) is not int
                or not 0 <= index < 2**64 or index > self.number
                or self.last_index is not None and index < self.last_index):
            return self._fail()
        self.last_index = index
        if index < self.number:
            return MotionStatus.PENDING
        if (type(sample) is not Sample or sample.session != self.session
                or sample.time != self.clock() or sample.fault is not False):
            return self._fail()
        if self.target is None:
            matches = setting_applied is True
        else:
            matches = sample.pose == self.target and sample.stationary is True
        if not matches:
            return MotionStatus.PENDING
        self.pending = None
        self.events.append("completed")
        return MotionStatus.COMPLETED

    def tick(self):
        if self.pending is not None and self.clock() >= self.deadline:
            self._fail()

    def stop(self, independent_sample=None):
        self.fenced = True
        if self.stop_time is None:
            self.stop_time = self.clock()
            self.events.append("stop-request")
            if self.connected and not self.quarantined:
                self.events.append("stop-write")
        sample = independent_sample
        confirmed = (self.connected and self.pending is None and not self.quarantined
                     and type(sample) is Sample and sample.session == self.session
                     and self.stop_time <= sample.time == self.clock()
                     and sample.stationary is True and sample.fault is False)
        self.confirmation = StopConfirmation.CONFIRMED if confirmed else StopConfirmation.UNKNOWN
        return self.confirmation

    def disconnect(self):
        if self.pending is not None or self.confirmation is not StopConfirmation.CONFIRMED:
            return False
        self.connected = False
        self.events.append("close")
        return True
