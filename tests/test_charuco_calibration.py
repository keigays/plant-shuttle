"""ChArUco calibration board support: synthetic images only, no camera access."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
import cv2
import numpy as np
from vision.aruco_calibration_record import (Charuco, Chessboard, board_from_args,
    build_record, calibrate_snapshots, collect_snapshots)
from vision.calibration import load_legacy_intrinsics
from vision.charuco_board_image import page_image
from vision.step_evaluation import c1_move, run_c1
from tests.test_step_evaluation import K, live_report, write_folder, write_npz

ROOT = Path(__file__).resolve().parent.parent
SPEC = dict(squares=(7, 10), square_mm=25., marker_mm=18., dictionary="DICT_5X5_100")


def charuco_view(board, r, t, size=(1280, 720), ppm=8, pad=40, cover=None):
    """Project the board through K; cover=(x0,y0,x1,y1) in board mm is blanked."""
    sx, sy = board.squares
    w, h = round(sx * board.square_mm * ppm), round(sy * board.square_mm * ppm)
    pattern = board.board.generateImage((w, h), marginSize=0, borderBits=1)
    pattern = cv2.copyMakeBorder(pattern, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=255)
    if cover is not None:
        x0, y0, x1, y1 = (round(v * ppm) + pad for v in cover)
        pattern[y0:y1, x0:x1] = 255
    s = np.array([[1 / ppm, 0, (0.5 - pad) / ppm], [0, 1 / ppm, (0.5 - pad) / ppm], [0, 0, 1]])
    H = K @ np.column_stack([r[:, 0], r[:, 1], t]) @ s
    return cv2.warpPerspective(pattern, H, size, flags=cv2.INTER_LINEAR, borderValue=255)


def views(n, seed=5):
    rng = np.random.default_rng(seed)
    out = []
    for _ in range(n):
        ang = np.radians([rng.uniform(-30, 30), rng.uniform(-30, 30), rng.uniform(-10, 10)])
        r, _ = cv2.Rodrigues(ang)
        t = np.array([rng.uniform(-110, -60), rng.uniform(-150, -100), rng.uniform(650, 800)])
        out.append((r, t))
    return out


def write_views(root, board, poses, **kw):
    for i, (r, t) in enumerate(poses):
        image = cv2.cvtColor(charuco_view(board, r, t, **kw), cv2.COLOR_GRAY2BGR)
        write_folder(root, f"{i:03d}", live_report(), image)
    return collect_snapshots(root)


class BoardSpecTests(unittest.TestCase):
    def test_teacher_dictionary_and_layout(self):
        b = Charuco(**SPEC)
        d = b.describe()
        self.assertEqual(d["dictionary"], "DICT_5X5_100")
        self.assertFalse(d["legacy_pattern"])
        self.assertEqual(len(b.board.getIds()), 35)
        self.assertEqual(len(b.board.getChessboardCorners()), 54)

    def test_invalid_specs_rejected(self):
        for kw, msg in ((dict(SPEC, dictionary="DICT_4X4_250"), "overlaps"),
                        (dict(SPEC, dictionary="DICT_4X4_50"), "overlaps"),
                        (dict(SPEC, dictionary="DICT_NOPE"), "unknown"),
                        (dict(SPEC, dictionary="cv2"), "unknown"),
                        (dict(SPEC, marker_mm=25.), "marker_mm"),
                        (dict(SPEC, marker_mm=0.), "marker_mm"),
                        (dict(SPEC, squares=(2, 10)), "3x3"),
                        (dict(SPEC, squares=(20, 20), dictionary="DICT_5X5_50"), "more markers")):
            with self.assertRaisesRegex(ValueError, msg, msg=kw):
                Charuco(**kw)
        for m in (5, 55, 12.0):
            with self.assertRaises(ValueError):
                Charuco(**SPEC, min_corners=m)

    def test_cli_board_arguments(self):
        def ns(**kw):
            base = dict(board="charuco", board_cols=None, board_rows=None, charuco_squares=[7, 10],
                        square_mm=25., marker_mm=18., dictionary="DICT_5X5_100", min_corners=12)
            return argparse.Namespace(**dict(base, **kw))
        self.assertIsInstance(board_from_args(ns()), Charuco)
        self.assertIsInstance(board_from_args(ns(board="chessboard", board_cols=9, board_rows=6)),
                              Chessboard)
        for bad in (ns(marker_mm=None), ns(square_mm=None), ns(charuco_squares=None),
                    ns(board="chessboard")):
            with self.assertRaises(ValueError):
                board_from_args(bad)


class DetectionTests(unittest.TestCase):
    board = Charuco(**SPEC)
    r, _ = cv2.Rodrigues(np.radians([10., -8., 3.]))
    t = np.array([-90., -125., 700.])

    def test_full_and_partly_hidden_board(self):
        full = self.board.detect(charuco_view(self.board, self.r, self.t))
        self.assertIsNotNone(full)
        self.assertEqual(len(full[0]), 54)
        half = self.board.detect(charuco_view(self.board, self.r, self.t, cover=(0, 0, 175, 120)))
        self.assertIsNotNone(half)
        self.assertLess(len(half[0]), 54)
        self.assertGreaterEqual(len(half[0]), 12)
        # Object points stay in the same board frame when part is hidden.
        self.assertTrue(np.all(half[0][:, 1] >= 100.))

    def test_reprojection_matches_projection(self):
        obj, img = self.board.detect(charuco_view(self.board, self.r, self.t))
        rv, _ = cv2.Rodrigues(self.r)
        proj, _ = cv2.projectPoints(obj, rv, self.t, K, np.zeros(5))
        # Synthetic smoke tolerance (small resampled markers), not a C1 criterion.
        d = (img - proj).reshape(-1, 2)
        self.assertLess(float(np.abs(d).max()), 1.0)
        self.assertLess(float(np.abs(d.mean(0)).max()), 0.15)

    def test_too_few_corners_or_blank(self):
        self.assertIsNone(self.board.detect(np.full((720, 1280), 255, np.uint8)))
        mostly = charuco_view(self.board, self.r, self.t, cover=(0, 0, 175, 215))
        self.assertIsNone(self.board.detect(mostly))

    def test_monitor_dictionary_does_not_see_board_markers(self):
        from vision.aruco_monitor_core import detect
        image = cv2.cvtColor(charuco_view(self.board, self.r, self.t), cv2.COLOR_GRAY2BGR)
        self.assertEqual(len(detect(image)), 0)


class CalibrationTests(unittest.TestCase):
    def test_charuco_calibration_npz_and_record(self):
        board = Charuco(**SPEC)
        with TemporaryDirectory() as root:
            folders = write_views(root, board, views(10))
            blank = write_folder(root, "zzz_blank", live_report(),
                                 np.full((720, 1280, 3), 255, np.uint8))
            data, summary = calibrate_snapshots(folders + [blank], board=board, min_images=8)
            self.assertEqual(summary["rejected_no_board"], ["zzz_blank"])
            self.assertEqual(summary["board"]["type"], "charuco")
            self.assertLess(summary["rms_px"], 0.5)
            npz = Path(root) / "c.npz"
            npz.write_bytes(data)
            cal = load_legacy_intrinsics(npz, camera_id="cam", calibration_id="ch",
                                         expected_resolution=(1280, 720), max_rms_px=1.)
            self.assertAlmostEqual(cal.intrinsics.fx, 900., delta=9.)
            self.assertAlmostEqual(cal.intrinsics.fy, 900., delta=9.)
            with np.load(npz, allow_pickle=False) as z:
                self.assertEqual(str(z["board_type"]), "charuco")
                self.assertEqual(str(z["dictionary"]), "DICT_5X5_100")
                self.assertEqual(z["charuco_squares"].tolist(), [7, 10])
                self.assertAlmostEqual(float(z["marker_size_mm"]), 18.)
            rec = build_record(data, summary, camera_id="cam", calibration_id="ch")
            self.assertEqual(rec["board"]["marker_mm"], 18.)
            self.assertEqual(set(rec["points_per_image"]), set(summary["used"]))
            json.dumps(rec, allow_nan=False)

    def test_calibration_cli_with_charuco(self):
        board = Charuco(**SPEC)
        with TemporaryDirectory() as d:
            caps = Path(d) / "caps"
            caps.mkdir()
            write_views(caps, board, views(8))
            base = [sys.executable, "-m", "vision.aruco_calibration_record", "--captures", str(caps),
                    "--camera-id", "cam", "--calibration-id", "ch", "--max-rms", "0.5",
                    "--min-images", "6", "--npz", str(Path(d) / "c.npz"),
                    "--record", str(Path(d) / "c.json")]
            missing = subprocess.run(base + ["--board", "charuco", "--charuco-squares", "7", "10",
                                             "--square-mm", "25"],
                                     cwd=ROOT, capture_output=True, text=True, timeout=120)
            self.assertNotEqual(missing.returncode, 0)
            self.assertIn("--marker-mm", missing.stderr)
            self.assertFalse((Path(d) / "c.npz").exists())
            ok = subprocess.run(base + ["--board", "charuco", "--charuco-squares", "7", "10",
                                        "--square-mm", "25", "--marker-mm", "18"],
                                cwd=ROOT, capture_output=True, text=True, timeout=120)
            self.assertEqual(ok.returncode, 0, ok.stderr)
            rec = json.loads((Path(d) / "c.json").read_text(encoding="utf-8"))
            self.assertEqual(rec["board"]["type"], "charuco")
            self.assertEqual(rec["board"]["dictionary"], "DICT_5X5_100")

    def test_chessboard_form_still_records_board(self):
        from tests.test_aruco_monitor_records import CalibrationRecordTests
        with TemporaryDirectory() as root:
            CalibrationRecordTests.write_snapshots(CalibrationRecordTests(), root)
            data, summary = calibrate_snapshots(collect_snapshots(root), inner_corners=(9, 6),
                                                square_mm=28., min_images=6)
            rec = build_record(data, summary, camera_id="cam", calibration_id="cb")
        self.assertEqual(rec["board"], {"type": "chessboard", "inner_corners": [9, 6],
                                        "square_mm": 28.})


class MoveTests(unittest.TestCase):
    def test_c1_move_with_charuco_partly_hidden(self):
        board = Charuco(**SPEC)
        r, _ = cv2.Rodrigues(np.radians([8., -6., 2.]))
        t = np.array([-90., -125., 650.])
        with TemporaryDirectory() as d:
            near = write_folder(d, "near", live_report(), cv2.cvtColor(
                charuco_view(board, r, t), cv2.COLOR_GRAY2BGR))
            far = write_folder(d, "far", live_report(), cv2.cvtColor(
                charuco_view(board, r, t + [0, 0, 100], cover=(0, 0, 90, 100)), cv2.COLOR_GRAY2BGR))
            npz = write_npz(Path(d) / "c.npz")
            m = c1_move(near, far, npz, board=board)
            result = run_c1(npz, near, far, board)
        # Synthetic 1280x720 smoke tolerance, not the teacher's 100 ± 2 mm.
        self.assertAlmostEqual(m["displacement_3d_mm"], 100., delta=1.0)
        self.assertAlmostEqual(m["depth_difference_mm"], 100., delta=1.0)
        self.assertLess(m["poses"][1]["points"], m["poses"][0]["points"])
        self.assertEqual(m["board"]["type"], "charuco")
        self.assertEqual(len(result["checks"]), 6)

    def test_c1_move_board_not_found(self):
        board = Charuco(**SPEC)
        with TemporaryDirectory() as d:
            blank = np.full((720, 1280, 3), 255, np.uint8)
            near = write_folder(d, "near", live_report(), blank)
            far = write_folder(d, "far", live_report(), blank)
            with self.assertRaisesRegex(ValueError, "calibration board not found"):
                c1_move(near, far, write_npz(Path(d) / "c.npz"), board=board)


class PrintPageTests(unittest.TestCase):
    def test_a4_page_scale_and_detectable(self):
        board = Charuco(**SPEC)
        page, layout = page_image(board, dpi=200)
        px = 200 / 25.4
        self.assertEqual(layout["page_px"], [round(210 * px), round(297 * px)])
        self.assertEqual(layout["board_mm"], [175., 250.])
        found = board.detect(page)
        self.assertIsNotNone(found)
        obj, img = found
        x0, y0 = layout["board_origin_px"]
        expected = obj[:, :2] * (layout["board_px"][0] / 175.) + [x0, y0]
        self.assertLess(float(np.abs(expected - img.reshape(-1, 2)).max()), 1.0)

    def test_page_rejects_oversize_and_bad_dpi(self):
        with self.assertRaises(ValueError):
            page_image(Charuco((9, 12), 25., 18.))
        with self.assertRaises(ValueError):
            page_image(Charuco(**SPEC), dpi=100)

    def test_cli_writes_new_file_only(self):
        with TemporaryDirectory() as d:
            out = Path(d) / "board.png"
            cmd = [sys.executable, "-m", "vision.charuco_board_image", "--dpi", "150",
                   "--output", str(out)]
            first = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=60)
            self.assertEqual(first.returncode, 0, first.stderr)
            from PIL import Image
            with Image.open(out) as im:
                self.assertEqual(round(im.info["dpi"][0]), 150)
            before = out.read_bytes()
            second = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=60)
            self.assertNotEqual(second.returncode, 0)
            self.assertEqual(out.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
