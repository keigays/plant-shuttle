"""Offline calibration candidates. No camera access or motion authorization."""
from dataclasses import dataclass
from pathlib import Path
import hashlib
import io
import math
import numpy as np
from .models import CameraIntrinsics, RigidTransform, exact, finite, positive, text, vector
from .transforms import apply, camera_to_arm


@dataclass(frozen=True)
class IntrinsicCalibration:
    intrinsics: CameraIntrinsics
    distortion: tuple
    rms_px: float
    source_digest: str

    def __post_init__(self):
        exact(self.intrinsics, CameraIntrinsics)
        # OpenCV standard five-coefficient pinhole model used by the old script.
        object.__setattr__(self, "distortion", vector(self.distortion, 5))
        rms = finite(self.rms_px)
        if rms < 0:
            raise ValueError("negative RMS")
        object.__setattr__(self, "rms_px", rms)
        if (type(self.source_digest) is not str or len(self.source_digest) != 64
                or any(c not in "0123456789abcdef" for c in self.source_digest)):
            raise ValueError("invalid source SHA256")


def _numeric(a, shape):
    if a.shape != shape or a.dtype.kind not in "iuf" or not np.isfinite(a).all():
        raise ValueError("invalid numeric array")
    return a


def read_legacy_npz(data):
    """Validated (K, dist(5), (w, h), rms, extras) from legacy NPZ bytes; no limits applied."""
    with np.load(io.BytesIO(data), allow_pickle=False) as z:
        k = _numeric(z["camera_matrix"], (3, 3))
        d = z["dist_coeffs"]
        if d.shape not in ((5,), (1,5), (5,1)):
            raise ValueError("unsupported distortion model")
        d = _numeric(d, d.shape).reshape(5)
        dims = []
        for key in ("image_width", "image_height"):
            v = _numeric(z[key], ())
            if v.dtype.kind not in "iu":
                raise ValueError("integer resolution required")
            dims.append(int(v))
        rms = float(_numeric(z["rms"], ()))
        extras = {}
        if "mean_reprojection_error" in z.files:
            extras["mean_reprojection_error"] = float(_numeric(z["mean_reprojection_error"], ()))
    if (k[0,1] != 0 or k[1,0] != 0 or
            tuple(k[2]) != (0,0,1)):
        raise ValueError("unsupported camera matrix")
    return k, d, tuple(dims), rms, extras


def load_legacy_intrinsics(path, *, camera_id, calibration_id, expected_resolution, max_rms_px):
    """Read explicit NPZ path; supplied identity is a declaration, not proof."""
    limit = positive(max_rms_px)
    data = Path(path).read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    k, d, dims, rms, _ = read_legacy_npz(data)
    if tuple(dims) != tuple(expected_resolution):
        raise ValueError("resolution mismatch")
    if not (0 <= rms <= limit):
        raise ValueError("RMS limit exceeded")
    i = CameraIntrinsics(camera_id, calibration_id, tuple(dims),
                         float(k[0,0]), float(k[1,1]), float(k[0,2]), float(k[1,2]))
    return IntrinsicCalibration(i, tuple(float(v) for v in d), rms, digest)


def normalized_ray(calibration, uv_px, *, max_roundtrip_error_px):
    """Undistort one point with OpenCV; reject inaccurate numerical inversion.

    A roundtrip check is not a guarantee of physical accuracy or unique inversion.
    """
    import cv2
    exact(calibration, IntrinsicCalibration)
    u,v = vector(uv_px, 2)
    i = calibration.intrinsics
    w,h = i.resolution
    if not (0 <= u < w and 0 <= v < h):
        raise ValueError("pixel outside image")
    limit = positive(max_roundtrip_error_px)
    k = np.array(((i.fx,0,i.cx),(0,i.fy,i.cy),(0,0,1)), dtype=np.float64)
    d = np.array(calibration.distortion, dtype=np.float64)
    ray = cv2.undistortPoints(np.array([[[u,v]]], dtype=np.float64), k, d)
    x,y = vector(tuple(float(a) for a in ray.reshape(2)), 2)
    projected,_ = cv2.projectPoints(np.array([[x,y,1.]], dtype=np.float64),
                                     np.zeros(3), np.zeros(3), k, d)
    pu,pv = vector(tuple(float(a) for a in projected.reshape(2)), 2)
    if math.hypot(pu-u,pv-v) > limit:
        raise ValueError("undistortion roundtrip failed")
    return x,y


@dataclass(frozen=True)
class PointPair:
    point_id: str
    source_mm: tuple
    target_mm: tuple

    def __post_init__(self):
        text(self.point_id)
        for n in ("source_mm","target_mm"):
            object.__setattr__(self,n,vector(getattr(self,n),3))


def _pairs(pairs, minimum):
    if type(pairs) is not tuple or len(pairs) < minimum:
        raise ValueError("insufficient point pairs")
    for p in pairs:
        exact(p, PointPair)
    for attr in ("point_id","source_mm","target_mm"):
        if len({getattr(p,attr) for p in pairs}) != len(pairs):
            raise ValueError("duplicate correspondences")
    return pairs


def kabsch(a, b):
    """Proper rigid fit b ~= R a + t (N x 3 each). Shared with frames.fit_rigid.

    Collinear points are rejected; a planar normal-sign flip is corrected, but
    full-rank reflected correspondences are rejected rather than mirrored.
    """
    a,b = np.asarray(a,dtype=np.float64),np.asarray(b,dtype=np.float64)
    if a.ndim != 2 or a.shape != b.shape or a.shape[1] != 3 or len(a) < 3:
        raise ValueError("expected matching N x 3 points, N >= 3")
    if not (np.isfinite(a).all() and np.isfinite(b).all()):
        raise ValueError("non-finite points")
    ac,bc = a-a.mean(0),b-b.mean(0)
    if min(np.linalg.matrix_rank(ac),np.linalg.matrix_rank(bc)) < 2:
        raise ValueError("collinear calibration points")
    u,s,vt = np.linalg.svd(ac.T @ bc)
    r = vt.T @ u.T
    if np.linalg.det(r) < 0:
        # Planar data have an unconstrained normal sign in the SVD;
        # full-rank reflected correspondences are not a proper rigid fit.
        if np.linalg.matrix_rank(ac) == 3 and np.linalg.matrix_rank(bc) == 3:
            raise ValueError("reflected correspondences")
        vt[-1] *= -1
        r = vt.T @ u.T
    return r, b.mean(0)-r@a.mean(0)


def fit_arm_board(pairs, *, calibration_id, max_fit_error_mm):
    """Kabsch fit T_B_M from previously measured points, never moves arm."""
    pairs = _pairs(pairs, 3)
    limit = positive(max_fit_error_mm)
    a,b = (np.array([getattr(p,attr) for p in pairs],dtype=np.float64)
           for attr in ("source_mm","target_mm"))
    r,t = kabsch(a,b)
    m = np.eye(4)
    m[:3,:3],m[:3,3] = r,t
    tf = RigidTransform("M","B",m.tolist(),calibration_id,"measured-point-fit")
    if max(point_errors(tf,pairs)) > limit:
        raise ValueError("fit residual exceeds limit")
    return tf


def point_errors(transform, pairs):
    exact(transform,RigidTransform)
    return tuple(finite(math.dist(apply(transform,p.source_mm),p.target_mm))
                 for p in _pairs(pairs,1))


def verify_independent(transform, fit_pairs, check_pairs, *, max_error_mm):
    """Numerical independent-point check; no approval or physical certification."""
    fit_pairs,check_pairs = _pairs(fit_pairs,3),_pairs(check_pairs,3)
    for attr in ("point_id","source_mm","target_mm"):
        if {getattr(p,attr) for p in fit_pairs} & {getattr(p,attr) for p in check_pairs}:
            raise ValueError("verification points overlap fitting points")
    # Require noncollinear verification samples and more than one source height.
    a = np.array([p.source_mm for p in check_pairs])
    if np.linalg.matrix_rank(a-a.mean(0)) < 2 or len(set(a[:,2])) < 2:
        raise ValueError("insufficient verification coverage")
    errors = point_errors(transform,check_pairs)
    if max(errors) > positive(max_error_mm):
        raise ValueError("independent point error exceeds limit")
    return errors


def external_candidate(arm_from_board, camera_from_board):
    """Compose a previously estimated marker pose; no solvePnP in this stage."""
    return camera_to_arm(arm_from_board,camera_from_board)
