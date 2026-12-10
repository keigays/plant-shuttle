import unittest
from vision.dataset_capture_plan import frame_indices, validate_group_splits


class CapturePlanTests(unittest.TestCase):
    def test_sample(self):
        self.assertEqual(frame_indices(100, 30, 1), (0, 30, 60, 90))

    def test_fractional(self):
        self.assertEqual(frame_indices(10, 5, .5), (0, 2, 5, 7))

    def test_invalid(self):
        for args in ((0, 30, 1), (10, float("nan"), 1), (10, 30, .001)):
            with self.assertRaises(ValueError):
                frame_indices(*args)

    def test_groups(self):
        self.assertEqual(validate_group_splits([("a", "train"), ("a", "train"),
                                               ("b", "val"), ("c", "test")]),
                         {"a": "train", "b": "val", "c": "test"})

    def test_leakage(self):
        with self.assertRaises(ValueError):
            validate_group_splits([("a", "train"), ("a", "test"), ("b", "val")])

    def test_missing_split(self):
        with self.assertRaises(ValueError):
            validate_group_splits([("a", "train"), ("b", "val")])
