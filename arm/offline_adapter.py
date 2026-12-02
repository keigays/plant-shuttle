"""T09 in-memory communication adapter.

Only a concrete MemoryTransport with a ManualClock is accepted. Mock IDs
200..205, payload layouts, and out-of-band correlation are NOT device APIs.
The physical backend and its command mapping remain deliberately absent.
"""
from collections import deque
from dataclasses import dataclass
from math import isfinite
from struct import pack, unpack
from threading import get_ident

from .communication_backend import CommunicationError, Evidence, Observation, StopEvidence
from .dobot_frame import Frame, ResponseParser, decode_index
from .mock_communication import ManualClock
from .models import CommandToken, DeviceMotion, DeviceStatus, MotionSegment, MotionStatus, Pose, StopSendStatus


IDENTITY, MOVE, SETTING, STATUS, SETTING_PROOF, STOP = range(200, 206)
INDEX = 246


@dataclass(frozen=True)
class Chunk:
    data: bytes
    final: bool
    delay: float = 0.0
    session: str | None = None
    exchange: int | None = None
    observed_at: float | None = None
    ignore_deadline: bool = False


@dataclass(frozen=True)
class StaticSample:
    session: str
    exchange: int
    observed_at: float
    stopped: bool
    queue_clear: bool


@dataclass(frozen=True)
class ExchangePlan:
    request: bytes
    chunks: tuple[Chunk, ...]
    written: int | None = None
    write_delay: float = 0.0
    ignore_deadline: bool = False
    gate: tuple | None = None
    static_sample: StaticSample | None = None


class MemoryTransport:
    """Scripted byte transport; no path, port, file, socket or device factory."""
    def __init__(self, clock):
        if type(clock) is not ManualClock:
            raise TypeError("offline transport requires ManualClock")
        self.clock = clock
        self.log = []
        self.plans = deque()
        self.session = None
        self._opened = False
        self._plan = None
        self._parts = deque()
        self._exchange = None
        self._sample = None

    def script(self, *plans):
        if any(type(p) is not ExchangePlan for p in plans):
            raise TypeError("explicit memory exchange plans required")
        self.plans.extend(plans)

    def _delay(self, delay, deadline, ignore=False):
        remaining = deadline - self.clock()
        if remaining <= 0:
            raise TimeoutError("mock I/O deadline exhausted")
        if type(delay) not in (int, float) or not isfinite(delay) or delay < 0:
            raise ValueError("invalid mock delay")
        if not ignore and delay >= remaining:
            self.clock.advance(remaining)
            raise TimeoutError("mock I/O reached deadline")
        self.clock.advance(delay)

    def open(self, session, deadline):
        self._delay(0, deadline)
        if self._opened or self.session is not None:
            raise RuntimeError("mock transport cannot reopen")
        self._opened = True
        self.session = session
        self.log.append(("open", session))
        return True

    def write(self, session, exchange, data, deadline):
        if session != self.session or self._plan is not None:
            raise RuntimeError("mock transport not ready")
        self.log.append(("write_attempt", exchange, data, deadline-self.clock()))
        if not self.plans:
            raise RuntimeError("unscripted mock write")
        plan = self.plans.popleft()
        if plan.request != data:
            raise RuntimeError("unexpected mock request")
        self._plan = plan
        self._exchange = exchange
        if plan.gate is not None:
            entered, resume = plan.gate
            entered.set()
            if not resume.wait(2):
                raise TimeoutError("mock write gate timed out")
        # Intentional deadline violation is available ONLY to test quarantine.
        if plan.ignore_deadline and self.clock() >= deadline:
            self.clock.advance(plan.write_delay)
        else:
            self._delay(plan.write_delay, deadline, plan.ignore_deadline)
        written = len(data) if plan.written is None else plan.written
        self.log.append(("write", exchange, data, written))
        self._parts = deque(plan.chunks)
        self._sample = plan.static_sample
        return written

    def read(self, session, exchange, deadline):
        if session != self.session or exchange != self._exchange or self._plan is None:
            raise RuntimeError("no current mock exchange")
        self.log.append(("read", exchange, deadline-self.clock()))
        if not self._parts:
            self._delay(deadline-self.clock(), deadline)
            raise TimeoutError("mock response missing")
        part = self._parts.popleft()
        if type(part) is not Chunk:
            raise ValueError("invalid mock fragment")
        self._delay(part.delay, deadline, part.ignore_deadline)
        if part.final:
            if self._parts:
                raise ValueError("unconsumed response fragments")
            self._plan = None
        return (session if part.session is None else part.session,
                exchange if part.exchange is None else part.exchange,
                self.clock() if part.observed_at is None else part.observed_at,
                part.data, part.final)

    def static_sample(self, exchange, deadline):
        self._delay(0, deadline)
        self.log.append(("static_sample", exchange))
        sample, self._sample = self._sample, None
        return sample

    def close(self, session, deadline):
        self._delay(0, deadline)
        if self.session != session or self._plan is not None:
            raise RuntimeError("mock disconnect refused")
        self.log.append(("close", session))
        self.session = None
        return True


@dataclass(frozen=True)
class _Pending:
    token: CommandToken
    segment: MotionSegment | None
    index: int | None


class OfflineAdapter:
    """Six-operation backend, admitted only to the existing mock worker."""
    def __init__(self, transport, *, expected_identity, pose_matches):
        if type(transport) is not MemoryTransport or type(transport.clock) is not ManualClock:
            raise TypeError("only the in-memory transport is supported")
        if type(expected_identity) is not bytes or not 1 <= len(expected_identity) <= 253:
            raise ValueError("explicit synthetic identity required")
        if not callable(pose_matches):
            raise TypeError("mock pose predicate required")
        self._transport = transport
        self.clock = transport.clock
        self._identity = expected_identity
        self._pose_matches = pose_matches
        self._thread = None
        self._exchange_guard = None
        self._session = None
        self._connected = False
        self._blocked = False
        self._poisoned = False
        self._sequence = 0
        self._pending = None
        self._last_index = None
        self._last_token = -1
        self._stop_confirmed = False
        self._stop_result = None

    @property
    def unresolved(self):
        return self._pending is not None

    @property
    def blocked(self):
        return self._blocked

    def _bind_exchange_guard(self, guard):
        if self._thread is not None or self._exchange_guard is not None or not callable(guard):
            raise ValueError("offline exchange guard must be bound once before use")
        self._exchange_guard = guard

    def _claim(self):
        if self._thread is None:
            self._thread = get_ident()
        if self._thread != get_ident():
            raise CommunicationError("offline adapter has one owner thread", False)

    def _time(self, deadline):
        if type(deadline) not in (int, float) or not isfinite(deadline) or self.clock() >= deadline:
            raise TimeoutError("offline exchange deadline expired")

    def _normal(self, session):
        self._claim()
        if self._blocked or not self._connected or session != self._session:
            raise CommunicationError("offline normal operation refused", False)

    def _fail(self, reason, *, poison=False, unknown=True):
        self._blocked = True
        self._poisoned |= poison
        return CommunicationError(reason, unknown)

    def _exchange(self, frame, size, deadline, *, management=False):
        self._time(deadline)
        if self._poisoned:
            raise CommunicationError("offline channel correlation lost", True)
        if not management and self._exchange_guard is not None:
            self._exchange_guard()
        self._sequence += 1
        seq = self._sequence
        parser = ResponseParser(frame.command, frame.control, size)
        data = frame.encode()
        try:
            written = self._transport.write(self._session, seq, data, deadline)
            self._time(deadline)
            if type(written) is not int or written != len(data):
                raise ValueError("partial or uncertain write")
            previous = self.clock()
            # Every fragment must advance the parser. Bound work even if a
            # defective scripted transport returns empty fragments.
            for _ in range(size + 7):
                session, request, observed, chunk, final = self._transport.read(
                    self._session, seq, deadline)
                self._time(deadline)
                if (session != self._session or type(request) is not int or request != seq
                        or type(observed) not in (int, float) or not isfinite(observed)
                        or not previous <= observed <= self.clock() or observed >= deadline
                        or type(chunk) is not bytes or (not chunk and not final)):
                    raise ValueError("stale or uncorrelated response")
                previous = observed
                params = parser.feed(chunk, final=final)
                if params is not None:
                    return params, observed, seq
            raise ValueError("fragment limit exceeded")
        except Exception as exc:
            raise self._fail(str(exc) or "offline exchange failed", poison=True) from exc

    def connect(self, session_id, deadline):
        self._claim()
        if self._session is not None or self._blocked or type(session_id) is not str or not session_id:
            return False
        self._session = session_id
        try:
            self._time(deadline)
            if self._transport.open(session_id, deadline) is not True:
                raise ValueError("mock open refused")
            identity, _, _ = self._exchange(Frame(IDENTITY, 0), len(self._identity), deadline)
            if identity != self._identity:
                self._blocked = True
                return False
            self._connected = True
            return True
        except Exception as exc:
            raise self._fail(str(exc) or "offline connect failed", poison=True) from exc

    def observe(self, session_id, deadline):
        self._normal(session_id)
        try:
            params, observed, _ = self._exchange(Frame(STATUS, 0), 34, deadline)
            motion, fault, x, y, z, r = unpack("<BBdddd", params)
            if motion > 2 or fault > 2:
                raise ValueError("invalid synthetic status")
            status = DeviceStatus(True, Pose(x,y,z,r),
                                  (DeviceMotion.STOPPED, DeviceMotion.MOVING, DeviceMotion.UNKNOWN)[motion],
                                  (False, True, None)[fault])
            return Observation(session_id, observed, status)
        except Exception as exc:
            raise self._fail(str(exc) or "offline observation failed") from exc

    def _index(self, deadline):
        params, observed, _ = self._exchange(Frame(INDEX, 0), 8, deadline)
        return decode_index(params), observed

    def submit(self, token, segment, deadline):
        if type(token) is not CommandToken:
            raise TypeError("command token required")
        self._normal(token.session_id)
        if self._pending is not None or token.command_id <= self._last_token:
            raise self._fail("previous or unresolved command", unknown=self.unresolved)
        if segment is not None and type(segment) is not MotionSegment:
            raise TypeError("mock motion segment required")
        try:
            baseline, _ = self._index(deadline)
            if self._last_index is not None and baseline != self._last_index:
                raise ValueError("unexpected queue progress")
            self._last_index = baseline
            if baseline == (1 << 64)-1:
                raise ValueError("queue index continuity unavailable")
            # Mock-only payload. No physical PTP mode or speed command chosen.
            if segment is None:
                frame = Frame(SETTING, 3)
            else:
                p = segment.command_pose
                frame = Frame(MOVE, 3, pack("<5d", p.x,p.y,p.z,p.r,segment.speed))
            self._pending = _Pending(token, segment, None)
            self._last_token = token.command_id
            params, _, _ = self._exchange(frame, 8, deadline)
            index = decode_index(params)
            if index != baseline + 1:
                raise ValueError("unexpected accepted queue index")
            self._pending = _Pending(token, segment, index)
            return True
        except Exception as exc:
            raise self._fail(str(exc) or "offline submit failed", unknown=self.unresolved) from exc

    def completion(self, token, deadline):
        if type(token) is not CommandToken:
            raise TypeError("command token required")
        self._normal(token.session_id)
        pending = self._pending
        if pending is None or pending.token != token or pending.index is None:
            raise self._fail("command correlation unavailable")
        try:
            index, observed = self._index(deadline)
            if not self._last_index <= index <= pending.index:
                raise ValueError("queue index rollback or unexpected advance")
            self._last_index = index
            if index < pending.index:
                return Evidence(token, observed, MotionStatus.PENDING)
            obs = self.observe(token.session_id, deadline)
            if obs.status.fault is not False or obs.status.motion is not DeviceMotion.STOPPED:
                raise ValueError("completion needs fresh stopped fault-free status")
            if pending.segment is None:
                proof, observed, _ = self._exchange(
                    Frame(SETTING_PROOF, 0, pending.index.to_bytes(8,"little")), 9, deadline)
                if decode_index(proof[:8]) != pending.index or proof[8] not in (0,1):
                    raise ValueError("invalid setting-specific proof")
                if proof[8] != 1:
                    return Evidence(token, observed, MotionStatus.PENDING)
            else:
                if self._pose_matches(pending.segment.command_pose, obs.status.pose) is not True:
                    raise ValueError("completion pose mismatch")
                observed = obs.observed_at
            self._time(deadline)
            self._pending = None
            return Evidence(token, observed, MotionStatus.COMPLETED)
        except Exception as exc:
            raise self._fail(str(exc) or "offline completion failed") from exc

    def stop(self, session_id, deadline):
        self._claim()
        if self._stop_result is not None:
            return self._stop_result
        self._blocked = True
        start = self.clock()
        sent = StopSendStatus.NOT_ATTEMPTED
        if self._connected and session_id == self._session and not self._poisoned:
            try:
                self._time(deadline)
                sent = StopSendStatus.UNKNOWN
                _, ack_time, seq = self._exchange(Frame(STOP, 1), 0, deadline, management=True)
                sent = StopSendStatus.SENT
                sample = self._transport.static_sample(seq, deadline)
                self._time(deadline)
                if (type(sample) is StaticSample and sample.session == session_id
                        and type(sample.exchange) is int and sample.exchange == seq
                        and type(sample.observed_at) in (int,float) and isfinite(sample.observed_at)
                        and max(start, ack_time) <= sample.observed_at <= self.clock() and sample.observed_at < deadline
                        and sample.stopped is True and sample.queue_clear is True
                        and not self.unresolved):
                    self._stop_confirmed = True
                    self._stop_result = StopEvidence(session_id, sample.observed_at, sent, True, False)
                    return self._stop_result
            except Exception:
                self._poisoned = True
        self._stop_result = StopEvidence(session_id, self.clock(), sent, False, self.unresolved or self._poisoned)
        return self._stop_result

    def disconnect(self, deadline):
        self._claim()
        if not self._blocked or not self._stop_confirmed or self.unresolved or self._poisoned or not self._connected:
            raise CommunicationError("offline safe disconnect conditions absent", True)
        try:
            self._time(deadline)
            if self._transport.close(self._session, deadline) is not True:
                raise ValueError("mock close refused")
            self._time(deadline)
            self._connected = False
            return True
        except Exception as exc:
            raise self._fail(str(exc) or "offline disconnect failed", poison=True) from exc
