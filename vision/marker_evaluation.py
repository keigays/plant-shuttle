"""Diagnostic ArUco observations and local snapshots, not motion permits."""
from dataclasses import asdict
from pathlib import Path
import hashlib
import json
import numpy as np
from .markers import MarkerDefinition, MarkerBoard, MarkerPoseEstimator
from .models import positive

def load_board(path):
    data=json.loads(Path(path).read_text(encoding="utf-8"))
    return MarkerBoard(data["board_id"],data["revision"],data["role"],data["dictionary_code"],
                       tuple(MarkerDefinition(m["marker_id"],tuple(tuple(p) for p in m["corners_mm"]))
                             for m in data["markers"]))

def observe(frame,calibration,estimator,axis_mm):
    import cv2
    axis_mm=positive(axis_mm)
    i=calibration.intrinsics
    if (frame.stamp.camera_id,frame.stamp.resolution)!=(i.camera_id,i.resolution):
        raise ValueError("calibration mismatch")
    dictionary=cv2.aruco.getPredefinedDictionary(estimator.board.dictionary_code)
    if any(m.marker_id>=len(dictionary.bytesList) for m in estimator.board.markers):
        raise ValueError("board ID outside dictionary")
    corners,ids,_=cv2.aruco.ArucoDetector(dictionary).detectMarkers(frame.image().copy())
    obs=() if ids is None else tuple((int(n),tuple(tuple(float(x) for x in p) for p in c.reshape(4,2)))
                                    for n,c in zip(ids.flatten(),corners,strict=True))
    canvas=frame.image().copy()
    if ids is not None:
        cv2.aruco.drawDetectedMarkers(canvas,corners,ids)
    for n,pts in obs:
        for j,(u,v) in enumerate(pts):
            cv2.putText(canvas,str(j),(round(u),round(v)),cv2.FONT_HERSHEY_SIMPLEX,.5,(0,255,255),1)
    pose=None
    try:
        pose=estimator.estimate(frame,calibration,obs)
        status="candidate"
    except ValueError as e:
        status=str(e)
    lines=["DIAGNOSTIC ONLY / CALIBRATION UNVERIFIED",status]
    if pose is not None:
        m=np.array(pose.transform.matrix)
        k=np.array(((i.fx,0,i.cx),(0,i.fy,i.cy),(0,0,1)),dtype=float)
        rv,_=cv2.Rodrigues(m[:3,:3].copy())
        cv2.drawFrameAxes(canvas,k,np.array(calibration.distortion),rv,m[:3,3].copy(),axis_mm)
        lines.append("XYZ mm: "+", ".join(f"{v:.2f}" for v in m[:3,3]))
        lines.append("Rotation vector rad: "+", ".join(f"{v:.3f}" for v in rv.ravel()))
        lines.append(f"RMS px: {pose.rms_px:.3f}")
    for j,line in enumerate(lines):
        cv2.putText(canvas,line,(10,25+25*j),cv2.FONT_HERSHEY_SIMPLEX,.55,(0,0,0),4)
        cv2.putText(canvas,line,(10,25+25*j),cv2.FONT_HERSHEY_SIMPLEX,.55,(255,255,255),1)
    return canvas,obs,pose,status

def save_observation(root,label,frame,calibration,estimator,obs,pose):
    """One new directory per A/B observation; manifest last, no overwrite."""
    import cv2
    root=Path(root)
    if label not in ("A","B") or pose is None:
        raise ValueError("valid pose and A/B required")
    if pose.frame_id!=frame.stamp.frame_id or pose.board!=estimator.board:
        raise ValueError("pose mismatch")
    # Recompute from the same observation before writing.
    checked=estimator.estimate(frame,calibration,obs)
    if checked!=pose:
        raise ValueError("pose not reproducible")
    ok,encoded=cv2.imencode(".png",frame.image())
    if not ok: raise ValueError("encoding failed")
    data=encoded.tobytes()
    out=root/label
    out.mkdir(exist_ok=False)
    with (out/"raw.png").open("xb") as f: f.write(data)
    report={"status":"diagnostic_only","label":label,"image_sha256":hashlib.sha256(data).hexdigest(),
            "frame":asdict(frame.stamp),"provenance":frame.provenance,
            "calibration_sha256":calibration.source_digest,"board":asdict(estimator.board),
            "limits":asdict(estimator.limits),"corners_px":obs,"pose":asdict(pose)}
    with (out/"observation.json").open("x",encoding="utf-8") as f:
        json.dump(report,f,indent=2,allow_nan=False)
    return report
