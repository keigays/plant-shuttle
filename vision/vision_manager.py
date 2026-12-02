"""Offline-only orchestration of observations and numeric coordinate candidates."""
from dataclasses import dataclass
from .models import ViewObservation, PlatformPose, PairContext, exact, text
from .camera import CapturedFrame
from .calibration_store import CalibrationCandidate
from .markers import MarkerPoseEstimator, PoseCandidate
from .association import ViewMatcher, AssociationResult
from .identity import FlowerIdRegistry
from .transforms import camera_to_arm, platform_point_to_arm


@dataclass(frozen=True)
class OfflineObservation:
    frame: CapturedFrame
    view: ViewObservation

    def __post_init__(self):
        exact(self.frame,CapturedFrame)
        exact(self.view,ViewObservation)
        if self.frame.provenance not in ("saved","synthetic") or self.frame.stamp!=self.view.frame:
            raise ValueError("offline observation required")


@dataclass(frozen=True)
class CoordinateCandidate:
    flower_id: int
    point_p_mm: tuple
    point_b_mm: tuple


@dataclass(frozen=True)
class OfflineVisionResult:
    status: str
    candidates: tuple
    association: AssociationResult
    unresolved_identity: tuple
    final_frame_id: str
    environment_revision: str
    calibration_id: str
    platform_id: str
    visit_id: str
    stop_reference: str
    valid_until: float
    # These are offline numerical candidates, never arm commands.


class VisionManager:
    def __init__(self, *, calibration, detector, marker_estimator, matcher, registry):
        exact(calibration,CalibrationCandidate)
        exact(marker_estimator,MarkerPoseEstimator)
        exact(matcher,ViewMatcher)
        exact(registry,FlowerIdRegistry)
        if marker_estimator.board.role!="platform":
            raise ValueError("platform marker board required")
        self.calibration=calibration
        self.detector=detector
        self.marker_estimator=marker_estimator
        self.matcher=matcher
        self.registry=registry
        self._last_time=None
        self._last_frame=None

    def observe(self, frame, *, visit_id, stop_reference):
        exact(frame,CapturedFrame)
        if frame.provenance not in ("saved","synthetic"):
            raise ValueError("live observations not authorized in V-D")
        text(visit_id)
        text(stop_reference)
        k=self.calibration.intrinsic.intrinsics
        if (frame.stamp.camera_id,frame.stamp.resolution)!=(k.camera_id,k.resolution):
            raise ValueError("camera mismatch")
        p=self.marker_estimator.detect(frame,self.calibration.intrinsic)
        exact(p,PoseCandidate)
        if p.frame_id!=frame.stamp.frame_id or p.board!=self.marker_estimator.board:
            raise ValueError("marker result mismatch")
        pose=PlatformPose(p.board.board_id,p.transform,p.frame_id,p.board.revision,
                          p.rms_px,frame.stamp.captured_at)
        detections=self.detector.detect(frame)
        return OfflineObservation(frame,ViewObservation(frame.stamp,pose,detections,
                                  stop_reference,k.calibration_id,visit_id))

    def reconstruct(self, first, second, context):
        exact(first,OfflineObservation)
        exact(second,OfflineObservation)
        exact(context,PairContext)
        a,b=first.view,second.view
        if self._last_time is not None and (b.frame.captured_at<=self._last_time
                                           or b.frame.frame_id==self._last_frame):
            raise ValueError("replayed or out-of-order batch")
        scope=(b.pose.platform_id,b.visit_id,b.calibration_id,b.pose.board_revision)
        if scope!=self.registry.scope:
            raise ValueError("identity scope mismatch")
        if any(v.pose.platform_id!=self.marker_estimator.board.board_id or
               v.pose.board_revision!=self.marker_estimator.board.revision for v in (a,b)):
            raise ValueError("board mismatch")
        association=self.matcher.match(a,b,context,self.calibration.intrinsic)
        points=tuple(e.point_p_mm for _,e in association.matches)
        transform=camera_to_arm(self.calibration.arm_from_board,self.calibration.camera_from_board)
        # Compute all coordinate transforms before changing identity state.
        arm_points=tuple(platform_point_to_arm(p,transform,b.pose) for p in points)
        ids=self.registry.associate(points,scope=scope)
        candidates=tuple(CoordinateCandidate(fid,points[i],arm_points[i]) for i,fid in ids.assigned)
        unresolved=bool(association.unmatched_a or association.unmatched_b or
                        association.ambiguous_a or association.ambiguous_b or ids.unresolved)
        status="PARTIAL" if unresolved else ("OK" if candidates else "EMPTY")
        self._last_time=b.frame.captured_at
        self._last_frame=b.frame.frame_id
        return OfflineVisionResult(status,candidates,association,ids.unresolved,
            b.frame.frame_id,b.frame.environment_revision,b.calibration_id,b.pose.platform_id,
            b.visit_id,b.stop_evidence_id,context.valid_until)
