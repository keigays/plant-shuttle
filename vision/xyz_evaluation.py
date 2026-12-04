"""Read-only A/B diagnostic replay. Never creates an operational observation or permit."""
import hashlib
import json
import math
from pathlib import Path
import cv2
import numpy as np
from .camera import CapturedFrame
from .models import FrameStamp, GeometryLimits, positive, vector, text
from .markers import MarkerBoard, MarkerDefinition, PoseLimits, MarkerPoseEstimator
from .calibration import load_legacy_intrinsics, normalized_ray
from .transforms import apply, inverse

def load_snapshot(root,label,intrinsics):
    if label not in ("A","B"):
        raise ValueError("A/B required")
    folder=Path(root)/label
    report=json.loads((folder/"observation.json").read_text(encoding="utf-8"))
    if report["status"]!="diagnostic_only" or report["label"]!=label:
        raise ValueError("invalid observation manifest")
    raw=(folder/"raw.png").read_bytes()
    digest=hashlib.sha256(raw).hexdigest()
    if digest!=report["image_sha256"]:
        raise ValueError("image digest mismatch")
    stamp=FrameStamp(**report["frame"])
    image=cv2.imdecode(np.frombuffer(raw,np.uint8),cv2.IMREAD_COLOR)
    frame=CapturedFrame.from_array(stamp,image,"saved",stamp.captured_at,stamp.captured_at)
    sha=report["calibration_sha256"]
    # Explicit file is read only; identity remains unverified.
    with np.load(intrinsics,allow_pickle=False) as z:
        rms=float(z["rms"])
    cal=load_legacy_intrinsics(intrinsics,camera_id=stamp.camera_id,
        calibration_id=sha,expected_resolution=stamp.resolution,max_rms_px=max(rms,1e-12))
    if cal.source_digest!=sha:
        raise ValueError("calibration digest mismatch")
    data=report["board"]
    board=MarkerBoard(data["board_id"],data["revision"],data["role"],data["dictionary_code"],
        tuple(MarkerDefinition(m["marker_id"],tuple(tuple(p) for p in m["corners_mm"])) for m in data["markers"]))
    if board.role!="platform":
        raise ValueError("platform board required")
    limits=PoseLimits(**report["limits"])
    estimator=MarkerPoseEstimator(board,limits)
    obs=tuple((n,tuple(tuple(p) for p in pts)) for n,pts in report["corners_px"])
    pose=estimator.estimate(frame,cal,obs)
    # Replay stored corners; do not treat saved pose alone as evidence.
    stored=report["pose"]
    if stored["frame_id"]!=stamp.frame_id or stored["board"]!=data:
        raise ValueError("pose metadata mismatch")
    from .models import RigidTransform
    tf=RigidTransform(**stored["transform"])
    if ((tf.from_frame,tf.to_frame,tf.revision)!=( "P","C",sha)
        or not np.allclose(tf.matrix,pose.transform.matrix,rtol=0,atol=1e-6)):
        raise ValueError("stored pose differs from replay")
    return frame,cal,board,limits,pose,digest

def validate_pair(a,b):
    fa,ca,ba,la,pa,ha=a
    fb,cb,bb,lb,pb,hb=b
    sa,sb=fa.stamp,fb.stamp
    if (ha==hb or sa.frame_id==sb.frame_id or sa.captured_at>=sb.captured_at
        or sa.source_epoch!=sb.source_epoch or sa.camera_id!=sb.camera_id
        or sa.resolution!=sb.resolution or sa.environment_revision!=sb.environment_revision
        or ca!=cb or ba!=bb or la!=lb):
        raise ValueError("incompatible diagnostic pair")
    return pa,pb

def reconstruct_point(cal,pa,pb,uv_a,uv_b,limits,roundtrip):
    """Same closest-ray midpoint geometry as production kernel, without fake stop evidence."""
    rays=[normalized_ray(cal,uv,max_roundtrip_error_px=roundtrip) for uv in (uv_a,uv_b)]
    poses=(pa,pb)
    centers=[]; directions=[]
    for pose,ray in zip(poses,rays,strict=True):
        if pose.rms_px>limits.max_pose_error_px:
            raise ValueError("pose residual")
        inv=inverse(pose.transform)
        centers.append(np.array(apply(inv,(0,0,0))))
        d=np.array(inv.matrix)[:3,:3]@np.array((*ray,1.))
        directions.append(d/np.linalg.norm(d))
    a,b=centers
    u,v=directions
    baseline=float(np.linalg.norm(b-a))
    if baseline<limits.min_baseline_mm:
        raise ValueError("insufficient baseline")
    dot=float(np.clip(u@v,-1,1))
    angle=math.degrees(math.acos(abs(dot)))
    if angle<limits.min_ray_angle_deg or 1-dot*dot<=1e-14:
        raise ValueError("insufficient parallax")
    # Solve closest points on the two rays in platform coordinates.
    s,t=np.linalg.lstsq(np.column_stack((u,-v)),b-a,rcond=None)[0]
    p,q=a+s*u,b+t*v
    gap=float(np.linalg.norm(p-q))
    if gap>limits.max_ray_gap_mm:
        raise ValueError("ray gap too large")
    point=tuple(float(x) for x in (p+q)/2)
    errors=[]
    for pose,ray in zip(poses,rays,strict=True):
        x,y,z=apply(pose.transform,point)
        if z<limits.min_depth_mm:
            raise ValueError("insufficient depth")
        k=cal.intrinsics
        e=math.hypot((x/z-ray[0])*k.fx,(y/z-ray[1])*k.fy)
        if e>limits.max_reprojection_error_px:
            raise ValueError("reprojection error too large")
        errors.append(e)
    return {"point_p_mm":point,"baseline_mm":baseline,"ray_angle_deg":angle,
            "ray_gap_mm":gap,"reprojection_errors_px":errors}

def assess(a,b,measurements,*,limits,roundtrip):
    pa,pb=validate_pair(a,b)
    if measurements["image_a_sha256"]!=a[-1] or measurements["image_b_sha256"]!=b[-1]:
        raise ValueError("measurement image mismatch")
    if measurements["board_id"]!=a[2].board_id or measurements["board_revision"]!=a[2].revision:
        raise ValueError("measurement board mismatch")
    positive(roundtrip)
    rows=[]; seen=set()
    for item in measurements["points"]:
        name=text(item["point_id"])
        if name in seen:
            raise ValueError("duplicate point id")
        seen.add(name)
        truth=vector(item["measured_p_mm"],3)
        uv_a=vector(item["uv_a_px"],2)
        uv_b=vector(item["uv_b_px"],2)
        try:
            result=reconstruct_point(a[1],pa,pb,uv_a,uv_b,limits,roundtrip)
        except ValueError as e:
            rows.append({"point_id":name,"status":"rejected","reason":str(e)})
            continue
        delta=tuple(x-y for x,y in zip(result["point_p_mm"],truth))
        rows.append(dict(result,point_id=name,status="estimated",measured_p_mm=truth,
                         error_xyz_mm=delta,error_3d_mm=math.hypot(*delta)))
    if not rows:
        raise ValueError("at least one measured point required")
    errors=[r["error_3d_mm"] for r in rows if r["status"]=="estimated"]
    return {"status":"diagnostic_only","physical_acceptance":"not_evaluated",
            "measurement_identity":"operator_declared","total":len(rows),"estimated":len(errors),
            "rejected":len(rows)-len(errors),"mean_3d_mm":sum(errors)/len(errors) if errors else None,
            "rmse_3d_mm":math.sqrt(sum(x*x for x in errors)/len(errors)) if errors else None,
            "max_3d_mm":max(errors) if errors else None,"points":rows}
