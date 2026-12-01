"""Immutable data contracts for the arm. No device access."""
from dataclasses import dataclass
from enum import Enum
import math


def _type(value, expected, name):
    if type(value) is not expected:
        raise TypeError(f"{name} must be {expected.__name__}")


def _finite(value, name):
    if type(value) not in (int, float):
        raise TypeError(f"{name} must be int or float")
    try:
        number = float(value)
    except OverflowError as exc:
        raise ValueError(f"{name} must be finite") from exc
    if not math.isfinite(number):
        raise ValueError(f"{name} must be finite")
    return number


def _numbers(obj, *names):
    for name in names:
        object.__setattr__(obj, name, _finite(getattr(obj, name), name))


def _reason(reason, required):
    _type(reason, str, "reason")
    if required and not reason.strip():
        raise ValueError("reason is required")


def _tuple(items, element_type, name):
    _type(items, tuple, name)
    for item in items:
        _type(item, element_type, name + " element")


class ArmState(Enum):
    DISCONNECTED = "disconnected"
    INITIALIZING = "initializing"
    STANDBY = "standby"
    BUSY = "busy"
    STOPPED = "stopped"
    FAULT = "fault"
    READY = "ready"


class ResultStatus(Enum):
    COMPLETED = "completed"
    UNREACHABLE = "unreachable"
    UNSAFE_PATH = "unsafe_path"
    NOT_EXECUTED = "not_executed"
    ABORTED_BEFORE_CONTACT = "aborted_before_contact"
    UNKNOWN = "unknown"


class BatchStatus(Enum):
    FINISHED = "finished"
    REJECTED = "rejected"
    ABORTED = "aborted"


class MotionPhase(Enum):
    TRANSFER = "transfer"
    APPROACH = "approach"
    POLLEN_CONTACT = "pollen_contact"
    STROKE = "stroke"
    RETREAT = "retreat"
    STANDBY = "standby"


class PathStatus(Enum):
    ALLOWED = "allowed"
    UNREACHABLE = "unreachable"
    UNSAFE = "unsafe"
    UNKNOWN = "unknown"


class MotionStatus(Enum):
    PENDING = "pending"
    COMPLETED = "completed"
    FAILED = "failed"
    UNKNOWN = "unknown"


class StopSendStatus(Enum):
    NOT_ATTEMPTED = "not_attempted"
    SENT = "sent"
    FAILED = "failed"
    UNKNOWN = "unknown"


class StopConfirmation(Enum):
    NOT_CONFIRMED = "not_confirmed"
    CONFIRMED = "confirmed"
    UNKNOWN = "unknown"


class DeviceMotion(Enum):
    MOVING = "moving"
    STOPPED = "stopped"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class Vector3:
    x: float
    y: float
    z: float

    def __post_init__(self):
        _numbers(self, "x", "y", "z")


@dataclass(frozen=True)
class Pose:
    x: float
    y: float
    z: float
    r: float

    def __post_init__(self):
        _numbers(self, "x", "y", "z", "r")


@dataclass(frozen=True)
class FlowerTarget:
    flower_id: int
    position: Vector3

    def __post_init__(self):
        _type(self.flower_id, int, "flower_id")
        _type(self.position, Vector3, "position")


@dataclass(frozen=True)
class PollinationResult:
    flower_id: int
    status: ResultStatus
    reason: str = ""

    def __post_init__(self):
        _type(self.flower_id, int, "flower_id")
        _type(self.status, ResultStatus, "status")
        _reason(self.reason, self.status is not ResultStatus.COMPLETED)


@dataclass(frozen=True)
class OperationResult:
    ok: bool
    state: ArmState
    reason: str = ""

    def __post_init__(self):
        _type(self.ok, bool, "ok")
        _type(self.state, ArmState, "state")
        _reason(self.reason, not self.ok)


@dataclass(frozen=True)
class BatchResult:
    status: BatchStatus
    results: tuple[PollinationResult, ...]
    final_state: ArmState
    standby_confirmed: bool
    reason: str = ""

    def __post_init__(self):
        _type(self.status, BatchStatus, "status")
        _tuple(self.results, PollinationResult, "results")
        _type(self.final_state, ArmState, "final_state")
        _type(self.standby_confirmed, bool, "standby_confirmed")
        _reason(self.reason, self.status is not BatchStatus.FINISHED)
        ids = [item.flower_id for item in self.results]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate flower IDs")
        if self.standby_confirmed != (self.final_state is ArmState.STANDBY):
            raise ValueError("inconsistent standby confirmation")
        if self.status is BatchStatus.FINISHED:
            allowed = (ResultStatus.COMPLETED, ResultStatus.UNREACHABLE,
                       ResultStatus.UNSAFE_PATH)
            if not self.results or not self.standby_confirmed or any(
                item.status not in allowed for item in self.results
            ):
                raise ValueError("invalid finished batch")
        elif self.status is BatchStatus.REJECTED:
            if any(item.status is not ResultStatus.NOT_EXECUTED for item in self.results):
                raise ValueError("rejected batch cannot contain executed flowers")
        elif not self.results or self.final_state not in (ArmState.STOPPED, ArmState.FAULT):
            raise ValueError("invalid aborted batch")


@dataclass(frozen=True)
class MotionSegment:
    command_pose: Pose
    speed: float
    phase: MotionPhase

    def __post_init__(self):
        _type(self.command_pose, Pose, "command_pose")
        _type(self.phase, MotionPhase, "phase")
        _numbers(self, "speed")
        if self.speed <= 0:
            raise ValueError("speed must be positive")


@dataclass(frozen=True)
class MotionPath:
    segments: tuple[MotionSegment, ...]

    def __post_init__(self):
        _tuple(self.segments, MotionSegment, "segments")
        if not self.segments:
            raise ValueError("segments must not be empty")


@dataclass(frozen=True)
class PathDecision:
    status: PathStatus
    reason: str = ""

    def __post_init__(self):
        _type(self.status, PathStatus, "status")
        _reason(self.reason, self.status is not PathStatus.ALLOWED)


@dataclass(frozen=True)
class MotionOutcome:
    status: MotionStatus
    reason: str = ""

    def __post_init__(self):
        _type(self.status, MotionStatus, "status")
        _reason(self.reason, self.status in (MotionStatus.FAILED, MotionStatus.UNKNOWN))


@dataclass(frozen=True)
class CommandToken:
    session_id: str
    command_id: int

    def __post_init__(self):
        _type(self.session_id, str, "session_id")
        _type(self.command_id, int, "command_id")
        if not self.session_id.strip() or self.command_id < 0:
            raise ValueError("invalid command identity")


@dataclass(frozen=True)
class StopOutcome:
    requested: bool
    send_status: StopSendStatus
    confirmation: StopConfirmation
    reason: str = ""

    def __post_init__(self):
        _type(self.requested, bool, "requested")
        _type(self.send_status, StopSendStatus, "send_status")
        _type(self.confirmation, StopConfirmation, "confirmation")
        _reason(self.reason, self.confirmation is not StopConfirmation.CONFIRMED
                or self.send_status in (StopSendStatus.FAILED, StopSendStatus.UNKNOWN))
        if not self.requested and (
            self.send_status is not StopSendStatus.NOT_ATTEMPTED
            or self.confirmation is not StopConfirmation.NOT_CONFIRMED
        ):
            raise ValueError("invalid unrequested stop")


@dataclass(frozen=True)
class DeviceStatus:
    connected: bool
    pose: Pose | None
    motion: DeviceMotion
    fault: bool | None

    def __post_init__(self):
        _type(self.connected, bool, "connected")
        if self.pose is not None:
            _type(self.pose, Pose, "pose")
        _type(self.motion, DeviceMotion, "motion")
        if self.fault is not None:
            _type(self.fault, bool, "fault")
        if not self.connected and (
            self.pose is not None or self.motion is not DeviceMotion.UNKNOWN or self.fault is not None
        ):
            raise ValueError("disconnected device status must be unknown")


@dataclass(frozen=True)
class PollinationMotionOutcome:
    status: MotionStatus
    contact_may_have_started: bool
    retreat_confirmed: bool
    reason: str = ""

    def __post_init__(self):
        _type(self.status, MotionStatus, "status")
        _type(self.contact_may_have_started, bool, "contact_may_have_started")
        _type(self.retreat_confirmed, bool, "retreat_confirmed")
        _reason(self.reason, self.status in (MotionStatus.FAILED, MotionStatus.UNKNOWN))
        if self.status is MotionStatus.PENDING:
            raise ValueError("pollination outcome must be terminal")
        if self.status is MotionStatus.COMPLETED and not (
            self.contact_may_have_started and self.retreat_confirmed
        ):
            raise ValueError("completed pollination requires all phases confirmed")
