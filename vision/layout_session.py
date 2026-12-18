"""Non-GUI state of the ArUco layout tool: settings, calibration, gate, statistics.

No device access. The GUI (layout_app) and the tests drive this class with
frames; the capture worker calls process() and the GUI changes settings
between frames. Settings objects are immutable and swapped under a lock, so a
frame is always processed with one consistent set of settings.
"""
import csv
import io
import json
import math
import os
from pathlib import Path
import shutil
import threading
import time
import numpy as np
from .aruco_monitor_core import detect, detector_settings
from .aruco_monitor_record import (calibration_summary, code_revision, load_conditions_record,
    utc_now, validate_conditions)
from .calibration import IntrinsicCalibration, load_legacy_intrinsics, read_legacy_npz
from .layout_config import LayoutConfig, MarkerSet, Placement
from .layout_gate import provisional_gate
from .layout_measure import PoseSettings, analyze_layout
from .layout_stability import Stability

TOOL = "plant-shuttle.aruco-layout-tool"
# Copied to the top level of report.json so that aruco_calibration_record can
# build a provisional calibration from this tool's S snapshots.
META_KEYS = ("source", "requested_resolution", "actual_resolution", "property_set_results",
             "backend", "fourcc_requested", "fourcc", "reported_fps",
             "autofocus_raw", "focus_raw", "zoom_raw")


def load_calibration(npz_path, record_path=None, *, max_rms_px):
    """(IntrinsicCalibration, record or None). Files are only read, never changed.

    With a conditions record the declared identity comes from the record and
    the NPZ must be the exact file it names (SHA256). Without a record the NPZ
    is accepted only for saved images and the synthetic demo (the gate refuses
    live use).
    """
    npz_path = Path(npz_path)
    if record_path is not None:
        record = validate_conditions(json.loads(Path(record_path).read_text(encoding="utf-8")))
        cal = load_legacy_intrinsics(npz_path, camera_id=record["camera_id"],
            calibration_id=record["calibration_id"],
            expected_resolution=tuple(record["resolution"]), max_rms_px=max_rms_px)
        return cal, load_conditions_record(record_path, cal)
    data = npz_path.read_bytes()
    _, _, dims, _, _ = read_legacy_npz(data)
    cal = load_legacy_intrinsics(npz_path, camera_id="未宣言", calibration_id=npz_path.name,
                                 expected_resolution=dims, max_rms_px=max_rms_px)
    return cal, None


def synthetic_setup(scale=1, target_yaw_deg=0.):
    """Demo frame, virtual calibration and a matching layout config.

    The demo's expected AGV1 -> パレット1 offset is (230, -40, 150) mm with the
    given relative yaw (counter-clockwise positive).
    """
    from .aruco_monitor_demo import scene
    image, cal, geometry, _ = scene(scale, target_yaw_deg)
    names = {"agv_1": "AGV1", "pallet_1": "パレット1"}
    sets = []
    for name, board in geometry.items():
        placements = []
        for i, corners in board.items():
            c = np.asarray(corners, float).mean(axis=0)
            placements.append(Placement(i, tuple(float(v) for v in c), (0., 0., 0.)))
        sets.append(MarkerSet(names[name], tuple(placements)))
    return image, cal, LayoutConfig(40., (), tuple(sets))


class LayoutSession:
    def __init__(self, config=None, *, window=30):
        self._lock = threading.Lock()
        self.config = config or LayoutConfig()
        self.settings = PoseSettings()
        self.refinement = "none"
        self.calibration = None
        self.record = None
        self.calibration_files = None
        self.base = None
        self.target = None
        self.stability = Stability(window)
        self.frame_number = 0
        self._last_time = None

    # ---- settings (GUI thread) -----------------------------------------
    def set_config(self, config):
        if type(config) is not LayoutConfig:
            raise ValueError("invalid config")
        with self._lock:
            self.config = config
            self.stability.reset()

    def set_pose_settings(self, settings):
        with self._lock:
            self.settings = settings
            self.stability.reset()

    def set_refinement(self, refinement):
        detector_settings(refinement)
        with self._lock:
            self.refinement = refinement
            self.stability.reset()

    def set_calibration(self, calibration, record=None, files=None):
        if calibration is not None and type(calibration) is not IntrinsicCalibration:
            raise ValueError("invalid calibration")
        with self._lock:
            self.calibration, self.record = calibration, record
            self.calibration_files = files
            self.stability.reset()

    def select(self, base=None, target=None):
        with self._lock:
            self.base, self.target = base, target

    def set_window(self, window):
        with self._lock:
            self.stability.resize(window)

    def reset_statistics(self):
        with self._lock:
            self.stability.reset()

    # ---- per frame (worker thread) -------------------------------------
    def process(self, frame, *, mode, meta=None, focus_result=None):
        with self._lock:
            config, settings, refinement = self.config, self.settings, self.refinement
            calibration, record = self.calibration, self.record
            files = self.calibration_files
            base, target = self.base, self.target
        meta = dict(meta or {})
        meta.setdefault("actual_resolution", [frame.shape[1], frame.shape[0]])
        start = time.perf_counter()
        observations = detect(frame, refinement)
        detection_ms = (time.perf_counter() - start) * 1000
        gate = provisional_gate(mode=mode, calibration=calibration, record=record,
                                meta=meta, focus_result=focus_result)
        result = analyze_layout(observations, config,
                                calibration if gate["allowed"] else None, settings, base, target)
        now = time.perf_counter()
        with self._lock:
            self.frame_number += 1
            loop_fps = None if self._last_time is None or now <= self._last_time \
                else 1. / (now - self._last_time)
            self._last_time = now
            # Statistics are reset whenever settings change, so samples in one
            # window were all processed with the same settings.
            if all(a is b for a, b in ((config, self.config), (settings, self.settings),
                    (calibration, self.calibration), (refinement, self.refinement))):
                self.stability.update(result)
            stability = self.stability.summary(sorted(result["entities"]))
            number = self.frame_number
        result.update(mode=mode, gate=gate, meta=meta, focus_request_result=focus_result,
                      detection_ms=detection_ms, processing_ms=(now - start) * 1000,
                      observed_loop_fps=loop_fps, frame_number=number, stability=stability,
                      refinement=refinement, resolution=[frame.shape[1], frame.shape[0]])
        # The settings this frame was processed with (not JSON; report() records them).
        result["used"] = {"config": config, "calibration": calibration, "record": record,
                          "files": files}
        return result

    # ---- records --------------------------------------------------------
    def report(self, result):
        """JSON-ready record of one processed frame with its provenance."""
        used = result["used"]
        config, calibration, record, files = (used[k] for k in ("config", "calibration",
                                                                "record", "files"))
        meta = result.get("meta") or {}
        rep = {"tool": TOOL, "captured_at_utc": utc_now(), "code_revision": code_revision(),
               "notice": ("配置検討用の参考値。正式なC1・C2の試験結果ではない。"
                          "焦点などの読取値の一致は物理的な固定の証明ではない。"),
               **{k: meta.get(k) for k in META_KEYS},
               "focus_request_result": result.get("focus_request_result"),
               "mode": result["mode"], "frame_number": result["frame_number"],
               "resolution": result["resolution"],
               "detection_ms": result["detection_ms"], "processing_ms": result["processing_ms"],
               "observed_loop_fps": result["observed_loop_fps"],
               "detector": detector_settings(result["refinement"]),
               "calibration": calibration_summary(calibration),
               "calibration_files": files,
               "calibration_record_sha256": record["record_sha256"] if record else None,
               "calibration_purpose": record.get("purpose") if record else None,
               "gate": result["gate"], "pose_settings": result["pose_settings"],
               "layout_config": config.to_dict(),
               "base": result["base"], "target": result["target"],
               "detections": result["detections"], "entities": result["entities"],
               "relative": result["relative"], "relative_all": result["relative_all"],
               "pixel_relative": result["pixel_relative"], "camera": result["camera"],
               "stability": result["stability"]}
        return rep


def _deg(v):
    return "" if v is None else f"{math.degrees(v):.3f}"


def csv_text(report):
    """Detections, then entities, then the selected relative measurement."""
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["区分", "キー", "ID", "セット", "先生の割当て", "重複", "サイズmm", "1辺px",
                "px/mm", "中心u", "中心v", "状態", "X_mm", "Y_mm", "Z_mm", "距離mm",
                "方向角deg", "仰角deg", "yaw_deg", "相対回転deg", "カメラ距離mm", "視線角deg",
                "検出率", "中心揺れpx", "位置ばらつきmm"])
    for r in report["detections"]:
        w.writerow(["検出", f"#{r['index']}", r["id"], r["set"] or "", r["teacher_group"],
                    "あり" if r["duplicate"] else "", r["size_mm"] or "",
                    f"{r['mean_edge_px']:.2f}", "" if r["px_per_mm"] is None else f"{r['px_per_mm']:.3f}",
                    f"{r['center_uv_px'][0]:.1f}", f"{r['center_uv_px'][1]:.1f}"] + [""] * 14)
    stab = (report.get("stability") or {}).get("entities", {})
    for key, e in sorted(report["entities"].items()):
        m = (report.get("relative_all") or {}).get(key)
        s = stab.get(key) or {}
        view = e.get("view") or {}
        row = ["対象", key, e.get("id", ""), e.get("set") or "", "", "", e.get("size_mm", ""),
               "", "", "", "", e.get("status", "")]
        if m:
            row += [f"{v:.2f}" for v in m["xyz_mm"]] + [f"{m['distance_mm']:.2f}",
                    _deg(m["direction_rad"]), _deg(m["elevation_rad"]), _deg(m["yaw_rad"]),
                    _deg(m["rotation_angle_rad"])]
        elif key == report.get("base") and "T_cam" in e:
            row += ["0.00", "0.00", "0.00", "0.00", "", "", "", "0.000"]
        else:
            row += [""] * 8
        row += ["" if not view else f"{view['camera_distance_mm']:.1f}",
                _deg(view.get("view_angle_rad")),
                "" if "rate" not in s else f"{s['rate']:.3f}",
                "" if "center_jitter_px" not in s else f"{s['center_jitter_px']:.2f}",
                "" if "position_std_mm" not in s else f"{s['position_std_mm']:.2f}"]
        w.writerow(row)
    return out.getvalue()


def save_snapshot(folder, frame, preview, report):
    """raw.png, preview.png, report.json, measurements.csv; nothing is overwritten.

    All payloads are encoded before any file is written; the folder is filled
    under a '.partial' name and renamed only when complete.
    """
    import cv2
    folder = Path(folder)
    if folder.exists():
        raise FileExistsError(folder.name)
    text = json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False)
    ok, raw = cv2.imencode(".png", frame)
    if not ok:
        raise RuntimeError("image encoding failed")
    buffer = io.BytesIO()
    preview.save(buffer, format="PNG")
    files = {"raw.png": raw.tobytes(), "preview.png": buffer.getvalue(),
             "report.json": text.encode("utf-8"),
             "measurements.csv": csv_text(report).encode("utf-8-sig")}
    folder.parent.mkdir(parents=True, exist_ok=True)
    temp = folder.with_name(folder.name + ".partial")
    temp.mkdir(exist_ok=False)
    try:
        for name, data in files.items():
            with open(temp / name, "xb") as f:
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
        os.rename(temp, folder)
    except BaseException:
        shutil.rmtree(temp, ignore_errors=True)
        raise
    return folder


__all__ = ["LayoutSession", "load_calibration", "synthetic_setup", "save_snapshot", "csv_text"]
