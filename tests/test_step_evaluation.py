"""C1/C2 offline evaluation: synthetic files only, no camera or device access."""
import csv
import io
import json
import math
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
import cv2
import numpy as np
from vision.aruco_monitor_record import write_new_files
from vision.frames import inv_T, make_T, rot_z
from vision.step_evaluation import (c1_move, c1_quality, compare_series, evaluate_c2,
    load_series, run_c1, run_c2, series_stats, write_outputs)
from tests.test_aruco_monitor_records import FOCUS, chess_image

ROOT = Path(__file__).resolve().parent.parent
LIVE = {"source": "live_unverified", "actual_resolution": [1280, 720], "backend": "dshow",
        "fourcc": "MJPG", "focus_raw": 30.0, "autofocus_raw": 0.0}
K = np.array([[900., 0, 640], [0, 900., 360], [0, 0, 1]])


def write_npz(path, fx=900., fy=900., rms=0.4, mean_err=0.35, size=(1280, 720), skew=0.):
    k = np.array([[fx, skew, 640.], [0, fy, 360.], [0, 0, 1.]])
    np.savez(path, camera_matrix=k, dist_coeffs=np.zeros((1, 5)),
             image_width=np.int64(size[0]), image_height=np.int64(size[1]),
             rms=np.float64(rms), mean_reprojection_error=np.float64(mean_err))
    return path


def live_report(**extra):
    r = dict(LIVE, focus_request_result=dict(FOCUS))
    r.update(extra)
    return r


def write_folder(root, name, report, image=None):
    folder = Path(root) / name
    folder.mkdir(parents=True)
    raw = b"not read" if image is None else cv2.imencode(".png", image)[1].tobytes()
    (folder / "raw.png").write_bytes(raw)
    (folder / "report.json").write_text(json.dumps(report), encoding="utf-8")
    return folder


def group(T, ids=(0, 1, 2, 3), status="診断用推定", revision="r1"):
    row = {"status": status, "markers": [{"id": i} for i in ids],
           "rms_px": 0.2, "max_error_px": 0.4}
    if status == "診断用推定":
        row.update(T_cam_board=np.asarray(T).tolist(), pose_revision=revision)
    return row


T_CAM_BASE = make_T(rot_z(0.3) @ np.array([[1., 0, 0], [0, -1, 0], [0, 0, -1]]), (40., -20., 900.))


def c2_report(T_base_target, *, sha="a" * 64, metric=True, groups=None):
    groups = groups if groups is not None else {
        "station_A": group(T_CAM_BASE, (200, 201, 202, 203)),
        "pallet_1": group(T_CAM_BASE @ T_base_target)}
    return live_report(metric_enabled=metric, resolution=[1280, 720], groups=groups,
                       record={"captured_at_utc": "2026-12-16T00:00:00+00:00",
                               "calibration": {"sha256": sha},
                               "geometry": {"sha256": "b" * 64},
                               "detector": {"corner_refinement": "none"},
                               "lift_states": {}})


def series_dir(root, name, poses, **kw):
    return [write_folder(Path(root) / name, f"{i:03d}", c2_report(T, **kw))
            for i, T in enumerate(poses)]


def pose(x=0., y=0., z=0., yaw_deg=0.):
    return make_T(rot_z(math.radians(yaw_deg)), (x, y, z))


class C1Tests(unittest.TestCase):
    def test_quality_values_and_open_interpretation(self):
        with TemporaryDirectory() as d:
            q = c1_quality(write_npz(Path(d) / "c.npz", fx=1000., fy=1004., rms=0.6))
        self.assertAlmostEqual(q["fx_fy_diff_percent"], 4 / 1002 * 100)
        by = {c["definition"]: c for c in q["checks"]}
        self.assertFalse(by["全体RMS（calibrateCameraの戻り値）"]["within_computed"])
        self.assertTrue(by["画像ごとRMSの平均"]["within_computed"])
        self.assertTrue(by["|fx-fy| / ((fx+fy)/2) × 100"]["within_computed"])
        for c in q["checks"]:
            self.assertIsNone(c["formal_result"])
            self.assertEqual(c["interpretation"], "要確認")
        self.assertEqual(q["calibration"]["file_name"], "c.npz")

    def test_quality_rejects_invalid_npz(self):
        with TemporaryDirectory() as d:
            with self.assertRaises(ValueError):
                c1_quality(write_npz(Path(d) / "s.npz", skew=1.))
            bad = Path(d) / "x.npz"
            bad.write_bytes(b"not an npz")
            with self.assertRaises(Exception):
                c1_quality(bad)

    def move_folders(self, d, shift=(0., 0., 100.), far_extra=None, blank=False):
        r, _ = cv2.Rodrigues(np.radians([8., -6., 2.]))
        t = np.array([-130., -80., 600.])
        near = chess_image(K, r, t)
        far = np.full_like(near, 255) if blank else chess_image(K, r, t + np.array(shift))
        a = write_folder(d, "near", live_report(), cv2.cvtColor(near, cv2.COLOR_GRAY2BGR))
        b = write_folder(d, "far", live_report(**(far_extra or {})),
                         cv2.cvtColor(far, cv2.COLOR_GRAY2BGR))
        return a, b

    def test_move_100mm_recovered(self):
        with TemporaryDirectory() as d:
            near, far = self.move_folders(d)
            m = c1_move(near, far, write_npz(Path(d) / "c.npz"), inner_corners=(9, 6), square_mm=28.)
        self.assertAlmostEqual(m["displacement_3d_mm"], 100., delta=0.5)
        self.assertAlmostEqual(m["depth_difference_mm"], 100., delta=0.5)
        self.assertLess(m["board_rotation_change_deg"], 0.1)
        self.assertTrue(all(c["within_computed"] for c in m["checks"]))

    def test_move_abnormal_inputs(self):
        with TemporaryDirectory() as d:
            near, far = self.move_folders(d)
            with self.assertRaisesRegex(ValueError, "differs from calibration"):
                c1_move(near, far, write_npz(Path(d) / "c.npz", size=(3840, 2160)),
                        inner_corners=(9, 6), square_mm=28.)
        with TemporaryDirectory() as d:
            near, far = self.move_folders(d, blank=True)
            with self.assertRaisesRegex(ValueError, "calibration board not found"):
                c1_move(near, far, write_npz(Path(d) / "c.npz"), inner_corners=(9, 6), square_mm=28.)
        with TemporaryDirectory() as d:
            near, far = self.move_folders(d, far_extra={"focus_raw": 40.0})
            with self.assertRaisesRegex(ValueError, "capture conditions differ"):
                c1_move(near, far, write_npz(Path(d) / "c.npz"), inner_corners=(9, 6), square_mm=28.)

    def test_run_c1_requires_complete_move_arguments(self):
        with TemporaryDirectory() as d:
            npz = write_npz(Path(d) / "c.npz")
            self.assertIsNone(run_c1(npz)["move"])
            with self.assertRaises(ValueError):
                run_c1(npz, near=Path(d), far=None)


class C2StatisticsTests(unittest.TestCase):
    def test_repeat_statistics_match_numpy(self):
        offs = np.array([[0., 0, 0], [.2, -.1, .05], [-.2, .1, 0], [.4, 0, -.05], [-.4, 0, 0]])
        with TemporaryDirectory() as d:
            folders = series_dir(d, "s", [pose(100 + a, 50 + b, c) for a, b, c in offs])
            s = series_stats(load_series(folders, "pallet_1", "station_A")["samples"])
        P = offs + [100, 50, 0]
        np.testing.assert_allclose(s["position_mm"]["mean"], P.mean(0), atol=1e-6)
        np.testing.assert_allclose(s["position_mm"]["std_ddof1"], P.std(0, ddof=1), atol=1e-6)
        np.testing.assert_allclose(s["position_mm"]["min"], P.min(0), atol=1e-6)
        np.testing.assert_allclose(s["position_mm"]["max"], P.max(0), atol=1e-6)
        dev = np.linalg.norm(P - P.mean(0), axis=1)
        self.assertAlmostEqual(s["deviation_3d_mm"]["max"], dev.max(), places=6)
        self.assertEqual(s["n"], 5)
        self.assertEqual(s["marker_count"], {"min": 4, "max": 4})

    def test_yaw_statistics_across_pi(self):
        yaws = [179.9, -179.9, 180.0, 179.95]
        with TemporaryDirectory() as d:
            s = series_stats(load_series(series_dir(d, "s", [pose(yaw_deg=y) for y in yaws]),
                                         "pallet_1", "station_A")["samples"])
        y = s["yaw_deg"]
        self.assertAlmostEqual(abs(y["circular_mean"]), 179.9875, places=4)
        self.assertAlmostEqual(y["max_abs_deviation"], 0.1125, places=4)
        self.assertLess(s["orientation_deviation_deg"]["max"], 0.12)

    def test_single_sample_has_no_std(self):
        with TemporaryDirectory() as d:
            s = series_stats(load_series(series_dir(d, "s", [pose()]), "pallet_1")["samples"])
        self.assertIsNone(s["position_mm"]["std_ddof1"])
        self.assertIsNone(s["deviation_3d_mm"]["rms_ddof1"])

    def test_camera_frame_when_no_base(self):
        with TemporaryDirectory() as d:
            x = load_series(series_dir(d, "s", [pose(10, 20, 30)]), "pallet_1")["samples"][0]
        np.testing.assert_allclose(x["xyz_mm"], (T_CAM_BASE @ pose(10, 20, 30))[:3, 3], atol=1e-9)


class C2ComparisonTests(unittest.TestCase):
    def run_compare(self, kind, before, after):
        with TemporaryDirectory() as d:
            series = {"before": series_dir(d, "before", before), "after": series_dir(d, "after", after)}
            return evaluate_c2(series, "pallet_1", "station_A", [(kind, "before", "after")])

    def test_translation_in_base_frame(self):
        r = self.run_compare("translation", [pose(100, 50, 0, 30)] * 3,
                             [pose(100 + 60, 50 + 80, 0, 30)] * 3)
        c = r["comparisons"][0]
        self.assertAlmostEqual(c["distance_3d_mm"], 100., places=6)
        self.assertAlmostEqual(c["distance_xy_mm"], 100., places=6)
        np.testing.assert_allclose(c["delta_mm"], [60, 80, 0], atol=1e-6)
        self.assertTrue(all(x["within_computed"] for x in c["checks"]))
        self.assertTrue(all(x["formal_result"] is None for x in c["checks"]))

    def test_rotation_sign_and_magnitude(self):
        for target, sign in ((90., 1), (-90., -1)):
            c = self.run_compare("rotation", [pose(yaw_deg=10.)] * 2,
                                 [pose(yaw_deg=10. + target)] * 2)["comparisons"][0]
            self.assertAlmostEqual(c["yaw_difference_deg"], 90. * sign, places=6)
            self.assertAlmostEqual(c["rotation_3d_deg"], 90., places=6)
            self.assertTrue(all(x["within_computed"] for x in c["checks"]))

    def test_rotation_out_of_tolerance(self):
        c = self.run_compare("rotation", [pose()] * 2, [pose(yaw_deg=89.)] * 2)["comparisons"][0]
        self.assertFalse(any(x["within_computed"] for x in c["checks"]))

    def test_occlusion_reports_values_without_judgement(self):
        with TemporaryDirectory() as d:
            full = series_dir(d, "full", [pose()] * 2)
            hidden = [write_folder(Path(d) / "hidden", f"{i}", c2_report(None, groups={
                "station_A": group(T_CAM_BASE, (200, 201, 202, 203)),
                "pallet_1": group(T_CAM_BASE @ pose(.1 * i), ids=(0, 1))})) for i in range(2)]
            r = evaluate_c2({"full": full, "hidden": hidden}, "pallet_1", "station_A",
                            [("occlusion", "full", "hidden")])
        c = r["comparisons"][0]
        self.assertEqual(c["spread_comparison"]["after_marker_count"], {"min": 2, "max": 2})
        pos, ori, note = c["checks"]
        # Provisional rule: the occluded series meets the normal repeat criteria.
        self.assertAlmostEqual(pos["value"], 0.05, places=6)
        self.assertTrue(pos["within_computed"])
        self.assertTrue(ori["within_computed"])
        self.assertIsNone(note["within_computed"])
        self.assertTrue(all(x["provisional_adopted"] and x["formal_result"] is None
                            for x in c["checks"]))
        self.assertEqual(note["interpretation"], "未確定")

    def test_repeat_checks_list_every_candidate_as_undetermined(self):
        r = self.run_compare("translation", [pose()] * 3, [pose(100)] * 3)
        checks = r["series"]["before"]["checks"]
        self.assertEqual(len(checks), 8)
        self.assertTrue(all(c["interpretation"] == "未確定" and c["formal_result"] is None
                            for c in checks))
        self.assertEqual(r["series"]["before"]["procedure_repeat_count"], 10)


class ProvisionalDefinitionTests(unittest.TestCase):
    """User's provisional choices (2026-12-16) are flagged; all candidates stay."""
    def adopted(self, checks):
        return [c["definition"] for c in checks if c["provisional_adopted"]]

    def test_flags_match_the_recorded_decision(self):
        with TemporaryDirectory() as d:
            q = c1_quality(write_npz(Path(d) / "c.npz"))
            series = {"a": series_dir(d, "a", [pose()] * 2),
                      "b": series_dir(d, "b", [pose(100, yaw_deg=90)] * 2)}
            r = evaluate_c2(series, "pallet_1", "station_A",
                            [("translation", "a", "b"), ("rotation", "a", "b")])
        self.assertEqual(self.adopted(q["checks"]),
                         ["全体RMS（calibrateCameraの戻り値）", "|fx-fy| / ((fx+fy)/2) × 100"])
        self.assertEqual(len(q["checks"]), 3)
        self.assertEqual(self.adopted(r["series"]["a"]["checks"]),
                         ["3次元偏差（平均からの距離）の最大", "平均姿勢からの3次元角度偏差の最大"])
        self.assertEqual(len(r["series"]["a"]["checks"]), 8)
        t, rot = r["comparisons"]
        self.assertEqual(self.adopted(t["checks"]), ["平均位置の水平面(xy)内距離"])
        self.assertEqual(self.adopted(rot["checks"]), ["yaw差の大きさ（符号は別記録）"])
        for c in q["checks"] + t["checks"] + rot["checks"]:
            self.assertIsNone(c["formal_result"])
            self.assertEqual(c["provisional_note"] is not None, c["provisional_adopted"])

    def test_c1_move_adopts_3d_displacement(self):
        with TemporaryDirectory() as d:
            near, far = C1Tests.move_folders(None, d)
            m = c1_move(near, far, write_npz(Path(d) / "c.npz"), inner_corners=(9, 6), square_mm=28.)
        self.assertEqual(self.adopted(m["checks"]), ["ボード原点の3次元移動量"])


class C2AbnormalTests(unittest.TestCase):
    def test_exclusions_are_listed_with_reasons(self):
        with TemporaryDirectory() as d:
            ok = write_folder(d, "0", c2_report(pose()))
            gate = write_folder(d, "1", c2_report(pose(), metric=False))
            lost = write_folder(d, "2", c2_report(None, groups={
                "station_A": group(T_CAM_BASE, (200, 201, 202, 203))}))
            failed = write_folder(d, "3", c2_report(None, groups={
                "station_A": group(T_CAM_BASE, (200, 201, 202, 203)),
                "pallet_1": dict(group(None, status="推定不可"), reason="ambiguous planar pose")}))
            mixed = write_folder(d, "4", c2_report(None, groups={
                "station_A": group(T_CAM_BASE, (200, 201, 202, 203)),
                "pallet_1": group(T_CAM_BASE, revision="r2")}))
            r = load_series([ok, gate, lost, failed, mixed], "pallet_1", "station_A")
        self.assertEqual([s["folder"] for s in r["samples"]], ["0"])
        reasons = {e["folder"]: e["reason"] for e in r["excluded"]}
        self.assertIn("計測ゲート不許可", reasons["1"])
        self.assertIn("未検出", reasons["2"])
        self.assertIn("ambiguous planar pose", reasons["3"])
        self.assertIn("incompatible poses", reasons["4"])

    def test_provenance_mismatch_raises(self):
        with TemporaryDirectory() as d:
            a = write_folder(d, "0", c2_report(pose()))
            b = write_folder(d, "1", c2_report(pose(), sha="c" * 64))
            with self.assertRaisesRegex(ValueError, "provenance differs"):
                load_series([a, b], "pallet_1", "station_A")
        with TemporaryDirectory() as d:
            s1 = series_dir(d, "s1", [pose()])
            s2 = series_dir(d, "s2", [pose()], sha="c" * 64)
            with self.assertRaisesRegex(ValueError, "different provenance"):
                evaluate_c2({"s1": s1, "s2": s2}, "pallet_1", "station_A")

    def test_capture_condition_mismatch_raises(self):
        with TemporaryDirectory() as d:
            a = write_folder(d, "0", c2_report(pose()))
            rep = c2_report(pose())
            rep["focus_raw"] = 31.0
            b = write_folder(d, "1", rep)
            with self.assertRaisesRegex(ValueError, "capture conditions differ"):
                load_series([a, b], "pallet_1", "station_A")

    def test_invalid_requests(self):
        with TemporaryDirectory() as d:
            s = series_dir(d, "s", [pose()])
            empty = [write_folder(d, "x", c2_report(pose(), metric=False))]
            with self.assertRaises(ValueError):
                evaluate_c2({"s": s}, "pallet_1", "pallet_1")
            with self.assertRaises(ValueError):
                evaluate_c2({"s": s}, "pallet_1", "station_A", [("translation", "s", "missing")])
            with self.assertRaises(ValueError):
                evaluate_c2({"s": s, "e": empty}, "pallet_1", "station_A", [("translation", "s", "e")])
            with self.assertRaises(ValueError):
                evaluate_c2({}, "pallet_1")
        stats = {"mean_T": np.eye(4).tolist(), "yaw_deg": None}
        with self.assertRaises(ValueError):
            compare_series(stats, stats, "scale")


class OutputTests(unittest.TestCase):
    def test_outputs_written_once_and_parse(self):
        with TemporaryDirectory() as d:
            series = {"a": series_dir(d, "a", [pose()] * 2), "b": series_dir(d, "b", [pose(100)] * 2)}
            result = run_c2(series, "pallet_1", "station_A", [("translation", "a", "b")])
            prefix = Path(d) / "out" / "c2"
            prefix.parent.mkdir()
            paths = write_outputs(prefix, result)
            self.assertEqual(sorted(p.name for p in paths),
                             ["c2.json", "c2_checks.csv", "c2_record.md", "c2_samples.csv"])
            data = json.loads((prefix.parent / "c2.json").read_text(encoding="utf-8"))
            self.assertIsNone(data["formal_result"])
            self.assertEqual(data["reference"]["version"], "2026年12月16日版")
            rows = list(csv.DictReader(io.StringIO(
                (prefix.parent / "c2_checks.csv").read_text(encoding="utf-8-sig"))))
            self.assertEqual(len(rows), 8 * 2 + 2)
            md = (prefix.parent / "c2_record.md").read_text(encoding="utf-8")
            self.assertIn("（人が記入）", md)
            self.assertNotIn(str(Path(d)), md + json.dumps(data, ensure_ascii=False))
            before = (prefix.parent / "c2.json").read_bytes()
            with self.assertRaises(FileExistsError):
                write_outputs(prefix, result)
            self.assertEqual((prefix.parent / "c2.json").read_bytes(), before)

    def test_nan_value_writes_nothing(self):
        with TemporaryDirectory() as d:
            npz = write_npz(Path(d) / "c.npz")
            result = run_c1(npz)
            result["quality"]["rms_px"] = float("nan")
            with self.assertRaises(ValueError):
                write_outputs(Path(d) / "c1", result)
            self.assertEqual(sorted(p.name for p in Path(d).iterdir()), ["c.npz"])

    def test_write_new_files_removes_partial_output(self):
        with TemporaryDirectory() as d:
            files = {Path(d) / "a.txt": b"a", Path(d) / "missing" / "b.txt": b"b"}
            with self.assertRaises(FileNotFoundError):
                write_new_files(files)
            self.assertEqual(list(Path(d).iterdir()), [])

    def test_cli_c2_and_refuses_existing_prefix(self):
        with TemporaryDirectory() as d:
            series_dir(d, "a", [pose()] * 2)
            series_dir(d, "b", [pose(yaw_deg=90)] * 2)
            cmd = [sys.executable, "-m", "vision.step_evaluation", "c2", "--target", "pallet_1",
                   "--base", "station_A", "--series", "a", str(Path(d) / "a"),
                   "--series", "b", str(Path(d) / "b"), "--compare", "rotation", "a", "b",
                   "--output-prefix", str(Path(d) / "r")]
            first = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=60)
            self.assertEqual(first.returncode, 0, first.stderr)
            self.assertTrue((Path(d) / "r_samples.csv").is_file())
            second = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=60)
            self.assertEqual(second.returncode, 1)
            self.assertIn("error:", second.stderr)


if __name__ == "__main__":
    unittest.main()
