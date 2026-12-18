"""Per-frame measurement for the ArUco layout tool (no device access).

Pixel diagnostics work without calibration and list every detection, even
when the same ID appears more than once. Metric values (pose, distance,
angles) are computed only when a calibration is passed in, which the caller
does only after the provisional gate allowed it; they are reference values.
Duplicated IDs are never used for a pose because the physical marker is
ambiguous. All relative values come from the same frame.
"""
from collections import Counter
from dataclasses import dataclass
import math
import numpy as np
from .aruco_monitor_core import group_id, measurements, pixel_info
from .frames import inv_T, rotation_angle
from .layout_config import marker_corners_local


@dataclass(frozen=True)
class PoseSettings:
    """Explicit acceptance limits shown in the GUI and recorded with results."""
    max_reprojection_px: float = 2.0
    ambiguity_gap_px: float = 0.3      # alternative solution within this RMS gap ...
    ambiguity_angle_deg: float = 5.0   # ... and this far apart in rotation -> ambiguous

    def __post_init__(self):
        for name in ("max_reprojection_px", "ambiguity_gap_px", "ambiguity_angle_deg"):
            v = getattr(self, name)
            if type(v) not in (int, float) or not math.isfinite(v) or v <= 0:
                raise ValueError(f"{name} must be positive")

    def to_dict(self):
        return {"max_reprojection_px": self.max_reprojection_px,
                "ambiguity_gap_px": self.ambiguity_gap_px,
                "ambiguity_angle_deg": self.ambiguity_angle_deg}


def teacher_group(marker_id):
    name = group_id(marker_id)
    if name.startswith("pallet_"):
        return "パレット" + name[7:]
    if name.startswith("station_"):
        return "ステーション" + name[8:]
    if name.startswith("agv_"):
        return "AGV" + name[4:]
    return "予約"


def diagnose(observations, config):
    """One row per detection (duplicates included), in detection order."""
    counts = Counter(i for i, _ in observations)
    seen = Counter()
    rows = []
    for n, (i, corners) in enumerate(observations):
        seen[i] += 1
        info = pixel_info(corners)
        size = config.size_of(i)
        s = config.set_of(i)
        rows.append({"index": n, "id": i, "occurrence": seen[i], "count": counts[i],
                     "duplicate": counts[i] > 1, "teacher_group": teacher_group(i),
                     "set": s.name if s else None, "size_mm": size,
                     "size_source": config.size_source(i),
                     "corners_uv_px": [list(p) for p in corners],
                     "center_uv_px": info["center_uv_px"],
                     "edge_lengths_px": info["edge_lengths_px"],
                     "mean_edge_px": info["mean_edge_px"],
                     "px_per_mm": info["mean_edge_px"] / size if size else None})
    return rows


def _camera(calibration):
    i = calibration.intrinsics
    k = np.array([[i.fx, 0., i.cx], [0., i.fy, i.cy], [0., 0., 1.]])
    return k, np.array(calibration.distortion, float)


def _T(rvec, tvec):
    import cv2
    m = np.eye(4)
    m[:3, :3] = cv2.Rodrigues(np.asarray(rvec, float).reshape(3))[0]
    m[:3, 3] = np.asarray(tvec, float).reshape(3)
    return m


def _rms(obj, img, rvec, tvec, k, d):
    import cv2
    proj, _ = cv2.projectPoints(np.asarray(obj, float), rvec, tvec, k, d)
    diff = proj.reshape(-1, 2) - np.asarray(img, float).reshape(-1, 2)
    return float(np.sqrt(np.mean(np.sum(diff ** 2, axis=1))))


def marker_pose(corners, size_mm, calibration, settings):
    """T_cam_marker by IPPE_SQUARE; flags a two-fold ambiguity instead of guessing."""
    import cv2
    k, d = _camera(calibration)
    obj = marker_corners_local(size_mm)
    img = np.asarray(corners, float).reshape(4, 1, 2)
    n, rvecs, tvecs, _ = cv2.solvePnPGeneric(obj, img, k, d, flags=cv2.SOLVEPNP_IPPE_SQUARE)
    if not n:
        return {"status": "推定不可", "reason": "解が得られません"}
    sols = sorted(((_rms(obj, img, r, t, k, d), r, t) for r, t in zip(rvecs, tvecs)),
                  key=lambda s: s[0])
    rms, r, t = sols[0]
    T = _T(r, t)
    out = {"T_cam": T.tolist(), "rms_px": rms, "markers_used": 1}
    if len(sols) > 1:
        alt = _T(sols[1][1], sols[1][2])
        gap = sols[1][0] - rms
        angle = math.degrees(rotation_angle(T[:3, :3].T @ alt[:3, :3]))
        out.update(alt_rms_px=sols[1][0], alt_rotation_deg=angle)
        if gap < settings.ambiguity_gap_px and angle > settings.ambiguity_angle_deg:
            out.update(status="推定不可", reason=f"向きが2通りに解ける（差 {angle:.1f}°）")
            out.pop("T_cam")
            return out
    if T[2, 3] <= 0:
        out.update(status="推定不可", reason="カメラの後ろ側の解")
        out.pop("T_cam")
        return out
    if rms > settings.max_reprojection_px:
        out.update(status="推定不可", reason=f"再投影誤差 {rms:.2f}px が上限超え")
        out.pop("T_cam")
        return out
    out["status"] = "1枚推定"
    return out


def set_pose(marker_set, detections, config, calibration, settings):
    """T_cam_set from all visible, unique member markers.

    One marker: IPPE via that marker, then T_cam_set = T_cam_marker inv(T_set_marker).
    Two or more: SQPnP over all corners, refined by Levenberg-Marquardt.
    """
    import cv2
    usable = [r for r in detections if r["set"] == marker_set.name and not r["duplicate"]]
    dup = sorted({r["id"] for r in detections if r["set"] == marker_set.name and r["duplicate"]})
    base = {"set": marker_set.name, "registered": len(marker_set.ids),
            "visible_ids": sorted(r["id"] for r in usable), "excluded_duplicate_ids": dup}
    if not usable:
        return dict(base, status="未検出")
    if len(usable) == 1:
        r = usable[0]
        single = marker_pose(r["corners_uv_px"], config.size_of(r["id"]), calibration, settings)
        out = dict(base, **{k: v for k, v in single.items() if k != "status"})
        if "T_cam" not in single:
            return dict(out, status="推定不可")
        T = np.array(single["T_cam"]) @ inv_T(marker_set.placement(r["id"]).transform())
        return dict(out, T_cam=T.tolist(), status="セット推定（1枚）")
    k, d = _camera(calibration)
    obj = np.vstack([marker_set.placement(r["id"]).corners_in_set(config.size_of(r["id"]))
                     for r in usable])
    img = np.vstack([np.asarray(r["corners_uv_px"], float) for r in usable]).reshape(-1, 1, 2)
    ok, rvec, tvec = cv2.solvePnP(obj, img, k, d, flags=cv2.SOLVEPNP_SQPNP)
    if not ok:
        return dict(base, status="推定不可", reason="解が得られません")
    rvec, tvec = cv2.solvePnPRefineLM(obj, img, k, d, rvec, tvec)
    rms = _rms(obj, img, rvec, tvec, k, d)
    T = _T(rvec, tvec)
    out = dict(base, rms_px=rms, markers_used=len(usable))
    if rms > settings.max_reprojection_px:
        return dict(out, status="推定不可",
                    reason=f"再投影誤差 {rms:.2f}px が上限超え（配置の入力値を確認）")
    if T[2, 3] <= 0:
        return dict(out, status="推定不可", reason="カメラの後ろ側の解")
    return dict(out, T_cam=T.tolist(), status=f"セット推定（{len(usable)}枚）")


def relative_measure(T_base, T_target):
    """Target in the base frame: XYZ, distances, direction, elevation and rotation."""
    a, b = np.asarray(T_base, float), np.asarray(T_target, float)
    r = a[:3, :3].T @ b[:3, :3]
    p = a[:3, :3].T @ (b[:3, 3] - a[:3, 3])
    m = measurements(p, r)
    m["rotation_angle_rad"] = rotation_angle(r)
    m["rpy_rad"] = list(rpy_from_matrix(r))
    return m


def rpy_from_matrix(r):
    """Inverse of R = Rz(yaw) Ry(pitch) Rx(roll); (roll, pitch, yaw) in rad."""
    r = np.asarray(r, float)
    pitch = math.asin(max(-1., min(1., -r[2, 0])))
    if abs(r[2, 0]) > 1 - 1e-9:      # gimbal lock: put everything into yaw
        return 0., pitch, math.atan2(-r[0, 1], r[1, 1])
    return math.atan2(r[2, 1], r[2, 2]), pitch, math.atan2(r[1, 0], r[0, 0])


def camera_in_base(T_base):
    """Camera position and viewing direction expressed in the base frame.

    Height and depression are relative to the base XY plane; they describe the
    real floor only if the base marker or set is lying horizontally.
    """
    inv = inv_T(np.asarray(T_base, float))
    pos = inv[:3, 3]
    axis = inv[:3, :3] @ np.array([0., 0., 1.])
    return {"position_mm": pos.tolist(), "height_mm": float(pos[2]),
            "horizontal_distance_mm": float(math.hypot(pos[0], pos[1])),
            "optical_axis": axis.tolist(),
            "depression_rad": float(math.asin(max(-1., min(1., -axis[2])))),
            "heading_rad": None if math.hypot(axis[0], axis[1]) < 1e-9
            else float(math.atan2(axis[1], axis[0]))}


def view_info(T_cam):
    """Distance from the camera and the angle between the face normal and the camera."""
    T = np.asarray(T_cam, float)
    t = T[:3, 3]
    dist = float(np.linalg.norm(t))
    normal = T[:3, 2]
    cos = float(np.dot(normal, -t) / dist) if dist > 0 else 1.
    return {"camera_distance_mm": dist,
            "view_angle_rad": math.acos(max(-1., min(1., cos)))}


def entity_key(kind, name):
    return f"{kind}:{name}"


def analyze_layout(observations, config, calibration=None, settings=PoseSettings(),
                   base=None, target=None):
    """Everything for one frame; calibration None means pixel diagnostics only."""
    rows = diagnose(observations, config)
    entities = {}
    for r in rows:
        key = entity_key("marker", r["id"])
        if key in entities:
            entities[key].update(status="ID重複", reason="同じIDが複数写っています")
            entities[key].pop("T_cam", None)
            continue
        e = {"key": key, "kind": "marker", "label": f"ID{r['id']}", "id": r["id"],
             "center_uv_px": r["center_uv_px"], "set": r["set"]}
        if r["duplicate"]:
            e.update(status="ID重複", reason="同じIDが複数写っています")
        elif calibration is None:
            e["status"] = "画素診断"
        elif r["size_mm"] is None:
            e.update(status="サイズ未設定", reason="マーカー設定でサイズを入力してください")
        else:
            e.update(marker_pose(r["corners_uv_px"], r["size_mm"], calibration, settings))
            e["size_mm"] = r["size_mm"]
        entities[key] = e
    for s in config.sets:
        key = entity_key("set", s.name)
        members = [r for r in rows if r["set"] == s.name]
        if not members:
            continue
        e = {"key": key, "kind": "set", "label": s.name, "set": s.name,
             "center_uv_px": np.mean([r["center_uv_px"] for r in members], axis=0).tolist()}
        if calibration is None:
            e.update(status="画素診断", registered=len(s.ids),
                     visible_ids=sorted({r["id"] for r in members}))
        else:
            e.update(set_pose(s, rows, config, calibration, settings))
        entities[key] = e
    for e in entities.values():
        if "T_cam" in e:
            e["view"] = view_info(e["T_cam"])
    result = {"detections": rows, "entities": entities, "metric": calibration is not None,
              "pose_settings": settings.to_dict() if calibration is not None else None,
              "base": base, "target": target, "relative": None, "pixel_relative": None,
              "camera": None}
    b, t = entities.get(base), entities.get(target)
    if b and "T_cam" in b:
        result["camera"] = camera_in_base(b["T_cam"])
        result["relative_all"] = {k: relative_measure(b["T_cam"], e["T_cam"])
                                  for k, e in entities.items() if k != base and "T_cam" in e}
    else:
        result["relative_all"] = {}
    if b and t and base != target:
        if target in result["relative_all"]:
            result["relative"] = result["relative_all"][target]
        if "ID重複" in (b.get("status"), t.get("status")):
            # which of the duplicated markers is meant cannot be known
            return result
        (u0, v0), (u1, v1) = b["center_uv_px"], t["center_uv_px"]
        result["pixel_relative"] = {"distance_px": math.hypot(u1 - u0, v1 - v0),
                                    # image angle: +u right, counter-clockwise positive (v up)
                                    "angle_rad": math.atan2(-(v1 - v0), u1 - u0)}
    return result
