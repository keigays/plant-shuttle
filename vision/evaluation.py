"""Read-only offline inspection helpers. No hardware or training."""
import hashlib
import io
from pathlib import Path
import numpy as np
from .models import FrameStamp, Detection2D, exact
from .camera import CapturedFrame
from .calibration import load_legacy_intrinsics


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def read_image(path):
    import cv2
    path = Path(path)
    data = path.read_bytes()
    image = cv2.imdecode(np.frombuffer(data, dtype=np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError("image decode failed")
    h, w = image.shape[:2]
    sha = hashlib.sha256(data).hexdigest()
    stamp = FrameStamp("offline", "saved", sha, 0, (w,h), "offline")
    return CapturedFrame.from_array(stamp,image,"saved",0,0)


def render_detections(frame, detections):
    import cv2
    exact(frame,CapturedFrame)
    if frame.provenance not in ("saved","synthetic"):
        raise ValueError("offline images only")
    canvas = frame.image().copy()
    w,h = frame.stamp.resolution
    seen = set()
    for d in detections:
        exact(d,Detection2D)
        if d.frame_id != frame.stamp.frame_id or d.detection_id in seen:
            raise ValueError("detection provenance mismatch")
        seen.add(d.detection_id)
        x0,y0,x1,y1=d.bbox_xyxy_px
        u,v=d.center_uv_px
        if not (0<=x0<x1<=w and 0<=y0<y1<=h and 0<=u<w and 0<=v<h):
            raise ValueError("detection outside image")
        p=(min(w-1,round(u)),min(h-1,round(v)))
        cv2.rectangle(canvas,(round(x0),round(y0)),(min(w-1,round(x1)),min(h-1,round(y1))),(0,255,0),2)
        cv2.drawMarker(canvas,p,(0,0,255),cv2.MARKER_CROSS,12,2)
        label=f"det {d.detection_id} {d.confidence:.3f} ({u:.1f},{v:.1f})"
        cv2.putText(canvas,label,(max(0,round(x0)),min(h-1,max(12,round(y0)-5))),
                    cv2.FONT_HERSHEY_SIMPLEX,.45,(0,0,0),3,cv2.LINE_AA)
        cv2.putText(canvas,label,(max(0,round(x0)),min(h-1,max(12,round(y0)-5))),
                    cv2.FONT_HERSHEY_SIMPLEX,.45,(255,255,255),1,cv2.LINE_AA)
    return canvas


def inspect_intrinsics(path):
    """Validate structural format against its own metadata, not physical criteria."""
    data=Path(path).read_bytes()
    sha=hashlib.sha256(data).hexdigest()
    with np.load(io.BytesIO(data),allow_pickle=False) as z:
        keys=sorted(z.files)
        dims=[]
        for key in ("image_width","image_height"):
            a=z[key]
            if a.shape!=() or a.dtype.kind not in "iu" or int(a)<=0:
                raise ValueError("invalid image dimensions")
            dims.append(int(a))
        a=z["rms"]
        if a.shape!=() or a.dtype.kind not in "iuf" or not np.isfinite(a) or float(a)<0:
            raise ValueError("invalid RMS")
        rms=float(a)
    # Use the existing structural validator; this bound is derived from
    # the file itself and explicitly NOT an acceptance threshold.
    result=load_legacy_intrinsics(path,camera_id="unverified-camera",
        calibration_id=sha,expected_resolution=tuple(dims),max_rms_px=max(rms,1e-12))
    if result.source_digest!=sha:
        raise ValueError("file changed during inspection")
    i=result.intrinsics
    return {"status":"structure_valid_only","sha256":sha,"keys":keys,
            "resolution":list(i.resolution),"camera_matrix":[[i.fx,0,i.cx],[0,i.fy,i.cy],[0,0,1]],
            "distortion":list(result.distortion),"rms_px":result.rms_px,
            "physical_acceptance":"not_evaluated","device_identity":"unverified"}
