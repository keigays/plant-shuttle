"""Coordinate helpers in the form of the teacher's design document 8.1-8.5 (C0).

Plain 4x4 numpy matrices, T_to_from, mm and rad. Pure functions; no device access.

Naming (decision D3): new code uses the design symbols - "a" arm, "s_B"
pollination station B, "cam" camera, "pallet", "agv". Existing RigidTransform
code keeps its legacy letters (B = arm base, C = camera, P = platform/pallet,
M = arm-fixed board); LEGACY_FRAME_NAMES documents the correspondence and
to_rigid/from_rigid convert at the boundary. A bare "B" is not used here.

Not implemented on purpose (decision D2): pose_error and the conventions of
design sections 7.5-3 and 7.6, which are absent from the available version.
"""
import math
import numpy as np
from .calibration import kabsch
from .models import RigidTransform

LEGACY_FRAME_NAMES = {"B": "a", "C": "cam", "P": "pallet", "M": "arm_fixed_board"}
# Same numerical tolerance as RigidTransform; not a physical threshold.
_TOL = 1e-9


def _array(value, shape, name):
    a = np.asarray(value, dtype=float)
    if a.shape != shape or not np.isfinite(a).all():
        raise ValueError(f"{name} must be finite with shape {shape}")
    return a


def _rotation(r):
    r = _array(r, (3, 3), "R")
    if not np.allclose(r.T @ r, np.eye(3), atol=_TOL, rtol=0) or \
            not math.isclose(float(np.linalg.det(r)), 1., abs_tol=_TOL):
        raise ValueError("R must be a proper rotation")
    return r


def check_T(T):
    """Validated copy of a homogeneous rigid transform."""
    m = _array(T, (4, 4), "T")
    if not np.array_equal(m[3], [0., 0., 0., 1.]):
        raise ValueError("invalid homogeneous row")
    _rotation(m[:3, :3])
    return m.copy()


def make_T(R, t):
    m = np.eye(4)
    m[:3, :3] = _rotation(R)
    m[:3, 3] = _array(t, (3,), "t")
    return m


def inv_T(T):
    """R^T, -R^T t (not the full matrix transpose)."""
    m = check_T(T)
    r, t = m[:3, :3], m[:3, 3]
    return make_T(r.T, -r.T @ t)


def _points(P):
    a = np.asarray(P, dtype=float)
    if a.shape[-1:] != (3,) or a.ndim not in (1, 2) or not np.isfinite(a).all():
        raise ValueError("points must be finite (3,) or (N, 3)")
    return a


def apply(T, P):
    """Transform a point (3,) or points (N, 3); translation applies."""
    m = check_T(T)
    return _points(P) @ m[:3, :3].T + m[:3, 3]


def apply_dir(T, d):
    """Transform a direction (3,) or (N, 3); translation does not apply."""
    return _points(d) @ check_T(T)[:3, :3].T


def rot_z(theta):
    theta = float(theta)
    if not math.isfinite(theta):
        raise ValueError("theta must be finite")
    c, s = math.cos(theta), math.sin(theta)
    return np.array([[c, -s, 0.], [s, c, 0.], [0., 0., 1.]])


def turn_about(c, theta):
    """Rotation by theta about the z axis through point c (design 7.3)."""
    c = _array(c, (3,), "c")
    r = rot_z(theta)
    return make_T(r, c - r @ c)


def average_T(Ts):
    """Mean translation; rotation projected back onto SO(3) by SVD (design 8.3)."""
    ms = [check_T(T) for T in Ts]
    if not ms:
        raise ValueError("at least one transform required")
    u, _, vt = np.linalg.svd(sum(m[:3, :3] for m in ms))
    d = np.diag([1., 1., np.sign(np.linalg.det(u @ vt))])
    return make_T(u @ d @ vt, np.mean([m[:3, 3] for m in ms], axis=0))


def fit_rigid(Q, P):
    """T with P ~= R Q + t (design 8.4); reuses calibration.kabsch.

    Stricter than the design listing: collinear points and full-rank
    reflected correspondences raise instead of returning a mirrored fit.
    """
    r, t = kabsch(Q, P)
    return make_T(r, t)


def fit_circle_xy(points):
    """Centre (x, y) and radius of a circle through xy points (design 8.5)."""
    p = np.asarray(points, dtype=float)
    if p.ndim != 2 or p.shape[1] < 2 or len(p) < 3 or not np.isfinite(p).all():
        raise ValueError("at least three finite points required")
    p = p[:, :2]
    a = np.c_[2 * p, np.ones(len(p))]
    if np.linalg.matrix_rank(a) < 3:
        raise ValueError("points are collinear or repeated")
    b = (p ** 2).sum(1)
    (cx, cy, k), *_ = np.linalg.lstsq(a, b, rcond=None)
    r2 = k + cx ** 2 + cy ** 2
    if not r2 > 0:
        raise ValueError("degenerate circle")
    return np.array([cx, cy]), float(math.sqrt(r2))


def wrap(theta):
    """Angle in [-pi, pi)."""
    theta = float(theta)
    if not math.isfinite(theta):
        raise ValueError("theta must be finite")
    return (theta + math.pi) % (2 * math.pi) - math.pi


def T_from_pose2d(x, y, theta):
    """Planar pose (x, y, theta) to 4x4 with z = 0, rotation about +z.

    Standard definition; the design's 7.5-3 text is unconfirmed (D2).
    """
    return make_T(rot_z(theta), (x, y, 0.))


def pose2d_from_T(T, *, max_tilt_rad=None):
    """(x, y, theta): theta is the projected +x direction, as in aruco yaw.

    z and tilt are dropped; pass max_tilt_rad to reject tilted transforms.
    """
    m = check_T(T)
    if max_tilt_rad is not None:
        tilt = math.acos(max(-1., min(1., float(m[2, 2]))))
        if tilt > max_tilt_rad:
            raise ValueError("transform is tilted beyond the limit")
    if math.hypot(m[0, 0], m[1, 0]) < 1e-10:
        raise ValueError("x axis is vertical; heading undefined")
    return float(m[0, 3]), float(m[1, 3]), math.atan2(m[1, 0], m[0, 0])


def rotation_angle(R):
    """Geodesic angle of a rotation matrix, in rad (0..pi)."""
    r = _rotation(R)
    return math.acos(max(-1., min(1., (float(np.trace(r)) - 1.) / 2.)))


def to_rigid(T, *, from_frame, to_frame, revision, source):
    """Boundary to existing code; frame names are given explicitly (D3)."""
    return RigidTransform(from_frame, to_frame, check_T(T).tolist(), revision, source)


def from_rigid(transform):
    if not isinstance(transform, RigidTransform):
        raise TypeError("RigidTransform required")
    return check_T(transform.matrix)
