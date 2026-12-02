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
    reservation: object = None
    ledger_failed: bool = False
    real_deadline: float | None = None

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
    def __init__(self, backend=None, *, permit=None, interlock=None, clock=monotonic,
                 deadlines=None, pose_matches=None, status_ttl=None):
        from .offline_adapter import OfflineAdapter
        self._offline_backend = type(backend) is OfflineAdapter
        if self._offline_backend:
            if backend.clock is not clock or backend._pose_matches is not pose_matches:
                raise ValueError("offline adapter must share clock and pose predicate")
        elif not isinstance(backend, MockCommunication):
            raise ValueError("explicit in-memory mock backend required")
        if (permit is None) == (interlock is None):
            raise ValueError("choose exactly one permit mode")
        if permit is not None and not isinstance(permit, MockPermit):
            raise ValueError("legacy mode requires MockPermit")
        if interlock is not None:
            from system.motion_interlock import MotionInterlock
            if type(interlock) is not MotionInterlock:
                raise ValueError("integrated mode requires MotionInterlock")
            if interlock.clock is not clock:
                raise ValueError("interlock and communication must share one monotonic clock")
        if not isinstance(deadlines, Deadlines) or not callable(pose_matches):
            raise ValueError("deadlines and pose predicate required")
        if interlock is not None:
            if status_ttl is not None and status_ttl != interlock.status_ttl:
                raise ValueError("status freshness limit must be configured once on MotionInterlock")
            status_ttl = interlock.status_ttl
        elif status_ttl is None:
            status_ttl = 2.0
        if type(status_ttl) not in (int, float) or not math.isfinite(status_ttl) or status_ttl <= 0:
            raise ValueError("status_ttl must be finite and positive")
        self.backend = backend
        self.permit = permit
        self.interlock = interlock
        self.status_ttl = float(status_ttl)
        self.clock = clock
        self.deadlines = deadlines
        self.pose_matches = pose_matches
        self.sync_lock = permit.lock if permit is not None else interlock.sync_lock
        self._cv = Condition(self.sync_lock)
        self._queue = deque()
        self._active = None
        self._stop_request = None
        self._stop_result = None
        self._error = None
        self._last_failure = None
        self._session = None
        self._pose_epoch = uuid4().hex
        self._pose_sequence = -1
        self._connected = False
        self._command = None
        self._counter = 0
        self._closing = False
        self._shutdown_complete = False
        self._shutdown_failed = False
        self._ever_connected_attempt = False
        self._disconnect_complete = False
        self._quarantined = False
        self._active_command = None
        if self._offline_backend:
            backend._bind_exchange_guard(self._offline_exchange_guard)
        self._worker = Thread(target=self._run, name="arm-mock-worker", daemon=True)
        if permit is not None:
            permit.subscribe(self._revoked)
        else:
            interlock.subscribe_revocation(self._revoked, self._released)
        self._worker.start()

    def _offline_exchange_guard(self):
        # The framed backend may need several exchanges per accepted operation.
        # Check before each write; the lock is NOT held during simulated I/O.
        with self._cv:
            req = self._active
            if req is None or not req.accepted or req.kind in ("stop", "disconnect"):
                raise CommunicationError("no accepted normal offline request", False)
            self._check_locked(req)

    @property
    def fault_latched(self):
        with self._cv:
            return self._error is not None or (self.interlock is not None and self.interlock.fault_reason is not None)

    @property
    def both_blocked(self):
        with self._cv:
            return self.permit.blocked if self.permit is not None else self.interlock.fault_reason is not None

    @property
    def worker_busy(self):
        with self._cv:
            return self._active is not None or bool(self._queue)

    @property
    def release_blocked(self):
        """True while accepted work is publishing its result to the ledger/Future."""
        with self._cv:
            return bool(self._active is not None and self._active.accepted)

    @property
    def quarantined(self):
        with self._cv:
            return self._quarantined

    @property
    def active_command(self):
        with self._cv:
            return self._active_command

    @property
    def closing(self):
        with self._cv:
            return self._closing

    def wait_until_idle(self, timeout):
        if type(timeout) not in (int, float) or not math.isfinite(timeout) or timeout <= 0:
            raise ValueError("idle wait timeout must be finite and positive")
        with self._cv:
            return self._cv.wait_for(lambda: self._active is None and not self._queue,
                                     timeout=float(timeout))

    def _released(self, reservation_ids):
        """Resolve queued requests cancelled by a linearized normal release."""
        wanted = set(reservation_ids)
        with self._cv:
            keep = deque()
            while self._queue:
                req = self._queue.popleft()
                rid = getattr(req.reservation, "reservation_id", None)
                if rid in wanted:
                    if not req.future.done():
                        req.future.set_exception(CommunicationError("reservation cancelled by release", False))
                else:
                    keep.append(req)
            self._queue = keep
            active = self._active
            if active is not None and getattr(active.reservation, "reservation_id", None) in wanted:
                if not active.future.done():
                    active.future.set_exception(CommunicationError("reservation cancelled by release", False))
            self._cv.notify_all()

    def last_error(self):
        with self._cv:
            error = self._error or self._last_failure
            if error is None:
                return None
            return CommunicationError(*error)

    def _latch_locked(self, reason, unknown):
        if self._error is None:
            self._error = (reason, unknown)
        if self._last_failure is None or self._error is not None:
            self._last_failure = self._error
        if self.permit is not None:
            self.permit.prohibit()
        elif self.interlock.fault_reason is None:
            self.interlock.revoke(reason)
        while self._queue:
            req = self._queue.popleft()
            if not req.future.done():
                req.future.set_exception(CommunicationError("normal request prohibited", False))
        self._cv.notify_all()

    def _pristine_locked(self):
        return (not self._ever_connected_attempt and not self._connected and self._session is None and
                self._counter == 0 and self._command is None and self._active_command is None and
                not self._quarantined and self._active is None and not self._queue and self._stop_request is None and
                (self.interlock is None or not any((self.interlock.snapshot().accepted,
                                                   self.interlock.snapshot().unresolved,
                                                   self.interlock.snapshot().reservations))))

    def close_without_stop_allowed(self):
        with self._cv:
            return bool(self.interlock is not None and self.interlock.arm_closing and self._pristine_locked())

    def _revoked(self):
        with self._cv:
            if self.interlock is not None and self.interlock.fault_reason is not None:
                if self._error is None:
                    self._error = (self.interlock.fault_reason, self._active is not None or self._command is not None)
                while self._queue:
                    req = self._queue.popleft()
                    if not req.future.done():
                        req.future.set_exception(CommunicationError("normal request prohibited", False))
                self._cv.notify_all()
            else:
                self._latch_locked("permit revoked", self._active is not None or self._command is not None)
            if not (self.interlock is not None and self.interlock.arm_closing and self._pristine_locked()):
                self._schedule_stop_locked()

    def _schedule_stop_locked(self):
        if self._closing or self._shutdown_failed:
            return None
        if self._stop_request is None and self._stop_result is None:
            generation = self.permit.generation if self.permit is not None else self.interlock.generation
            self._stop_request = _Request(generation, self.clock()+self.deadlines.stop,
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
        proof_deadline = math.inf
        if self.permit is not None:
            valid = self.permit.valid(req.generation)
        else:
            current = self.interlock.current_ticket()
            if req.reservation is None or current != req.reservation.ticket:
                # A stale request is rejected without revoking a healthy new owner.
                raise CommunicationError("request ticket is no longer current", req.accepted)
            valid = self.interlock.validate(req.reservation.ticket, req.reservation.operation)
            proof_deadline = self.interlock.required_evidence_deadline(
                req.reservation.ticket, operation=req.reservation.operation)
        if not valid:
            raise self._fail_locked("permit invalid", req.accepted)
        if req.real_deadline is not None and monotonic() >= req.real_deadline:
            raise self._fail_locked("real-time operation deadline expired", req.accepted)
        if proof_deadline is None or self.clock() >= min(req.deadline, proof_deadline):
            raise self._fail_locked("required evidence deadline expired", req.accepted)
        if self.clock() >= req.deadline:
            raise self._fail_locked("deadline expired", req.accepted)

    def _check(self, req):
        with self._cv:
            self._check_locked(req)

    def _request(self, fn, kind, deadline=None, *, ticket=None, operation=None,
                 segment=None, authorization=None, command_token=None, monitor_context=None, real_deadline=None):
        for value in (deadline, real_deadline):
            if value is not None and (type(value) not in (int, float) or not math.isfinite(value)):
                raise ValueError("request deadline must be finite")
        with self._cv:
            if real_deadline is not None:
                remaining = real_deadline - monotonic()
                if remaining <= 0:
                    raise CommunicationError("real-time operation deadline expired", False)
                deadline = min(deadline if deadline is not None else math.inf, self.clock()+remaining)
            absolute_deadline = (min(self.clock()+self.deadlines.communication, deadline)
                                 if deadline is not None else self.clock()+self.deadlines.communication)
            reservation = None
            if self.interlock is not None:
                from system.motion_interlock import CommandKind
                if ticket is None or type(operation) is not CommandKind:
                    raise CommunicationError("explicit interlock ticket required", False)
                try:
                    reservation = self.interlock.reserve_command(ticket, operation, deadline=absolute_deadline,
                        segment=segment, authorization=authorization, command_token=command_token,
                        monitor_context=monitor_context)
                except Exception as exc:
                    raise CommunicationError(str(exc), False) from exc
                # reserve_command may shorten the requested deadline to the
                # earliest required evidence expiry. Use that same bound for
                # the backend call and the caller's Future wait.
                absolute_deadline = min(absolute_deadline, reservation.deadline)
            generation = self.permit.generation if self.permit is not None else ticket.generation
            req = _Request(generation, absolute_deadline, fn, Future(), kind, reservation=reservation,
                           real_deadline=real_deadline)
            try:
                self._check_locked(req)
            except Exception:
                if reservation is not None:
                    self.interlock.cancel_reservation(reservation)
                raise
            if kind == "submit" and (self._command is not None or any(r.kind == "submit" for r in self._queue) or
                    (self._active is not None and self._active.kind == "submit")):
                if reservation is not None:
                    self.interlock.cancel_reservation(reservation)
                raise CommunicationError("previous command unresolved", False)
            self._queue.append(req)
            self._cv.notify_all()
        return self._wait(req)

    def _wait(self, req):
        try:
            timeout = req.deadline-self.clock()
            if req.real_deadline is not None:
                timeout = min(timeout, req.real_deadline-monotonic())
            return req.future.result(timeout=max(0, timeout))
        except FutureTimeout:
            with self._cv:
                if req.future.done():
                    return req.future.result()
                if self._active is req:
                    # Active but not yet accepted may still be doing pure geometry.
                    # A replaced owner has no outstanding backend side effect.
                    if (req.reservation is None or self.interlock.current_ticket() == req.reservation.ticket or
                            req.accepted or self.interlock.reservation_accepted(req.reservation)):
                        self._quarantined = True
                else:
                    try:
                        self._queue.remove(req)
                    except ValueError:
                        pass
                accepted = req.accepted or (req.reservation is not None and
                    self.interlock.reservation_accepted(req.reservation))
                current = self.interlock.current_ticket() if self.interlock is not None else None
                if (req.reservation is not None and current != req.reservation.ticket and not accepted and
                        self.interlock.fault_reason is None):
                    self.interlock.cancel_reservation(req.reservation)
                    error = CommunicationError("obsolete request deadline expired", False)
                else:
                    error = self._fail_locked("communication deadline expired", accepted)
                if not req.future.done():
                    req.future.set_exception(error)
                raise error

    def _run(self):
        while True:
            result = None
            with self._cv:
                self._cv.wait_for(lambda: self._closing or self._stop_request is not None or self._queue)
                if self._closing and self._stop_request is None and not self._queue:
                    return
                if self._stop_request is not None:
                    req = self._stop_request
                    if req.future.done():
                        self._stop_request = None
                        self._cv.notify_all()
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
            # accept_command performs an expensive pure geometry recheck outside
            # MotionInterlock's lock, then reacquires that same lock to compare the
            # generation, evidence, pose and deadline snapshot at its linearization point.
            if self.interlock is not None and req.kind not in ("stop", "disconnect"):
                try:
                    accepted = self.interlock.accept_command(req.reservation)
                except Exception as exc:
                    error = CommunicationError("command acceptance ledger failed", True)
                    with self._cv:
                        self._fail_locked(error.reason, True)
                        self._active = None
                        if not req.future.done():
                            req.future.set_exception(error)
                        self._cv.notify_all()
                    continue
                if not accepted:
                    self.interlock.cancel_reservation(req.reservation)
                    with self._cv:
                        self._active = None
                        if not req.future.done():
                            req.future.set_exception(CommunicationError("reservation no longer valid", False))
                        self._cv.notify_all()
                    continue
                with self._cv:
                    req.accepted = True
            else:
                with self._cv:
                    req.accepted = True
            try:
                if req.kind not in ("stop", "disconnect"):
                    self._check(req)
                result = req.fn(req)
                with self._cv:
                    if req.kind not in ("stop", "disconnect") and not (
                            isinstance(result, MotionOutcome) and result.status is MotionStatus.FAILED):
                        self._check_locked(req)
                    if self.interlock is not None and req.reservation is not None:
                        try:
                            if req.kind == "submit":
                                self.interlock.finish_command(req.reservation, resolution="UNRESOLVED", token=result)
                            elif req.kind == "completion":
                                resolution = "RESOLVED" if isinstance(result, MotionOutcome) and result.status is MotionStatus.COMPLETED else "NO_EFFECT"
                                self.interlock.finish_command(req.reservation, resolution=resolution,
                                                              token=req.reservation.command_token)
                            else:
                                self.interlock.finish_command(req.reservation, resolution="RESOLVED")
                            if (req.kind == "status_evidence" and
                                    not self.interlock.publish_status_result(req.reservation, result)):
                                raise CommunicationError("monitor result no longer publishable", False)
                        except Exception as ledger_error:
                            req.ledger_failed = True
                            raise CommunicationError("command completion ledger failed", True) from ledger_error
                    if not req.future.done():
                        req.future.set_result(result)
            except Exception as exc:
                with self._cv:
                    if req.kind == "disconnect":
                        if self.interlock is not None and self.interlock.arm_closing:
                            self._shutdown_failed = True
                            self._quarantined = True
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
                        if req.ledger_failed:
                            error = CommunicationError(error.reason, True)
                            self._fail_locked(error.reason, True)
                        elif self.interlock is not None and req.reservation is not None:
                            if error.acceptance_unknown and req.kind == "submit" and self._command is not None:
                                try:
                                    self.interlock.finish_command(req.reservation, resolution="UNRESOLVED", token=self._command.token)
                                except Exception:
                                    error = CommunicationError("command ledger transition failed", True)
                                    self._fail_locked(error.reason, True)
                            elif not error.acceptance_unknown:
                                token = req.reservation.command_token if req.reservation.operation.value == "completion" else None
                                try:
                                    self.interlock.finish_command(req.reservation, resolution="NO_EFFECT", token=token)
                                except Exception:
                                    error = CommunicationError("command ledger transition failed", True)
                                    self._fail_locked(error.reason, True)
                        if (self.interlock is None or req.reservation is None or
                                self.interlock.current_ticket() == req.reservation.ticket):
                            self._fail_locked(error.reason, error.acceptance_unknown)
                        if not req.future.done():
                            req.future.set_exception(error)
            finally:
                with self._cv:
                    if req.kind == "submit" and self._command is not None:
                        self._active_command = self._command.token
                    elif req.kind == "completion" and isinstance(locals().get("result"), MotionOutcome) and result.status is MotionStatus.COMPLETED:
                        self._active_command = None
                    elif req.kind == "stop" and isinstance(locals().get("result"), StopOutcome) and result.confirmation is StopConfirmation.CONFIRMED:
                        self._active_command = None
                    self._active = None
                    if req.kind in ("stop", "disconnect"):
                        self._stop_request = None
                    self._cv.notify_all()

    def connect(self, *, ticket=None, deadline=None, real_deadline=None):
        def perform(req):
            with self._cv:
                self._check_locked(req)
                if self._connected:
                    raise CommunicationError("already connected", False)
                session = uuid4().hex
                self._session = session
                self._ever_connected_attempt = True
                self._disconnect_complete = False
                self._pose_epoch = uuid4().hex
                self._pose_sequence = -1
            result = self.backend.connect(session, req.deadline)
            with self._cv:
                self._check_locked(req)
                if result is not True:
                    raise CommunicationError("connection refused or invalid response", result is not False)
                self._connected = True
                if self.interlock is not None:
                    self.interlock.bind_session(session)
            return True
        try:
            if self.interlock is None:
                return self._request(perform, "connect", deadline, real_deadline=real_deadline)
            from system.motion_interlock import CommandKind
            return self._request(perform, "connect", deadline, ticket=ticket, operation=CommandKind.CONNECT, real_deadline=real_deadline)
        except CommunicationError as exc:
            with self._cv:
                if self.interlock is None:
                    self._latch_locked(exc.reason, exc.acceptance_unknown)
                else:
                    from system.motion_interlock import CommandKind, MotionOwner
                    if (ticket is None or ticket.owner is not MotionOwner.ARM or
                            self.interlock.current_ticket() != ticket or
                            not self.interlock.validate(ticket, CommandKind.CONNECT)):
                        if self._error is None:
                            self._last_failure = (exc.reason, exc.acceptance_unknown)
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

    def read_pose(self, *, ticket=None):
        def perform(req):
            obs = self._observe(req)
            if (obs.status.pose is None or obs.status.motion is not DeviceMotion.STOPPED or
                    obs.status.fault is not False):
                raise CommunicationError("stopped, fault-free pose evidence unavailable", True)
            return obs.status.pose
        if self.interlock is None:
            return self._request(perform, "pose")
        from system.motion_interlock import CommandKind
        return self._request(perform, "pose", ticket=ticket, operation=CommandKind.READ_POSE)

    def read_pose_evidence(self, *, ticket, deadline=None, real_deadline=None):
        if self.interlock is None:
            raise CommunicationError("pose evidence requires integrated mode", False)
        from system.motion_interlock import CommandKind, PoseEvidence
        def perform(req):
            obs = self._observe(req)
            if (obs.status.pose is None or obs.status.motion is not DeviceMotion.STOPPED or
                    obs.status.fault is not False):
                raise CommunicationError("pose unknown", True)
            now = self.clock()
            self._pose_sequence += 1
            ticket_deadline = self.interlock.required_evidence_deadline(ticket, operation=CommandKind.READ_POSE)
            evidence = PoseEvidence(uuid4().hex, obs.status.pose, obs.session_id, obs.observed_at,
                min(obs.observed_at + self.status_ttl, ticket_deadline or req.deadline, req.deadline),
                self.interlock.environment_revision, self._pose_epoch, self._pose_sequence)
            if not self.interlock.publish_pose_evidence(evidence, publisher=self):
                raise CommunicationError("pose evidence rejected", True)
            return evidence
        return self._request(perform, "pose_evidence", deadline, ticket=ticket, operation=CommandKind.READ_POSE, real_deadline=real_deadline)

    def read_status(self, *, ticket=None):
        try:
            if self.interlock is None:
                return self._request(lambda req: self._observe(req).status, "status")
            from system.motion_interlock import CommandKind
            return self._request(lambda req: self._observe(req).status, "status", ticket=ticket,
                                 operation=CommandKind.READ_STATUS)
        except CommunicationError:
            with self._cv:
                connected = self._connected and not self._quarantined
            return DeviceStatus(connected, None, DeviceMotion.UNKNOWN, None)

    def read_status_evidence(self, *, ticket, context, deadline=None, real_deadline=None):
        """Integrated-only monitor read; failure propagates and never fabricates a status."""
        if self.interlock is None:
            raise CommunicationError("status evidence requires integrated mode", False)
        from system.motion_interlock import CommandKind
        if ticket != context.ticket:
            raise CommunicationError("monitor ticket mismatch", False)
        def perform(req):
            obs = self._observe(req)
            if obs.status.fault is not False or obs.status.motion is DeviceMotion.UNKNOWN:
                raise CommunicationError("normal status evidence unavailable", True)
            evidence = self.interlock.publish_status_evidence(context, req.reservation,
                                                              obs.status, obs.observed_at, publisher=self)
            if evidence is None:
                raise CommunicationError("status evidence rejected", True)
            return evidence
        return self._request(perform, "status_evidence", min(context.deadline, deadline) if deadline is not None else context.deadline, ticket=ticket,
                             operation=CommandKind.READ_STATUS, monitor_context=context, real_deadline=real_deadline)

    def _submit(self, segment, *, ticket=None, authorization=None, deadline=None, real_deadline=None):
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
                evidence_deadline = (self.interlock.required_evidence_deadline(ticket, operation=CommandKind.MOVE)
                                     if self.interlock is not None else req.deadline)
                if evidence_deadline is None:
                    raise CommunicationError("required evidence expired", False)
                command = _Command(token, segment.command_pose if segment is not None else None,
                                   min(self.clock()+self.deadlines.motion, req.deadline, evidence_deadline),
                                   req.generation, self.clock())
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
        if self.interlock is None:
            return self._request(perform, "submit", deadline, real_deadline=real_deadline)
        from system.motion_interlock import CommandKind
        operation = CommandKind.MOVE if segment is not None else CommandKind.SETTING
        return self._request(perform, "submit", deadline, ticket=ticket, operation=operation,
                             segment=segment, authorization=authorization, real_deadline=real_deadline)

    def send_move(self, segment, *, ticket=None, segment_authorization=None, deadline=None, real_deadline=None):
        if type(segment) is not MotionSegment:
            raise TypeError("segment must be MotionSegment")
        return self._submit(segment, ticket=ticket, authorization=segment_authorization, deadline=deadline, real_deadline=real_deadline)

    def send_mock_setting(self, *, ticket=None, deadline=None, real_deadline=None):
        """Logical setting command only; no real speed values or wire command."""
        return self._submit(None, ticket=ticket, deadline=deadline, real_deadline=real_deadline)

    def read_completion(self, token, *, ticket=None, deadline=None, real_deadline=None):
        if self.interlock is not None:
            from system.motion_interlock import CommandKind, MotionOwner, PermitTicket
            # Reject a stale/wrong-owner caller before inspecting the command
            # token. A bad caller must not revoke a healthy current owner.
            with self.interlock.sync_lock:
                if (type(ticket) is not PermitTicket or ticket.owner is not MotionOwner.ARM or
                        self.interlock.current_ticket() != ticket):
                    return MotionOutcome(MotionStatus.UNKNOWN, "completion ticket invalid")
                if not self.interlock.validate(ticket, CommandKind.COMPLETION):
                    self.interlock.revoke("current completion ticket proof invalid or expired")
                    return MotionOutcome(MotionStatus.UNKNOWN, "completion ticket invalid")
        if type(token) is not CommandToken:
            raise TypeError("token must be CommandToken")
        with self._cv:
            cmd = self._command
            if cmd is None or token != cmd.token:
                if self.interlock is None:
                    self._fail_locked("command token not current", True)
                return MotionOutcome(MotionStatus.UNKNOWN, "command token not current")
        def perform(req):
            start = self.clock()
            with self._cv:
                permit_ok = self.permit.valid(cmd.generation) if self.permit is not None else self.interlock.validate(req.reservation.ticket, req.reservation.operation)
                if self._command != cmd or not permit_ok:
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
            if self._offline_backend and (
                    obs.status.motion is DeviceMotion.UNKNOWN
                    or (evidence.status is MotionStatus.COMPLETED and
                        (obs.status.motion is not DeviceMotion.STOPPED or not match))):
                raise CommunicationError("offline completion observation inconsistent", True)
            with self._cv:
                self._check_locked(req)
                permit_ok = self.permit.valid(cmd.generation) if self.permit is not None else self.interlock.validate(req.reservation.ticket, req.reservation.operation)
                if not permit_ok or self.clock() >= cmd.deadline:
                    raise CommunicationError("command expired or revoked", True)
                if evidence.status is MotionStatus.COMPLETED and match:
                    self._command = None
                    return MotionOutcome(MotionStatus.COMPLETED)
            return MotionOutcome(MotionStatus.PENDING)
        try:
            if self.interlock is None:
                return self._request(perform, "completion", min(cmd.deadline, deadline) if deadline is not None else cmd.deadline, real_deadline=real_deadline)
            from system.motion_interlock import CommandKind
            return self._request(perform, "completion", min(cmd.deadline, deadline) if deadline is not None else cmd.deadline, ticket=ticket,
                                 operation=CommandKind.COMPLETION, command_token=token, real_deadline=real_deadline)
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
                if self._offline_backend:
                    # Adapter-local completion is not the upper ledger's publication.
                    # A stop observation cannot resolve either outstanding command.
                    snap = self.interlock.snapshot() if self.interlock is not None else None
                    confirmed = (confirmed and self._command is None and self._active_command is None
                                 and (snap is None or not (snap.unresolved or snap.accepted or snap.reservations)))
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
            if self._closing or self._shutdown_failed or self.close_without_stop_allowed():
                return StopOutcome(True, StopSendStatus.NOT_ATTEMPTED, StopConfirmation.UNKNOWN, "communication closing or unused")
            self._latch_locked("stop requested", self._active is not None or self._command is not None)
            req = self._schedule_stop_locked()
            if req is None:
                return StopOutcome(True, StopSendStatus.NOT_ATTEMPTED, StopConfirmation.UNKNOWN, "stop unavailable")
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
            if self._closing or self._shutdown_failed:
                raise CommunicationError("communication closing", False)
            prohibited = self.permit.blocked if self.permit is not None else self.interlock.fault_reason is not None
            if (self._stop_result is None or self._stop_result.confirmation is not StopConfirmation.CONFIRMED
                or self._command is not None or self._quarantined or not prohibited):
                raise CommunicationError("safe disconnect conditions not established", False)
            if self.interlock is not None and self.interlock.arm_closing:
                snap = self.interlock.snapshot()
                if snap.reservations or snap.accepted or snap.unresolved or self._active_command is not None:
                    raise CommunicationError("unresolved ledger prevents disconnect", True)
            if not self._connected and self._session is None:
                return
            # Reuse the single worker's priority slot; keep the normal-motion latch set.
            if not self._cv.wait_for(lambda: self._stop_request is None and self._active is None,
                                     timeout=self.deadlines.communication):
                raise CommunicationError("worker not idle", False)
            if self._closing or self._shutdown_failed:
                raise CommunicationError("communication closing", False)
            if self.interlock is not None and self.interlock.arm_closing:
                snap = self.interlock.snapshot()
                if (snap.reservations or snap.accepted or snap.unresolved or self._quarantined or
                        self._command is not None or self._active_command is not None):
                    raise CommunicationError("unresolved ledger prevents disconnect", True)
            if not self._connected and self._session is None:
                return
            def perform(req):
                result = self.backend.disconnect(req.deadline)
                with self._cv:
                    if self.interlock is not None and self.interlock.arm_closing and result is not True:
                        raise CommunicationError("disconnect not confirmed", True)
                    if self.clock() >= req.deadline or self._quarantined or self._shutdown_failed or req.future.done():
                        raise CommunicationError("disconnect deadline expired or close failed", True)
                    self._connected = False
                    old_session = self._session
                    self._session = None
                    self._disconnect_complete = True
                    if self.interlock is not None and old_session is not None:
                        self.interlock.unbind_session(old_session)
                return None
            generation = self.permit.generation if self.permit is not None else self.interlock.generation
            req = _Request(generation,self.clock()+self.deadlines.communication,perform,Future(),"disconnect")
            self._stop_request = req
            self._cv.notify_all()
        try:
            result = req.future.result(timeout=max(0,req.deadline-self.clock()))
            if result is not None:
                raise CommunicationError("disconnect failed", True)
        except FutureTimeout:
            with self._cv:
                self._quarantined = True
                if self.interlock is not None and self.interlock.arm_closing:
                    self._shutdown_failed = True
                error = CommunicationError("disconnect deadline expired", True)
                if not req.future.done():
                    req.future.set_exception(error)
            raise error

    def seal_failed_close(self):
        """Keep an authorized failed close irreversible; no new management I/O."""
        with self._cv:
            if self.interlock is None or not self.interlock.arm_closing:
                raise CommunicationError("close not authorized", False)
            self._shutdown_failed = True
            self._closing = True
            self._cv.notify_all()

    def _shutdown_reject_locked(self, reason):
        # Once the authorized close path fails, never reopen management I/O.
        self._shutdown_failed = True
        self._closing = True
        self._cv.notify_all()
        raise CommunicationError(reason, True)

    def shutdown(self, *, timeout):
        """Terminate the mock worker after an authorized safe close.

        This is not a stop or disconnect operation. One real-time budget covers
        only already-started management publication and worker join.
        """
        if type(timeout) not in (int, float) or not math.isfinite(timeout) or timeout <= 0:
            raise ValueError("shutdown timeout must be finite and positive")
        real_deadline = monotonic() + float(timeout)
        with self._cv:
            if self._shutdown_complete:
                return
            if self.interlock is None or not self.interlock.arm_closing or not self.both_blocked:
                raise CommunicationError("shutdown requires authorized close", False)
            if self._shutdown_failed:
                raise CommunicationError("previous shutdown failed", True)
            while True:
                snap = self.interlock.snapshot()
                if (self._queue or snap.reservations or snap.accepted or snap.unresolved or
                        self._quarantined or self._command is not None or self._active_command is not None or
                        (self._active is not None and self._active.kind not in ("stop", "disconnect"))):
                    self._shutdown_reject_locked("shutdown has unresolved or normal work")
                if self._active is None and self._stop_request is None:
                    break
                remaining = real_deadline - monotonic()
                if remaining <= 0:
                    self._shutdown_reject_locked("shutdown management wait expired")
                self._cv.wait(timeout=remaining)
            pristine = self._pristine_locked()
            if (self._connected or self._session is not None or self.interlock.session_id() is not None or
                    (not pristine and (not self._disconnect_complete or self._stop_result is None or
                     self._stop_result.confirmation is not StopConfirmation.CONFIRMED))):
                self._shutdown_reject_locked("shutdown requires confirmed stop and disconnect")
            if monotonic() >= real_deadline:
                self._shutdown_reject_locked("shutdown deadline expired")
            self._closing = True
            self._cv.notify_all()
        try:
            self._worker.join(max(0, real_deadline-monotonic()))
        except Exception as exc:
            with self._cv:
                self._shutdown_reject_locked("worker join failed")
        with self._cv:
            if self._worker.is_alive() or monotonic() >= real_deadline or self._shutdown_failed:
                self._shutdown_reject_locked("worker termination not confirmed within deadline")
            self._shutdown_complete = True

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
