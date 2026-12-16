"""Diagnostic-only ArUco multi-board core (Issue #35).
No device access, motion commands, calibration activation or cached poses.
All metric measurements are candidates, not operational safety evidence.
"""
from collections import Counter, defaultdict
import math
import numpy as np
from .models import RigidTransform
from .markers import MarkerDefinition, MarkerBoard, MarkerPoseEstimator


def group_id(marker_id):
    """Teacher's allocation, with three markers per AGV; reserved IDs excluded."""
    if type(marker_id) is not int or not 0 <= marker_id < 250:
        raise ValueError("ID outside DICT_4X4_250")
    if marker_id < 200:
        return f"pallet_{marker_id // 4 + 1}"
    if marker_id < 212:
        return "station_" + "ABC"[(marker_id - 200) // 4]
    if marker_id < 220:
        return "reserved"
    return f"agv_{(marker_id - 220) // 3 + 1}"


def partition(observations):
    """Group observations without silently accepting duplicated physical IDs."""
    observations = tuple(observations)
    counts = Counter(i for i, _ in observations)
    groups = defaultdict(list)
    conflicts = set()
    for i, corners in observations:
        group = group_id(i)
        if counts[i] > 1:
            conflicts.add(group)
        groups[group].append((i, corners))
    return dict(groups), conflicts


def expected_markers(name):
    """Registered marker count per set: AGV 3, pallet/station 4."""
    if name.startswith("agv_"):
        return 3
    if name.startswith(("pallet_", "station_")):
        return 4
    return None


# OpenCV constant names; the setting is recorded with every report.
REFINEMENTS = {"none": "CORNER_REFINE_NONE", "subpix": "CORNER_REFINE_SUBPIX",
               "contour": "CORNER_REFINE_CONTOUR", "apriltag": "CORNER_REFINE_APRILTAG"}


def detector_settings(refinement):
    if refinement not in REFINEMENTS:
        raise ValueError("unknown corner refinement")
    return {"dictionary": "DICT_4X4_250", "corner_refinement": refinement,
            "opencv_constant": REFINEMENTS[refinement], "other_parameters": "OpenCV default"}


def detect(image, refinement="none"):
    import cv2
    detector_settings(refinement)
    dictionary = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_250)
    params = cv2.aruco.DetectorParameters()
    params.cornerRefinementMethod = getattr(cv2.aruco, REFINEMENTS[refinement])
    detector = cv2.aruco.ArucoDetector(dictionary, params)
    corners, ids, _ = detector.detectMarkers(image)
    if ids is None:
        return ()
    return tuple((int(i), tuple(tuple(float(v) for v in p)
                 for p in c.reshape(4, 2)))
                 for i, c in zip(ids.flatten(), corners, strict=True))


def parse_lift_states(items):
    """CLI values NAME=STATE, for example agv_1=down."""
    result = {}
    for item in items or ():
        name, sep, state = item.partition("=")
        if not sep or not name.startswith("agv_") or not state or name in result:
            raise ValueError("lift state must be unique agv_N=STATE")
        result[name] = state
    return result


def resolve_geometry(raw, lift_states):
    """Flatten a geometry file. AGV sets must give one layout per lift state.

    Format: {"pallet_1": {"0": corners, ...},
             "agv_1": {"lift_states": {"down": {"220": corners, ...}, ...}}}
    The selected state is an operator declaration, not an AGV sensor reading.
    """
    if type(raw) is not dict or not raw:
        raise ValueError("geometry must be a non-empty object")
    lift_states = dict(lift_states or {})
    result = {}
    for name, board in raw.items():
        if type(board) is not dict:
            raise ValueError("invalid geometry entry")
        if "lift_states" in board:
            if set(board) != {"lift_states"} or type(board["lift_states"]) is not dict:
                raise ValueError("invalid lift state geometry")
            if name not in lift_states:
                raise ValueError(f"lift state required for {name}")
            state = lift_states.pop(name)
            if state not in board["lift_states"]:
                raise ValueError(f"unregistered lift state {state} for {name}")
            board = board["lift_states"][state]
            if type(board) is not dict:
                raise ValueError("invalid lift state geometry")
        elif name.startswith("agv_"):
            raise ValueError(f"{name} requires per-lift-state geometry")
        ids = {}
        for key, corners in board.items():
            if type(key) is not str or not key.isdecimal() or str(int(key)) != key:
                raise ValueError("marker id keys must be decimal strings")
            ids[int(key)] = corners
        result[name] = ids
    if lift_states:
        raise ValueError("lift state given for unregistered set")
    return result


def pixel_info(corners):
    a = np.asarray(corners, dtype=float)
    if a.shape != (4, 2) or not np.isfinite(a).all():
        raise ValueError("invalid corners")
    edges = np.linalg.norm(np.roll(a, -1, axis=0) - a, axis=1)
    if min(edges) <= 0:
        raise ValueError("degenerate corners")
    return {"center_uv_px": a.mean(axis=0).tolist(),
            "edge_lengths_px": edges.tolist(), "mean_edge_px": float(edges.mean())}


def estimate_group(frame, calibration, name, geometry, observations, limits):
    """Reuse existing planar estimator through an explicit plane-frame adapter.

    geometry maps IDs to measured ordered corners in the desired body frame.
    The supported horizontal marker plane has +Z up, so canonical corner
    ordering viewed from above is clockwise. The legacy estimator requires
    positive winding and z=0; reverse both correspondence lists together.
    The AGV height must be explicitly supplied for the observed lift state.
    """
    import cv2
    if name == "reserved" or not geometry:
        raise ValueError("unregistered geometry")
    if limits.min_markers < 2:
        raise ValueError("at least two markers required")
    expected = {i for i in range(250) if group_id(i) == name}
    if set(geometry) != expected:
        raise ValueError("complete board geometry required")
    arrays = {i: np.asarray(v, dtype=float) for i, v in geometry.items()}
    if any(a.shape != (4, 3) or not np.isfinite(a).all() for a in arrays.values()):
        raise ValueError("invalid geometry")
    heights = [float(p[2]) for a in arrays.values() for p in a]
    z = heights[0]
    if any(abs(h-z) > 1e-8 for h in heights):
        raise ValueError("only horizontal coplanar boards supported")
    order = [0, 3, 2, 1]
    defs = []
    for i, a in sorted(arrays.items()):
        if np.cross(a[1]-a[0], a[2]-a[1])[2] >= 0:
            raise ValueError("expected clockwise canonical corners viewed from +Z")
        pts = tuple((float(a[j,0]), float(a[j,1]), 0.) for j in order)
        defs.append(MarkerDefinition(i, pts))
    board = MarkerBoard(name, "diagnostic", "platform",
                        cv2.aruco.DICT_4X4_250, tuple(defs))
    obs = tuple((i, tuple(c[j] for j in order)) for i,c in observations)
    candidate = MarkerPoseEstimator(board, limits).estimate(frame, calibration, obs)
    m = np.array(candidate.transform.matrix)
    # T_cam_body = T_cam_plane * Trans(0, 0, -z)
    m[:3,3] -= m[:3,:3] @ np.array([0.,0.,z])
    tf = RigidTransform(name, "C", m.tolist(),
                        candidate.transform.revision, "diagnostic-only")
    return tf, candidate.rms_px, candidate.max_error_px


def relative(base, target):
    """T_base_target, same-frame requirement is enforced by the caller."""
    if base.to_frame != "C" or target.to_frame != "C" or base.revision != target.revision:
        raise ValueError("incompatible poses")
    a,b = (np.array(t.matrix) for t in (base,target))
    r = a[:3,:3].T @ b[:3,:3]
    p = a[:3,:3].T @ (b[:3,3]-a[:3,3])
    return measurements(p, r)


def measurements(p, r):
    x,y,z = map(float,p)
    h = math.hypot(x,y)
    d = math.hypot(h,z)
    # Yaw is the direction of projected target +X, not an Euler angle
    # at singularity. Distances refer to the chosen base XY plane.
    yaw = None if math.hypot(r[0,0],r[1,0]) < 1e-10 else math.atan2(r[1,0],r[0,0])
    return {"xyz_mm":[x,y,z], "xy_distance_mm":h, "distance_mm":d,
            "direction_rad":None if h < 1e-10 else math.atan2(y,x),
            "elevation_rad":None if d < 1e-10 else math.atan2(z,h),
            "yaw_rad":yaw, "rotation_matrix":np.asarray(r).tolist()}
