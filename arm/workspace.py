"""Virtual-only workspace and segment authorization checks."""
from dataclasses import dataclass
import math
from typing import Protocol

from .models import (MotionPath, MotionPhase, MotionSegment, PathDecision,
                     PathStatus, Pose, Vector3)


def _finite(value, name):
    if type(value) not in (int, float):
        raise TypeError(f"{name} must be a number")
    try:
        value = float(value)
    except OverflowError as exc:
        raise ValueError(f"{name} must be finite") from exc
    if not math.isfinite(value):
        raise ValueError(f"{name} must be finite")
    return value


@dataclass(frozen=True)
class AxisRange:
    minimum: float
    maximum: float

    def __post_init__(self):
        lo, hi = _finite(self.minimum, "minimum"), _finite(self.maximum, "maximum")
        if lo >= hi:
            raise ValueError("axis range must be increasing")
        object.__setattr__(self, "minimum", lo)
        object.__setattr__(self, "maximum", hi)


@dataclass(frozen=True)
class WorkspaceLimits:
    x: AxisRange
    y: AxisRange
    z: AxisRange
    r: AxisRange

    def __post_init__(self):
        if any(type(v) is not AxisRange for v in (self.x, self.y, self.z, self.r)):
            raise TypeError("all workspace axes must be AxisRange")


@dataclass(frozen=True)
class AABB:
    minimum: Vector3
    maximum: Vector3

    def __post_init__(self):
        if type(self.minimum) is not Vector3 or type(self.maximum) is not Vector3:
            raise TypeError("AABB bounds must be Vector3")
        if any(a >= b for a, b in zip(self.minimum.__dict__.values(), self.maximum.__dict__.values())):
            raise ValueError("AABB minimum must be less than maximum")


@dataclass(frozen=True)
class WorkspacePolicy:
    limits: WorkspaceLimits
    obstacles: tuple[AABB, ...]
    clearance_mm: float
    max_speed: float
    allowed_phases: tuple[MotionPhase, ...]
    revision: str
    mock_only: bool = True

    def __post_init__(self):
        if type(self.limits) is not WorkspaceLimits:
            raise TypeError("limits must be WorkspaceLimits")
        if type(self.obstacles) is not tuple or any(type(v) is not AABB for v in self.obstacles):
            raise TypeError("obstacles must be a tuple of AABB")
        if type(self.allowed_phases) is not tuple or not self.allowed_phases:
            raise TypeError("allowed_phases must be a non-empty tuple")
        if any(type(p) is not MotionPhase for p in self.allowed_phases):
            raise TypeError("invalid phase")
        if len(set(self.allowed_phases)) != len(self.allowed_phases):
            raise ValueError("duplicate allowed phase")
        if type(self.revision) is not str or not self.revision.strip():
            raise ValueError("revision is required")
        if type(self.mock_only) is not bool or self.mock_only is not True:
            raise ValueError("workspace policy is virtual-only")
        clearance = _finite(self.clearance_mm, "clearance_mm")
        speed = _finite(self.max_speed, "max_speed")
        if clearance < 0 or speed <= 0:
            raise ValueError("invalid clearance or max speed")
        object.__setattr__(self, "clearance_mm", clearance)
        object.__setattr__(self, "max_speed", speed)


class SegmentEvaluator(Protocol):
    def evaluate(self, start: Pose, segment: MotionSegment,
                 policy: WorkspacePolicy) -> PathDecision: ...


class MockLinearEvaluator:
    """Analytic XYZ segment against clearance-inflated closed AABBs."""
    @staticmethod
    def intersects(start: Pose, end: Pose, box: AABB, clearance: float) -> bool:
        lows = tuple(a - clearance for a in (box.minimum.x, box.minimum.y, box.minimum.z))
        highs = tuple(a + clearance for a in (box.maximum.x, box.maximum.y, box.maximum.z))
        p0, p1 = (start.x, start.y, start.z), (end.x, end.y, end.z)
        deltas = tuple(b - a for a, b in zip(p0, p1))
        if not all(math.isfinite(v) for v in (*lows, *highs, *p0, *p1, *deltas)):
            raise ArithmeticError("non-finite segment input")
        slabs = []
        for a, d, lo, hi in zip(p0, deltas, lows, highs):
            if d == 0:
                if a < lo or a > hi:
                    slabs.append(None)
                else:
                    slabs.append((0.0, 1.0))
                continue
            enter, leave = (lo-a)/d, (hi-a)/d
            if not math.isfinite(enter) or not math.isfinite(leave):
                raise ArithmeticError("non-finite slab quotient")
            if enter > leave:
                enter, leave = leave, enter
            # Widen rounded intersections conservatively: uncertainty may reject a
            # path, but must never turn it into a proven clear path.
            enter = math.nextafter(enter, -math.inf)
            leave = math.nextafter(leave, math.inf)
            if not math.isfinite(enter) or not math.isfinite(leave):
                raise ArithmeticError("uncertain slab boundary")
            slabs.append((enter, leave))
        t0, t1 = 0.0, 1.0
        for slab in slabs:
            if slab is None:
                return False
            enter, leave = slab
            t0, t1 = max(t0, enter), min(t1, leave)
            if t0 > t1:
                return False
        if not math.isfinite(t0) or not math.isfinite(t1):
            raise ArithmeticError("non-finite intersection interval")
        return t1 >= 0 and t0 <= 1

    def evaluate(self, start, segment, policy):
        end = segment.command_pose
        limits = policy.limits
        for name, value, axis in (("x", end.x, limits.x), ("y", end.y, limits.y),
                                  ("z", end.z, limits.z), ("r", end.r, limits.r)):
            if not math.isfinite(value):
                return PathDecision(PathStatus.UNKNOWN, f"non-finite {name}")
            if value < axis.minimum or value > axis.maximum:
                return PathDecision(PathStatus.UNREACHABLE, f"{name} outside range")
        if segment.speed > policy.max_speed or segment.phase not in policy.allowed_phases:
            return PathDecision(PathStatus.UNSAFE, "speed or phase is not allowed")
        try:
            for index, obstacle in enumerate(policy.obstacles):
                if self.intersects(start, end, obstacle, policy.clearance_mm):
                    return PathDecision(PathStatus.UNSAFE, f"segment intersects obstacle {index}")
        except (ArithmeticError, OverflowError, ValueError):
            return PathDecision(PathStatus.UNKNOWN, "segment geometry is indeterminate")
        return PathDecision(PathStatus.ALLOWED)


class WorkspaceChecker:
    def __init__(self, policy: WorkspacePolicy | None, evaluator: SegmentEvaluator | None = None):
        self.policy = policy
        self.evaluator = evaluator or MockLinearEvaluator()

    def check_path(self, path: MotionPath, current_pose: Pose) -> PathDecision:
        if type(self.policy) is not WorkspacePolicy or not self.policy.mock_only:
            return PathDecision(PathStatus.UNKNOWN, "virtual workspace policy unavailable")
        if type(path) is not MotionPath or type(current_pose) is not Pose:
            return PathDecision(PathStatus.UNKNOWN, "invalid path or current pose")
        p = self.policy
        for name, value, axis in (("x", current_pose.x, p.limits.x), ("y", current_pose.y, p.limits.y),
                                  ("z", current_pose.z, p.limits.z), ("r", current_pose.r, p.limits.r)):
            if not math.isfinite(value) or value < axis.minimum or value > axis.maximum:
                return PathDecision(PathStatus.UNKNOWN, f"current pose {name} is unknown or outside range")
        try:
            if any(MockLinearEvaluator.intersects(current_pose, current_pose, o, p.clearance_mm)
                   for o in p.obstacles):
                return PathDecision(PathStatus.UNKNOWN, "current pose is in or on an obstacle")
        except (ArithmeticError, OverflowError, ValueError):
            return PathDecision(PathStatus.UNKNOWN, "current pose obstacle check is indeterminate")
        start = current_pose
        for i, segment in enumerate(path.segments):
            try:
                decision = self.evaluator.evaluate(start, segment, p)
            except Exception:
                return PathDecision(PathStatus.UNKNOWN, f"segment {i}: evaluator failed")
            if type(decision) is not PathDecision or decision.status is not PathStatus.ALLOWED:
                status = decision.status if type(decision) is PathDecision else PathStatus.UNKNOWN
                reason = decision.reason if type(decision) is PathDecision else "invalid evaluator result"
                return PathDecision(status, f"segment {i}: {reason or status.value}")
            start = segment.command_pose
        return PathDecision(PathStatus.ALLOWED)


class SegmentAuthorizationIssuer:
    """Trusted mock upper-layer adapter that binds a fresh decision to one segment."""
    def __init__(self, interlock, checker):
        from system.motion_interlock import MotionInterlock
        if type(interlock) is not MotionInterlock or type(checker) is not WorkspaceChecker:
            raise TypeError("interlock and WorkspaceChecker required")
        interlock.register_workspace_policy(checker.policy)
        self._interlock, self._checker = interlock, checker

    def issue(self, ticket, start, segment, *, valid_until):
        if self._checker.policy.revision != self._interlock.policy_revision:
            return None
        return self._interlock._issue_segment_authorization(
            ticket, start, segment, self._checker, valid_until=valid_until)
