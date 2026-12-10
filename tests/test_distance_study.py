import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from types import SimpleNamespace
from vision.distance_study import capture_plan, measured_distance, capture_session, preview_action, validate_distances, distance_input, distance_summary


class DistanceStudyTests(unittest.TestCase):
    def test_plan(self):
        plan = capture_plan()
        self.assertEqual(len(plan), 15)
        self.assertEqual(plan[0], (650, 1))
        self.assertEqual(plan[-1], (950, 3))

    def test_distance(self):
        self.assertEqual(measured_distance("205", 200), 205)
        for value in ("nan", "inf", "0", "300", "abc"):
            with self.assertRaises(ValueError):
                measured_distance(value, 200)

    def test_cancel_before_capture(self):
        with TemporaryDirectory() as d:
            self.assertFalse(capture_session(None, Path(d), lambda n:n,
                                             lambda n,i:False))
            self.assertEqual(list(Path(d).iterdir()), [])

    def test_capture_evidence(self):
        class Source:
            def capture(self, **kwargs):
                return SimpleNamespace(stamp=SimpleNamespace(resolution=(1280,720),
                                                              frame_id="1"))
        with TemporaryDirectory() as d:
            root=Path(d)
            with patch("vision.distance_study.save_raw", side_effect=lambda p,f:p.write_bytes(b"synthetic")):
                self.assertFalse(capture_session(Source(), root, lambda n:n,
                                 lambda n,i:i==1, clock=lambda:0))
            self.assertTrue((root/"d650_1.png").exists())
            self.assertTrue((root/"d650_1.json").exists())
            self.assertEqual(len(list(root.iterdir())),2)

    def test_preview_keys(self):
        self.assertEqual(preview_action(ord("s")), "save")
        self.assertEqual(preview_action(ord("Q")), "quit")
        self.assertEqual(preview_action(27), "quit")
        self.assertEqual(preview_action(ord("r")), "continue")

    def test_preview_cancel(self):
        with TemporaryDirectory() as d:
            self.assertFalse(capture_session(None, Path(d), lambda n:n,
                             lambda n,i:True, preview=lambda s,n,i:None))
            self.assertEqual(list(Path(d).iterdir()), [])

    def test_preview_uses_confirmed_frame(self):
        frame = SimpleNamespace(stamp=SimpleNamespace(resolution=(1280,720),
                                                       frame_id="confirmed"))
        with TemporaryDirectory() as d:
            root = Path(d)
            with patch("vision.distance_study.save_raw", side_effect=lambda p,f:p.write_bytes(b"synthetic")) as save:
                self.assertFalse(capture_session(None, root, lambda n:n,
                                 lambda n,i:i==1, preview=lambda s,n,i:frame))
                self.assertIs(save.call_args.args[1], frame)

    def test_custom_order(self):
        self.assertEqual(capture_plan((800,650)), ((800,1),(800,2),(800,3),(650,1),(650,2),(650,3)))
        for invalid in ((), (650,650), (0,), (-1,), (True,), (10001,)):
            with self.assertRaises(ValueError):
                validate_distances(invalid)

    def test_live_input_retry(self):
        self.assertEqual(distance_input("200",13,650),("200","invalid",None))
        self.assertEqual(distance_input("200",8,650),("20","editing",None))
        self.assertEqual(distance_input("65",ord("0"),650),("650","editing",None))
        self.assertEqual(distance_input("650",13,650),("650","accepted",650.0))
        self.assertEqual(distance_input("",ord("q"),650),("","quit",None))

    def test_invalid_measurement_retry_and_cancel(self):
        values = iter(("200","650"))
        with TemporaryDirectory() as d:
            self.assertFalse(capture_session(None,Path(d),lambda n:next(values),
                             lambda n,i:False,distances=(650,)))
            self.assertEqual(list(Path(d).iterdir()),[])
        with TemporaryDirectory() as d:
            self.assertFalse(capture_session(None,Path(d),lambda n:None,
                             lambda n,i:True,distances=(650,)))

    def test_distance_summary(self):
        from vision.recognition_diagnostics import CLASSES
        rows=[{"nominal_mm":650,"measured_mm":652,"counts":{c:2 for c in CLASSES}}]
        summary=distance_summary(rows,(650,350))
        self.assertEqual(summary[0]["measured_mm"],[652])
        self.assertEqual(summary[0]["mean_counts"]["pistil"],2)
        self.assertEqual(summary[1]["frames"],0)
        self.assertIsNone(summary[1]["mean_counts"]["pistil"])
