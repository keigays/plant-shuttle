"""Synthetic diagnostic display and injected loop only; no camera or GUI."""
import unittest
from unittest.mock import Mock
from dataclasses import replace
import numpy as np
from vision.models import FrameStamp,CameraIntrinsics,Detection2D
from vision.camera import CapturedFrame
from vision.calibration import IntrinsicCalibration
from vision.live_evaluation import diagnostic_overlay,processing_fps,observe_loop


def fixture():
    stamp=FrameStamp("cam","epoch","1",1,(640,480),"env")
    f=CapturedFrame.from_array(stamp,np.zeros((480,640,3),np.uint8),"synthetic",1,1)
    d=Detection2D("1","2","pistil",(390,390,410.8,411.6),(400.4,400.8),.9,"manual")
    c=IntrinsicCalibration(CameraIntrinsics("cam","cal",(640,480),800,800,320,240),
                           (.1,0,0,0,0),.2,"a"*64)
    return f,d,c


class LiveEvaluationTests(unittest.TestCase):
    def test_raw_corrected_and_immutable(self):
        f,d,c=fixture()
        canvas,rows=diagnostic_overlay(f,(d,),c,fps=10,roundtrip_limit_px=1e-5)
        self.assertEqual(rows[0].raw_px,(400.4,400.8))
        self.assertAlmostEqual(rows[0].corrected_px[0],400,places=4)
        self.assertAlmostEqual(rows[0].corrected_px[1],400,places=4)
        self.assertEqual(canvas.shape,(480,1150,3))
        self.assertTrue(np.any(canvas[:480,:640]))
        self.assertFalse(np.any(f.image()))

    def test_empty_display(self):
        f,d,c=fixture()
        canvas,rows=diagnostic_overlay(f,(),c,fps=10,roundtrip_limit_px=1e-5)
        self.assertEqual(rows,())
        self.assertFalse(np.any(canvas[:480,:640]))

    def test_calibration_mismatch(self):
        f,d,c=fixture()
        for i in (replace(c.intrinsics,camera_id="other"),replace(c.intrinsics,resolution=(320,240))):
            with self.subTest(i=i),self.assertRaises(ValueError):
                diagnostic_overlay(f,(d,),replace(c,intrinsics=i),fps=10,roundtrip_limit_px=1e-5)

    def test_frame_mismatch_and_duplicate(self):
        f,d,c=fixture()
        for ds in ((replace(d,frame_id="other"),),(d,d)):
            with self.subTest(ds=ds),self.assertRaises(ValueError):
                diagnostic_overlay(f,ds,c,fps=10,roundtrip_limit_px=1e-5)

    def test_fps(self):
        self.assertAlmostEqual(processing_fps(1,1.1),10)
        with self.assertRaises(ValueError):
            processing_fps(1,1)

    def test_loop_quit(self):
        f,d,c=fixture()
        source=Mock()
        source.capture.return_value=f
        detector=Mock()
        detector.detect.return_value=(d,)
        show=Mock()
        times=iter((0.,.1,.2))
        n=observe_loop(source,detector,c,clock=lambda:next(times),show=show,
            wait_key=lambda:ord("q"),is_visible=lambda:True,timeout_s=1,
            roundtrip_limit_px=1e-5,environment_revision="env")
        self.assertEqual(n,1)
        show.assert_called_once()

    def test_late_inference_not_displayed(self):
        f,d,c=fixture()
        source=Mock()
        source.capture.return_value=f
        detector=Mock()
        detector.detect.return_value=(d,)
        show=Mock()
        times=iter((0.,2.))
        with self.assertRaises(TimeoutError):
            observe_loop(source,detector,c,clock=lambda:next(times),show=show,
                wait_key=lambda:0,is_visible=lambda:True,timeout_s=1,
                roundtrip_limit_px=1e-5,environment_revision="env")
        show.assert_not_called()

    def test_late_overlay_not_displayed(self):
        f,d,c=fixture()
        source=Mock()
        source.capture.return_value=f
        detector=Mock()
        detector.detect.return_value=(d,)
        show=Mock()
        times=iter((0.,.1,2.))
        with self.assertRaises(TimeoutError):
            observe_loop(source,detector,c,clock=lambda:next(times),show=show,
                wait_key=lambda:0,is_visible=lambda:True,timeout_s=1,
                roundtrip_limit_px=1e-5,environment_revision="env")
        show.assert_not_called()
