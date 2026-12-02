"""Offline calibration candidates. No hardware access or activation authority."""
from dataclasses import dataclass
import hashlib
import io
from pathlib import Path
import math
import numpy as np
from .models import CameraIntrinsics, RigidTransform, exact, text, finite, positive, vector
from .transforms import apply, camera_to_arm

@dataclass(frozen=True)
class IntrinsicCandidate:
    intrinsics: CameraIntrinsics
    distortion: tuple
    rms_px: float
    source_sha256: str

    def __post_init__(self):
        exact(self.intrinsics, CameraIntrinsics)
        object.__setattr__(self, "distortion", vector(self.distortion, 5))
        rms = finite(self.rms_px)
        if rms < 0:
            raise ValueError("negative RMS")
        object.__setattr__(self, "rms_px", rms)
        if (type(self.source_sha256) is not str or len(self.source_sha256) != 64
                or any(c not in "0123456789abcdef" for c in self.source_sha256)):
            raise ValueError("invalid source digest")

def _numeric(a, shape):
    if a.shape != shape or a.dtype.kind not in "iuf" or not np.isfinite(a).all():
        raise ValueError("invalid numeric array")
    return a.astype(np.float64)

def load_legacy_npz(path, *, camera_id, calibration_id, expected_resolution):
    """Read legacy 5-coefficient pinhole data; identity is caller-declared."""
    text(camera_id)
    text(calibration_id)
    raw = Path(path).read_bytes()
    with np.load(io.BytesIO(raw), allow_pickle=False) as data:
        k = _numeric(data["camera_matrix"], (3,3))
        d = data["dist_coeffs"]
        if d.shape not in ((5,), (1,5), (5,1)):
            raise ValueError("unsupported distortion model")
        d = _numeric(d,d.shape).reshape(5)
        dims = []
        for name in ("image_width","image_height"):
            a = data[name]
            if a.shape != () or a.dtype.kind not in "iu":
                raise ValueError("invalid image dimensions")
            dims.append(int(a))
        rms = float(_numeric(data["rms"], ()))
    if tuple(dims) != tuple(expected_resolution):
        raise ValueError("resolution mismatch")
    if (k[0,1] != 0 or k[1,0] != 0 or tuple(k[2]) != (0.,0.,1.)):
        raise ValueError("unsupported camera matrix")
    intr = CameraIntrinsics(camera_id,calibration_id,tuple(dims),
                            float(k[0,0]),float(k[1,1]),float(k[0,2]),float(k[1,2]))
    return IntrinsicCandidate(intr,tuple(map(float,d)),rms,hashlib.sha256(raw).hexdigest())

@dataclass(frozen=True)
class FitCandidate:
    transform: RigidTransform
    fit_errors_mm: tuple

    def __post_init__(self):
        exact(self.transform,RigidTransform)
        errors = tuple(finite(x) for x in self.fit_errors_mm)
        if not errors or min(errors)<0:
            raise ValueError("invalid residuals")
        object.__setattr__(self,"fit_errors_mm",errors)

def _points(points):
    if type(points) not in (tuple,list) or len(points)<3:
        raise ValueError("at least three points required")
    a=np.array([vector(p,3) for p in points],dtype=np.float64)
    if len(set(map(tuple,a)))!=len(a):
        raise ValueError("duplicate points")
    return a

def fit_rigid(source_points, target_points, *, from_frame, to_frame, revision,
              max_fit_error_mm):
    """Kabsch candidate from measured point pairs; no device commands."""
    limit=positive(max_fit_error_mm)
    a,b=_points(source_points),_points(target_points)
    if a.shape!=b.shape:
        raise ValueError("point count mismatch")
    ac,bc=a-a.mean(axis=0),b-b.mean(axis=0)
    for p in (ac,bc):
        s=np.linalg.svd(p,compute_uv=False)
        if s[0]<=0 or s[1]<=s[0]*1e-10:
            raise ValueError("collinear points")
    u,s,vt=np.linalg.svd(ac.T@bc)
    r=vt.T@u.T
    if np.linalg.det(r)<0:
        # Full-rank reflection is inconsistent with a proper rigid mapping.
        if s[2]>s[0]*1e-10:
            raise ValueError("reflected point set")
        vt[-1]*=-1
        r=vt.T@u.T
    t=b.mean(axis=0)-r@a.mean(axis=0)
    matrix=tuple(tuple(map(float,r[i]))+(float(t[i]),) for i in range(3))+((0.,0.,0.,1.),)
    transform=RigidTransform(from_frame,to_frame,matrix,revision,"paired-point-fit")
    errors=tuple(math.dist(apply(transform,tuple(map(float,p))),tuple(map(float,q))) for p,q in zip(a,b))
    if any(not math.isfinite(e) or e>limit for e in errors):
        raise ValueError("fit residual exceeds limit")
    return FitCandidate(transform,errors)

def verify_independent(transform, source_points, target_points, *, fit_source_points,
                       max_error_mm):
    """Numerical verification only. Caller is responsible for independent measurements."""
    exact(transform,RigidTransform)
    limit=positive(max_error_mm)
    a,b=_points(source_points),_points(target_points)
    if a.shape!=b.shape:
        raise ValueError("point count mismatch")
    fit=_points(fit_source_points)
    if set(map(tuple,a)) & set(map(tuple,fit)):
        raise ValueError("verification points overlap fit points")
    # Require verification points at different source Z heights.
    if np.ptp(a[:,2])<=0:
        raise ValueError("verification requires different heights")
    errors=tuple(math.dist(apply(transform,tuple(map(float,p))),tuple(map(float,q))) for p,q in zip(a,b))
    if any(not math.isfinite(e) or e>limit for e in errors):
        raise ValueError("independent point error exceeds limit")
    return errors

def external_candidate(arm_from_board, camera_from_board):
    return camera_to_arm(arm_from_board,camera_from_board)
