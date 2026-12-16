"""Diagnostic overlay; coordinates are projected with the active calibration."""
import math
import numpy as np
from .aruco_monitor_view import COLORS


def pick_group(report, uv):
    """Select a unique detected marker polygon, not an arbitrary 3-D pixel."""
    import cv2
    hits=set()
    for name,row in report["groups"].items():
        if row.get("status")=="ID重複":
            continue
        for marker in row["markers"]:
            polygon=np.asarray(marker["corners_uv_px"],np.float32)
            if cv2.pointPolygonTest(polygon,tuple(map(float,uv)),False)>=0:
                hits.add(name)
    return next(iter(hits)) if len(hits)==1 else None


def display_to_image(x,y,display_size,panel_size,image_preview_size,image_size):
    """Map actual displayed pixels to original image; reject side/bottom panels."""
    dw,dh=display_size
    pw,ph=panel_size
    vw,vh=image_preview_size
    iw,ih=image_size
    if min(dw,dh,pw,ph,vw,vh,iw,ih)<=0 or not (0<=x<dw and 0<=y<dh):
        return None
    px,py=x*pw/dw,y*ph/dh
    if not (0<=px<vw and 0<=py<vh):
        return None
    return px*iw/vw,py*ih/vh


def pick_display_group(report,x,y,display_size,panel_size,preview_size,image_size,regions):
    """Clickable rendered ID labels plus marker polygons; reject ambiguous hits."""
    uv=display_to_image(x,y,display_size,panel_size,preview_size,image_size)
    if uv is None:
        return None
    px=x*panel_size[0]/display_size[0]
    py=y*panel_size[1]/display_size[1]
    labels={name for name,(x0,y0,x1,y1) in regions if x0<=px<=x1 and y0<=py<=y1}
    if labels:
        return next(iter(labels)) if len(labels)==1 else None
    return pick_group(report,uv)


def project(points,calibration):
    import cv2
    i=calibration.intrinsics
    a=np.asarray(points,dtype=float).reshape(-1,3)
    if not np.isfinite(a).all() or np.any(a[:,2]<=0):
        return None
    k=np.array([[i.fx,0,i.cx],[0,i.fy,i.cy],[0,0,1]],float)
    uv,_=cv2.projectPoints(a,np.zeros(3),np.zeros(3),k,
                           np.asarray(calibration.distortion,float))
    uv=uv.reshape(-1,2)
    if not np.isfinite(uv).all() or np.any(np.abs(uv)>1e7):
        return None
    return uv


def valid_poses(report):
    return {name:np.asarray(row["T_cam_board"],float)
            for name,row in report["groups"].items()
            if row.get("status")=="診断用推定" and "T_cam_board" in row}


def draw_overlay(image, report, calibration, *, target=None, axes=True,
                 distances=True, angles=True, axis_mm=50., labels=True):
    """Draw on a copy. Axis length is a display choice, not marker size."""
    import cv2
    out=image.copy()
    if calibration is None or not report.get("metric_enabled",False):
        return out
    if tuple(calibration.intrinsics.resolution)!=(image.shape[1],image.shape[0]):
        return out
    if not math.isfinite(axis_mm) or axis_mm<=0:
        raise ValueError("axis length must be positive")
    poses=valid_poses(report)
    base=report.get("base")
    def line(a,b,color,label=None):
        uv=project([a,b],calibration)
        if uv is None:
            return
        p,q=[tuple(int(round(v)) for v in point) for point in uv]
        rgb=tuple(int(COLORS[color][i:i+2],16) for i in (1,3,5))
        bgr=rgb[::-1]
        ok,p,q=cv2.clipLine((0,0,out.shape[1],out.shape[0]),p,q)
        if ok:
            cv2.line(out,p,q,bgr,3,cv2.LINE_AA)
            if label and (labels or color in ('x','y','z')):
                scale=max(0.65,out.shape[1]/1100)
                cv2.putText(out,label,q,cv2.FONT_HERSHEY_SIMPLEX,scale,(30,30,30),4,cv2.LINE_AA)
                cv2.putText(out,label,q,cv2.FONT_HERSHEY_SIMPLEX,scale,bgr,2,cv2.LINE_AA)
    if axes:
        for name,t in poses.items():
            o=t[:3,3]
            for j,key in enumerate(("x","y","z")):
                line(o,o+t[:3,j]*axis_mm,key,key.upper())
    if base not in poses:
        return out
    a=poses[base]
    for name,m in report["relative"].items():
        if name not in poses or (target is not None and name!=target):
            continue
        o=a[:3,3]
        t=poses[name]
        if distances:
            line(o,t[:3,3],"distance",f"3D {m['distance_mm']:.1f} mm")
        if angles:
            direction=m["direction_rad"]
            if direction is not None:
                v=a[:3,:3]@np.array([math.cos(direction),math.sin(direction),0.])
                line(o,o+axis_mm*v,"direction",f"dir {math.degrees(direction):.1f} deg")
            yaw=m["yaw_rad"]
            if yaw is not None:
                v=a[:3,:3]@np.array([math.cos(yaw),math.sin(yaw),0.])
                line(t[:3,3],t[:3,3]+axis_mm*v,"yaw",f"yaw {math.degrees(yaw):.1f} deg")
    return out
