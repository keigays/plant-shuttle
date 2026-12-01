"""Single-lock virtual ARM/AGV interlock and communication ledger."""
from dataclasses import dataclass
from enum import Enum
import math
from threading import RLock
from uuid import uuid4

from arm.models import CommandToken, DeviceStatus, DeviceMotion, MotionSegment, Pose, PathDecision


def _text(v, name):
    if type(v) is not str or not v.strip():
        raise ValueError(f"{name} must be non-empty text")


def _time(v, name):
    if type(v) not in (int, float):
        raise TypeError(f"{name} must be finite time")
    try:
        v = float(v)
    except OverflowError as exc:
        raise ValueError(f"{name} must be finite time") from exc
    if not math.isfinite(v):
        raise ValueError(f"{name} must be finite time")
    return v


class MotionOwner(Enum):
    NONE = "none"
    ARM = "arm"
    AGV = "agv"


class OperationKind(Enum):
    INITIALIZE = "initialize"
    STANDBY = "standby"
    POLLINATION = "pollination"


class CommandKind(Enum):
    CONNECT = "connect"
    READ_POSE = "read_pose"
    READ_STATUS = "read_status"
    SETTING = "setting"
    MOVE = "move"
    COMPLETION = "completion"


@dataclass(frozen=True)
class TimedEvidence:
    value: bool | None
    observed_at: float
    valid_until: float
    environment_revision: str
    source_epoch: str

    def __post_init__(self):
        if self.value is not None and type(self.value) is not bool:
            raise TypeError("evidence value must be bool or None")
        for name in ("environment_revision", "source_epoch"):
            _text(getattr(self, name), name)
        observed, valid = _time(self.observed_at, "observed_at"), _time(self.valid_until, "valid_until")
        if observed >= valid:
            raise ValueError("evidence validity interval must be positive")
        object.__setattr__(self, "observed_at", observed)
        object.__setattr__(self, "valid_until", valid)


@dataclass(frozen=True)
class PermitTicket:
    owner: MotionOwner
    generation: int
    kind: OperationKind | None
    environment_revision: str
    issuer_id: str
    ticket_id: str

    def __post_init__(self):
        if type(self.owner) is not MotionOwner or type(self.generation) is not int or self.generation < 1:
            raise TypeError("invalid ticket owner or generation")
        if self.owner is MotionOwner.ARM and type(self.kind) is not OperationKind:
            raise TypeError("ARM ticket requires operation kind")
        if self.owner is MotionOwner.AGV and self.kind is not None:
            raise TypeError("AGV ticket kind must be None")
        for name in ("environment_revision", "issuer_id", "ticket_id"):
            _text(getattr(self, name), name)


@dataclass(frozen=True)
class PoseEvidence:
    evidence_id: str
    pose: Pose
    session_id: str
    observed_at: float
    valid_until: float
    environment_revision: str
    source_epoch: str
    source_sequence: int

    def __post_init__(self):
        for name in ("evidence_id", "session_id", "environment_revision", "source_epoch"):
            _text(getattr(self, name), name)
        if type(self.pose) is not Pose or type(self.source_sequence) is not int or self.source_sequence < 0:
            raise TypeError("invalid pose evidence")
        a, b = _time(self.observed_at, "observed_at"), _time(self.valid_until, "valid_until")
        if a >= b:
            raise ValueError("invalid pose evidence interval")
        object.__setattr__(self, "observed_at", a)
        object.__setattr__(self, "valid_until", b)


@dataclass(frozen=True)
class SegmentAuthorization:
    authorization_id: str
    ticket: PermitTicket
    policy_revision: str
    start: PoseEvidence
    segment: MotionSegment
    valid_until: float

    def __post_init__(self):
        _text(self.authorization_id, "authorization_id")
        _text(self.policy_revision, "policy_revision")
        if type(self.ticket) is not PermitTicket or type(self.start) is not PoseEvidence or type(self.segment) is not MotionSegment:
            raise TypeError("invalid segment authorization")
        object.__setattr__(self, "valid_until", _time(self.valid_until, "valid_until"))
        if self.valid_until > self.start.valid_until:
            raise ValueError("authorization exceeds pose evidence")
        if self.valid_until <= self.start.observed_at:
            raise ValueError("authorization has no usable lifetime")


@dataclass(frozen=True)
class Reservation:
    reservation_id: str
    ticket: PermitTicket
    operation: CommandKind
    authorization_id: str | None
    deadline: float
    command_token: CommandToken | None = None

    def __post_init__(self):
        _text(self.reservation_id, "reservation_id")
        if type(self.ticket) is not PermitTicket or type(self.operation) is not CommandKind:
            raise TypeError("invalid reservation ticket or operation")
        if self.authorization_id is not None:
            _text(self.authorization_id, "authorization_id")
        object.__setattr__(self, "deadline", _time(self.deadline, "deadline"))
        if self.command_token is not None and type(self.command_token) is not CommandToken:
            raise TypeError("command_token must be CommandToken or None")


@dataclass(frozen=True)
class MonitorContext:
    monitor_id: str
    generation: int
    environment_revision: str
    policy_revision: str
    session_id: str
    source_epoch: str
    started_at: float
    deadline: float
    evidence_revision: int
    adopted_sequence: int | None
    ticket: PermitTicket | None

    def __post_init__(self):
        for name in ("monitor_id", "environment_revision", "policy_revision", "session_id", "source_epoch"):
            _text(getattr(self, name), name)
        if type(self.generation) is not int or self.generation < 0 or type(self.evidence_revision) is not int:
            raise TypeError("invalid monitor generation or revision")
        for name in ("started_at", "deadline"):
            object.__setattr__(self, name, _time(getattr(self, name), name))
        if self.started_at >= self.deadline:
            raise ValueError("monitor deadline must follow start")
        if self.adopted_sequence is not None and (type(self.adopted_sequence) is not int or self.adopted_sequence < 0):
            raise TypeError("invalid adopted sequence")
        if self.ticket is not None and type(self.ticket) is not PermitTicket:
            raise TypeError("invalid monitor ticket")


@dataclass(frozen=True)
class StatusEvidence:
    evidence_id: str
    monitor_id: str
    reservation_id: str
    ticket: PermitTicket
    status: DeviceStatus
    session_id: str
    observed_at: float
    valid_until: float
    source_epoch: str
    source_sequence: int
    environment_revision: str
    policy_revision: str

    def __post_init__(self):
        for name in ("evidence_id", "monitor_id", "reservation_id", "session_id", "source_epoch",
                     "environment_revision", "policy_revision"):
            _text(getattr(self, name), name)
        if type(self.ticket) is not PermitTicket or type(self.status) is not DeviceStatus:
            raise TypeError("invalid status evidence payload")
        if type(self.source_sequence) is not int or self.source_sequence < 0:
            raise TypeError("invalid source sequence")
        a, b = _time(self.observed_at, "observed_at"), _time(self.valid_until, "valid_until")
        if a >= b:
            raise ValueError("invalid status evidence interval")
        object.__setattr__(self, "observed_at", a)
        object.__setattr__(self, "valid_until", b)


@dataclass(frozen=True)
class InterlockSnapshot:
    owner: MotionOwner
    generation: int
    environment_revision: str
    policy_revision: str
    fault_reason: str | None
    reservations: int
    accepted: int
    unresolved: int
    evidence_revision: int


class MotionInterlock:
    """No hardware behavior. Evidence is explicitly published by test/upper layers."""
    COMMON = ("agv_stopped", "environment", "configuration", "start_approval")
    PURPOSE = {
        OperationKind.INITIALIZE: (),
        OperationKind.STANDBY: ("position_reference", "route_approved"),
        OperationKind.POLLINATION: ("position_reference", "route_approved", "calibration", "flower_fresh"),
    }
    AGV_REQUIRED = ("agv_standby_confirmed", "agv_position_valid", "agv_stopped",
                    "agv_fault_clear", "agv_safety_ready")

    def __init__(self, *, clock, environment_revision="virtual-0", policy_revision="virtual-0",
                 evidence_ttl=30.0, status_ttl=2.0):
        if not callable(clock):
            raise TypeError("clock must be callable")
        _text(environment_revision, "environment_revision")
        _text(policy_revision, "policy_revision")
        self.clock = clock
        self.sync_lock = RLock()
        self.environment_revision = environment_revision
        self.policy_revision = policy_revision
        self.issuer_id = uuid4().hex
        self.evidence_ttl = self._positive(evidence_ttl, "evidence_ttl")
        self.status_ttl = self._positive(status_ttl, "status_ttl")
        self.owner = MotionOwner.NONE
        self.generation = 0
        self.fault_reason = None
        self._ticket = None
        self._evidence = {}
        self._evidence_epochs = {}
        self._evidence_revision = 0
        self._reservations = {}
        self._accepted = {}
        self._unresolved = {}
        self._auth = {}
        self._auth_reserved = set()
        self._listeners = []
        self._communication = None
        self._pose_latest = None
        self._pose_epoch = None
        self._pose_sequence = -1
        self._pose_evidence_ids = set()
        self._status_epoch = uuid4().hex
        self._status_sequence = -1
        self._status_issued = {}
        self._status_adopted = -1
        self._monitor_contexts = {}
        self._session_id = None

    @staticmethod
    def _positive(value, name):
        value = _time(value, name)
        if value <= 0:
            raise ValueError(f"{name} must be positive")
        return value

    @property
    def connected(self):
        with self.sync_lock:
            return self._session_id is not None

    def subscribe_revocation(self, callback):
        if not callable(callback):
            raise TypeError("callback must be callable")
        with self.sync_lock:
            if self._communication is not None:
                raise ValueError("only one communication boundary may subscribe")
            self._communication = callback.__self__ if hasattr(callback, "__self__") else callback
            self._listeners.append(callback)

    def update_evidence(self, name, evidence):
        _text(name, "evidence name")
        if type(evidence) is not TimedEvidence:
            raise TypeError("evidence must be TimedEvidence")
        with self.sync_lock:
            current_epoch = self._evidence_epochs.get(name)
            previous = self._evidence.get(name)
            if current_epoch is not None and evidence.source_epoch != current_epoch:
                raise ValueError("evidence epoch change requires explicit registration")
            if previous is not None and evidence.source_epoch == previous.source_epoch and evidence.observed_at < previous.observed_at:
                raise ValueError("out-of-order evidence update")
            self._evidence_epochs.setdefault(name, evidence.source_epoch)
            self._evidence[name] = evidence
            self._evidence_revision += 1

    def set_evidence_epoch(self, name, epoch):
        _text(name, "evidence name"); _text(epoch, "source epoch")
        with self.sync_lock:
            self._evidence_epochs[name] = epoch
            self._evidence.pop(name, None)
            self._evidence_revision += 1

    def _evidence_ok(self, names, now):
        deadlines = []
        for name in names:
            ev = self._evidence.get(name)
            if (type(ev) is not TimedEvidence or ev.value is not True or
                ev.environment_revision != self.environment_revision or
                ev.observed_at > now or not ev.observed_at <= now < ev.valid_until):
                return None
            deadlines.append(ev.valid_until)
        return min(deadlines) if deadlines else math.inf

    def grant_arm(self, kind):
        if type(kind) is not OperationKind:
            raise TypeError("kind must be OperationKind")
        with self.sync_lock:
            now = self.clock()
            required = self.COMMON + self.PURPOSE[kind]
            if self.owner is not MotionOwner.NONE or self.fault_reason is not None:
                return None
            if self._unresolved or self._accepted or self._reservations:
                return None
            valid_until = self._evidence_ok(required, now)
            if valid_until is None:
                return None
            self.generation += 1
            ticket = PermitTicket(MotionOwner.ARM, self.generation, kind,
                                  self.environment_revision, self.issuer_id, uuid4().hex)
            self._ticket, self.owner = ticket, MotionOwner.ARM
            self._ticket_deadline = valid_until
            return ticket

    def grant_agv(self):
        with self.sync_lock:
            now = self.clock()
            deadline = self._evidence_ok(self.AGV_REQUIRED, now)
            epochs = {self._evidence[name].source_epoch for name in self.AGV_REQUIRED if name in self._evidence}
            if len(epochs) != 1:
                deadline = None
            if self.owner is not MotionOwner.NONE or self.fault_reason is not None or deadline is None or self._unresolved or self._accepted or self._reservations:
                return None
            self.generation += 1
            ticket = PermitTicket(MotionOwner.AGV, self.generation, None, self.environment_revision,
                                  self.issuer_id, uuid4().hex)
            self._ticket, self.owner = ticket, MotionOwner.AGV
            self._ticket_deadline = deadline
            return ticket

    def validate(self, ticket, operation):
        with self.sync_lock:
            return self._validate_locked(ticket, operation)

    def _validate_locked(self, ticket, operation):
        if not (type(ticket) is PermitTicket and ticket == self._ticket and
                ticket.issuer_id == self.issuer_id and ticket.generation == self.generation and
                ticket.owner is self.owner and ticket.environment_revision == self.environment_revision and
                self.fault_reason is None and self.clock() < getattr(self, "_ticket_deadline", -math.inf) and
                type(operation) is CommandKind):
            return False
        if ticket.owner is MotionOwner.ARM:
            if operation in (CommandKind.CONNECT, CommandKind.SETTING) and ticket.kind is not OperationKind.INITIALIZE:
                return False
            if operation is CommandKind.MOVE:
                required = self.COMMON + self.PURPOSE[ticket.kind]
                if ticket.kind is OperationKind.INITIALIZE:
                    required += ("position_reference", "route_approved")
                if self._evidence_ok(required, self.clock()) is None:
                    return False
            if self._evidence_ok(self.COMMON + self.PURPOSE[ticket.kind], self.clock()) is None:
                return False
        elif ticket.owner is MotionOwner.AGV and operation in (CommandKind.CONNECT, CommandKind.SETTING):
            return False
        return True

    def snapshot(self):
        with self.sync_lock:
            return InterlockSnapshot(self.owner, self.generation, self.environment_revision,
                                     self.policy_revision, self.fault_reason, len(self._reservations),
                                     len(self._accepted), len(self._unresolved), self._evidence_revision)

    def current_ticket(self):
        with self.sync_lock:
            return self._ticket

    def session_id(self):
        with self.sync_lock:
            return self._session_id

    def ticket_deadline(self, ticket):
        with self.sync_lock:
            if ticket != self._ticket:
                return None
            return self._ticket_deadline

    def required_evidence_deadline(self, ticket, *, operation=CommandKind.READ_STATUS):
        with self.sync_lock:
            if ticket != self._ticket or not self._validate_locked(ticket, operation):
                return None
            names = self.COMMON + self.PURPOSE[ticket.kind] if ticket.owner is MotionOwner.ARM else self.AGV_REQUIRED
            if operation is CommandKind.MOVE and ticket.owner is MotionOwner.ARM and ticket.kind is OperationKind.INITIALIZE:
                names += ("position_reference", "route_approved")
            evidence_deadline = self._evidence_ok(names, self.clock())
            if ticket.owner is MotionOwner.AGV and len({self._evidence[name].source_epoch for name in names if name in self._evidence}) != 1:
                return None
            return min(evidence_deadline, self._ticket_deadline) if evidence_deadline is not None else None

    def publish_pose_evidence(self, evidence, *, publisher):
        if publisher is not self._communication:
            return False
        return self._register_pose_evidence(evidence)

    def _register_pose_evidence(self, evidence):
        if type(evidence) is not PoseEvidence:
            raise TypeError("evidence must be PoseEvidence")
        with self.sync_lock:
            if (evidence.environment_revision != self.environment_revision or
                (self._session_id is not None and evidence.session_id != self._session_id) or
                evidence.observed_at > self.clock() or self.clock() >= evidence.valid_until):
                return False
            if self._pose_epoch is not None and evidence.source_epoch != self._pose_epoch:
                return False
            if evidence.source_sequence <= self._pose_sequence:
                return False
            if evidence.evidence_id in self._pose_evidence_ids:
                return False
            self._pose_epoch = evidence.source_epoch
            self._pose_sequence = evidence.source_sequence
            self._pose_evidence_ids.add(evidence.evidence_id)
            self._pose_latest = evidence
            self._evidence_revision += 1
            if self._session_id is None:
                self._session_id = evidence.session_id
            return True

    def _issue_segment_authorization(self, ticket, start, segment, checker, *, valid_until):
        """Dedicated virtual issuer: checker runs outside lock and must return ALLOWED decision."""
        from arm.models import MotionPath, PathStatus
        if type(start) is not PoseEvidence or type(segment) is not MotionSegment:
            return None
        with self.sync_lock:
            before = (self._ticket, self.environment_revision, self.policy_revision,
                      self._pose_latest, self._evidence_revision)
            if not self._validate_locked(ticket, CommandKind.MOVE) or self._pose_latest != start:
                return None
        try:
            decision = checker.check_path(MotionPath((segment,)), start.pose)
        except Exception:
            return None
        with self.sync_lock:
            after = (self._ticket, self.environment_revision, self.policy_revision,
                     self._pose_latest, self._evidence_revision)
            deadline = min(_time(valid_until, "valid_until"), start.valid_until,
                           getattr(self, "_ticket_deadline", -math.inf))
            if (type(decision) is not PathDecision or decision.status is not PathStatus.ALLOWED or before != after or
                self.clock() >= deadline or ticket.environment_revision != self.environment_revision):
                return None
            auth = SegmentAuthorization(uuid4().hex, ticket, self.policy_revision, start, segment, deadline)
            self._auth[auth.authorization_id] = auth
            return auth

    def reserve_command(self, ticket, operation, *, deadline, segment=None, authorization=None, command_token=None):
        if type(operation) is not CommandKind:
            raise TypeError("operation must be CommandKind")
        deadline = _time(deadline, "deadline")
        with self.sync_lock:
            now = self.clock()
            if not self._validate_locked(ticket, operation) or now >= deadline:
                raise PermissionError("ticket or deadline invalid")
            if operation is CommandKind.COMPLETION:
                if command_token not in self._unresolved:
                    raise RuntimeError("completion token is not unresolved")
            elif operation not in (CommandKind.READ_POSE, CommandKind.READ_STATUS) and (
                self._unresolved or
                any(r.operation in (CommandKind.CONNECT, CommandKind.MOVE, CommandKind.SETTING)
                    for r in self._accepted.values()) or
                any(r[0].operation in (CommandKind.MOVE, CommandKind.SETTING)
                    for r in self._reservations.values())):
                raise RuntimeError("unresolved command exists")
            aid = None
            if operation is CommandKind.MOVE:
                if ticket.owner is MotionOwner.AGV and authorization is None and segment is None:
                    pass
                else:
                    if type(segment) is not MotionSegment or type(authorization) is not SegmentAuthorization:
                        raise PermissionError("ARM MOVE requires explicit segment authorization")
                    auth = self._auth.get(authorization.authorization_id)
                    if auth != authorization or auth.ticket != ticket or auth.segment != segment or now >= auth.valid_until or auth.authorization_id in self._auth_reserved:
                        raise PermissionError("segment authorization invalid")
                    if self._pose_latest != auth.start or auth.policy_revision != self.policy_revision:
                        raise PermissionError("segment authorization stale")
                    self._auth_reserved.add(auth.authorization_id)
                    aid = auth.authorization_id
            elif authorization is not None or segment is not None:
                raise PermissionError("authorization only applies to MOVE")
            res = Reservation(uuid4().hex, ticket, operation, aid, min(deadline, getattr(self, "_ticket_deadline", deadline)), command_token)
            self._reservations[res.reservation_id] = [res, False, "reserved"]
            return res

    def accept_command(self, reservation):
        with self.sync_lock:
            row = self._reservations.get(getattr(reservation, "reservation_id", None))
            if not row or row[0] != reservation or row[1] or self.clock() >= reservation.deadline or not self._validate_locked(reservation.ticket, reservation.operation):
                return False
            if reservation.authorization_id:
                auth = self._auth.get(reservation.authorization_id)
                if auth is None or self.clock() >= auth.valid_until or auth.ticket != reservation.ticket:
                    return False
                self._auth_reserved.discard(auth.authorization_id)
                self._auth.pop(auth.authorization_id, None)
                for key in tuple(self._auth):
                    self._auth.pop(key, None)
                row[2] = "accepted"
            row[1] = True
            self._accepted[reservation.reservation_id] = reservation
            return True

    def finish_command(self, reservation, *, resolution, token=None):
        if resolution not in ("NO_EFFECT", "RESOLVED", "UNRESOLVED"):
            raise ValueError("invalid resolution")
        with self.sync_lock:
            self._reservations.pop(reservation.reservation_id, None)
            self._accepted.pop(reservation.reservation_id, None)
            if resolution == "UNRESOLVED":
                if type(token) is not CommandToken:
                    raise TypeError("unresolved command requires CommandToken")
                self._unresolved[token] = reservation
            elif resolution == "RESOLVED" and token is not None:
                self._unresolved.pop(token, None)

    def cancel_reservation(self, reservation):
        with self.sync_lock:
            row = self._reservations.get(getattr(reservation, "reservation_id", None))
            if not row or row[1]:
                return False
            self._reservations.pop(reservation.reservation_id, None)
            if reservation.authorization_id:
                self._auth_reserved.discard(reservation.authorization_id)
                self._auth.pop(reservation.authorization_id, None)
            return True

    def release(self, ticket):
        with self.sync_lock:
            if ticket != self._ticket or self.fault_reason is not None or self._accepted or self._unresolved:
                return False
            if self._communication is not None and getattr(self._communication, "worker_busy", False):
                return False
            for reservation in tuple(self._reservations.values()):
                self._reservations.pop(reservation[0].reservation_id, None)
                if reservation[0].authorization_id:
                    self._auth.pop(reservation[0].authorization_id, None)
            self._auth.clear(); self._auth_reserved.clear()
            self.owner, self._ticket = MotionOwner.NONE, None
            self.generation += 1
            self._monitor_contexts.clear()
            self._status_issued.clear()
            return True

    def revoke(self, reason):
        _text(reason, "reason")
        callbacks = ()
        with self.sync_lock:
            if self.fault_reason is None:
                self.fault_reason = reason
            self.generation += 1
            self.owner, self._ticket = MotionOwner.NONE, None
            self._auth.clear(); self._auth_reserved.clear()
            for rid, row in tuple(self._reservations.items()):
                if not row[1]:
                    self._reservations.pop(rid, None)
            self._monitor_contexts.clear()
            self._status_issued.clear()
            callbacks = tuple(self._listeners)
        for callback in callbacks:
            try:
                callback()
            except Exception:
                pass

    def start_agv_motion(self, ticket):
        """Atomically invalidate ARM environmental proofs and rotate the AGV continuation ticket."""
        with self.sync_lock:
            if not self._validate_locked(ticket, CommandKind.MOVE) or ticket.owner is not MotionOwner.AGV:
                return None
            if not any(row[0].ticket == ticket and row[0].operation is CommandKind.MOVE and row[1]
                       for row in self._reservations.values()):
                return None
            self.environment_revision = f"{self.environment_revision}:{self.generation + 1}"
            self.generation += 1
            self._evidence.pop("flower_fresh", None)
            self._evidence.pop("agv_stopped", None)
            self._evidence.pop("agv_ready", None)
            self._evidence_revision += 1
            self._auth.clear(); self._auth_reserved.clear()
            continued = PermitTicket(MotionOwner.AGV, self.generation, None,
                                     self.environment_revision, self.issuer_id, uuid4().hex)
            self._ticket = continued
            return continued

    def report_agv_fault(self, reason):
        self.revoke(reason)

    def resolve_after_stop(self, *, confirmed, lower_layer_clear):
        if type(confirmed) is not bool or type(lower_layer_clear) is not bool:
            raise TypeError("stop resolution flags must be bool")
        with self.sync_lock:
            if confirmed and lower_layer_clear:
                self._unresolved.clear()
                self._accepted.clear()
            return not self._unresolved and not self._accepted

    def bind_session(self, session_id):
        _text(session_id, "session_id")
        with self.sync_lock:
            self._session_id = session_id
            self._pose_epoch = None
            self._pose_sequence = -1
            self._pose_evidence_ids.clear()
            self._status_epoch = uuid4().hex
            self._status_sequence = -1
            self._status_adopted = -1
            self._status_issued.clear()

    def begin_monitor(self, *, deadline):
        deadline = _time(deadline, "deadline")
        with self.sync_lock:
            arm_monitor = self.owner is MotionOwner.ARM
            ctx = MonitorContext(uuid4().hex, self.generation, self.environment_revision,
                                 self.policy_revision, (self._session_id or "none") if arm_monitor else "none",
                                 self._status_epoch, self.clock(), deadline, self._evidence_revision,
                                 None if self._status_adopted < 0 else self._status_adopted,
                                 self._ticket if arm_monitor else None)
            self._monitor_contexts[ctx.monitor_id] = ctx
            return ctx

    def publish_status_evidence(self, context, reservation_id, status, observed_at, *, publisher):
        if publisher is not self._communication:
            return None
        return self._issue_status_evidence(context, reservation_id, status, observed_at)

    def _issue_status_evidence(self, context, reservation_id, status, observed_at):
        with self.sync_lock:
            if self._monitor_contexts.get(context.monitor_id) != context or self.clock() >= context.deadline:
                return None
            if context.source_epoch != self._status_epoch:
                return None
            if type(status) is not DeviceStatus or context.session_id == "none":
                return None
            observed_at = _time(observed_at, "observed_at")
            if observed_at < context.started_at or observed_at > self.clock():
                return None
            self._status_sequence += 1
            required = self.COMMON + (self.PURPOSE[context.ticket.kind] if context.ticket is not None and context.ticket.owner is MotionOwner.ARM else ())
            evidence_deadline = self._evidence_ok(required, self.clock())
            if context.ticket is not None and evidence_deadline is None:
                return None
            valid_until = min(observed_at + self.status_ttl, context.deadline,
                              getattr(self, "_ticket_deadline", context.deadline), evidence_deadline or context.deadline)
            evidence = StatusEvidence(uuid4().hex, context.monitor_id, reservation_id,
                context.ticket, status, context.session_id, observed_at, valid_until,
                self._status_epoch, self._status_sequence, self.environment_revision, self.policy_revision)
            self._status_issued[evidence.evidence_id] = evidence
            return evidence

    def cancel_monitor(self, context):
        with self.sync_lock:
            self._monitor_contexts.pop(getattr(context, "monitor_id", None), None)
            for evidence_id, evidence in tuple(self._status_issued.items()):
                if evidence.monitor_id == getattr(context, "monitor_id", None):
                    self._status_issued.pop(evidence_id, None)

    def accept_status_evidence(self, context, evidence):
        with self.sync_lock:
            now = self.clock()
            if type(evidence) is not StatusEvidence or self._monitor_contexts.get(context.monitor_id) != context:
                return False
            issued = self._status_issued.get(evidence.evidence_id)
            if issued != evidence or evidence.monitor_id != context.monitor_id or evidence.ticket != context.ticket:
                return False
            if (context.generation != self.generation or context.environment_revision != self.environment_revision or
                context.policy_revision != self.policy_revision or context.session_id != self._session_id or
                context.source_epoch != self._status_epoch or context.evidence_revision != self._evidence_revision or
                evidence.source_epoch != context.source_epoch or evidence.source_sequence <= (context.adopted_sequence if context.adopted_sequence is not None else -1) or
                evidence.session_id != context.session_id or evidence.environment_revision != self.environment_revision or
                evidence.policy_revision != self.policy_revision or evidence.observed_at < context.started_at or
                evidence.observed_at > now or now >= evidence.valid_until or now >= context.deadline or
                evidence.source_sequence <= self._status_adopted):
                self._monitor_contexts.pop(context.monitor_id, None)
                self._status_issued.pop(evidence.evidence_id, None)
                return False
            if (not evidence.status.connected or evidence.status.fault is not False or
                evidence.status.motion is DeviceMotion.UNKNOWN):
                self._monitor_contexts.pop(context.monitor_id, None)
                self._status_issued.pop(evidence.evidence_id, None)
                return False
            self._status_adopted = evidence.source_sequence
            self._evidence_revision += 1
            self._monitor_contexts.pop(context.monitor_id, None)
            self._status_issued.pop(evidence.evidence_id, None)
            return True
