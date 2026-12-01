"""Single-lock virtual ARM/AGV interlock and communication ledger."""
from dataclasses import dataclass
from enum import Enum
import math
from threading import RLock, Event
from time import monotonic
from uuid import uuid4

from arm.models import CommandToken, DeviceStatus, DeviceMotion, MotionSegment, Pose, PathDecision, PathStatus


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
    monitor_id: str | None = None

    def __post_init__(self):
        _text(self.reservation_id, "reservation_id")
        if type(self.ticket) is not PermitTicket or type(self.operation) is not CommandKind:
            raise TypeError("invalid reservation ticket or operation")
        if self.authorization_id is not None:
            _text(self.authorization_id, "authorization_id")
        object.__setattr__(self, "deadline", _time(self.deadline, "deadline"))
        if self.command_token is not None and type(self.command_token) is not CommandToken:
            raise TypeError("command_token must be CommandToken or None")
        if self.monitor_id is not None:
            _text(self.monitor_id, "monitor_id")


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
    AGV_REQUIRED = ("arm_standby_confirmed", "arm_position_valid", "arm_stopped",
                    "arm_fault_clear", "agv_position_valid", "agv_stopped",
                    "agv_fault_clear", "agv_safety_ready")
    AGV_CONTINUATION_REQUIRED = ("environment", "configuration", "agv_motion_confirmed",
                                 "agv_fault_clear", "agv_safety_ready")
    ARM_END_REQUIRED = ("arm_standby_confirmed", "arm_position_valid", "arm_stopped", "arm_fault_clear")
    AGV_END_REQUIRED = ("environment", "configuration", "arm_standby_confirmed", "arm_position_valid", "arm_stopped", "arm_fault_clear",
                        "agv_position_valid", "agv_stopped", "agv_fault_clear")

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
        self._evidence_ticket_ids = {}
        self._evidence_revision = 0
        self._evidence_revisions = {}
        self._arm_completion_revision = None
        self._reservations = {}
        self._accepted = {}
        self._unresolved = {}
        self._auth = {}
        self._auth_reserved = set()
        self._auth_checkers = {}
        self._workspace_policy = None
        self._listeners = []
        self._stop_events = []
        self._release_listeners = []
        self._communication = None
        self._pose_latest = None
        self._pose_epoch = None
        self._pose_sequence = -1
        self._pose_evidence_ids = set()
        self._status_epoch = uuid4().hex
        self._status_sequence = -1
        self._status_issued = {}
        self._status_published = set()
        self._status_adopted = -1
        self._status_latest = None
        self._monitor_contexts = {}
        self._session_id = None
        self._agv_started = False
        self._arm_closing = False
        self._standby_target = None
        self._standby_ttl = None
        self._standby_publication = None
        self._standby_used_pose_id = None
        self._standby_used_status_id = None
        self._pose_revision = -1
        self._status_revision = -1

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

    def subscribe_revocation(self, callback, release_callback=None):
        if not callable(callback):
            raise TypeError("callback must be callable")
        with self.sync_lock:
            if self._communication is not None:
                raise ValueError("only one communication boundary may subscribe")
            self._communication = callback.__self__ if hasattr(callback, "__self__") else callback
            self._listeners.append(callback)
            if release_callback is not None:
                if not callable(release_callback):
                    raise TypeError("release callback must be callable")
                self._release_listeners.append(release_callback)

    def subscribe_stop_event(self, event):
        if not isinstance(event, Event):
            raise TypeError("stop event required")
        with self.sync_lock:
            self._stop_events.append(event)
            if self.fault_reason is not None or self._arm_closing:
                event.set()

    def _revoke_locked(self, reason):
        if self.fault_reason is None:
            self.fault_reason = reason
        for event in self._stop_events:
            event.set()
        self.generation += 1
        self.owner, self._ticket = MotionOwner.NONE, None
        self._auth.clear()
        self._auth_reserved.clear()
        self._auth_checkers.clear()
        for rid, row in tuple(self._reservations.items()):
            if not row[1]:
                self._reservations.pop(rid, None)
        self._monitor_contexts.clear()
        self._status_issued.clear()
        self._status_published.clear()
        return tuple(self._listeners)

    @staticmethod
    def _notify_revocation(callbacks):
        for callback in callbacks:
            try:
                callback()
            except Exception:
                pass

    def update_evidence(self, name, evidence):
        _text(name, "evidence name")
        if type(evidence) is not TimedEvidence:
            raise TypeError("evidence must be TimedEvidence")
        callbacks = ()
        with self.sync_lock:
            if self._standby_target is not None and name in self.ARM_END_REQUIRED:
                raise ValueError("ARM end evidence requires observed standby publication")
            current_epoch = self._evidence_epochs.get(name)
            previous = self._evidence.get(name)
            if current_epoch is not None and evidence.source_epoch != current_epoch:
                raise ValueError("evidence epoch change requires explicit registration")
            if previous is not None and evidence.source_epoch == previous.source_epoch and evidence.observed_at < previous.observed_at:
                raise ValueError("out-of-order evidence update")
            self._evidence_epochs.setdefault(name, evidence.source_epoch)
            self._evidence[name] = evidence
            self._evidence_ticket_ids[name] = self._ticket.ticket_id if self._ticket is not None else None
            self._evidence_revision += 1
            self._evidence_revisions[name] = self._evidence_revision
            now = self.clock()
            active = self._ticket
            if active is not None:
                for row in tuple(self._reservations.values()):
                    reservation = row[0]
                    if reservation.ticket == active:
                        deadline = self.required_evidence_deadline(active, operation=reservation.operation)
                        if deadline is None or reservation.deadline > deadline:
                            callbacks = self._revoke_locked("required evidence deadline shortened during reservation")
                            break
                required = (self.COMMON + self.PURPOSE[active.kind] if active.owner is MotionOwner.ARM
                            else (self.AGV_CONTINUATION_REQUIRED if self._agv_started
                                  else self.COMMON + self.AGV_REQUIRED))
                if not callbacks and self._evidence_ok(required, now) is None:
                    callbacks = self._revoke_locked(f"required evidence lost: {name}")
        self._notify_revocation(callbacks)

    def update_evidence_batch(self, evidence_by_name):
        if type(evidence_by_name) is not dict or not evidence_by_name:
            raise TypeError("evidence batch must be a non-empty dict")
        for name, evidence in evidence_by_name.items():
            _text(name, "evidence name")
            if type(evidence) is not TimedEvidence:
                raise TypeError("evidence must be TimedEvidence")
        callbacks = ()
        with self.sync_lock:
            if self._standby_target is not None and set(evidence_by_name).intersection(self.ARM_END_REQUIRED):
                raise ValueError("ARM end evidence requires observed standby publication")
            for name, evidence in evidence_by_name.items():
                current_epoch = self._evidence_epochs.get(name)
                previous = self._evidence.get(name)
                if current_epoch is not None and evidence.source_epoch != current_epoch:
                    raise ValueError("evidence epoch change requires explicit registration")
                if (previous is not None and evidence.source_epoch == previous.source_epoch and
                        evidence.observed_at < previous.observed_at):
                    raise ValueError("out-of-order evidence update")
            for name, evidence in evidence_by_name.items():
                self._evidence_epochs.setdefault(name, evidence.source_epoch)
                self._evidence[name] = evidence
                self._evidence_ticket_ids[name] = self._ticket.ticket_id if self._ticket is not None else None
            self._evidence_revision += 1
            for name in evidence_by_name:
                self._evidence_revisions[name] = self._evidence_revision
            if self._ticket is not None:
                ticket = self._ticket
                for row in tuple(self._reservations.values()):
                    reservation = row[0]
                    if reservation.ticket == ticket:
                        deadline = self.required_evidence_deadline(ticket, operation=reservation.operation)
                        if deadline is None or reservation.deadline > deadline:
                            callbacks = self._revoke_locked("required evidence deadline shortened during reservation")
                            break
                required = (self.COMMON + self.PURPOSE[ticket.kind] if ticket.owner is MotionOwner.ARM
                            else (self.AGV_CONTINUATION_REQUIRED if self._agv_started
                                  else self.COMMON + self.AGV_REQUIRED))
                if not callbacks and self._evidence_ok(required, self.clock()) is None:
                    callbacks = self._revoke_locked("required evidence batch invalid")
        self._notify_revocation(callbacks)

    def set_evidence_epoch(self, name, epoch):
        _text(name, "evidence name"); _text(epoch, "source epoch")
        callbacks = ()
        with self.sync_lock:
            if self._standby_target is not None and name in self.ARM_END_REQUIRED:
                self._invalidate_arm_standby_locked()
            self._evidence_epochs[name] = epoch
            self._evidence.pop(name, None)
            self._evidence_ticket_ids.pop(name, None)
            self._evidence_revision += 1
            # Epoch rotation invalidates any currently held permission that
            # depended on the previous stream. The next grant must use fresh proof.
            if self._ticket is not None:
                ticket = self._ticket
                required = (self.COMMON + self.PURPOSE[ticket.kind] if ticket.owner is MotionOwner.ARM
                            else (self.AGV_CONTINUATION_REQUIRED if self._agv_started else self.AGV_REQUIRED))
                if name in required:
                    callbacks = self._revoke_locked(f"evidence epoch changed: {name}")
        self._notify_revocation(callbacks)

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
            if self._standby_target is not None:
                self._invalidate_arm_standby_locked()
                self._pose_latest = None
                self._status_latest = None
            self.generation += 1
            ticket = PermitTicket(MotionOwner.ARM, self.generation, kind,
                                  self.environment_revision, self.issuer_id, uuid4().hex)
            self._ticket, self.owner = ticket, MotionOwner.ARM
            self._ticket_deadline = valid_until
            return ticket

    def grant_agv(self):
        with self.sync_lock:
            now = self.clock()
            if self._standby_target is not None and not self._standby_confirmed_locked():
                return None
            required = self.COMMON + self.AGV_REQUIRED
            deadline = self._evidence_ok(required, now)
            arm_names = tuple(name for name in self.AGV_REQUIRED if name.startswith("arm_"))
            agv_names = tuple(name for name in self.AGV_REQUIRED if name.startswith("agv_"))
            arm_epochs = {self._evidence[name].source_epoch for name in arm_names if name in self._evidence}
            agv_epochs = {self._evidence[name].source_epoch for name in agv_names if name in self._evidence}
            if (len(arm_epochs) != 1 or len(agv_epochs) != 1 or
                    (self._session_id is not None and arm_epochs != {self._session_id})):
                deadline = None
            if self.owner is not MotionOwner.NONE or self.fault_reason is not None or deadline is None or self._unresolved or self._accepted or self._reservations:
                return None
            self.generation += 1
            ticket = PermitTicket(MotionOwner.AGV, self.generation, None, self.environment_revision,
                                  self.issuer_id, uuid4().hex)
            self._ticket, self.owner = ticket, MotionOwner.AGV
            self._ticket_deadline = deadline
            self._agv_started = False
            return ticket

    def validate(self, ticket, operation):
        with self.sync_lock:
            return self._validate_locked(ticket, operation)

    def validate_agv_start(self, ticket):
        callbacks = ()
        with self.sync_lock:
            valid = (ticket == self._ticket and type(ticket) is PermitTicket and
                     ticket.owner is MotionOwner.AGV and not self._agv_started and
                     self._validate_agv_locked(ticket, self.COMMON + self.AGV_REQUIRED))
            if (ticket == self._ticket and ticket is not None and
                    type(ticket) is PermitTicket and ticket.owner is MotionOwner.AGV and
                    not self._agv_started and not valid):
                callbacks = self._revoke_locked("AGV start evidence lost or expired")
        self._notify_revocation(callbacks)
        return valid

    def validate_agv_continuation(self, ticket):
        callbacks = ()
        with self.sync_lock:
            valid = (ticket == self._ticket and type(ticket) is PermitTicket and
                     ticket.owner is MotionOwner.AGV and self._agv_started and
                     self._validate_agv_locked(ticket, self.AGV_CONTINUATION_REQUIRED))
            if (ticket == self._ticket and ticket is not None and
                    type(ticket) is PermitTicket and ticket.owner is MotionOwner.AGV and
                    self._agv_started and not valid):
                callbacks = self._revoke_locked("AGV continuation evidence lost or expired")
        self._notify_revocation(callbacks)
        return valid

    def _validate_agv_locked(self, ticket, required):
        if (ticket.issuer_id != self.issuer_id or ticket.generation != self.generation or
                ticket.environment_revision != self.environment_revision or self.fault_reason is not None or
                self.clock() >= getattr(self, "_ticket_deadline", -math.inf)):
            return False
        deadline = self._evidence_ok(required, self.clock())
        if "arm_standby_confirmed" in required:
            if self._standby_target is not None and not self._standby_confirmed_locked(allow_agv_reservation=True):
                return False
            arm_names = tuple(name for name in required if name.startswith("arm_"))
            agv_names = tuple(name for name in required if name.startswith("agv_"))
            arm_epochs = {self._evidence[name].source_epoch for name in arm_names if name in self._evidence}
            agv_epochs = {self._evidence[name].source_epoch for name in agv_names if name in self._evidence}
            return deadline is not None and len(arm_epochs) == 1 and len(agv_epochs) == 1
        epochs = {self._evidence[name].source_epoch for name in required if name.startswith("agv_") and name in self._evidence}
        return deadline is not None and len(epochs) == 1

    def register_workspace_policy(self, policy):
        revision = getattr(policy, "revision", None)
        if type(revision) is not str or revision != self.policy_revision:
            raise ValueError("workspace policy revision is not current")
        with self.sync_lock:
            if self._workspace_policy is not None and self._workspace_policy is not policy:
                raise ValueError("workspace policy snapshot already registered")
            self._workspace_policy = policy

    def update_policy_revision(self, revision):
        _text(revision, "policy_revision")
        callbacks = ()
        with self.sync_lock:
            if revision != self.policy_revision:
                self.policy_revision = revision
                if self._standby_target is not None:
                    self._invalidate_arm_standby_locked()
                self._workspace_policy = None
                self._pose_latest = None
                self._auth.clear(); self._auth_reserved.clear(); self._auth_checkers.clear()
                self._evidence_revision += 1
                if self._ticket is not None:
                    callbacks = self._revoke_locked("policy revision changed")
        self._notify_revocation(callbacks)

    def update_environment_revision(self, revision):
        _text(revision, "environment_revision")
        callbacks = ()
        with self.sync_lock:
            if revision != self.environment_revision:
                self.environment_revision = revision
                if self._standby_target is not None:
                    self._invalidate_arm_standby_locked()
                self._pose_latest = None
                self._auth.clear(); self._auth_reserved.clear(); self._auth_checkers.clear()
                self._evidence_revision += 1
                if self._ticket is not None:
                    callbacks = self._revoke_locked("environment revision changed")
        self._notify_revocation(callbacks)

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
        else:
            # The ARM communication worker is never an AGV transport. AGV
            # start/continue transitions use the separate methods below.
            return False
        return True

    def _operation_allowed_locked(self, ticket, operation):
        """Separate a caller's wrong operation from loss of current proof."""
        if type(ticket) is not PermitTicket or ticket.owner is not MotionOwner.ARM:
            return False
        if operation in (CommandKind.CONNECT, CommandKind.SETTING):
            return ticket.kind is OperationKind.INITIALIZE
        if operation is CommandKind.MOVE:
            return True
        return operation in (CommandKind.READ_POSE, CommandKind.READ_STATUS, CommandKind.COMPLETION)

    def snapshot(self):
        with self.sync_lock:
            return InterlockSnapshot(self.owner, self.generation, self.environment_revision,
                                     self.policy_revision, self.fault_reason, len(self._reservations),
                                     len(self._accepted), len(self._unresolved), self._evidence_revision)

    @property
    def arm_closing(self):
        with self.sync_lock:
            return self._arm_closing

    def begin_arm_close(self, *, ticket=None):
        """Fence both owners atomically, without disturbing a preceding AGV grant."""
        with self.sync_lock:
            if self._arm_closing or self.owner not in (MotionOwner.NONE, MotionOwner.ARM):
                return False
            # Check all ledgers, even after an earlier fault removed the owner.
            if (any(r.ticket.owner is MotionOwner.AGV for r in self._accepted.values()) or
                    any(r.ticket.owner is MotionOwner.AGV for r in self._unresolved.values()) or
                    any(row[0].ticket.owner is MotionOwner.AGV for row in self._reservations.values())):
                return False
            if self.owner is MotionOwner.NONE:
                if ticket is not None or self._ticket is not None:
                    return False
            elif (type(ticket) is not PermitTicket or ticket.owner is not MotionOwner.ARM or
                  ticket != self._ticket or ticket.generation != self.generation or
                  ticket.issuer_id != self.issuer_id or ticket.environment_revision != self.environment_revision):
                return False
            self._arm_closing = True
            if self._standby_target is not None:
                self._invalidate_arm_standby_locked()
            callbacks = self._revoke_locked("controller close")
        self._notify_revocation(callbacks)
        return True

    def configure_arm_standby(self, target, ttl):
        """Enable observation-backed standby proof for the T06 mock path.

        T05 fixture-only interlocks retain their original evidence interface.
        A configured interlock cannot switch back to that legacy path.
        """
        if type(target) is not Pose:
            raise TypeError("standby target must be Pose")
        ttl = self._positive(ttl, "standby proof ttl")
        with self.sync_lock:
            if self._standby_target is not None:
                if self._standby_target != target or self._standby_ttl != ttl:
                    raise ValueError("standby configuration is immutable")
                return
            if self.owner is not MotionOwner.NONE or self._reservations or self._accepted or self._unresolved:
                raise RuntimeError("configure standby before granting motion")
            self._standby_target, self._standby_ttl = target, ttl
            self._invalidate_arm_standby_locked()

    def _invalidate_arm_standby_locked(self):
        self._standby_publication = None
        for name in self.ARM_END_REQUIRED:
            self._evidence.pop(name, None)
            self._evidence_ticket_ids.pop(name, None)
            self._evidence_revisions.pop(name, None)
        self._evidence_revision += 1

    def _standby_inputs_locked(self, ticket, pose, status, expected_snapshot):
        now = self.clock()
        comm = self._communication
        if (self._standby_target is None or comm is None or
                type(ticket) is not PermitTicket or ticket.owner is not MotionOwner.ARM or
                not self._validate_locked(ticket, CommandKind.MOVE) or
                type(expected_snapshot) is not InterlockSnapshot or self.snapshot() != expected_snapshot or
                type(pose) is not PoseEvidence or type(status) is not StatusEvidence or
                pose is not self._pose_latest or status is not self._status_latest or
                status.ticket != ticket or self._session_id is None or
                pose.session_id != self._session_id or status.session_id != self._session_id or
                pose.environment_revision != self.environment_revision or
                status.environment_revision != self.environment_revision or
                status.policy_revision != self.policy_revision or
                pose.source_epoch != self._pose_epoch or pose.source_sequence != self._pose_sequence or
                status.source_epoch != self._status_epoch or status.source_sequence != self._status_adopted or
                self._status_revision <= self._pose_revision or
                pose.evidence_id == self._standby_used_pose_id or
                status.evidence_id == self._standby_used_status_id or
                not pose.observed_at <= status.observed_at <= now or
                now >= min(pose.valid_until, status.valid_until) or
                status.status.connected is not True or status.status.fault is not False or
                status.status.motion is not DeviceMotion.STOPPED or status.status.pose is None or
                self._reservations or self._accepted or self._unresolved or
                comm.worker_busy or comm.quarantined or comm.closing or comm.fault_latched or
                comm.active_command is not None):
            return False
        if self._arm_completion_revision is not None and (
                self._pose_revision <= self._arm_completion_revision or
                self._status_revision <= self._arm_completion_revision):
            return False
        return True

    def publish_arm_standby(self, ticket, pose_evidence, status_evidence, *,
                            valid_until, expected_snapshot, real_deadline=None):
        """Atomically derive all four end proofs from actual adopted observations."""
        valid_until = _time(valid_until, "standby valid_until")
        if real_deadline is not None:
            real_deadline = _time(real_deadline, "standby real deadline")
        with self.sync_lock:
            if real_deadline is not None and monotonic() >= real_deadline:
                return False
            if not self._standby_inputs_locked(ticket, pose_evidence, status_evidence, expected_snapshot):
                return False
            target = self._standby_target
            predicate = self._communication.pose_matches
        # Pure predicate only; never hold the interlock during evaluation.
        try:
            pose_match = predicate(target, pose_evidence.pose)
            status_match = predicate(target, status_evidence.status.pose)
        except Exception:
            return False
        if pose_match is not True or status_match is not True:
            return False
        with self.sync_lock:
            if real_deadline is not None and monotonic() >= real_deadline:
                return False
            if not self._standby_inputs_locked(ticket, pose_evidence, status_evidence, expected_snapshot):
                return False
            if predicate is not self._communication.pose_matches:
                return False
            required_deadline = self.required_evidence_deadline(ticket, operation=CommandKind.MOVE)
            if required_deadline is None:
                return False
            observed = min(pose_evidence.observed_at, status_evidence.observed_at)
            expiry = min(valid_until, pose_evidence.valid_until, status_evidence.valid_until,
                         required_deadline, observed + self._standby_ttl)
            if expiry <= self.clock():
                return False
            # A new publication needs two new observations, even after invalidation.
            proof = TimedEvidence(True, observed, expiry, self.environment_revision, self._session_id)
            self._evidence_revision += 1
            for name in self.ARM_END_REQUIRED:
                self._evidence[name] = proof
                self._evidence_epochs[name] = self._session_id
                self._evidence_ticket_ids[name] = ticket.ticket_id
                self._evidence_revisions[name] = self._evidence_revision
            self._standby_used_pose_id = pose_evidence.evidence_id
            self._standby_used_status_id = status_evidence.evidence_id
            self._standby_publication = (ticket, pose_evidence, status_evidence, proof,
                                         self.policy_revision, self._evidence_revision)
            return True

    def _standby_confirmed_locked(self, *, allow_agv_reservation=False):
        publication = self._standby_publication
        comm = self._communication
        if (publication is None or comm is None or self.fault_reason is not None or
                self._arm_closing or self._unresolved or
                (not allow_agv_reservation and (self._accepted or self._reservations)) or
                comm.worker_busy or comm.quarantined or comm.closing or comm.fault_latched or
                comm.active_command is not None):
            return False
        ticket, pose, status, proof, policy, revision = publication
        if (self.owner is MotionOwner.ARM and self._ticket != ticket or
                self.owner is MotionOwner.AGV and self._agv_started or
                self._session_id is None or proof.source_epoch != self._session_id or
                proof.environment_revision != self.environment_revision or policy != self.policy_revision or
                not proof.observed_at <= self.clock() < proof.valid_until or
                self._arm_completion_revision is not None and revision <= self._arm_completion_revision):
            return False
        if self._evidence_ok(self.ARM_END_REQUIRED, self.clock()) is None:
            return False
        return all(self._evidence.get(name) is proof and
                   self._evidence_ticket_ids.get(name) == ticket.ticket_id and
                   self._evidence_revisions.get(name) == revision
                   for name in self.ARM_END_REQUIRED)

    def standby_confirmed(self):
        """Read-only confirmation; never refresh timestamps or perform I/O."""
        with self.sync_lock:
            return self._standby_confirmed_locked()

    def current_ticket(self):
        with self.sync_lock:
            return self._ticket

    def has_unresolved_move(self, ticket):
        """Whether this exact ARM ticket owns an unresolved MOVE command."""
        with self.sync_lock:
            return (type(ticket) is PermitTicket and ticket == self._ticket and
                    ticket.owner is MotionOwner.ARM and
                    any(reservation.ticket == ticket and reservation.operation is CommandKind.MOVE
                        for reservation in self._unresolved.values()))

    def session_id(self):
        with self.sync_lock:
            return self._session_id

    def latest_status_evidence(self):
        with self.sync_lock:
            return self._status_latest

    def latest_pose_evidence(self):
        with self.sync_lock:
            return self._pose_latest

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
            if (self._unresolved or any(r.operation in (CommandKind.MOVE, CommandKind.SETTING)
                                        for r in self._accepted.values())):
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
            self._pose_revision = self._evidence_revision
            if self._standby_publication is not None and evidence.pose != self._standby_publication[1].pose:
                self._invalidate_arm_standby_locked()
            if self._session_id is None:
                self._session_id = evidence.session_id
            return True

    def _issue_segment_authorization(self, ticket, start, segment, checker, *, valid_until):
        """Dedicated virtual issuer: checker runs outside lock and must return ALLOWED decision."""
        from arm.models import MotionPath, PathStatus
        if type(start) is not PoseEvidence or type(segment) is not MotionSegment:
            return None
        with self.sync_lock:
            policy = self._workspace_policy
            if policy is None or checker.policy is not policy or policy.revision != self.policy_revision:
                return None
            if self._unresolved or self._accepted:
                return None
            before = (self._ticket, self.environment_revision, self.policy_revision,
                      self._pose_latest, self._evidence_revision)
            if not self._validate_locked(ticket, CommandKind.MOVE) or self._pose_latest != start:
                return None
        try:
            from arm.workspace import WorkspaceChecker
            bound_checker = WorkspaceChecker(policy, checker.evaluator)
            decision = bound_checker.check_path(MotionPath((segment,)), start.pose)
        except Exception:
            return None
        with self.sync_lock:
            after = (self._ticket, self.environment_revision, self.policy_revision,
                     self._pose_latest, self._evidence_revision)
            evidence_deadline = self._evidence_ok(self.COMMON + self.PURPOSE[ticket.kind] +
                (("position_reference", "route_approved") if ticket.kind is OperationKind.INITIALIZE else ()),
                self.clock())
            deadline = min(_time(valid_until, "valid_until"), start.valid_until,
                           getattr(self, "_ticket_deadline", -math.inf),
                           evidence_deadline if evidence_deadline is not None else -math.inf)
            if (checker.policy is not policy or self._workspace_policy is not policy or
                type(decision) is not PathDecision or decision.status is not PathStatus.ALLOWED or before != after or
                self.clock() >= deadline or ticket.environment_revision != self.environment_revision):
                return None
            auth = SegmentAuthorization(uuid4().hex, ticket, self.policy_revision, start, segment, deadline)
            self._auth[auth.authorization_id] = auth
            self._auth_checkers[auth.authorization_id] = (checker, policy, bound_checker)
            return auth

    def reserve_command(self, ticket, operation, *, deadline, segment=None, authorization=None,
                        command_token=None, monitor_context=None):
        if type(operation) is not CommandKind:
            raise TypeError("operation must be CommandKind")
        deadline = _time(deadline, "deadline")
        with self.sync_lock:
            now = self.clock()
            if type(ticket) is not PermitTicket or ticket.owner is not MotionOwner.ARM:
                raise PermissionError("ARM communication accepts ARM tickets only")
            if not self._operation_allowed_locked(ticket, operation):
                raise PermissionError("operation is not allowed for this ticket purpose")
            if not self._validate_locked(ticket, operation):
                # An obsolete caller must not damage a newer owner's permit.
                # Loss of proof for the current generation is different: fail
                # closed and notify the communication boundary immediately.
                if ticket == self._ticket:
                    self._notify_revocation(self._revoke_locked("current permit proof invalid at reservation"))
                raise PermissionError("ticket or required evidence invalid")
            if now >= deadline:
                raise PermissionError("ticket or deadline invalid")
            if operation is CommandKind.COMPLETION:
                if (type(command_token) is not CommandToken or command_token not in self._unresolved or
                        self._unresolved[command_token].ticket != ticket):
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
                if type(segment) is not MotionSegment or type(authorization) is not SegmentAuthorization:
                    raise PermissionError("ARM MOVE requires explicit segment authorization")
                auth = self._auth.get(authorization.authorization_id)
                if (auth != authorization or auth.ticket != ticket or auth.segment != segment or
                        now >= auth.valid_until or auth.authorization_id in self._auth_reserved):
                    raise PermissionError("segment authorization invalid")
                if self._pose_latest != auth.start or auth.policy_revision != self.policy_revision:
                    raise PermissionError("segment authorization stale")
                self._auth_reserved.add(auth.authorization_id)
                aid = auth.authorization_id
            elif authorization is not None or segment is not None:
                raise PermissionError("authorization only applies to MOVE")
            if operation is CommandKind.READ_STATUS and monitor_context is not None:
                if type(monitor_context) is not MonitorContext or not self._monitor_context_current_locked(monitor_context):
                    raise PermissionError("status read monitor context is stale")
                if any(item.monitor_id == monitor_context.monitor_id
                       for item in self._status_issued.values()):
                    raise PermissionError("monitor context already issued status evidence")
            elif operation is not CommandKind.READ_STATUS and monitor_context is not None:
                raise PermissionError("monitor context only applies to status reads")
            required_deadline = self.required_evidence_deadline(ticket, operation=operation)
            if required_deadline is None:
                raise PermissionError("required evidence is unavailable")
            capped_deadline = min(deadline, self._ticket_deadline, required_deadline,
                                  authorization.valid_until if authorization is not None else math.inf,
                                  monitor_context.deadline if monitor_context is not None else math.inf)
            if now >= capped_deadline:
                raise PermissionError("required evidence deadline expired")
            res = Reservation(uuid4().hex, ticket, operation, aid, capped_deadline, command_token,
                              monitor_context.monitor_id if monitor_context is not None else None)
            self._reservations[res.reservation_id] = [res, False, "reserved"]
            return res

    def _monitor_context_current_locked(self, context):
        if type(context) is not MonitorContext or self._monitor_contexts.get(context.monitor_id) != context:
            return False
        if (self.clock() >= context.deadline or context.generation != self.generation or
                context.environment_revision != self.environment_revision or
                context.policy_revision != self.policy_revision or
                context.session_id != (self._session_id or "none") or
                context.source_epoch != self._status_epoch or
                context.evidence_revision != self._evidence_revision or
                context.adopted_sequence != (None if self._status_adopted < 0 else self._status_adopted)):
            return False
        if context.ticket is not None:
            return context.ticket == self._ticket and self._validate_locked(context.ticket, CommandKind.READ_STATUS)
        return self.owner is MotionOwner.NONE and self.fault_reason is None

    def reservation_accepted(self, reservation):
        """Read the acceptance ledger at the timeout linearization point."""
        with self.sync_lock:
            return self._accepted.get(getattr(reservation, "reservation_id", None)) == reservation and reservation is not None

    def accept_command(self, reservation):
        # Check an authorization outside the shared lock, then compare the full
        # snapshot again at the linearization point.
        checker = None
        authorization = None
        callbacks = ()
        with self.sync_lock:
            row = self._reservations.get(getattr(reservation, "reservation_id", None))
            if not row or row[0] != reservation or row[1]:
                return False
            operation_allowed = self._operation_allowed_locked(reservation.ticket, reservation.operation)
            if (not operation_allowed or not self._validate_locked(reservation.ticket, reservation.operation)):
                if reservation.ticket == self._ticket and operation_allowed:
                    callbacks = self._revoke_locked("current permit proof invalid at command acceptance")
                # Notify below, outside the shared critical section.
                invalid = True
            else:
                invalid = False
            if not invalid and self.clock() >= reservation.deadline:
                return False
            if not invalid:
                current_deadline = self.required_evidence_deadline(
                    reservation.ticket, operation=reservation.operation)
                if current_deadline is None or self.clock() >= current_deadline or reservation.deadline > current_deadline:
                    return False
            if invalid:
                pass
            else:
                context = self._monitor_contexts.get(reservation.monitor_id) if reservation.monitor_id else None
                if reservation.monitor_id is not None and not self._monitor_context_current_locked(context):
                    return False
                if reservation.authorization_id:
                    authorization = self._auth.get(reservation.authorization_id)
                    checker_record = self._auth_checkers.get(reservation.authorization_id)
                    if checker_record is None:
                        checker = policy = bound_checker = None
                    else:
                        checker, policy, bound_checker = checker_record
                    if (authorization is None or checker is None or bound_checker is None or
                            checker.policy is not policy or policy is not self._workspace_policy or
                            policy.revision != self.policy_revision or self.clock() >= authorization.valid_until or
                            authorization.ticket != reservation.ticket or authorization.start != self._pose_latest or
                            authorization.policy_revision != self.policy_revision):
                        return False
                    snapshot = (self._ticket, self.environment_revision, self.policy_revision,
                                self._pose_latest, self._evidence_revision,
                                self._evidence_ok(self.COMMON + self.PURPOSE[reservation.ticket.kind] +
                                    (("position_reference", "route_approved") if reservation.ticket.kind is OperationKind.INITIALIZE else ()),
                                    self.clock()))
                else:
                    snapshot = None
        if callbacks or invalid:
            self._notify_revocation(callbacks)
            return False
        if authorization is not None:
            try:
                decision = bound_checker.check_path(
                    __import__("arm.models", fromlist=["MotionPath"]).MotionPath((authorization.segment,)),
                    authorization.start.pose)
            except Exception:
                return False
            if type(decision) is not PathDecision or decision.status is not PathStatus.ALLOWED:
                return False
        callbacks = ()
        with self.sync_lock:
            row = self._reservations.get(getattr(reservation, "reservation_id", None))
            if not row or row[0] != reservation or row[1]:
                return False
            operation_allowed = self._operation_allowed_locked(reservation.ticket, reservation.operation)
            if (not operation_allowed or not self._validate_locked(reservation.ticket, reservation.operation)):
                if reservation.ticket == self._ticket and operation_allowed:
                    callbacks = self._revoke_locked("current permit proof invalid at command acceptance")
                invalid = True
            else:
                invalid = False
            if not invalid and self.clock() >= reservation.deadline:
                return False
            if not invalid:
                current_deadline = self.required_evidence_deadline(
                    reservation.ticket, operation=reservation.operation)
                if current_deadline is None or self.clock() >= current_deadline or reservation.deadline > current_deadline:
                    return False
            if invalid:
                pass
            else:
                if reservation.monitor_id is not None:
                    if not self._monitor_context_current_locked(context):
                        return False
                if authorization is not None:
                    current = (self._ticket, self.environment_revision, self.policy_revision,
                               self._pose_latest, self._evidence_revision,
                               self._evidence_ok(self.COMMON + self.PURPOSE[reservation.ticket.kind] +
                                   (("position_reference", "route_approved") if reservation.ticket.kind is OperationKind.INITIALIZE else ()),
                                   self.clock()))
                    current_auth = self._auth.get(authorization.authorization_id)
                    if (checker.policy is not policy or self._workspace_policy is not policy or
                            current != snapshot or current_auth != authorization or
                            self.clock() >= authorization.valid_until or current[-1] is None or
                            reservation.deadline > authorization.valid_until or
                            reservation.deadline > current[-1]):
                        return False
                    self._auth_reserved.discard(authorization.authorization_id)
                    self._auth.pop(authorization.authorization_id, None)
                    self._auth_checkers.pop(authorization.authorization_id, None)
                    self._auth.clear(); self._auth_checkers.clear(); self._auth_reserved.clear()
                    # A pre-move observation can never authorize a later segment.
                    self._pose_latest = None
                    for name in self.ARM_END_REQUIRED:
                        self._evidence.pop(name, None)
                        self._evidence_ticket_ids.pop(name, None)
                    self._evidence_revision += 1
                if self._standby_target is not None and reservation.operation in (CommandKind.MOVE, CommandKind.SETTING, CommandKind.CONNECT):
                    self._invalidate_arm_standby_locked()
                    self._status_latest = None
                row[1] = True
                row[2] = "accepted"
                self._accepted[reservation.reservation_id] = reservation
                return True
        self._notify_revocation(callbacks)
        return False

    def finish_command(self, reservation, *, resolution, token=None):
        if resolution not in ("NO_EFFECT", "RESOLVED", "UNRESOLVED"):
            raise ValueError("invalid resolution")
        with self.sync_lock:
            row = self._reservations.get(getattr(reservation, "reservation_id", None))
            if (type(reservation) is not Reservation or row is None or row[0] != reservation or
                    not row[1] or self._accepted.get(reservation.reservation_id) != reservation):
                raise RuntimeError("only the matching accepted reservation may finish")
            if resolution == "UNRESOLVED":
                if type(token) is not CommandToken:
                    raise TypeError("unresolved command requires CommandToken")
                if reservation.operation not in (CommandKind.MOVE, CommandKind.SETTING):
                    raise ValueError("only MOVE or SETTING can create unresolved work")
                if token in self._unresolved:
                    raise RuntimeError("command token already unresolved")
                if self._session_id is not None and token.session_id != self._session_id:
                    raise ValueError("unresolved token belongs to another session")
                self._unresolved[token] = reservation
            elif resolution == "RESOLVED":
                if reservation.operation is CommandKind.COMPLETION:
                    if token != reservation.command_token:
                        raise ValueError("RESOLVED requires the matching completion reservation")
                    prior = self._unresolved.get(token)
                    if prior is None or prior.ticket != reservation.ticket:
                        raise RuntimeError("unresolved command record is missing")
                    self._unresolved.pop(token)
                    if reservation.ticket.owner is MotionOwner.ARM:
                        self._arm_completion_revision = self._evidence_revision
                elif token is not None:
                    raise ValueError("non-command resolution cannot name a token")
            elif reservation.operation is CommandKind.COMPLETION:
                if token != reservation.command_token:
                    raise ValueError("completion result token mismatch")
            self._reservations.pop(reservation.reservation_id)
            self._accepted.pop(reservation.reservation_id)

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
        callbacks = ()
        cancelled = ()
        with self.sync_lock:
            if (ticket != self._ticket or self.fault_reason is not None or self._accepted or
                    self._unresolved or ticket is None):
                return False
            comm = self._communication
            if comm is not None and getattr(comm, "release_blocked", False):
                return False
            if (ticket.owner is MotionOwner.ARM and self._standby_target is not None and
                    not self._standby_confirmed_locked()):
                return False
            required = self.ARM_END_REQUIRED if ticket.owner is MotionOwner.ARM else self.AGV_END_REQUIRED
            end_deadline = self._evidence_ok(required, self.clock())
            if end_deadline is None:
                return False
            if any(self._evidence_ticket_ids.get(name) != ticket.ticket_id for name in required):
                return False
            if (ticket.owner is MotionOwner.ARM and self._arm_completion_revision is not None and
                    any(self._evidence_revisions.get(name, -1) <= self._arm_completion_revision
                        for name in required)):
                return False
            arm_epochs = {self._evidence[name].source_epoch for name in required
                          if name.startswith("arm_") and name in self._evidence}
            if ticket.owner is MotionOwner.ARM:
                if len(arm_epochs) != 1 or (self._session_id is not None and arm_epochs != {self._session_id}):
                    return False
            else:
                agv_epochs = {self._evidence[name].source_epoch for name in required
                              if name.startswith("agv_") and name in self._evidence}
                if (len(arm_epochs) != 1 or len(agv_epochs) != 1 or
                        self._session_id is None or arm_epochs != {self._session_id}):
                    return False
            cancelled = tuple(row[0].reservation_id for row in self._reservations.values() if not row[1])
            for rid in cancelled:
                self._reservations.pop(rid, None)
            self._auth.clear(); self._auth_reserved.clear()
            self._auth_checkers.clear()
            self.owner, self._ticket = MotionOwner.NONE, None
            self.generation += 1
            self._monitor_contexts.clear()
            self._status_issued.clear()
            self._status_published.clear()
            callbacks = tuple(self._release_listeners)
            # Release callbacks only settle in-memory Futures under the shared
            # RLock; invoke before another grant can linearize.
            for callback in callbacks:
                try:
                    callback(cancelled)
                except Exception:
                    pass
        return True

    def revoke(self, reason):
        _text(reason, "reason")
        callbacks = ()
        with self.sync_lock:
            if self.fault_reason is None:
                self.fault_reason = reason
            for event in self._stop_events:
                event.set()
            self.generation += 1
            self.owner, self._ticket = MotionOwner.NONE, None
            self._auth.clear(); self._auth_reserved.clear()
            for rid, row in tuple(self._reservations.items()):
                if not row[1]:
                    self._reservations.pop(rid, None)
            self._monitor_contexts.clear()
            self._status_issued.clear()
            self._status_published.clear()
            callbacks = tuple(self._listeners)
        for callback in callbacks:
            try:
                callback()
            except Exception:
                pass

    def reserve_agv_start(self, ticket, *, deadline, command_token):
        deadline = _time(deadline, "deadline")
        if type(command_token) is not CommandToken:
            raise TypeError("AGV start requires a command token")
        with self.sync_lock:
            existing_start = any(row[0].ticket == ticket and row[0].operation is CommandKind.MOVE
                                 for row in self._reservations.values())
            if (not self.validate_agv_start(ticket) or self.clock() >= deadline or self._accepted or
                    self._unresolved or existing_start):
                return None
            proof_deadline = self._evidence_ok(self.COMMON + self.AGV_REQUIRED, self.clock())
            if proof_deadline is None:
                return None
            reservation = Reservation(uuid4().hex, ticket, CommandKind.MOVE, None,
                                      min(deadline, proof_deadline, self._ticket_deadline), command_token)
            self._reservations[reservation.reservation_id] = [reservation, False, "reserved"]
            return reservation

    def accept_agv_start(self, reservation):
        with self.sync_lock:
            row = self._reservations.get(getattr(reservation, "reservation_id", None))
            if (row is None or row[0] != reservation or row[1] or
                    self.clock() >= reservation.deadline or not self.validate_agv_start(reservation.ticket) or
                    any(r.ticket == reservation.ticket for r in self._accepted.values())):
                return False
            row[1], row[2] = True, "accepted"
            self._accepted[reservation.reservation_id] = reservation
            return True

    def start_agv_motion(self, ticket, reservation, command_token, *, continuation_evidence):
        if type(command_token) is not CommandToken:
            raise TypeError("AGV start requires a command token")
        if type(continuation_evidence) is not dict:
            raise TypeError("continuation evidence must be an explicit mapping")
        with self.sync_lock:
            row = self._reservations.get(getattr(reservation, "reservation_id", None))
            if (ticket != self._ticket or reservation.ticket != ticket or row is None or row[0] != reservation or
                    not row[1] or self._accepted.get(reservation.reservation_id) != reservation or
                    reservation.command_token != command_token or self.clock() >= reservation.deadline or
                    not self.validate_agv_start(ticket)):
                return None
            old_deadline = self._ticket_deadline
            new_environment = f"{self.environment_revision}:{self.generation + 1}"
            if set(continuation_evidence) != set(self.AGV_CONTINUATION_REQUIRED):
                return None
            agv_epochs = set()
            deadlines = []
            now = self.clock()
            for name, evidence in continuation_evidence.items():
                if (type(evidence) is not TimedEvidence or evidence.value is not True or
                        evidence.environment_revision != new_environment or
                        not evidence.observed_at <= now < evidence.valid_until):
                    return None
                if name.startswith("agv_"):
                    agv_epochs.add(evidence.source_epoch)
                elif (name in self._evidence_epochs and
                      self._evidence_epochs[name] != evidence.source_epoch):
                    return None
                deadlines.append(evidence.valid_until)
            if len(agv_epochs) != 1:
                return None
            self.environment_revision = new_environment
            if self._standby_target is not None:
                self._invalidate_arm_standby_locked()
            self.generation += 1
            for name in tuple(self._evidence):
                if name.startswith("arm_") or name in ("flower_fresh", "agv_stopped", "agv_standby_confirmed"):
                    self._evidence.pop(name, None)
                    self._evidence_ticket_ids.pop(name, None)
            self._evidence_revision += 1
            self._evidence.update(continuation_evidence)
            self._auth.clear(); self._auth_reserved.clear(); self._auth_checkers.clear()
            continued = PermitTicket(MotionOwner.AGV, self.generation, None,
                                     self.environment_revision, self.issuer_id, uuid4().hex)
            self._ticket = continued
            self._ticket_deadline = min(old_deadline, reservation.deadline, *deadlines)
            self._agv_started = True
            self._accepted.pop(reservation.reservation_id, None)
            self._reservations.pop(reservation.reservation_id, None)
            self._unresolved[command_token] = reservation
            return continued

    def finish_agv_motion(self, continuation_ticket, command_token):
        with self.sync_lock:
            reservation = self._unresolved.get(command_token)
            if (type(command_token) is not CommandToken or reservation is None or
                    continuation_ticket != self._ticket or continuation_ticket.owner is not MotionOwner.AGV or
                    not self.validate_agv_continuation(continuation_ticket)):
                return False
            if self._evidence_ok(self.AGV_END_REQUIRED, self.clock()) is None:
                return False
            if any(self._evidence_ticket_ids.get(name) != continuation_ticket.ticket_id
                   for name in self.AGV_END_REQUIRED):
                return False
            arm_epochs = {self._evidence[n].source_epoch for n in self.AGV_END_REQUIRED
                          if n.startswith("arm_") and n in self._evidence}
            if self._session_id is None or arm_epochs != {self._session_id}:
                return False
            self._unresolved.pop(command_token)
            self._agv_started = False
            return True

    def report_agv_fault(self, reason):
        self.revoke(reason)

    def resolve_after_stop(self, *, confirmed, lower_layer_clear):
        if type(confirmed) is not bool or type(lower_layer_clear) is not bool:
            raise TypeError("stop resolution flags must be bool")
        with self.sync_lock:
            comm = self._communication
            actual_clear = (comm is None or (not getattr(comm, "worker_busy", False) and
                            not getattr(comm, "quarantined", True) and
                            getattr(comm, "active_command", None) is None))
            if confirmed and lower_layer_clear and actual_clear:
                for reservation_id, reservation in tuple(self._accepted.items()):
                    if reservation.ticket.owner is MotionOwner.ARM:
                        self._reservations.pop(reservation_id, None)
                        self._accepted.pop(reservation_id, None)
                for token, reservation in tuple(self._unresolved.items()):
                    if reservation.ticket.owner is MotionOwner.ARM:
                        self._unresolved.pop(token, None)
                return True
            return False

    def bind_session(self, session_id):
        _text(session_id, "session_id")
        with self.sync_lock:
            if self._standby_target is not None:
                self._invalidate_arm_standby_locked()
            self._session_id = session_id
            self._pose_epoch = None
            self._pose_sequence = -1
            self._pose_evidence_ids.clear()
            self._pose_latest = None
            self._auth.clear(); self._auth_reserved.clear(); self._auth_checkers.clear()
            self._status_epoch = uuid4().hex
            self._status_sequence = -1
            self._status_adopted = -1
            self._status_latest = None
            self._status_issued.clear()
            self._status_published.clear()
            self._monitor_contexts.clear()
            self._evidence_revision += 1

    def unbind_session(self, session_id):
        callbacks = ()
        with self.sync_lock:
            if session_id != self._session_id:
                return False
            if self._standby_target is not None:
                self._invalidate_arm_standby_locked()
            self._session_id = None
            self._pose_latest = None
            self._pose_epoch = None
            self._pose_sequence = -1
            self._pose_evidence_ids.clear()
            self._status_epoch = uuid4().hex
            self._status_sequence = -1
            self._status_adopted = -1
            self._status_latest = None
            self._status_issued.clear()
            self._status_published.clear()
            self._monitor_contexts.clear()
            self._evidence_revision += 1
            if self._ticket is not None and self._ticket.owner is MotionOwner.ARM:
                callbacks = self._revoke_locked("communication session disconnected")
        self._notify_revocation(callbacks)
        return True

    def begin_monitor(self, *, deadline):
        deadline = _time(deadline, "deadline")
        with self.sync_lock:
            arm_monitor = self.owner is MotionOwner.ARM
            if arm_monitor:
                proof_deadline = self.required_evidence_deadline(self._ticket, operation=CommandKind.READ_STATUS)
                deadline = min(deadline, self._ticket_deadline, proof_deadline or -math.inf)
            if deadline <= self.clock():
                raise PermissionError("monitor has no valid evidence deadline")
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

    def _issue_status_evidence(self, context, reservation, status, observed_at):
        with self.sync_lock:
            if (type(reservation) is not Reservation or
                    self._accepted.get(reservation.reservation_id) != reservation or
                    reservation.operation is not CommandKind.READ_STATUS or
                    reservation.monitor_id != getattr(context, "monitor_id", None)):
                return None
            if not self._monitor_context_current_locked(context):
                return None
            if context.source_epoch != self._status_epoch:
                return None
            if self.clock() >= min(context.deadline, reservation.deadline):
                return None
            if any(item.monitor_id == context.monitor_id and item.reservation_id == reservation.reservation_id
                   for item in self._status_issued.values()):
                return None
            if type(status) is not DeviceStatus or context.session_id == "none":
                return None
            observed_at = _time(observed_at, "observed_at")
            if observed_at < context.started_at or observed_at > self.clock():
                return None
            self._status_sequence += 1
            required = (self.COMMON + self.PURPOSE[context.ticket.kind]
                        if context.ticket is not None and context.ticket.owner is MotionOwner.ARM else ())
            evidence_deadline = self._evidence_ok(required, self.clock())
            if context.ticket is not None and evidence_deadline is None:
                return None
            valid_until = min(observed_at + self.status_ttl, context.deadline,
                              reservation.deadline,
                              getattr(self, "_ticket_deadline", context.deadline), evidence_deadline or context.deadline)
            if valid_until <= self.clock():
                self._status_sequence -= 1
                return None
            evidence = StatusEvidence(uuid4().hex, context.monitor_id, reservation.reservation_id,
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
                    self._status_published.discard(evidence_id)

    def publish_status_result(self, reservation, evidence):
        """Commit issued status evidence only with its successful worker result."""
        with self.sync_lock:
            issued = self._status_issued.get(getattr(evidence, "evidence_id", None))
            context = self._monitor_contexts.get(getattr(evidence, "monitor_id", None))
            now = self.clock()
            if (type(reservation) is not Reservation or
                    reservation.operation is not CommandKind.READ_STATUS or
                    type(evidence) is not StatusEvidence or issued != evidence or
                    evidence.reservation_id != reservation.reservation_id or
                    reservation.monitor_id != evidence.monitor_id or context is None or
                    evidence.ticket != reservation.ticket or
                    not self._monitor_context_current_locked(context) or
                    now >= min(reservation.deadline, context.deadline, evidence.valid_until)):
                return False
            self._status_published.add(evidence.evidence_id)
            return True

    def accept_status_evidence(self, context, evidence):
        with self.sync_lock:
            now = self.clock()
            if type(evidence) is not StatusEvidence or not self._monitor_context_current_locked(context):
                return False
            issued = self._status_issued.get(evidence.evidence_id)
            if (issued != evidence or evidence.evidence_id not in self._status_published or
                    evidence.monitor_id != context.monitor_id or evidence.ticket != context.ticket):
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
                self._status_published.discard(evidence.evidence_id)
                return False
            if (not evidence.status.connected or evidence.status.fault is not False or
                evidence.status.motion is DeviceMotion.UNKNOWN):
                self._monitor_contexts.pop(context.monitor_id, None)
                self._status_issued.pop(evidence.evidence_id, None)
                self._status_published.discard(evidence.evidence_id)
                return False
            self._status_adopted = evidence.source_sequence
            self._status_latest = evidence
            self._evidence_revision += 1
            self._status_revision = self._evidence_revision
            if self._standby_publication is not None and (evidence.status.motion is not DeviceMotion.STOPPED or
                    evidence.status.pose != self._standby_publication[2].status.pose):
                self._invalidate_arm_standby_locked()
            self._monitor_contexts.pop(context.monitor_id, None)
            self._status_issued.pop(evidence.evidence_id, None)
            self._status_published.discard(evidence.evidence_id)
            return True
