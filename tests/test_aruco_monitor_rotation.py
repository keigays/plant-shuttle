"""Review No.1: rotation direction, direction angle sign, rejection paths.

Offline synthetic geometry only; no hardware or calibration files.
Convention under test: base +X forward, +Y left, +Z up, counter-clockwise positive.
"""
import math
import unittest
import numpy as np
import cv2
from vision.aruco_monitor_core import estimate_group, relative
from vision.aruco_monitor_demo import evaluate, rot_z
from vision.models import CameraIntrinsics, FrameStamp
from vision.calibration import IntrinsicCalibration
from vision.camera import CapturedFrame
from vision.markers import PoseLimits


def square(x,y,z,s=40):
    return [(x,y+s,z),(x+s,y+s,z),(x+s,y,z),(x,y,z)]


class RotationTests(unittest.TestCase):
    def setUp(self):
        self.k=np.array([[900.,0,640],[0,900.,360],[0,0,1]])
        self.d=np.zeros(5)
        self.cal=IntrinsicCalibration(CameraIntrinsics("synthetic","test",(1280,720),
            900.,900.,640.,360.),(0.,)*5,0.,"0"*64)
        self.frame=CapturedFrame.from_array(
            FrameStamp("synthetic","test","1",0.,(1280,720),"test"),
            np.zeros((720,1280,3),np.uint8),"synthetic",0.,0.)
        self.limits=PoseLimits(2,0.1,0.000001)
        self.agv={220:square(-20,70,120),221:square(-90,-60,120),222:square(50,-60,120)}
        self.pallet={0:square(0,160,0),1:square(160,160,0),
                     2:square(0,0,0),3:square(160,0,0)}
        self.r,_=cv2.Rodrigues(np.array([2.6,0.2,-0.1]))
        self.ta=np.array([0.,0.,900.])

    def obs(self,geometry,r,t,noise=0.):
        rv,_=cv2.Rodrigues(r)
        rng=np.random.default_rng(1)
        out=[]
        for i,c in geometry.items():
            uv=cv2.projectPoints(np.array(c,float),rv,np.array(t,float),self.k,self.d)[0].reshape(4,2)
            uv=uv+noise*rng.standard_normal(uv.shape)
            out.append((i,tuple(map(tuple,uv.tolist()))))
        return tuple(out)

    def pair(self,yaw_deg,delta):
        a=estimate_group(self.frame,self.cal,"agv_1",self.agv,
            self.obs(self.agv,self.r,self.ta),self.limits)[0]
        rp=self.r@rot_z(yaw_deg)
        p=estimate_group(self.frame,self.cal,"pallet_1",self.pallet,
            self.obs(self.pallet,rp,self.ta+self.r@np.array(delta,float)),self.limits)[0]
        return relative(a,p)

    def test_yaw_sign_counter_clockwise_positive(self):
        for yaw in (30.,-30.,90.,150.,-150.,179.):
            m=self.pair(yaw,[80.,40.,150.])
            self.assertAlmostEqual(math.degrees(m["yaw_rad"]),yaw,places=4,msg=yaw)
            np.testing.assert_allclose(m["xyz_mm"],[80.,40.,150.],atol=1e-4)

    def test_direction_quadrants_and_wrap(self):
        for delta,expected in (([80,40,0],26.565),([-80,40,0],153.435),
                               ([-80,-40,0],-153.435),([80,-40,0],-26.565),
                               ([-80,0,0],180.)):
            m=self.pair(0.,delta)
            got=math.degrees(m["direction_rad"])
            # +/-180 are the same direction; compare on the circle.
            diff=(got-expected+180.)%360.-180.
            self.assertAlmostEqual(diff,0.,places=2,msg=delta)
            self.assertAlmostEqual(m["xy_distance_mm"],math.hypot(delta[0],delta[1]),places=3)

    def test_mirrored_geometry_rejected(self):
        mirrored={i:[c[3],c[2],c[1],c[0]] for i,c in self.agv.items()}
        with self.assertRaisesRegex(ValueError,"clockwise"):
            estimate_group(self.frame,self.cal,"agv_1",mirrored,
                           self.obs(self.agv,self.r,self.ta),self.limits)

    def test_residual_limit_rejects_noisy_corners(self):
        with self.assertRaisesRegex(ValueError,"residual"):
            estimate_group(self.frame,self.cal,"agv_1",self.agv,
                self.obs(self.agv,self.r,self.ta,noise=2.),PoseLimits(2,0.5,0.000001))

    def test_ambiguity_gap_rejects(self):
        # An impossible gap forces the ambiguity branch (this view gives two
        # positive-depth IPPE solutions; confirmed when the test was written).
        with self.assertRaisesRegex(ValueError,"ambiguous planar pose"):
            estimate_group(self.frame,self.cal,"agv_1",self.agv,
                self.obs(self.agv,self.r,self.ta),PoseLimits(2,0.1,1e6))

    def test_image_pipeline_yaw(self):
        for yaw in (30.,-30.):
            _,_,report=evaluate(target_yaw_deg=yaw)
            m=report["relative"]["pallet_1"]
            # Pixel quantization: smoke-test tolerance, not physical acceptance.
            self.assertAlmostEqual(math.degrees(m["yaw_rad"]),yaw,delta=1.)
            np.testing.assert_allclose(m["xyz_mm"],report["expected_relative_xyz_mm"],atol=20.)

    def test_4k_synthetic_pipeline(self):
        image,cal,report=evaluate(scale=3,target_yaw_deg=30.)
        self.assertEqual(image.shape[:2],(2160,3840))
        self.assertEqual(report["resolution"],[3840,2160])
        self.assertEqual(sum(len(g["markers"]) for g in report["groups"].values()),7)
        m=report["relative"]["pallet_1"]
        self.assertAlmostEqual(math.degrees(m["yaw_rad"]),30.,delta=1.)
        np.testing.assert_allclose(m["xyz_mm"],report["expected_relative_xyz_mm"],atol=20.)


if __name__=="__main__":
    unittest.main()
