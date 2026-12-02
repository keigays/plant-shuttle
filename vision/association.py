"""Conservative one-to-one association of undistorted two-view observations."""
from dataclasses import dataclass
from .models import (ViewObservation, PairContext, GeometryLimits, NormalizedMatch,
                     EstimateStatus, exact, positive)
from .calibration import IntrinsicCalibration, normalized_ray
from .triangulation import reconstruct


@dataclass(frozen=True)
class AssociationResult:
    matches: tuple  # (NormalizedMatch, FlowerEstimate)
    unmatched_a: tuple
    unmatched_b: tuple
    ambiguous_a: tuple
    ambiguous_b: tuple


class ViewMatcher:
    def __init__(self, limits, *, max_roundtrip_error_px):
        exact(limits, GeometryLimits)
        self.limits = limits
        self.roundtrip = positive(max_roundtrip_error_px)

    def match(self, a, b, context, calibration):
        exact(a, ViewObservation)
        exact(b, ViewObservation)
        exact(context, PairContext)
        exact(calibration, IntrinsicCalibration)
        k = calibration.intrinsics
        # Validate even when no detections exist.
        if ((a.frame.frame_id,b.frame.frame_id)!=(context.frame_a,context.frame_b)
                or (a.frame.environment_revision,b.frame.environment_revision)!=(context.revision_a,context.revision_b)
                or (a.stop_evidence_id,b.stop_evidence_id)!=(context.stop_a,context.stop_b)
                or not a.frame.captured_at < b.frame.captured_at <= context.now < context.valid_until
                or a.frame.source_epoch!=b.frame.source_epoch
                or a.pose.board_revision!=b.pose.board_revision):
            raise ValueError("pair context mismatch")
        for view in (a,b):
            if (view.visit_id!=context.visit_id or view.pose.platform_id!=context.platform_id
                    or view.calibration_id!=context.calibration_id
                    or view.calibration_id!=k.calibration_id
                    or view.frame.camera_id!=k.camera_id or view.frame.resolution!=k.resolution
                    or view.pose.reprojection_error_px>self.limits.max_pose_error_px):
                raise ValueError("observation context mismatch")
        rays = {}
        for view in (a,b):
            for d in view.detections:
                rays[(view.frame.frame_id,d.detection_id)] = normalized_ray(
                    calibration,d.center_uv_px,max_roundtrip_error_px=self.roundtrip)
        edges_a={d.detection_id:[] for d in a.detections}
        edges_b={d.detection_id:[] for d in b.detections}
        candidates={}
        for da in a.detections:
            for db in b.detections:
                if da.class_name!=db.class_name:
                    continue
                ia,ib=da.detection_id,db.detection_id
                m=NormalizedMatch(a.frame.frame_id,ia,rays[(a.frame.frame_id,ia)],
                                  b.frame.frame_id,ib,rays[(b.frame.frame_id,ib)])
                e=reconstruct(a,b,m,context,k,self.limits)
                if e.status is EstimateStatus.ESTIMATED:
                    edges_a[ia].append(ib)
                    edges_b[ib].append(ia)
                    candidates[(ia,ib)]=(m,e)
        # No arbitrary tie-breaking or greedy assignment. Accept only mutually
        # unique feasible edges; ambiguous components remain unresolved.
        matches=[]
        used_a,used_b=set(),set()
        for ia,ibs in edges_a.items():
            if len(ibs)==1 and len(edges_b[ibs[0]])==1:
                ib=ibs[0]
                matches.append(candidates[(ia,ib)])
                used_a.add(ia)
                used_b.add(ib)
        return AssociationResult(tuple(matches),
            tuple(i for i,e in edges_a.items() if not e),
            tuple(i for i,e in edges_b.items() if not e),
            tuple(i for i,e in edges_a.items() if e and i not in used_a),
            tuple(i for i,e in edges_b.items() if e and i not in used_b))
