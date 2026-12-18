"""Drawing for the ArUco layout tool: camera view overlay and top-down view.

Only a reduced display copy is drawn on; the original frame is untouched and
is what gets detected and saved. Metric drawings (axes, metric guide line,
top-down view) use the same frame's poses and the active calibration only.
"""
import math
import numpy as np
from .aruco_monitor_dashboard import grid_step

COLORS = {"marker": "#3ce05a", "set_member": "#4fc3ff", "duplicate": "#ff4040",
          "base": "#ff9f1a", "target": "#00e5ff", "x": "#ff5555", "y": "#55dd77",
          "z": "#5599ff", "guide": "#ffdd33", "camera": "#e0e0e0", "grid": "#34404a",
          "text": "#ffffff", "muted": "#a0a8b0", "bg": "#1b2127"}

DEFAULT_FLAGS = {"outline": True, "labels": True, "pixels": False, "axes": True,
                 "guide": True}


def _camera(calibration):
    i = calibration.intrinsics
    k = np.array([[i.fx, 0., i.cx], [0., i.fy, i.cy], [0., 0., 1.]])
    return k, np.array(calibration.distortion, float)


def project(points_cam, calibration):
    """Camera-frame points (N,3) mm -> image pixels, or None if any is behind."""
    import cv2
    p = np.asarray(points_cam, float).reshape(-1, 3)
    if not np.isfinite(p).all() or (p[:, 2] <= 1.).any():
        return None
    k, d = _camera(calibration)
    uv, _ = cv2.projectPoints(p, np.zeros(3), np.zeros(3), k, d)
    uv = uv.reshape(-1, 2)
    return uv if np.isfinite(uv).all() else None


def entity_role(key, result):
    if key == result.get("base"):
        return "base"
    if key == result.get("target"):
        return "target"
    return None


def detection_color(row, result):
    for key in (f"marker:{row['id']}", f"set:{row['set']}" if row["set"] else None):
        role = entity_role(key, result) if key else None
        if role:
            return COLORS[role]
    if row["duplicate"]:
        return COLORS["duplicate"]
    return COLORS["set_member"] if row["set"] else COLORS["marker"]


def _axis_length(e):
    return 0.75 * e["size_mm"] if e["kind"] == "marker" and e.get("size_mm") else None


def render_view(frame, result, display_size, font, *, calibration=None, flags=None,
                axis_mm=80.):
    """PIL image of the reduced frame with overlays; returns (image, scale, hit_regions).

    hit_regions: [(entity_key, polygon in display pixels)] for mouse selection,
    marker polygons first, so a click on a marker selects that marker.
    """
    import cv2
    from PIL import Image, ImageDraw
    flags = dict(DEFAULT_FLAGS, **(flags or {}))
    h, w = frame.shape[:2]
    dw, dh = display_size
    scale = min(dw / w, dh / h)
    size = (max(1, round(w * scale)), max(1, round(h * scale)))
    small = cv2.resize(frame, size, interpolation=cv2.INTER_AREA) if scale != 1 else frame
    image = Image.fromarray(cv2.cvtColor(small, cv2.COLOR_BGR2RGB))
    d = ImageDraw.Draw(image)
    regions = []
    metric = result.get("metric") and calibration is not None
    entities = result["entities"]

    def pts(uv):
        return [(float(u) * scale, float(v) * scale) for u, v in uv]

    def text(xy, s, color):
        x, y = xy
        box = d.textbbox((x, y), s, font=font)
        d.rectangle((box[0] - 2, box[1] - 1, box[2] + 2, box[3] + 1), fill="#000000")
        d.text((x, y), s, font=font, fill=color)

    for row in result["detections"]:
        poly = pts(row["corners_uv_px"])
        color = detection_color(row, result)
        if flags["outline"]:
            d.line(poly + [poly[0]], fill=color, width=2)
            d.ellipse((poly[0][0] - 3, poly[0][1] - 3, poly[0][0] + 3, poly[0][1] + 3), fill=color)
        regions.append((f"marker:{row['id']}", poly, row["index"]))
        if flags["labels"]:
            label = f"ID{row['id']}" + (f" #{row['occurrence']}" if row["duplicate"] else "")
            if flags["pixels"]:
                label += f" {row['mean_edge_px']:.0f}px"
            top = min(p[1] for p in poly)
            text((min(p[0] for p in poly), max(0, top - 22)), label, color)

    if metric and flags["axes"]:
        for key, e in entities.items():
            if "T_cam" not in e:
                continue
            T = np.asarray(e["T_cam"], float)
            length = _axis_length(e) or axis_mm
            axes = np.array([[0, 0, 0], [length, 0, 0], [0, length, 0], [0, 0, length]], float)
            uv = project((T[:3, :3] @ axes.T).T + T[:3, 3], calibration)
            if uv is None:
                continue
            o, *ends = pts(uv)
            width = 3 if entity_role(key, result) else 2
            for end, c in zip(ends, ("x", "y", "z")):
                d.line([o, end], fill=COLORS[c], width=width)

    base, target = entities.get(result.get("base")), entities.get(result.get("target"))
    if flags["guide"] and base and target and base is not target:
        line = None
        label = None
        rel = result.get("relative")
        if metric and rel is not None:
            uv = project(np.array([np.asarray(base["T_cam"])[:3, 3],
                                   np.asarray(target["T_cam"])[:3, 3]]), calibration)
            if uv is not None:
                line = pts(uv)
                label = f"{rel['distance_mm']:.0f} mm"
        if line is None and result.get("pixel_relative"):
            line = pts([base["center_uv_px"], target["center_uv_px"]])
            label = f"{result['pixel_relative']['distance_px']:.0f} px（画素）"
        if line:
            d.line(line, fill=COLORS["guide"], width=3)
            mid = ((line[0][0] + line[1][0]) / 2, (line[0][1] + line[1][1]) / 2)
            text((mid[0] + 6, mid[1] + 6), label, COLORS["guide"])
    for key, e in entities.items():
        role = entity_role(key, result)
        if role and e["kind"] == "set":
            u, v = (c * scale for c in e["center_uv_px"])
            d.ellipse((u - 6, v - 6, u + 6, v + 6), outline=COLORS[role], width=3)
            # below the centre, so the marker ID labels above the outlines stay visible
            text((u + 8, v + 10), ("基準 " if role == "base" else "対象 ") + e["label"], COLORS[role])
    return image, scale, regions


def hit_test(regions, x, y):
    """Entity key of the marker polygon under (x, y) in display pixels, else None.

    When the same ID was detected more than once the key is still returned;
    the measurement itself refuses duplicated IDs.
    """
    hits = []
    for key, poly, _ in regions:
        if _inside(poly, x, y):
            hits.append(key)
    return hits[0] if len(set(hits)) == 1 else None


def _inside(poly, x, y):
    inside = False
    n = len(poly)
    for i in range(n):
        (x1, y1), (x2, y2) = poly[i], poly[(i + 1) % n]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            inside = not inside
    return inside


def topdown_points(result):
    """{key: (x, y, yaw or None)} in the base frame, plus the camera, from one frame."""
    base = result.get("base")
    if base not in result["entities"] or "T_cam" not in result["entities"][base]:
        return None
    points = {base: (0., 0., 0.)}
    for key, m in (result.get("relative_all") or {}).items():
        points[key] = (m["xyz_mm"][0], m["xyz_mm"][1], m["yaw_rad"])
    return points


def render_topdown(result, size, font):
    """Base-frame XY view seen from +Z (x right, y up), with the camera position."""
    from PIL import Image, ImageDraw
    w, h = size
    image = Image.new("RGB", size, COLORS["bg"])
    d = ImageDraw.Draw(image)
    points = topdown_points(result)
    if not result.get("metric"):
        d.text((12, 12), "俯瞰図：実寸計測が無効です（画素診断）", font=font, fill=COLORS["muted"])
        return image
    if points is None:
        d.text((12, 12), "俯瞰図：基準を選び、推定できる状態にしてください", font=font,
               fill=COLORS["muted"])
        return image
    cam = result.get("camera")
    xy = [p[:2] for p in points.values()]
    if cam:
        xy.append(tuple(cam["position_mm"][:2]))
    xy = np.array(xy, float)
    lo, hi = xy.min(0), xy.max(0)
    span = max(float((hi - lo).max()), 100.)
    centre = (lo + hi) / 2
    margin = 40
    mm_per_px = span / max(10, min(w, h) - 2 * margin)

    def to_px(x, y):
        return (w / 2 + (x - centre[0]) / mm_per_px, h / 2 - (y - centre[1]) / mm_per_px)

    step = grid_step(mm_per_px)
    x0 = math.floor((centre[0] - w / 2 * mm_per_px) / step) * step
    y0 = math.floor((centre[1] - h / 2 * mm_per_px) / step) * step
    for i in range(int(w * mm_per_px / step) + 2):
        px = to_px(x0 + i * step, 0)[0]
        d.line([(px, 0), (px, h)], fill=COLORS["grid"])
    for i in range(int(h * mm_per_px / step) + 2):
        py = to_px(0, y0 + i * step)[1]
        d.line([(0, py), (w, py)], fill=COLORS["grid"])
    o = to_px(0, 0)
    axis = 40
    d.line([o, (o[0] + axis, o[1])], fill=COLORS["x"], width=3)
    d.line([o, (o[0], o[1] - axis)], fill=COLORS["y"], width=3)
    target = result.get("target")
    if target in points:
        d.line([o, to_px(*points[target][:2])], fill=COLORS["guide"], width=3)
    if cam:
        c = to_px(*cam["position_mm"][:2])
        head = cam.get("heading_rad")
        if head is not None:
            d.line([c, (c[0] + 30 * math.cos(head), c[1] - 30 * math.sin(head))],
                   fill=COLORS["camera"], width=2)
        d.rectangle((c[0] - 7, c[1] - 7, c[0] + 7, c[1] + 7), outline=COLORS["camera"], width=2)
        d.text((c[0] + 10, c[1] - 8), "カメラ", font=font, fill=COLORS["camera"])
    for key, (x, y, yaw) in points.items():
        e = result["entities"][key]
        role = entity_role(key, result)
        color = COLORS[role] if role else (COLORS["set_member"] if e["kind"] == "set" else COLORS["marker"])
        p = to_px(x, y)
        r = 7 if e["kind"] == "set" else 5
        d.ellipse((p[0] - r, p[1] - r, p[0] + r, p[1] + r), fill=color)
        if yaw is not None and key != result.get("base"):
            d.line([p, (p[0] + 18 * math.cos(yaw), p[1] - 18 * math.sin(yaw))], fill=color, width=2)
        d.text((p[0] + 8, p[1] + 4), e["label"], font=font, fill=color)
    d.text((8, h - 26), f"格子 {step:g} mm ／ 基準の XY 平面を真上（+Z）から見た図",
           font=font, fill=COLORS["muted"])
    return image
