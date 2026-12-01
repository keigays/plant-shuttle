"""Single-flower pollination using the T06 mock controller."""
from dataclasses import dataclass
from math import cos, isfinite, radians, sin, tau

from arm.arm_controller import ArmController, PathExecution
from arm.models import (FlowerTarget, MotionPath, MotionPhase, MotionSegment,
                        MotionStatus, PathStatus, PollinationMotionOutcome,
                        Pose, Vector3)
from system.motion_interlock import MotionOwner, OperationKind, PermitTicket


@dataclass(frozen=True)
class MockPollinationPolicy:
    offset: Vector3
    calibrated: bool
    device_compensation: bool
    rotation_deg: float
    start_angle_deg: float
    outer_radius: float
    inner_radius: float
    contact_z_offset: float
    approach_clearance: float
    transfer_z: float
    turns: float
    divisions: int
    travel_speed: float
    contact_speed: float

    def __post_init__(self):
        if type(self.offset) is not Vector3 or self.calibrated is not True or self.device_compensation is not False:
            raise ValueError("calibrated arm-frame offset and software-only compensation required")
        numbers = (self.rotation_deg, self.start_angle_deg, self.outer_radius,
                   self.inner_radius, self.contact_z_offset, self.approach_clearance,
                   self.transfer_z, self.turns, self.travel_speed, self.contact_speed)
        if any(type(value) not in (int, float) or not isfinite(value) for value in numbers):
            raise ValueError("finite numeric parameters required")
        if not 0 < self.inner_radius < self.outer_radius or min(
                self.approach_clearance, self.turns, self.travel_speed, self.contact_speed) <= 0:
            raise ValueError("invalid radius, clearance, turns or speed")
        if type(self.divisions) is not int or not 1 <= self.divisions <= 4096 or self.turns > self.divisions / 3:
            raise ValueError("invalid mock interpolation budget")


@dataclass(frozen=True)
class PollinationExecution:
    outcome: PollinationMotionOutcome
    path_result: PathExecution


class PollinationPreparationError(ValueError):
    """No movement for the current flower has been submitted."""


class FlowerGeometryRejected(PollinationPreparationError):
    """Flower-specific pre-movement refusal, safe to skip only after proof."""


class Pollination:
    def __init__(self, controller: ArmController, policy: MockPollinationPolicy):
        if type(controller) is not ArmController or type(policy) is not MockPollinationPolicy:
            raise TypeError("T06 mock controller and validated policy required")
        self.controller = controller
        self.policy = policy

    def generate_path(self, target: FlowerTarget, current_pose: Pose) -> MotionPath:
        if type(target) is not FlowerTarget or type(current_pose) is not Pose:
            raise TypeError("flower target and command pose required")
        p = self.policy
        flower = target.position
        d = p.offset
        z = flower.z + p.contact_z_offset
        above = z + p.approach_clearance
        orientation_target = Pose(current_pose.x, current_pose.y, current_pose.z, p.rotation_deg)
        if self.controller.communication.pose_matches(orientation_target, current_pose) is not True:
            raise ValueError("fixed orientation unavailable")
        if p.transfer_z < current_pose.z + d.z:
            raise ValueError("current pose above transfer clearance")
        if p.transfer_z < above:
            raise FlowerGeometryRejected("flower above transfer clearance")
        angle = radians(p.start_angle_deg)
        segments = []

        def append(x, y, height, phase, speed):
            pose = Pose(x - d.x, y - d.y, height - d.z, p.rotation_deg)
            segments.append(MotionSegment(pose, speed, phase))

        x = flower.x + p.outer_radius * cos(angle)
        y = flower.y + p.outer_radius * sin(angle)
        append(current_pose.x + d.x, current_pose.y + d.y, p.transfer_z, MotionPhase.TRANSFER, p.travel_speed)
        append(x, y, p.transfer_z, MotionPhase.TRANSFER, p.travel_speed)
        append(x, y, above, MotionPhase.APPROACH, p.travel_speed)
        append(x, y, z, MotionPhase.POLLEN_CONTACT, p.contact_speed)
        for index in range(p.divisions + 1):
            # Reduce whole turns before trig so integer turns close exactly.
            theta = angle + tau * ((p.turns * index / p.divisions) % 1)
            x = flower.x + p.inner_radius * cos(theta)
            y = flower.y + p.inner_radius * sin(theta)
            append(x, y, z, MotionPhase.STROKE, p.contact_speed)
        append(x, y, above, MotionPhase.RETREAT, p.travel_speed)
        return MotionPath(tuple(segments))

    def execute(self, target: FlowerTarget, *, ticket: PermitTicket) -> PollinationExecution:
        if (type(ticket) is not PermitTicket or ticket.owner is not MotionOwner.ARM or
                ticket.kind is not OperationKind.POLLINATION or
                ticket != self.controller.interlock.current_ticket()):
            raise PollinationPreparationError("current pollination ticket required")
        try:
            start = self.controller.get_pose(ticket=ticket)
            path = self.generate_path(target, start)
        except FlowerGeometryRejected as exc:
            if not self.controller.check_skip_safe(start, ticket=ticket):
                raise PollinationPreparationError("safe continuation not established") from exc
            raise
        except Exception as exc:
            raise PollinationPreparationError(str(exc) or "pollination preparation failed") from exc
        result = self.controller.execute_path(path, ticket=ticket)
        contact = any(segment.phase in (MotionPhase.POLLEN_CONTACT, MotionPhase.STROKE)
                      and step.acceptance_may_have_occurred
                      for segment, step in zip(path.segments, result.results))
        decision = result.results[-1].decision if result.results else result.preflight
        if (not result.completed and decision.status in (PathStatus.UNREACHABLE, PathStatus.UNSAFE)
                and not any(step.acceptance_may_have_occurred for step in result.results)
                and not self.controller.check_skip_safe(start, ticket=ticket)):
            raise PollinationPreparationError("safe continuation not established")
        if result.completed:
            status = MotionStatus.COMPLETED
        elif contact or result.preflight.status is PathStatus.UNKNOWN or (
                result.results and result.results[-1].outcome.status is MotionStatus.UNKNOWN):
            status = MotionStatus.UNKNOWN
        else:
            status = MotionStatus.FAILED
        return PollinationExecution(PollinationMotionOutcome(
            status, contact, result.completed, result.reason), result)
