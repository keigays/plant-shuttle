import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from types import SimpleNamespace
from vision.distance_study import capture_plan, measured_distance, capture_session, preview_action


class DistanceStudyTests(unittest.TestCase):
    def test_plan(self):
        plan = capture_plan()
        self.assertEqual(len(plan), 15)
        self.assertEqual(plan[0], (200, 1))
        self.assertEqual(plan[-1], (600, 3))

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
            self.assertTrue((root/"d200_1.png").exists())
            self.assertTrue((root/"d200_1.json").exists())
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
