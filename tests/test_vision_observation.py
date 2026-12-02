"""Offline image, fake camera/model, synthetic planar geometry."""
import math
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
from dataclasses import replace
import numpy as np
import cv2
from vision.models import FrameStamp,CameraIntrinsics
from vision.camera import CapturedFrame,CameraSource,load_saved_image
from vision.detection import FlowerDetector
from vision.calibration import IntrinsicCalibration
from vision.markers import MarkerDefinition,MarkerBoard,PoseLimits,MarkerPoseEstimator
from vision.transforms import apply


def stamp():
    return FrameStamp("cam","epoch","f",1,(640,480),"env")


def frame():
    return CapturedFrame.from_array(stamp(),np.zeros((480,640,3),np.uint8),"synthetic",1,1)


class Backend:
    def __init__(self,ok=True,image=None):
        self.ok=ok
        self.image=np.zeros((480,640,3),np.uint8) if image is None else image
        self.closed=0
    def isOpened(self):
        return True
    def read(self):
        return self.ok,self.image
    def release(self):
        self.closed+=1


def box(xy=(10,20,31,41),cls=0,conf=.9):
    return SimpleNamespace(xyxy=np.array([xy]),cls=np.array([cls]),conf=np.array([conf]))


class Model:
    names={0:"flower"}
    def __init__(self,boxes):
        self.boxes=boxes
    def predict(self,**kw):
        kw["source"][:]=255
        self.kw=kw
        return [SimpleNamespace(names=self.names,boxes=self.boxes,orig_shape=(480,640))]


def detector(model):
    return FlowerDetector(model,class_name="flower",device="cpu",confidence=.5)


def board(role="platform"):
    def marker(n,x):
        return MarkerDefinition(n,((x,0,0),(x+40,0,0),(x+40,40,0),(x,40,0)))
    return MarkerBoard("table","board",role,cv2.aruco.DICT_4X4_50,
                       (marker(0,0),marker(1,60),marker(2,120)))


def calibration():
    return IntrinsicCalibration(CameraIntrinsics("cam","cal",(640,480),800,800,320,240),
                               (0,0,0,0,0),.1,"a"*64)


def observed(b):
    # Independent pinhole projection, rotation 30 degrees about Y.
    c,s=math.cos(math.pi/6),math.sin(math.pi/6)
    return tuple((m.marker_id,tuple((320+800*(c*x-40)/(500-s*x),
                                    240+800*(y-20)/(500-s*x))
                                   for x,y,z in m.corners_mm)) for m in b.markers)


class ObservationTests(unittest.TestCase):
    def test_frame_immutable(self):
        a=np.zeros((480,640,3),np.uint8)
        f=CapturedFrame.from_array(stamp(),a,"synthetic",1,1)
        a[:]=255
        self.assertEqual(int(f.image().max()),0)
        self.assertFalse(f.image().flags.writeable)

    def test_saved_image(self):
        with TemporaryDirectory() as d:
            p=Path(d)/"画像.png"
            ok,encoded=cv2.imencode(".png",frame().image())
            self.assertTrue(ok)
            p.write_bytes(encoded.tobytes())
            self.assertEqual(load_saved_image(p,stamp()).provenance,"saved")
            p.write_bytes(b"not image")
            with self.assertRaises(ValueError):
                load_saved_image(p,stamp())

    def test_camera_explicit_open(self):
        b=Backend()
        calls=[]
        def factory():
            calls.append(1)
            return b
        s=CameraSource(camera_id="cam",resolution=(640,480),source_epoch="e")
        self.assertEqual(calls,[])
        with self.assertRaises(RuntimeError):
            s.open(factory,approved=False)
        self.assertEqual(calls,[])
        s.open(factory,approved=True)
        s.close()
        s.close()
        self.assertEqual(b.closed,1)
        with self.assertRaises(RuntimeError):
            s.open(factory,approved=True)

    def test_camera_capture(self):
        clock=iter((1.,2.,3.,4.))
        s=CameraSource(camera_id="cam",resolution=(640,480),source_epoch="e",clock=lambda:next(clock))
        b=Backend()
        s.open(lambda:b,approved=True)
        a=s.capture(environment_revision="x",deadline=5)
        c=s.capture(environment_revision="y",deadline=5)
        self.assertNotEqual(a.stamp.frame_id,c.stamp.frame_id)
        self.assertEqual(c.stamp.environment_revision,"y")
        self.assertEqual(a.provenance,"live_unverified")
        s.close()

    def test_camera_failure_latches(self):
        for b,clock in ((Backend(False),(1,2)),(Backend(),(1,6)),
                        (Backend(image=np.zeros((5,5,3),np.uint8)),(1,2))):
            with self.subTest(clock=clock):
                times=iter(clock)
                s=CameraSource(camera_id="cam",resolution=(640,480),source_epoch="e",clock=lambda:next(times))
                s.open(lambda:b,approved=True)
                with self.assertRaises((RuntimeError,ValueError)):
                    s.capture(environment_revision="x",deadline=5)
                self.assertEqual(b.closed,1)
                with self.assertRaises(RuntimeError):
                    s.capture(environment_revision="x",deadline=5)

    def test_camera_expired_no_read(self):
        b=Backend()
        s=CameraSource(camera_id="cam",resolution=(640,480),source_epoch="e",clock=lambda:5)
        s.open(lambda:b,approved=True)
        with patch.object(b,"read") as read:
            with self.assertRaises(TimeoutError):
                s.capture(environment_revision="x",deadline=5)
            read.assert_not_called()
        s.close()

    def test_detect_float_and_copy(self):
        f=frame()
        m=Model([box()])
        d=detector(m).detect(f)
        self.assertEqual(d[0].center_uv_px,(20.5,30.5))
        self.assertEqual(d[0].frame_id,"f")
        self.assertEqual(int(f.image().max()),0)
        self.assertEqual(m.kw["device"],"cpu")

    def test_detect_empty(self):
        self.assertEqual(detector(Model([])).detect(frame()),())

    def test_detect_wrong_class_map(self):
        m=Model([])
        m.names={0:"pistil"}
        with self.assertRaises(ValueError):
            detector(m)

    def test_detect_invalid_response(self):
        for b in (box(cls=.5),box(cls=2),box(conf=math.nan),box(xy=(-1,0,4,5))):
            with self.subTest(b=b),self.assertRaises(ValueError):
                detector(Model([b])).detect(frame())

    def test_detect_duplicates(self):
        with self.assertRaises(ValueError):
            detector(Model([box(),box()])).detect(frame())

    def test_detect_failure_not_empty(self):
        m=Model([])
        with patch.object(m,"predict",side_effect=RuntimeError("failure")):
            with self.assertRaises(RuntimeError):
                detector(m).detect(frame())

    def test_weights_no_implicit_download(self):
        with self.assertRaises(ValueError):
            FlowerDetector.from_local_weights("missing.pt",trusted=False)
        with TemporaryDirectory() as d:
            with self.assertRaises(ValueError):
                FlowerDetector.from_local_weights(Path(d)/"missing.pt",trusted=True)

    def test_pose_known(self):
        b=board()
        p=MarkerPoseEstimator(b,PoseLimits(2,1,.001)).estimate(frame(),calibration(),observed(b))
        for actual,expected in zip(apply(p.transform,(0,0,0)),(-40,-20,500)):
            self.assertAlmostEqual(actual,expected,places=4)

    def test_pose_partial(self):
        b=board()
        p=MarkerPoseEstimator(b,PoseLimits(2,1,.001)).estimate(frame(),calibration(),observed(b)[:2])
        self.assertEqual(p.visible_ids,(0,1))
        self.assertEqual(p.transform.from_frame,"P")

    def test_pose_arm_role(self):
        b=board("arm_fixed")
        p=MarkerPoseEstimator(b,PoseLimits(2,1,.001)).estimate(frame(),calibration(),observed(b))
        self.assertEqual(p.transform.from_frame,"M")

    def test_pose_invalid_observations(self):
        b=board()
        obs=observed(b)
        e=MarkerPoseEstimator(b,PoseLimits(2,1,.001))
        for bad in (obs[:1],obs+(obs[0],),obs+((99,obs[0][1]),)):
            with self.subTest(bad=bad),self.assertRaises(ValueError):
                e.estimate(frame(),calibration(),bad)

    def test_pose_ambiguity(self):
        b=board()
        r=np.zeros((3,1))
        t=np.array([[0.],[0.],[500.]])
        with patch("cv2.solvePnPGeneric",return_value=(2,(r,r),(t,t),None)):
            with self.assertRaisesRegex(ValueError,"ambiguous"):
                MarkerPoseEstimator(b,PoseLimits(2,1000,.001)).estimate(frame(),calibration(),observed(b))

    def test_pose_negative_depth(self):
        b=board()
        r=np.zeros((3,1))
        t=np.array([[0.],[0.],[-500.]])
        with patch("cv2.solvePnPGeneric",return_value=(2,(r,r),(t,t),None)):
            with self.assertRaisesRegex(ValueError,"positive-depth"):
                MarkerPoseEstimator(b,PoseLimits(2,1,.001)).estimate(frame(),calibration(),observed(b))

    def test_pose_calibration_mismatch(self):
        b=board()
        c=calibration()
        c=replace(c,intrinsics=replace(c.intrinsics,camera_id="other"))
        with self.assertRaises(ValueError):
            MarkerPoseEstimator(b,PoseLimits(2,1,.001)).estimate(frame(),c,observed(b))

    def test_marker_detect_no_marker(self):
        with self.assertRaisesRegex(ValueError,"no marker"):
            MarkerPoseEstimator(board(),PoseLimits(2,1,.001)).detect(frame(),calibration())

    def test_synthetic_marker_detection(self):
        # Generate a marker image; intercept pose stage to inspect detected IDs.
        dictionary=cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50)
        a=np.full((480,640,3),255,np.uint8)
        for n,x in ((0,80),(1,280)):
            marker=cv2.aruco.generateImageMarker(dictionary,n,100)
            a[100:200,x:x+100]=marker[:,:,None]
        f=CapturedFrame.from_array(stamp(),a,"synthetic",1,1)
        e=MarkerPoseEstimator(board(),PoseLimits(2,1,.001))
        with patch.object(e,"estimate",return_value="candidate") as solve:
            self.assertEqual(e.detect(f,calibration()),"candidate")
            self.assertEqual({n for n,_ in solve.call_args.args[2]},{0,1})


if __name__=="__main__":
    unittest.main()
