"""Immutable geometry contracts; no camera, model or actuator access."""
from dataclasses import dataclass
from enum import Enum
import math


def finite(value):
    if type(value) not in (float, int):
        raise TypeError("expected real number")
    try:
        value = float(value)
    except OverflowError as exc:
        raise ValueError("nonfinite number") from exc
    if not math.isfinite(value):
        raise ValueError("nonfinite number")
    return value


def text(value):
    if type(value) is not str or not value.strip():
        raise ValueError("nonempty identifier required")
    return value


def vector(value, n):
    if type(value) not in (tuple, list) or len(value) != n:
        raise ValueError("incorrect vector shape")
    return tuple(finite(x) for x in value)


def positive(value):
    value = finite(value)
    if value <= 0:
        raise ValueError("positive value required")
    return value


def exact(value, cls):
    if type(value) is not cls:
        raise TypeError("expected " + cls.__name__)


@dataclass(frozen=True)
class FrameStamp:
    camera_id: str
    source_epoch: str
    frame_id: str
    captured_at: float
    resolution: tuple
    environment_revision: str

    def __post_init__(self):
        for name in ("camera_id", "source_epoch", "frame_id", "environment_revision"):
            text(getattr(self, name))
        object.__setattr__(self, "captured_at", finite(self.captured_at))
        if (type(self.resolution) not in (tuple, list) or len(self.resolution) != 2
                or any(type(x) is not int or x <= 0 for x in self.resolution)):
            raise ValueError("invalid resolution")
        object.__setattr__(self, "resolution", tuple(self.resolution))


@dataclass(frozen=True)
class Detection2D:
    frame_id: str
    detection_id: str
    class_name: str
    bbox_xyxy_px: tuple
    center_uv_px: tuple
    confidence: float
    center_method: str

    def __post_init__(self):
        for name in ("frame_id", "detection_id", "class_name", "center_method"):
            text(getattr(self, name))
        box = vector(self.bbox_xyxy_px, 4)
        uv = vector(self.center_uv_px, 2)
        c = finite(self.confidence)
        x0, y0, x1, y1 = box
        if not (0 <= x0 < x1 and 0 <= y0 < y1 and
                x0 <= uv[0] <= x1 and y0 <= uv[1] <= y1 and 0 <= c <= 1):
            raise ValueError("invalid detection")
        if self.center_method == "bbox_center" and (
            uv != (x0 / 2 + x1 / 2, y0 / 2 + y1 / 2)
        ):
            raise ValueError("inconsistent bbox center")
        object.__setattr__(self, "bbox_xyxy_px", box)
        object.__setattr__(self, "center_uv_px", uv)
        object.__setattr__(self, "confidence", c)


@dataclass(frozen=True)
class RigidTransform:
    """T_to_from; points in mm, immutable 4x4 homogeneous matrix."""
    from_frame: str
    to_frame: str
    matrix: tuple
    revision: str
    source: str
    units: str = "mm"

    def __post_init__(self):
        for name in ("from_frame", "to_frame", "revision", "source"):
            text(getattr(self, name))
        if self.units != "mm":
            raise ValueError("only mm supported")
        if type(self.matrix) not in (list, tuple) or len(self.matrix) != 4:
            raise ValueError("expected 4x4 matrix")
        m = tuple(vector(row, 4) for row in self.matrix)
        if m[3] != (0., 0., 0., 1.):
            raise ValueError("invalid homogeneous row")
        # Numerical rotation tolerance, not a physical calibration threshold.
        for i in range(3):
            for j in range(3):
                dot = sum(m[k][i] * m[k][j] for k in range(3))
                if not math.isclose(dot, float(i == j), abs_tol=1e-9, rel_tol=0):
                    raise ValueError("rotation not orthonormal")
        a,b,c = (row[:3] for row in m[:3])
        det = (a[0]*(b[1]*c[2]-b[2]*c[1])
               -a[1]*(b[0]*c[2]-b[2]*c[0])
               +a[2]*(b[0]*c[1]-b[1]*c[0]))
        if not math.isclose(det, 1., abs_tol=1e-9, rel_tol=0):
            raise ValueError("rotation not proper")
        object.__setattr__(self, "matrix", m)


@dataclass(frozen=True)
class PlatformPose:
    platform_id: str
    transform: RigidTransform
    frame_id: str
    board_revision: str
    reprojection_error_px: float
    observed_at: float

    def __post_init__(self):
        for name in ("platform_id", "frame_id", "board_revision"):
            text(getattr(self, name))
        exact(self.transform, RigidTransform)
        if (self.transform.from_frame, self.transform.to_frame) != ("P", "C"):
            raise ValueError("expected T_C_P")
        error = finite(self.reprojection_error_px)
        if error < 0:
            raise ValueError("negative reprojection error")
        object.__setattr__(self, "reprojection_error_px", error)
        object.__setattr__(self, "observed_at", finite(self.observed_at))


@dataclass(frozen=True)
class ViewObservation:
    frame: FrameStamp
    pose: PlatformPose
    detections: tuple
    stop_evidence_id: str
    calibration_id: str
    visit_id: str

    def __post_init__(self):
        exact(self.frame, FrameStamp)
        exact(self.pose, PlatformPose)
        for name in ("stop_evidence_id", "calibration_id", "visit_id"):
            text(getattr(self, name))
        if (self.pose.frame_id != self.frame.frame_id or
                self.pose.observed_at != self.frame.captured_at or
                self.pose.transform.revision != self.calibration_id):
            raise ValueError("pose does not belong to frame/calibration")
        if type(self.detections) is not tuple:
            raise TypeError("detections must be immutable tuple")
        ids = set()
        w,h = self.frame.resolution
        for d in self.detections:
            exact(d, Detection2D)
            if (d.frame_id != self.frame.frame_id or d.detection_id in ids or
                    d.bbox_xyxy_px[2] > w or d.bbox_xyxy_px[3] > h or
                    not (0 <= d.center_uv_px[0] < w and 0 <= d.center_uv_px[1] < h)):
                raise ValueError("inconsistent detection")
            ids.add(d.detection_id)


@dataclass(frozen=True)
class CameraIntrinsics:
    camera_id: str
    calibration_id: str
    resolution: tuple
    fx: float
    fy: float
    cx: float
    cy: float

    def __post_init__(self):
        text(self.camera_id)
        text(self.calibration_id)
        if (type(self.resolution) not in (tuple,list) or len(self.resolution)!=2
                or any(type(x) is not int or x <= 0 for x in self.resolution)):
            raise ValueError("invalid resolution")
        object.__setattr__(self,"resolution",tuple(self.resolution))
        for name in ("fx","fy"):
            object.__setattr__(self,name,positive(getattr(self,name)))
        for name in ("cx","cy"):
            object.__setattr__(self,name,finite(getattr(self,name)))


@dataclass(frozen=True)
class NormalizedMatch:
    """Explicit correspondence, already undistorted. No automatic ID matching."""
    frame_a: str
    detection_a: str
    ray_a: tuple
    frame_b: str
    detection_b: str
    ray_b: tuple

    def __post_init__(self):
        for name in ("frame_a","detection_a","frame_b","detection_b"):
            text(getattr(self,name))
        if self.frame_a == self.frame_b:
            raise ValueError("same frame")
        for name in ("ray_a","ray_b"):
            object.__setattr__(self,name,vector(getattr(self,name),2))


@dataclass(frozen=True)
class GeometryLimits:
    """Explicit caller-supplied experimental limits. No real-world defaults."""
    min_baseline_mm: float
    min_ray_angle_deg: float
    min_depth_mm: float
    max_reprojection_error_px: float
    max_pose_error_px: float
    max_ray_gap_mm: float

    def __post_init__(self):
        for name in self.__dataclass_fields__:
            object.__setattr__(self,name,positive(getattr(self,name)))
        if self.min_ray_angle_deg >= 90:
            raise ValueError("ray angle limit must be below 90 degrees")


@dataclass(frozen=True)
class PairContext:
    """Synthetic continuity declaration; not an authenticated interlock proof."""
    visit_id: str
    platform_id: str
    calibration_id: str
    frame_a: str
    frame_b: str
    revision_a: str
    revision_b: str
    stop_a: str
    stop_b: str
    movement_id: str
    now: float
    valid_until: float

    def __post_init__(self):
        for name in ("visit_id","platform_id","calibration_id","frame_a","frame_b",
                     "revision_a","revision_b","stop_a","stop_b","movement_id"):
            text(getattr(self,name))
        if (self.frame_a == self.frame_b or self.stop_a == self.stop_b
                or self.revision_a == self.revision_b):
            raise ValueError("distinct observations required")
        for name in ("now","valid_until"):
            object.__setattr__(self,name,finite(getattr(self,name)))
        if self.now >= self.valid_until:
            raise ValueError("expired pair")


class EstimateStatus(Enum):
    ESTIMATED = "estimated"
    REJECTED = "rejected"


@dataclass(frozen=True)
class FlowerEstimate:
    status: EstimateStatus
    reason: str
    source_views: tuple
    point_p_mm: tuple | None = None
    reprojection_errors_px: tuple | None = None
    ray_gap_mm: float | None = None
    ray_angle_deg: float | None = None

    def __post_init__(self):
        exact(self.status, EstimateStatus)
        if (type(self.source_views) is not tuple or len(self.source_views) != 2
                or self.source_views[0] == self.source_views[1]):
            raise ValueError("two distinct views required")
        for v in self.source_views:
            text(v)
        if self.status is EstimateStatus.REJECTED:
            text(self.reason)
            if any(x is not None for x in (self.point_p_mm,self.reprojection_errors_px,
                                          self.ray_gap_mm,self.ray_angle_deg)):
                raise ValueError("rejected estimate cannot expose target")
        else:
            if self.reason != "":
                raise ValueError("unexpected success reason")
            object.__setattr__(self,"point_p_mm",vector(self.point_p_mm,3))
            errors=vector(self.reprojection_errors_px,2)
            gap=finite(self.ray_gap_mm)
            angle=positive(self.ray_angle_deg)
            if min(errors)<0 or gap<0 or angle>180:
                raise ValueError("invalid geometry diagnostics")
            object.__setattr__(self,"reprojection_errors_px",errors)
            object.__setattr__(self,"ray_gap_mm",gap)
            object.__setattr__(self,"ray_angle_deg",angle)
