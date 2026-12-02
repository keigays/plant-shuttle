"""Camera-only diagnostic presentation; never authorizes motion."""
from dataclasses import dataclass
import math
from .models import Detection2D, exact, finite, positive
from .camera import CapturedFrame
from .calibration import IntrinsicCalibration, normalized_ray


@dataclass(frozen=True)
class DisplayRow:
    detection_id: str
    raw_px: tuple
    corrected_px: tuple
    confidence: float


def processing_fps(start, end):
    """Completed processing cycles per second, not camera sensor FPS."""
    start,end=finite(start),finite(end)
    if end<=start:
        raise ValueError("nonpositive processing interval")
    return positive(1/(end-start))


def diagnostic_overlay(frame,detections,calibration,*,fps,roundtrip_limit_px):
    """Return new image with sidebar; no window/device access."""
    import cv2
    import numpy as np
    exact(frame,CapturedFrame)
    exact(calibration,IntrinsicCalibration)
    fps=positive(fps)
    limit=positive(roundtrip_limit_px)
    k=calibration.intrinsics
    if (frame.stamp.camera_id,frame.stamp.resolution)!=(k.camera_id,k.resolution):
        raise ValueError("calibration camera or resolution mismatch")
    if type(detections) is not tuple:
        raise TypeError("immutable detection batch required")
    w,h=frame.stamp.resolution
    image=frame.image().copy()
    rows=[]
    seen=set()
    for d in detections:
        exact(d,Detection2D)
        if d.frame_id!=frame.stamp.frame_id or d.detection_id in seen:
            raise ValueError("detection frame or identity mismatch")
        seen.add(d.detection_id)
        x0,y0,x1,y1=d.bbox_xyxy_px
        u,v=d.center_uv_px
        if not (0<=x0<x1<=w and 0<=y0<y1<=h and 0<=u<w and 0<=v<h):
            raise ValueError("detection outside image")
        x,y=normalized_ray(calibration,(u,v),max_roundtrip_error_px=limit)
        corrected=(finite(k.fx*x+k.cx),finite(k.fy*y+k.cy))
        rows.append(DisplayRow(d.detection_id,(u,v),corrected,d.confidence))
        p=(min(w-1,round(u)),min(h-1,round(v)))
        cv2.rectangle(image,(min(w-1,round(x0)),min(h-1,round(y0))),
                      (min(w-1,round(x1)),min(h-1,round(y1))),(0,220,0),2)
        cv2.drawMarker(image,p,(0,0,255),cv2.MARKER_CROSS,16,2)
        label=f"{d.detection_id}: {d.confidence:.2f}"
        (tw,th),baseline=cv2.getTextSize(label,cv2.FONT_HERSHEY_SIMPLEX,.6,1)
        lx=max(0,min(w-tw-8,round(x0)))
        ly=max(th+5,min(h-baseline-3,round(y0)-3))
        cv2.rectangle(image,(lx,max(0,ly-th-4)),(min(w-1,lx+tw+8),min(h-1,ly+baseline+2)),(20,20,20),-1)
        cv2.putText(image,label,(lx+3,ly),cv2.FONT_HERSHEY_SIMPLEX,.6,(255,255,255),1,cv2.LINE_AA)
    # Separate numeric sidebar from the raw image; corrected coordinates are
    # NOT plotted on distorted pixels. Extend canvas rather than hide rows.
    panel_width=510
    height=max(h,150+len(rows)*53)
    canvas=np.full((height,w+panel_width,3),24,dtype=np.uint8)
    canvas[:h,:w]=image
    def line(s,y,color=(240,240,240),scale=.58):
        cv2.putText(canvas,s,(w+16,y),cv2.FONT_HERSHEY_SIMPLEX,scale,color,1,cv2.LINE_AA)
    line("OBSERVATION ONLY - NO MOTION",28,(80,200,255),.62)
    line(f"Processing FPS: {fps:.1f}  Count: {len(rows)}",57)
    line("Calibration identity UNVERIFIED",83,(80,200,255))
    line("Raw / corrected pixel coordinates",109)
    for j,row in enumerate(rows):
        y=143+j*53
        u,v=row.raw_px
        cu,cv=row.corrected_px
        line(f"det {row.detection_id}  conf {row.confidence:.3f}",y)
        line(f"raw ({u:.1f}, {v:.1f})  corr ({cu:.1f}, {cv:.1f})",y+23,(180,220,240),.5)
    return canvas,tuple(rows)


def observe_loop(source,detector,calibration,*,clock,show,wait_key,is_visible,
                 timeout_s,roundtrip_limit_px,environment_revision):
    """Injected UI and clock. Caller owns source open/close and window cleanup.

    FPS measures capture + inference + prior-cycle display overhead after the
    first iteration. A synchronous camera/inference call may still block.
    """
    timeout=positive(timeout_s)
    limit=positive(roundtrip_limit_px)
    prior=None
    count=0
    while True:
        start=finite(clock())
        frame=source.capture(environment_revision=environment_revision,deadline=start+timeout)
        detections=detector.detect(frame)
        end=finite(clock())
        if end>=start+timeout:
            raise TimeoutError("diagnostic processing deadline exceeded")
        fps=processing_fps(start if prior is None else prior,end)
        canvas,_=diagnostic_overlay(frame,detections,calibration,fps=fps,roundtrip_limit_px=limit)
        if finite(clock())>=start+timeout:
            raise TimeoutError("diagnostic overlay deadline exceeded")
        show(canvas)
        count+=1
        prior=start
        key=wait_key()
        if key in (27,ord("q"),ord("Q")) or not is_visible():
            return count
