"""ArUco layout tool: settings, measurement, gate, statistics, records, drawing.

No camera, AGV or arm. Synthetic images are rendered from known poses.
"""
import hashlib
import io
import json
import math
from pathlib import Path
import tempfile
import time
import unittest
import numpy as np
import cv2

from vision.calibration import IntrinsicCalibration
from vision.models import CameraIntrinsics
from vision.layout_config import (LayoutConfig, MarkerSet, Placement, grid_placements, load_config,
    parse_id_list, rotation_rpy, save_config, with_placement, with_set, with_sizes,
    without_placement, without_sizes)
from vision.layout_measure import (PoseSettings, analyze_layout, camera_in_base, diagnose,
    relative_measure, rpy_from_matrix, view_info)
from vision.layout_gate import provisional_gate, calibration_kind
from vision.layout_stability import Stability, _circular_std_deg
from vision.layout_session import (LayoutSession, csv_text, load_calibration, save_snapshot,
    synthetic_setup, META_KEYS)
from vision.aruco_monitor_core import detect

W, H = 3840, 2160
K = np.array([[2800., 0, 1920.], [0, 2800., 1080.], [0, 0, 1.]])


def calibration(k=K, size=(W, H)):
    return IntrinsicCalibration(CameraIntrinsics("test", "unit", size, *(float(v) for v in (k[0, 0], k[1, 1],
                                                 k[0, 2], k[1, 2]))), (0.,) * 5, 0.2, "a" * 64)


def look_at(eye, target, up=(0, 0, 1)):
    """T_cam_world for a camera at eye looking at target (OpenCV: +Z forward, +Y down)."""
    eye, target, up = (np.asarray(v, float) for v in (eye, target, up))
    z = target - eye
    z /= np.linalg.norm(z)
    x = np.cross(z, up)
    x /= np.linalg.norm(x)
    y = np.cross(z, x)
    r = np.vstack([x, y, z])
    m = np.eye(4)
    m[:3, :3] = r
    m[:3, 3] = -r @ eye
    return m


def render(markers, size=(W, H), k=K):
    """markers: [(id, corners in camera frame (4,3))] -> BGR image."""
    w, h = size
    image = np.full((h, w), 255, np.uint8)
    dictionary = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_250)
    for i, corners in markers:
        uv, _ = cv2.projectPoints(np.asarray(corners, float), np.zeros(3), np.zeros(3), k, np.zeros(5))
        tag = cv2.aruco.generateImageMarker(dictionary, i, 600)
        src = np.array([[0, 0], [599, 0], [599, 599], [0, 599]], np.float32)
        m = cv2.getPerspectiveTransform(src, uv.reshape(4, 2).astype(np.float32))
        warped = cv2.warpPerspective(tag, m, (w, h), flags=cv2.INTER_LINEAR, borderValue=255)
        image = np.minimum(image, warped)
    return cv2.cvtColor(image, cv2.COLOR_GRAY2BGR)


def scene_from_config(config, T_cam_world, set_poses):
    """Render every set of config at T_world_set; returns image."""
    out = []
    for s in config.sets:
        T = T_cam_world @ set_poses[s.name]
        for p in s.placements:
            c = p.corners_in_set(config.size_of(p.marker_id))
            out.append((p.marker_id, (T[:3, :3] @ c.T).T + T[:3, 3]))
    return render(out)


def pose(x=0., y=0., z=0., yaw=0., pitch=0., roll=0.):
    m = np.eye(4)
    m[:3, :3] = rotation_rpy(roll, pitch, yaw)
    m[:3, 3] = (x, y, z)
    return m


class ConfigTests(unittest.TestCase):
    def test_parse_ids(self):
        self.assertEqual(parse_id_list("0-3, 8、12"), [0, 1, 2, 3, 8, 12])
        for bad in ("", "3-1", "250", "a", "-1"):
            with self.assertRaises(ValueError, msg=bad):
                parse_id_list(bad)

    def test_round_trip_and_file(self):
        c = with_sizes(LayoutConfig(50.), [0, 1], 38.)
        c = with_placement(c, "台", Placement(0, (0, 0, 0), (0, 0, 0)))
        c = with_placement(c, "台", Placement(12, (100, 0, 0), (0, 0, 90)))
        self.assertEqual(LayoutConfig.from_dict(json.loads(c.to_json())), c)
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "layout.json"
            save_config(path, c)
            self.assertEqual(load_config(path), c)
            self.assertFalse((Path(d) / "layout.json.tmp").exists())
        self.assertEqual(c.size_of(0), 38.)
        self.assertEqual(c.size_of(12), 50.)
        self.assertEqual(c.size_source(12), "既定")
        self.assertIsNone(LayoutConfig().size_of(5))

    def test_rejections(self):
        with self.assertRaises(ValueError):       # member without size
            with_placement(LayoutConfig(), "a", Placement(0, (0, 0, 0), (0, 0, 0)))
        with self.assertRaises(ValueError):       # one ID in two sets
            LayoutConfig(40., (), (MarkerSet("a", (Placement(1, (0, 0, 0), (0, 0, 0)),)),
                                   MarkerSet("b", (Placement(1, (0, 0, 0), (0, 0, 0)),))))
        for bad in (0, -5, float("nan"), 5000):
            with self.assertRaises(ValueError):
                LayoutConfig(bad)
        with self.assertRaises(ValueError):
            LayoutConfig.from_dict({"format": "other", "version": 1})
        with self.assertRaises(ValueError):
            Placement(0, (0, 0), (0, 0, 0))

    def test_editing_moves_and_removes(self):
        c = with_placement(LayoutConfig(40.), "a", Placement(1, (0, 0, 0), (0, 0, 0)))
        c = with_placement(c, "b", Placement(1, (5, 0, 0), (0, 0, 0)))
        self.assertIsNone(c.get_set("a"))          # emptied set disappears
        self.assertEqual(c.set_of(1).name, "b")
        c = with_set(c, "g", grid_placements([4, 5, 6], columns=2, spacing_mm=100))
        self.assertEqual([p.center_mm for p in c.get_set("g").placements],
                         [(0., 0., 0.), (100., 0., 0.), (0., 100., 0.)])
        c = without_placement(c, "g", 5)
        self.assertEqual(c.get_set("g").ids, (4, 6))
        self.assertEqual(without_sizes(with_sizes(c, [7], 30.), [7]).sizes, ())

    def test_rotation_convention(self):
        p = Placement(0, (0, 0, 0), (0, 0, 90))
        tl = p.corners_in_set(40.)[0]              # local (-20, 20) rotated +90 about Z
        np.testing.assert_allclose(tl, (-20, -20, 0), atol=1e-9)
        for rpy in ((10, 20, 30), (-45, 5, 170), (0, -60, -90)):
            got = np.degrees(rpy_from_matrix(rotation_rpy(*rpy)))
            np.testing.assert_allclose(got, rpy, atol=1e-9)


class MeasureTests(unittest.TestCase):
    def setUp(self):
        self.cal = calibration()
        self.cam = look_at((-600, -900, 1100), (150, 100, 0))

    def config(self):
        c = LayoutConfig(50.)
        c = with_set(c, "床", (Placement(0, (0, 0, 0), (0, 0, 0)), Placement(1, (200, 0, 0), (0, 0, 0)),
                               Placement(2, (0, 200, 0), (0, 0, 0))))
        # a box: one marker on top, one on the front face (non-planar set)
        c = with_set(c, "箱", (Placement(10, (0, 0, 80), (0, 0, 0)),
                               Placement(11, (0, -40, 40), (90, 0, 0))))
        return c

    def test_sets_and_markers_recover_known_poses(self):
        c = self.config()
        box = pose(320, 180, 0, yaw=30)
        image = scene_from_config(c, self.cam, {"床": np.eye(4), "箱": box})
        r = analyze_layout(detect(image), c, self.cal, PoseSettings(), "set:床", "set:箱")
        self.assertTrue(r["metric"])
        self.assertEqual(r["entities"]["set:箱"]["status"], "セット推定（2枚）")
        rel = r["relative"]
        # two 50 mm markers ~1.6 m away: depth error of a few mm without corner refinement
        np.testing.assert_allclose(rel["xyz_mm"], (320, 180, 0), atol=6.)
        self.assertAlmostEqual(math.degrees(rel["yaw_rad"]), 30, delta=0.5)
        self.assertAlmostEqual(math.degrees(rel["rotation_angle_rad"]), 30, delta=0.5)
        cam = r["camera"]
        np.testing.assert_allclose(cam["position_mm"], (-600, -900, 1100), atol=8.)
        expected = math.degrees(math.atan2(1100, math.hypot(750, 1000)))
        self.assertAlmostEqual(math.degrees(cam["depression_rad"]), expected, delta=0.5)
        # marker 2 relative to marker 0: (0, 200, 0)
        r2 = analyze_layout(detect(image), c, self.cal, PoseSettings(), "marker:0", "marker:2")
        self.assertEqual(r2["entities"]["marker:0"]["status"], "1枚推定")
        np.testing.assert_allclose(r2["relative"]["xyz_mm"], (0, 200, 0), atol=6.)

    def test_single_visible_member_gives_set_pose(self):
        c = self.config()
        one = with_set(LayoutConfig(50.), "箱", (Placement(10, (0, 0, 80), (0, 0, 0)),
                                                Placement(99, (300, 0, 80), (0, 0, 0))))
        image = scene_from_config(with_set(c, "箱", (Placement(10, (0, 0, 80), (0, 0, 0)),)),
                                  self.cam, {"床": np.eye(4), "箱": pose(100, 50, 0)})
        r = analyze_layout(detect(image), with_set(one, "床", c.get_set("床").placements),
                           self.cal, PoseSettings(), "set:床", "set:箱")
        self.assertEqual(r["entities"]["set:箱"]["status"], "セット推定（1枚）")
        np.testing.assert_allclose(r["relative"]["xyz_mm"], (100, 50, 0), atol=6.)

    def test_pixel_only_and_px_per_mm(self):
        c = self.config()
        image = scene_from_config(c, self.cam, {"床": np.eye(4), "箱": pose(320, 180)})
        obs = detect(image)
        r = analyze_layout(obs, c, None, PoseSettings(), "marker:0", "marker:1")
        self.assertFalse(r["metric"])
        self.assertIsNone(r["relative"])
        self.assertIsNone(r["camera"])
        self.assertTrue(all("T_cam" not in e for e in r["entities"].values()))
        self.assertGreater(r["pixel_relative"]["distance_px"], 0)
        row = next(x for x in r["detections"] if x["id"] == 0)
        self.assertAlmostEqual(row["px_per_mm"], row["mean_edge_px"] / 50.)
        self.assertEqual(row["teacher_group"], "パレット1")

    def test_duplicates_listed_but_not_measured(self):
        c = with_set(LayoutConfig(50.), "床", (Placement(0, (0, 0, 0), (0, 0, 0)),
                                               Placement(1, (200, 0, 0), (0, 0, 0))))
        corners = []
        for x in (0, 200, 400):
            mid = 0 if x != 200 else 1
            pts = Placement(mid, (x, 0, 0), (0, 0, 0)).corners_in_set(50.)
            corners.append((mid, (self.cam[:3, :3] @ pts.T).T + self.cam[:3, 3]))
        obs = detect(render(corners))
        rows = diagnose(obs, c)
        dup = [x for x in rows if x["id"] == 0]
        self.assertEqual(len(dup), 2)
        self.assertTrue(all(x["duplicate"] for x in dup))
        self.assertEqual(sorted(x["occurrence"] for x in dup), [1, 2])
        r = analyze_layout(obs, c, self.cal, PoseSettings(), "marker:0", "marker:1")
        self.assertEqual(r["entities"]["marker:0"]["status"], "ID重複")
        self.assertNotIn("T_cam", r["entities"]["marker:0"])
        self.assertIsNone(r["relative"])
        self.assertIsNone(r["pixel_relative"])
        s = r["entities"]["set:床"]
        self.assertEqual(s["excluded_duplicate_ids"], [0])
        self.assertEqual(s["visible_ids"], [1])

    def test_missing_size(self):
        image = scene_from_config(self.config(), self.cam, {"床": np.eye(4), "箱": pose(300, 0)})
        r = analyze_layout(detect(image), LayoutConfig(), self.cal)
        self.assertEqual(r["entities"]["marker:0"]["status"], "サイズ未設定")

    def test_wrong_layout_is_rejected_not_reported(self):
        c = self.config()
        image = scene_from_config(c, self.cam, {"床": np.eye(4), "箱": pose(320, 180)})
        wrong = with_set(c, "床", (Placement(0, (0, 0, 0), (0, 0, 0)), Placement(1, (260, 0, 0), (0, 0, 0)),
                                   Placement(2, (0, 200, 0), (0, 0, 0))))
        r = analyze_layout(detect(image), wrong, self.cal, PoseSettings(max_reprojection_px=1.))
        self.assertEqual(r["entities"]["set:床"]["status"], "推定不可")
        self.assertIn("再投影誤差", r["entities"]["set:床"]["reason"])

    def test_helpers(self):
        m = relative_measure(np.eye(4), pose(100, 100, 50, yaw=-90))
        self.assertAlmostEqual(math.degrees(m["direction_rad"]), 45)
        self.assertAlmostEqual(math.degrees(m["yaw_rad"]), -90)
        self.assertAlmostEqual(m["distance_mm"], 150)
        T = look_at((0, -1000, 1000), (0, 0, 0))
        cam = camera_in_base(T)
        self.assertAlmostEqual(cam["height_mm"], 1000)
        self.assertAlmostEqual(math.degrees(cam["depression_rad"]), 45)
        self.assertAlmostEqual(math.degrees(view_info(T)["view_angle_rad"]), 45)


def record(**capture):
    cap = {"source": "live_unverified", "backend": "msmf", "fourcc": None,
           "focus_requested": 515., "focus_raw": 0., "autofocus_raw": 0., "zoom_raw": 0.}
    cap.update(capture)
    return {"capture": cap, "purpose": "provisional"}


def meta(**kw):
    m = {"actual_resolution": [W, H], "backend": "msmf", "fourcc": None,
         "focus_raw": 0., "autofocus_raw": 0., "zoom_raw": 0.}
    m.update(kw)
    return m


FOCUS_OK = {"auto_requested": False, "auto_set_ok": True, "focus_set_ok": True,
            "focus_requested": 515.}


class GateTests(unittest.TestCase):
    def gate(self, **kw):
        args = dict(mode="live", calibration=calibration(), record=record(), meta=meta(),
                    focus_result=FOCUS_OK)
        args.update(kw)
        return provisional_gate(**args)

    def test_zero_readbacks_are_not_evidence(self):
        g = self.gate()
        self.assertTrue(g["allowed"])
        self.assertIn("仮校正", g["status"])
        self.assertIn("参考値", g["status"])
        self.assertEqual(sum("0（読取不可の可能性）" in n for n in g["notes"]), 3)

    def test_any_mismatch_switches_to_pixels(self):
        cases = {"解像度": dict(meta=meta(actual_resolution=[1920, 1080])),
                 "取得方式": dict(meta=meta(backend="dshow")),
                 "焦点要求値": dict(focus_result=dict(FOCUS_OK, focus_requested=525.)),
                 "手動焦点": dict(focus_result=dict(FOCUS_OK, focus_set_ok=False)),
                 "焦点読取値": dict(meta=meta(focus_raw=40.)),
                 "条件記録": dict(record=None),
                 "校正": dict(calibration=None)}
        for word, kw in cases.items():
            g = self.gate(**kw)
            self.assertFalse(g["allowed"], word)
            self.assertIn("画素診断", g["status"])
            self.assertTrue(any(word in r for r in g["reasons"]), (word, g["reasons"]))
        auto = self.gate(focus_result={"auto_requested": True, "auto_set_ok": True})
        self.assertFalse(auto["allowed"])

    def test_saved_and_synthetic(self):
        g = self.gate(mode="saved", record=None, focus_result=None)
        self.assertTrue(g["allowed"])
        self.assertTrue(any("照合できません" in n for n in g["notes"]))
        self.assertFalse(self.gate(mode="saved", meta=meta(actual_resolution=[1280, 720]))["allowed"])
        self.assertIn("仮想校正", self.gate(mode="synthetic")["status"])
        self.assertEqual(calibration_kind({"purpose": "c1"}), "C1用校正")
        self.assertEqual(calibration_kind({}), "校正の種類 記録なし")


def fake_result(present, base="marker:0", target="marker:1", rel=None, center=(10., 10.)):
    ents = {}
    dets = []
    for n, i in enumerate(present):
        ents[f"marker:{i}"] = {"key": f"marker:{i}", "kind": "marker", "id": i, "status": "画素診断",
                               "center_uv_px": list(center)}
        dets.append({"id": i, "mean_edge_px": 100.})
    return {"entities": ents, "detections": dets, "base": base, "target": target, "relative": rel}


class StabilityTests(unittest.TestCase):
    def test_rate_jitter_and_window(self):
        s = Stability(4)
        for n, present in enumerate(([0, 1], [0], [0, 1], [0])):
            s.update(fake_result(present, center=(10. + n, 10.)))
        e0, e1 = s.entity_summary("marker:0"), s.entity_summary("marker:1")
        self.assertEqual((e0["rate"], e1["rate"]), (1.0, 0.5))
        self.assertAlmostEqual(e0["center_jitter_px"], math.sqrt(1.25))
        s.update(fake_result([1]))
        self.assertEqual(s.entity_summary("marker:0")["seen"], 3)
        with self.assertRaises(ValueError):
            s.resize(1)

    def test_relative_series_restarts_on_new_pair(self):
        s = Stability(10)
        rel = {"xyz_mm": [1, 0, 0], "distance_mm": 1., "direction_rad": 0., "yaw_rad": 0.,
               "rotation_angle_rad": 0.}
        for _ in range(3):
            s.update(fake_result([0, 1], rel=rel))
        self.assertEqual(s.relative_summary()["metric_frames"], 3)
        s.update(fake_result([0, 1], target="marker:2", rel=rel))
        self.assertEqual(s.relative_summary()["metric_frames"], 1)

    def test_circular_std_across_180(self):
        a = math.radians
        self.assertLess(_circular_std_deg([a(179), a(-179)]), 1.5)
        self.assertAlmostEqual(_circular_std_deg([a(10)] * 3), 0., places=6)


class SessionTests(unittest.TestCase):
    def test_synthetic_relative_and_records(self):
        image, cal, config = synthetic_setup(3, target_yaw_deg=30.)
        s = LayoutSession(config, window=5)
        s.set_calibration(cal)
        s.select("set:AGV1", "set:パレット1")
        for _ in range(3):
            r = s.process(image, mode="synthetic")
        np.testing.assert_allclose(r["relative"]["xyz_mm"], (230, -40, 150), atol=5.)
        self.assertAlmostEqual(math.degrees(r["relative"]["yaw_rad"]), 30, delta=1.)
        self.assertEqual(r["stability"]["relative"]["metric_frames"], 3)
        s.set_calibration(None)                    # a later change does not rewrite this frame's record
        self.assertEqual(s.report(r)["calibration"]["calibration_id"], "demo")
        s.set_config(config)                       # any settings change restarts statistics
        self.assertEqual(len(s.stability.frames), 0)
        rep = s.report(r)
        json.dumps(rep, allow_nan=False)
        for k in META_KEYS:
            self.assertIn(k, rep)
        self.assertIn("C1", rep["notice"])
        text = csv_text(rep)
        self.assertTrue(text.startswith("区分,キー,ID"))
        self.assertIn("set:パレット1", text)
        from PIL import Image
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d) / "snap"
            save_snapshot(folder, image, Image.new("RGB", (8, 8)), rep)
            self.assertEqual(sorted(p.name for p in folder.iterdir()),
                             ["measurements.csv", "preview.png", "raw.png", "report.json"])
            with self.assertRaises(FileExistsError):
                save_snapshot(folder, image, Image.new("RGB", (8, 8)), rep)
            bad = dict(rep, bad=float("nan"))
            with self.assertRaises(ValueError):
                save_snapshot(Path(d) / "nan", image, Image.new("RGB", (8, 8)), bad)
            self.assertEqual(sorted(p.name for p in Path(d).iterdir()), ["snap"])

    def test_live_like_report_feeds_calibration_record(self):
        from vision.aruco_calibration_record import snapshot_conditions
        image, _, config = synthetic_setup(1)
        s = LayoutSession(config)
        m = meta(source="live_unverified", actual_resolution=[1280, 720])
        r = s.process(image, mode="live", meta=m, focus_result=FOCUS_OK)
        self.assertFalse(r["gate"]["allowed"])
        cond = snapshot_conditions(json.loads(json.dumps(s.report(r))))
        self.assertEqual(cond["focus_requested"], 515.)
        self.assertEqual(cond["backend"], "msmf")

    def test_load_calibration_binds_record_to_npz(self):
        from vision.aruco_calibration_record import build_record
        buf = io.BytesIO()
        np.savez(buf, camera_matrix=K, dist_coeffs=np.zeros((1, 5)), image_width=np.int64(W),
                 image_height=np.int64(H), rms=np.float64(0.4))
        data = buf.getvalue()
        summary = {"conditions": {"backend": "msmf", "fourcc": None, "focus_requested": 515.,
                                  "focus_raw": 0., "autofocus_raw": 0., "zoom_raw": 0.},
                   "resolution": [W, H], "rms_px": 0.4, "used": ["a"], "rejected_no_board": [],
                   "per_image_rms_px": {"a": 0.4}, "board": {"type": "charuco"}}
        rec = build_record(data, summary, camera_id="DW50", calibration_id="prov-1",
                           purpose="provisional")
        with tempfile.TemporaryDirectory() as d:
            npz, js = Path(d) / "c.npz", Path(d) / "c.json"
            npz.write_bytes(data)
            js.write_text(json.dumps(rec), encoding="utf-8")
            cal, loaded = load_calibration(npz, js, max_rms_px=1.)
            self.assertEqual(loaded["purpose"], "provisional")
            self.assertEqual(cal.source_digest, hashlib.sha256(data).hexdigest())
            g = provisional_gate(mode="live", calibration=cal, record=loaded, meta=meta(),
                                 focus_result=FOCUS_OK)
            self.assertTrue(g["allowed"])
            self.assertIn("仮校正", g["status"])
            cal2, none = load_calibration(npz, None, max_rms_px=1.)
            self.assertIsNone(none)
            self.assertFalse(provisional_gate(mode="live", calibration=cal2, meta=meta(),
                                              focus_result=FOCUS_OK)["allowed"])
            npz.write_bytes(data + b"x")
            with self.assertRaises(ValueError):
                load_calibration(npz, js, max_rms_px=1.)
            with self.assertRaises(ValueError):
                load_calibration(Path(d) / "c.npz", js, max_rms_px=0.1)
        with self.assertRaises(ValueError):
            build_record(data, summary, camera_id="x", calibration_id="y", purpose="formal")


class CaptureTests(unittest.TestCase):
    def test_live_source_requires_approval(self):
        from vision.layout_capture import LiveSource
        with self.assertRaises(PermissionError):
            LiveSource(1, approved=False)

    def test_worker_processes_and_routes_focus(self):
        from vision.layout_capture import CaptureWorker
        image, _, config = synthetic_setup(1)
        calls = []

        class Fake:
            mode, description = "live", "fake"
            closed = False

            def read(self):
                time.sleep(0.01)
                return image.copy()

            def metadata(self, frame):
                return meta(actual_resolution=[frame.shape[1], frame.shape[0]])

            def focus(self, *, auto, value=None):
                calls.append((auto, value))
                return dict(FOCUS_OK, focus_requested=value)

            def close(self):
                Fake.closed = True

        w = CaptureWorker(Fake, LayoutSession(config), focus=500.).start()
        w.request_focus(auto=False, value=510.)
        deadline = time.time() + 10
        item = None
        while time.time() < deadline:
            item = w.take() or item
            if item is not None and calls[-1:] == [(False, 510.)] and \
                    item[1]["focus_request_result"]["focus_requested"] == 510.:
                break
            time.sleep(0.02)
        w.stop()
        self.assertEqual(calls[:2], [(False, 500.), (False, 510.)])
        self.assertEqual(item[1]["focus_request_result"]["focus_requested"], 510.)
        self.assertTrue(Fake.closed)

    def test_worker_reports_errors_and_releases(self):
        from vision.layout_capture import CaptureWorker
        closed = []

        class Broken:
            mode, description = "saved", "broken"

            def read(self):
                raise RuntimeError("camera read failed")

            def close(self):
                closed.append(True)

        w = CaptureWorker(Broken, LayoutSession()).start()
        w.thread.join(5)
        self.assertIn("camera read failed", w.error)
        self.assertEqual(closed, [True])


def font():
    from PIL import ImageFont
    path = Path("C:/Windows/Fonts/meiryo.ttc")
    return ImageFont.truetype(str(path), 16) if path.is_file() else ImageFont.load_default()


class DrawTests(unittest.TestCase):
    def test_view_regions_and_topdown(self):
        from vision.layout_draw import hit_test, render_topdown, render_view
        image, cal, config = synthetic_setup(1)
        s = LayoutSession(config)
        s.set_calibration(cal)
        s.select("set:AGV1", "marker:0")
        r = s.process(image, mode="synthetic")
        before = image.copy()
        view, scale, regions = render_view(image, r, (640, 640), font(), calibration=cal)
        np.testing.assert_array_equal(image, before)        # original never drawn on
        self.assertEqual(view.size, (640, 360))
        self.assertAlmostEqual(scale, 0.5)
        row = next(x for x in r["detections"] if x["id"] == 0)
        u, v = (c * scale for c in row["center_uv_px"])
        self.assertEqual(hit_test(regions, u, v), "marker:0")
        self.assertIsNone(hit_test(regions, 1, 1))
        top = render_topdown(r, (400, 300), font())
        self.assertEqual(top.size, (400, 300))
        s.set_calibration(None)
        r2 = s.process(image, mode="synthetic")
        render_view(image, r2, (640, 360), font())
        render_topdown(r2, (400, 300), font())

    def test_measurement_text(self):
        from vision.layout_app import measurement_text
        image, cal, config = synthetic_setup(3)
        s = LayoutSession(config)
        s.set_calibration(cal)
        s.select("set:AGV1", "set:パレット1")
        s.process(image, mode="synthetic")
        text = measurement_text(s.process(image, mode="synthetic"))
        self.assertIn("参考値", text)
        self.assertIn("距離", text)
        self.assertIn("俯角", text)
        self.assertIn("ばらつき", text)
        s.set_calibration(None)
        self.assertIn("画素診断", measurement_text(s.process(image, mode="synthetic")))


class AppSmokeTests(unittest.TestCase):
    def test_gui_runs_synthetic_and_saves(self):
        import tkinter as tk
        from vision.layout_app import LayoutApp
        try:
            root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(f"Tk unavailable: {exc}")
        root.withdraw()
        try:
            with tempfile.TemporaryDirectory() as d:
                path = Path("C:/Windows/Fonts/meiryo.ttc")
                if not path.is_file():
                    self.skipTest("font not available")
                app = LayoutApp(root, font_path=path, output=d)
                with self.assertRaises(PermissionError):
                    app.source_var.set("camera")
                    app._open_factory()
                app.source_var.set("synthetic")
                app.start()
                app.session.select("set:AGV1", "set:パレット1")
                deadline = time.time() + 15
                while time.time() < deadline and (app.last is None or app.last[1]["relative"] is None):
                    root.update()
                    time.sleep(0.03)
                self.assertIsNotNone(app.last)
                self.assertIn("参考値", app.measure_text.get())
                self.assertTrue(app.list_tree.get_children())
                app.save()
                self.assertIn("保存しました", app.message.get())
                self.assertEqual(len([p for p in Path(d).iterdir() if p.is_dir()]), 1)
                app.stop()
                self.assertIsNone(app.session.calibration)   # synthetic calibration removed
                self.assertEqual(app.session.config, LayoutConfig())
        finally:
            root.destroy()


if __name__ == "__main__":
    unittest.main()
