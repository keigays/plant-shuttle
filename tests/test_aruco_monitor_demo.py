import unittest
import numpy as np
from vision.aruco_monitor_demo import scene, evaluate
from vision.aruco_monitor import analyze
from vision.aruco_monitor_view import rebase
from vision.aruco_monitor_overlay import draw_overlay


class DemoTests(unittest.TestCase):
    def test_synthetic_detection(self):
        image,cal,geometry,delta=scene()
        report=analyze(image)
        self.assertEqual(set(report["groups"]),set(geometry))
        for name,board in geometry.items():
            self.assertEqual({m["id"] for m in report["groups"][name]["markers"]},set(board))
        self.assertFalse(report["relative"])

    def test_synthetic_metric_pipeline(self):
        image,cal,report=evaluate()
        self.assertEqual(report["source"],"synthetic_demo")
        self.assertIn("pallet_1",report["relative"],report["groups"])
        actual=report["relative"]["pallet_1"]["xyz_mm"]
        # Rasterization/detection introduces pixel quantization. This is a
        # synthetic smoke-test tolerance, not a physical acceptance criterion.
        np.testing.assert_allclose(actual,report["expected_relative_xyz_mm"],atol=20.)
        result=draw_overlay(image,report,cal)
        self.assertTrue(np.any(result!=image))

    def test_loss_clears_relative(self):
        image,cal,report=evaluate()
        empty=analyze(np.full_like(image,255))
        rebase(empty,"agv_1")
        self.assertEqual(empty["relative"],{})


if __name__=="__main__":
    unittest.main()
