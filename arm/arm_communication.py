"""Mock-first communication boundary. No real-device backend is provided."""
from concurrent.futures import Future, TimeoutError as FutureTimeout
from dataclasses import dataclass
from collections import deque
import math
from threading import Condition, Thread
from time import monotonic
from uuid import uuid4

from .communication_backend import CommunicationError, Evidence, Observation, StopEvidence, MockPermit
from .mock_communication import MockCommunication
from .models import (CommandToken, MotionStatus, MotionOutcome, MotionSegment, Pose,
                     DeviceStatus, DeviceMotion, StopOutcome, StopSendStatus, StopConfirmation)

@dataclass(frozen=True)
class Deadlines:
    communication: float
    motion: float
    stop: float

    def __post_init__(self):
        for v in (self.communication, self.motion, self.stop):
            if type(v) not in (int, float) or not math.isfinite(v) or v <= 0:
                raise ValueError("mock deadlines must be finite positive numbers")

@dataclass
class _Request:
    generation: int
    deadline: float
    fn: object
    future: Future
    kind: str
    accepted: bool = False

@dataclass(frozen=True)
class _Command:
    token: CommandToken
    target: Pose | None
    deadline: float
    generation: int
    accepted_at: float

class ArmCommunication:
    """One worker owns all backend calls. All state/permit transitions share a lock.

    Mock only. An unresolved backend call is quarantined, not cancelled by fiction.
    Call close_worker() in tests after releasing any intentionally blocked mock.
    """
    def __init__(self, backend=None, *, permit=None, clock=monotonic,
                 deadlines=None, pose_matches=None):
        if not isinstance(backend, MockCommunication):
            raise ValueError("T04 requires an explicit mock backend")
        if not isinstance(permit, MockPermit) or not isinstance(deadlines, Deadlines) or not callable(pose_matches):
            raise ValueError("explicit mock permit, deadlines and pose predicate required")
        self.backend = backend
        self.permit = permit
        self.clock = clock
        self.deadlines = deadlines
        self.pose_matches = pose_matches
        self._cv = Condition(permit.lock)
        self._queue = deque()
        self._active = None
        self._stop_request = None
        self._stop_result = None
        self._error = None
        self._session = None
        self._connected = False
        self._command = None
        self._counter = 0
        self._closing = False
        self._quarantined = False
        self._worker = Thread(target=self._run, name="arm-mock-worker", daemon=True)
        permit.subscribe(self._revoked)
        self._worker.start()

    @property
    def fault_latched(self):
        with self._cv:
            return self._error is not None

    @property
    def both_blocked(self):
        with self._cv:
            return self.permit.blocked

    def last_error(self):
        with self._cv:
            if self._error is None:
                return None
            return CommunicationError(*self._error)

    def _latch_locked(self, reason, unknown):
        if self._error is None:
            self._error = (reason, unknown)
        self.permit.prohibit()
        while self._queue:
            req = self._queue.popleft()
            if not req.future.done():
                req.future.set_exception(CommunicationError("normal request prohibited", False))
        self._cv.notify_all()

    def _revoked(self):
        with self._cv:
            self._latch_locked("permit revoked", self._active is not None or self._command is not None)
            self._schedule_stop_locked()

    def _schedule_stop_locked(self):
        if self._stop_request is None and self._stop_result is None:
            self._stop_request = _Request(self.permit.generation, self.clock()+self.deadlines.stop,
                                          self._perform_stop, Future(), "stop")
            self._cv.notify_all()
        return self._stop_request

    def _fail_locked(self, reason, unknown):
        self._latch_locked(reason, unknown)
        self._schedule_stop_locked()
        return CommunicationError(reason, unknown)

    def _check_locked(self, req):
        if self._closing or self._quarantined or self._error is not None:
            raise CommunicationError("normal request prohibited", req.accepted)
        if not self.permit.valid(req.generation):
            raise self._fail_locked("permit invalid", req.accepted)
        if self.clock() >= req.deadline:
            raise self._fail_locked("deadline expired", req.accepted)

    def _check(self, req):
        with self._cv:
            self._check_locked(req)

    def _request(self, fn, kind, deadline=None):
        with self._cv:
            req = _Request(self.permit.generation,
                           min(self.clock()+self.deadlines.communication, deadline)
                           if deadline is not None else self.clock()+self.deadlines.communication,
                           fn, Future(), kind)
            self._check_locked(req)
            if kind == "submit" and (self._command is not None or any(r.kind == "submit" for r in self._queue) or
                    (self._active is not None and self._active.kind == "submit")):
                raise CommunicationError("previous command unresolved", False)
            self._queue.append(req)
            self._cv.notify_all()
        return self._wait(req)

    def _wait(self, req):
        try:
            return req.future.result(timeout=max(0, req.deadline-self.clock()))
        except FutureTimeout:
            with self._cv:
                if req.future.done():
                    return req.future.result()
                if self._active is req:
                    self._quarantined = True
                else:
                    try:
                        self._queue.remove(req)
                    except ValueError:
                        pass
                error = self._fail_locked("communication deadline expired", req.accepted)
                if not req.future.done():
                    req.future.set_exception(error)
                raise error

    def _run(self):
        while True:
            with self._cv:
                self._cv.wait_for(lambda: self._closing or self._stop_request is not None or self._queue)
                if self._closing and self._stop_request is None and not self._queue:
                    return
                if self._stop_request is not None:
                    req = self._stop_request
                    if req.future.done():
                        self._stop_request = None
                        continue
                else:
                    req = self._queue.popleft()
                    try:
                        self._check_locked(req)
                    except CommunicationError as exc:
                        if not req.future.done():
                            req.future.set_exception(exc)
                        continue
                self._active = req
                req.accepted = True
            try:
                if req.kind not in ("stop", "disconnect"):
                    self._check(req)
                result = req.fn(req)
                with self._cv:
                    if req.kind not in ("stop", "disconnect") and not (
                            isinstance(result, MotionOutcome) and result.status is MotionStatus.FAILED):
                        self._check_locked(req)
                    if not req.future.done():
                        req.future.set_result(result)
            except Exception as exc:
                with self._cv:
                    if req.kind == "disconnect":
                        if not req.future.done():
                            req.future.set_exception(CommunicationError("disconnect failed", True))
                    elif req.kind == "stop":
                        result = StopOutcome(True, StopSendStatus.UNKNOWN, StopConfirmation.UNKNOWN, "stop processing failed")
                        if self._stop_result is None:
                            self._stop_result = result
                        if not req.future.done():
                            req.future.set_result(self._stop_result)
                    else:
                        error = exc if isinstance(exc, CommunicationError) else CommunicationError("backend operation failed", req.accepted)
                        self._fail_locked(error.reason, error.acceptance_unknown)
                        if not req.future.done():
                            req.future.set_exception(error)
            finally:
                with self._cv:
                    self._active = None
                    if req.kind in ("stop", "disconnect"):
                        self._stop_request = None
                    self._cv.notify_all()

    def connect(self):
        def perform(req):
            with self._cv:
                self._check_locked(req)
                if self._connected:
                    raise CommunicationError("already connected", False)
                session = uuid4().hex
                self._session = session
            result = self.backend.connect(session, req.deadline)
            with self._cv:
                self._check_locked(req)
                if result is not True:
                    raise CommunicationError("connection refused or invalid response", result is not False)
                self._connected = True
            return True
        try:
            return self._request(perform, "connect")
        except CommunicationError as exc:
            with self._cv:
                self._latch_locked(exc.reason, exc.acceptance_unknown)
            return False

    def _require_session(self):
        with self._cv:
            if not self._connected or self._session is None:
                raise CommunicationError("not connected", False)
            return self._session

    def _timestamp(self, value, lower, deadline):
        return (type(value) in (int, float) and math.isfinite(value)
                and lower <= value <= self.clock() and value < deadline)

    def _observe(self, req, lower=None):
        session = self._require_session()
        start = self.clock()
        obs = self.backend.observe(session, req.deadline)
        self._check(req)
        if (type(obs) is Observation and obs.session_id == session
                and self._timestamp(obs.observed_at, max(start, lower) if lower is not None else start, req.deadline)
                and type(obs.status) is DeviceStatus and not obs.status.connected):
            with self._cv:
                self._connected = False
        if (type(obs) is not Observation or obs.session_id != session
            or not self._timestamp(obs.observed_at, max(start, lower) if lower is not None else start, req.deadline)
            or type(obs.status) is not DeviceStatus or not obs.status.connected):
            raise CommunicationError("invalid or disconnected observation", True)
        return obs

    def read_pose(self):
        def perform(req):
            obs = self._observe(req)
            if obs.status.pose is None:
                raise CommunicationError("pose unknown", True)
            return obs.status.pose
        return self._request(perform, "pose")

    def read_status(self):
        try:
            return self._request(lambda req: self._observe(req).status, "status")
        except CommunicationError:
            with self._cv:
                connected = self._connected and not self._quarantined
            return DeviceStatus(connected, None, DeviceMotion.UNKNOWN, None)

    def _submit(self, segment):
        with self._cv:
            if self._command is not None or any(r.kind == "submit" for r in self._queue) or (
                    self._active is not None and self._active.kind == "submit"):
                raise CommunicationError("previous command unresolved", False)
        def perform(req):
            session = self._require_session()
            with self._cv:
                self._check_locked(req)
                if self._command is not None:
                    raise CommunicationError("previous command unresolved", False)
                token = CommandToken(session, self._counter)
                self._counter += 1
                command = _Command(token, segment.command_pose if segment is not None else None,
                                   self.clock()+self.deadlines.motion, req.generation, self.clock())
                self._command = command
            accepted = self.backend.submit(token, segment, min(req.deadline, command.deadline))
            with self._cv:
                self._check_locked(req)
                if self.clock() >= command.deadline:
                    raise CommunicationError("command deadline expired", True)
                if accepted is not True:
                    if accepted is False:
                        self._command = None
                    raise CommunicationError("command rejected or response unknown", accepted is not False)
            return token
        return self._request(perform, "submit")

    def send_move(self, segment):
        if type(segment) is not MotionSegment:
            raise TypeError("segment must be MotionSegment")
        return self._submit(segment)

    def send_mock_setting(self):
        """Logical setting command only; no real speed values or wire command."""
        return self._submit(None)

    def read_completion(self, token):
        if type(token) is not CommandToken:
            raise TypeError("token must be CommandToken")
        with self._cv:
            cmd = self._command
            if cmd is None or token != cmd.token:
                self._fail_locked("command token not current", True)
                return MotionOutcome(MotionStatus.UNKNOWN, "command token not current")
        def perform(req):
            start = self.clock()
            with self._cv:
                if self._command != cmd or not self.permit.valid(cmd.generation):
                    raise CommunicationError("command no longer current", True)
            evidence = self.backend.completion(token, req.deadline)
            self._check(req)
            if (type(evidence) is not Evidence or evidence.token != token
                or type(evidence.status) is not MotionStatus
                or not self._timestamp(evidence.observed_at, max(start,cmd.accepted_at), req.deadline)):
                raise CommunicationError("invalid completion evidence", True)
            if evidence.status is MotionStatus.UNKNOWN:
                raise CommunicationError("completion unknown", True)
            if evidence.status is MotionStatus.FAILED:
                with self._cv:
                    self._fail_locked("command failed", False)
                return MotionOutcome(MotionStatus.FAILED, "command failed")
            obs = self._observe(req, evidence.observed_at)
            if obs.status.fault is None:
                raise CommunicationError("fault status unknown", True)
            if obs.status.fault:
                with self._cv:
                    self._fail_locked("device fault", False)
                return MotionOutcome(MotionStatus.FAILED, "device fault")
            match = cmd.target is None
            if cmd.target is not None and obs.status.pose is not None and evidence.status is MotionStatus.COMPLETED:
                match = self.pose_matches(cmd.target, obs.status.pose)
                if type(match) is not bool:
                    raise CommunicationError("invalid pose predicate", True)
            with self._cv:
                self._check_locked(req)
                if not self.permit.valid(cmd.generation) or self.clock() >= cmd.deadline:
                    raise CommunicationError("command expired or revoked", True)
                if evidence.status is MotionStatus.COMPLETED and match:
                    self._command = None
                    return MotionOutcome(MotionStatus.COMPLETED)
            return MotionOutcome(MotionStatus.PENDING)
        try:
            return self._request(perform, "completion", cmd.deadline)
        except CommunicationError as exc:
            return MotionOutcome(MotionStatus.UNKNOWN, exc.reason)

    def _perform_stop(self, req):
        with self._cv:
            if self._stop_result is not None:
                return self._stop_result
            if self._quarantined or self._session is None or self.clock() >= req.deadline:
                result = StopOutcome(True, StopSendStatus.NOT_ATTEMPTED, StopConfirmation.UNKNOWN, "stop unavailable")
                self._stop_result = result
                return result
            session = self._session
            start = self.clock()
        evidence = self.backend.stop(session, req.deadline)
        with self._cv:
            if self._stop_result is not None:
                return self._stop_result
            if (type(evidence) is not StopEvidence or evidence.session_id != session
                or not self._timestamp(evidence.observed_at,start,req.deadline)
                or type(evidence.send_status) is not StopSendStatus
                or type(evidence.independently_stopped) is not bool or type(evidence.unresolved) is not bool
                or self.clock() >= req.deadline or self._quarantined):
                result = StopOutcome(True, StopSendStatus.UNKNOWN, StopConfirmation.UNKNOWN, "invalid stop evidence")
            else:
                confirmed = evidence.independently_stopped and not evidence.unresolved
                reason = "" if confirmed and evidence.send_status not in (StopSendStatus.FAILED,StopSendStatus.UNKNOWN) else "stop confirmation or send uncertain"
                result = StopOutcome(True,evidence.send_status,
                                     StopConfirmation.CONFIRMED if confirmed else StopConfirmation.UNKNOWN,reason)
                if confirmed:
                    self._command = None
            self._stop_result = result
            return result

    def request_stop(self):
        with self._cv:
            if self._stop_result is not None:
                return self._stop_result
            self._latch_locked("stop requested", self._active is not None or self._command is not None)
            req = self._schedule_stop_locked()
        try:
            return req.future.result(timeout=max(0,req.deadline-self.clock()))
        except FutureTimeout:
            with self._cv:
                if self._stop_result is None:
                    self._quarantined = self._quarantined or self._active is not None
                    send = StopSendStatus.UNKNOWN if self._active is req else StopSendStatus.NOT_ATTEMPTED
                    self._stop_result = StopOutcome(True,send,StopConfirmation.UNKNOWN,"stop deadline expired")
                if not req.future.done():
                    req.future.set_result(self._stop_result)
                self._cv.notify_all()
                return self._stop_result

    def disconnect(self):
        # Disconnect is a management operation after a confirmed stop, not a normal motion command.
        with self._cv:
            if (self._stop_result is None or self._stop_result.confirmation is not StopConfirmation.CONFIRMED
                or self._command is not None or self._quarantined or not self.permit.blocked):
                raise CommunicationError("safe disconnect conditions not established", False)
            if not self._connected:
                return
            # Reuse the single worker's priority slot; keep the normal-motion latch set.
            if not self._cv.wait_for(lambda: self._stop_request is None and self._active is None,
                                     timeout=self.deadlines.communication):
                raise CommunicationError("worker not idle", False)
            def perform(req):
                self.backend.disconnect(req.deadline)
                with self._cv:
                    if self.clock() >= req.deadline or self._quarantined or req.future.done():
                        raise CommunicationError("disconnect deadline expired", True)
                    self._connected = False
                return None
            req = _Request(self.permit.generation,self.clock()+self.deadlines.communication,perform,Future(),"disconnect")
            self._stop_request = req
            self._cv.notify_all()
        try:
            result = req.future.result(timeout=max(0,req.deadline-self.clock()))
            if result is not None:
                raise CommunicationError("disconnect failed", True)
        except FutureTimeout:
            with self._cv:
                self._quarantined = True
                error = CommunicationError("disconnect deadline expired", True)
                if not req.future.done():
                    req.future.set_exception(error)
            raise error

    def close_worker(self, timeout=2.0):
        """Test teardown only; never a device stop or recovery operation."""
        with self._cv:
            self._closing = True
            while self._queue:
                req = self._queue.popleft()
                if not req.future.done():
                    req.future.set_exception(CommunicationError("worker closing",False))
            self._cv.notify_all()
        self._worker.join(timeout)
        if self._worker.is_alive():
            raise RuntimeError("mock worker still blocked; release test event")
