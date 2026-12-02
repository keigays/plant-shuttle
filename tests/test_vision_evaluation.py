"""Offline tool tests with synthetic files only."""
import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
import numpy as np
import cv2
from vision.models import Detection2D
from vision.evaluation import read_image,render_detections,inspect_intrinsics

class EvaluationTests(unittest.TestCase):
    def test_overlay_preserves_input(self):
        with TemporaryDirectory() as d:
            p=Path(d)/"画像.png"
            ok,data=cv2.imencode(".png",np.zeros((100,150,3),np.uint8))
            self.assertTrue(ok)
            p.write_bytes(data.tobytes())
            f=read_image(p)
            detection=Detection2D(f.stamp.frame_id,"0","flower",(20,30,50,60),(35,45),.9,"bbox_center")
            overlay=render_detections(f,(detection,))
            self.assertEqual(overlay.shape,(100,150,3))
            self.assertTrue(np.any(overlay))
            self.assertFalse(np.any(f.image()))
            self.assertEqual(p.read_bytes(),data.tobytes())

    def test_wrong_frame_rejected(self):
        with TemporaryDirectory() as d:
            p=Path(d)/"test.png"
            ok,data=cv2.imencode(".png",np.zeros((100,100,3),np.uint8))
            self.assertTrue(ok)
            p.write_bytes(data.tobytes())
            f=read_image(p)
            detection=Detection2D("wrong","0","flower",(20,30,50,60),(35,45),.9,"bbox_center")
            with self.assertRaises(ValueError):
                render_detections(f,(detection,))

    def test_intrinsics_report(self):
        with TemporaryDirectory() as d:
            p=Path(d)/"cal.npz"
            np.savez(p,camera_matrix=np.array([[800.,0,320],[0,800,240],[0,0,1]]),
                     dist_coeffs=np.zeros((1,5)),image_width=640,image_height=480,rms=.2)
            before=p.read_bytes()
            report=inspect_intrinsics(p)
            self.assertEqual(report["resolution"],[640,480])
            self.assertEqual(report["physical_acceptance"],"not_evaluated")
            self.assertEqual(p.read_bytes(),before)

    def test_intrinsics_rejects_nonfinite(self):
        with TemporaryDirectory() as d:
            p=Path(d)/"cal.npz"
            np.savez(p,image_width=640,image_height=480,rms=float("nan"))
            with self.assertRaises(ValueError):
                inspect_intrinsics(p)
