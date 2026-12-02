"""Two-ray closest-point triangulation in platform coordinates.

Inputs are normalized UNDISTORTED rays supplied by the caller. This pure
kernel does not establish physical observation authenticity, uncertainty
bounds, or a motion permit. No camera/AGV access and no default limits.
"""
import math
from .models import (ViewObservation, NormalizedMatch, PairContext,
                     CameraIntrinsics, GeometryLimits, FlowerEstimate,
                     EstimateStatus, exact, vector)
from .transforms import inverse, apply


def _dot(a,b):
    return sum(x*y for x,y in zip(a,b))


def _sub(a,b):
    return tuple(x-y for x,y in zip(a,b))


def _norm(a):
    return math.hypot(*a)


def _unit(a):
    n=_norm(a)
    if not math.isfinite(n) or n<=0:
        raise ValueError("invalid ray")
    return tuple(x/n for x in a)


def _ray(view,uv):
    inv=inverse(view.pose.transform)
    m=inv.matrix
    d=_unit((*uv,1.))
    return apply(inv,(0,0,0)),_unit(tuple(_dot(row[:3],d) for row in m[:3]))


def _pair_check(a,b,match,ctx,k,limits):
    if (a.frame.frame_id,b.frame.frame_id)!=(ctx.frame_a,ctx.frame_b):
        raise ValueError("pair frame mismatch")
    if (match.frame_a,match.frame_b)!=(ctx.frame_a,ctx.frame_b):
        raise ValueError("match frame mismatch")
    if ((a.frame.environment_revision,b.frame.environment_revision)!=(ctx.revision_a,ctx.revision_b)
        or (a.stop_evidence_id,b.stop_evidence_id)!=(ctx.stop_a,ctx.stop_b)):
        raise ValueError("pair continuity mismatch")
    if not a.frame.captured_at < b.frame.captured_at <= ctx.now < ctx.valid_until:
        raise ValueError("invalid observation ordering")
    for view in (a,b):
        if (view.visit_id!=ctx.visit_id or view.pose.platform_id!=ctx.platform_id
                or view.calibration_id!=ctx.calibration_id or view.calibration_id!=k.calibration_id
                or view.frame.camera_id!=k.camera_id or view.frame.resolution!=k.resolution):
            raise ValueError("observation context mismatch")
        if view.pose.reprojection_error_px>limits.max_pose_error_px:
            raise ValueError("platform pose residual")
    if (a.frame.source_epoch!=b.frame.source_epoch or
            a.pose.board_revision!=b.pose.board_revision):
        raise ValueError("source/board revision mismatch")
    da=next((d for d in a.detections if d.detection_id==match.detection_a),None)
    db=next((d for d in b.detections if d.detection_id==match.detection_b),None)
    if da is None or db is None or da.class_name!=db.class_name:
        raise ValueError("invalid correspondence")
    # The undistortion stage is not implemented here. Verify ray-to-raw-pixel
    # relation in a later calibration-aware stage before accepting real inputs.


def reconstruct(a,b,match,context,intrinsics,limits):
    for v,t in ((a,ViewObservation),(b,ViewObservation),(match,NormalizedMatch),
                (context,PairContext),(intrinsics,CameraIntrinsics),(limits,GeometryLimits)):
        exact(v,t)
    views=(match.frame_a,match.frame_b)
    try:
        _pair_check(a,b,match,context,intrinsics,limits)
        ca,da=_ray(a,match.ray_a)
        cb,db=_ray(b,match.ray_b)
        w=_sub(cb,ca)
        baseline=_norm(w)
        if not math.isfinite(baseline) or baseline<limits.min_baseline_mm:
            raise ValueError("insufficient baseline")
        # Solve min || ca + s*da - cb - t*db ||, using unit directions.
        dot=max(-1.,min(1.,_dot(da,db)))
        angle=math.degrees(math.acos(abs(dot)))
        denom=1.-dot*dot
        if angle<limits.min_ray_angle_deg or denom<=1e-14:
            raise ValueError("insufficient parallax")
        wa,wb=_dot(w,da),_dot(w,db)
        s=(wa-dot*wb)/denom
        t=(dot*wa-wb)/denom
        pa=vector(tuple(c+s*d for c,d in zip(ca,da)),3)
        pb=vector(tuple(c+t*d for c,d in zip(cb,db)),3)
        gap=_norm(_sub(pa,pb))
        if not math.isfinite(gap) or gap>limits.max_ray_gap_mm:
            raise ValueError("ray gap too large")
        point=vector(tuple(x/2+y/2 for x,y in zip(pa,pb)),3)
        errors=[]
        for view,uv in ((a,match.ray_a),(b,match.ray_b)):
            x,y,z=apply(view.pose.transform,point)
            if z<limits.min_depth_mm:
                raise ValueError("nonpositive or insufficient depth")
            # Error in undistorted equivalent pixels, not raw distorted pixels.
            e=math.hypot((x/z-uv[0])*intrinsics.fx,(y/z-uv[1])*intrinsics.fy)
            if not math.isfinite(e) or e>limits.max_reprojection_error_px:
                raise ValueError("reprojection error too large")
            errors.append(e)
        return FlowerEstimate(EstimateStatus.ESTIMATED,"",views,point,
                              tuple(errors),gap,angle)
    except (ValueError, OverflowError, ZeroDivisionError) as exc:
        return FlowerEstimate(EstimateStatus.REJECTED,str(exc) or "invalid geometry",views)
