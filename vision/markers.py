"""Planar ArUco pose candidates; ambiguous solutions are rejected."""
from dataclasses import dataclass
import math
import numpy as np
from .models import RigidTransform, PlatformPose, exact, text, vector, positive
from .camera import CapturedFrame
from .calibration import IntrinsicCalibration


@dataclass(frozen=True)
class MarkerDefinition:
    marker_id: int
    corners_mm: tuple

    def __post_init__(self):
        if type(self.marker_id) is not int or self.marker_id<0:
            raise ValueError("invalid marker id")
        if type(self.corners_mm) is not tuple or len(self.corners_mm)!=4:
            raise ValueError("four ordered corners required")
        corners=tuple(vector(p,3) for p in self.corners_mm)
        a=np.array(corners)
        if np.any(a[:,2]!=0) or len(set(corners))!=4:
            raise ValueError("distinct planar corners required")
        edges=np.roll(a,-1,axis=0)-a
        lengths=np.linalg.norm(edges,axis=1)
        if (min(lengths)<=0 or not np.allclose(lengths,lengths[0],rtol=1e-8,atol=0)
                or any(abs(float(np.dot(edges[i],edges[(i+1)%4])))>1e-8*lengths[0]**2 for i in range(4))
                or any(np.cross(edges[i],edges[(i+1)%4])[2]<=0 for i in range(4))):
            raise ValueError("ordered square corners required")
        object.__setattr__(self,"corners_mm",corners)


@dataclass(frozen=True)
class MarkerBoard:
    board_id: str
    revision: str
    role: str
    dictionary_code: int
    markers: tuple

    def __post_init__(self):
        text(self.board_id)
        text(self.revision)
        if self.role not in ("platform","arm_fixed"):
            raise ValueError("invalid board role")
        if type(self.dictionary_code) is not int or self.dictionary_code<0:
            raise ValueError("invalid dictionary")
        if type(self.markers) is not tuple or not self.markers:
            raise ValueError("markers required")
        for m in self.markers:
            exact(m,MarkerDefinition)
        if len({m.marker_id for m in self.markers})!=len(self.markers):
            raise ValueError("duplicate board id")
        points=[p for m in self.markers for p in m.corners_mm]
        if len(set(points))!=len(points):
            raise ValueError("overlapping corner coordinates")


@dataclass(frozen=True)
class PoseLimits:
    min_markers: int
    max_corner_error_px: float
    min_solution_gap_px: float

    def __post_init__(self):
        if type(self.min_markers) is not int or self.min_markers<1:
            raise ValueError("positive marker count required")
        for n in ("max_corner_error_px","min_solution_gap_px"):
            object.__setattr__(self,n,positive(getattr(self,n)))


@dataclass(frozen=True)
class PoseCandidate:
    frame_id: str
    board: MarkerBoard
    transform: RigidTransform
    rms_px: float
    max_error_px: float
    visible_ids: tuple


class MarkerPoseEstimator:
    def __init__(self,board,limits):
        exact(board,MarkerBoard)
        exact(limits,PoseLimits)
        if limits.min_markers>len(board.markers):
            raise ValueError("impossible marker count")
        self.board=board
        self.limits=limits

    def detect(self,frame,calibration):
        import cv2
        exact(frame,CapturedFrame)
        dictionary=cv2.aruco.getPredefinedDictionary(self.board.dictionary_code)
        if any(m.marker_id>=len(dictionary.bytesList) for m in self.board.markers):
            raise ValueError("marker id outside dictionary")
        detector=cv2.aruco.ArucoDetector(dictionary)
        corners,ids,_=detector.detectMarkers(frame.image().copy())
        if ids is None:
            raise ValueError("no marker detected")
        return self.estimate(frame,calibration,
            tuple((int(i),tuple(tuple(float(v) for v in p) for p in c.reshape(4,2)))
                  for i,c in zip(ids.flatten(),corners,strict=True)))

    def estimate(self,frame,calibration,observations):
        import cv2
        exact(frame,CapturedFrame)
        exact(calibration,IntrinsicCalibration)
        i=calibration.intrinsics
        if (frame.stamp.camera_id,frame.stamp.resolution)!=(i.camera_id,i.resolution):
            raise ValueError("camera calibration mismatch")
        known={m.marker_id:m for m in self.board.markers}
        seen=set()
        obj,img=[],[]
        w,h=i.resolution
        for marker_id,corners in observations:
            if type(marker_id) is not int or marker_id in seen or marker_id not in known:
                raise ValueError("unexpected or duplicate marker id")
            seen.add(marker_id)
            if type(corners) is not tuple or len(corners)!=4:
                raise ValueError("four image corners required")
            corners=tuple(vector(p,2) for p in corners)
            if any(not (0<=x<w and 0<=y<h) for x,y in corners) or len(set(corners))!=4:
                raise ValueError("invalid image corners")
            obj.extend(known[marker_id].corners_mm)
            img.extend(corners)
        if len(seen)<self.limits.min_markers:
            raise ValueError("insufficient visible markers")
        obj=np.array(obj,dtype=np.float64)
        img=np.array(img,dtype=np.float64)
        if np.linalg.matrix_rank(img-img.mean(0))<2:
            raise ValueError("degenerate image geometry")
        k=np.array(((i.fx,0,i.cx),(0,i.fy,i.cy),(0,0,1)),dtype=np.float64)
        d=np.array(calibration.distortion,dtype=np.float64)
        count,rs,ts,_=cv2.solvePnPGeneric(obj,img,k,d,flags=cv2.SOLVEPNP_IPPE)
        if count!=2 or len(rs)!=count or len(ts)!=count:
            raise ValueError("planar alternatives not available")
        candidates=[]
        for rv,tv in zip(rs,ts,strict=True):
            if not np.isfinite(rv).all() or not np.isfinite(tv).all():
                raise ValueError("invalid pose alternative")
            r,_=cv2.Rodrigues(rv)
            t=tv.reshape(3)
            if np.any((obj@r.T+t)[:,2]<=0):
                continue
            projected,_=cv2.projectPoints(obj,rv,tv,k,d)
            errors=np.linalg.norm(projected.reshape(-1,2)-img,axis=1)
            if not np.isfinite(errors).all():
                raise ValueError("invalid projection")
            rms=float(np.sqrt(np.mean(errors**2)))
            candidates.append((rms,float(max(errors)),r,t))
        if not candidates:
            raise ValueError("no positive-depth pose")
        candidates.sort(key=lambda x:x[0])
        rms,maximum,r,t=candidates[0]
        if maximum>self.limits.max_corner_error_px:
            raise ValueError("pose residual exceeds limit")
        if len(candidates)>1 and candidates[1][0]-rms<self.limits.min_solution_gap_px:
            raise ValueError("ambiguous planar pose")
        m=np.eye(4)
        m[:3,:3],m[:3,3]=r,t
        transform=RigidTransform("P" if self.board.role=="platform" else "M","C",
                                  m.tolist(),i.calibration_id,"aruco-candidate")
        return PoseCandidate(frame.stamp.frame_id,self.board,transform,rms,maximum,tuple(sorted(seen)))
