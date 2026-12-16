"""Offline synthetic geometry only; no hardware or calibration files."""
import unittest
import numpy as np
import cv2
from vision.aruco_monitor_core import estimate_group, relative
from vision.models import CameraIntrinsics, FrameStamp
from vision.calibration import IntrinsicCalibration
from vision.camera import CapturedFrame
from vision.markers import PoseLimits


def square(x,y,z,s=40):
    return [(x,y+s,z),(x+s,y+s,z),(x+s,y,z),(x,y,z)]


class PoseTests(unittest.TestCase):
    def setUp(self):
        self.k=np.array([[900.,0,640],[0,900.,360],[0,0,1]])
        self.d=np.zeros(5)
        self.cal=IntrinsicCalibration(CameraIntrinsics("synthetic","test",(1280,720),
            900.,900.,640.,360.),tuple(self.d.tolist()),0.,"0"*64)
        self.frame=CapturedFrame.from_array(
            FrameStamp("synthetic","test","1",0.,(1280,720),"test"),
            np.zeros((720,1280,3),np.uint8),"synthetic",0.,0.)
        self.limits=PoseLimits(2,0.1,0.000001)
        self.agv={220:square(-20,70,120),221:square(-90,-60,120),
                  222:square(50,-60,120)}
        self.pallet={0:square(0,160,0),1:square(160,160,0),
                     2:square(0,0,0),3:square(160,0,0)}
        self.rv=np.array([2.6,0.2,-0.1])
        self.r,_=cv2.Rodrigues(self.rv)

    def obs(self,geometry,t,ids=None):
        return tuple((i,tuple(map(tuple,cv2.projectPoints(
            np.array(geometry[i],float),self.rv,np.array(t,float),self.k,self.d
            )[0].reshape(4,2).tolist()))) for i in (geometry if ids is None else ids))

    def estimate(self,name,geometry,t,ids=None):
        return estimate_group(self.frame,self.cal,name,geometry,
                              self.obs(geometry,t,ids),self.limits)[0]

    def test_agv_floor_origin_restored(self):
        t=np.array([0.,0.,900.])
        tf=self.estimate("agv_1",self.agv,t)
        np.testing.assert_allclose(np.array(tf.matrix)[:3,3],t,atol=1e-5)
        np.testing.assert_allclose(np.array(tf.matrix)[:3,:3],self.r,atol=1e-7)

    def test_pallet_two_visible_and_relative(self):
        ta=np.array([0.,0.,900.])
        delta=np.array([80.,40.,150.])
        tp=ta+self.r@delta
        a=self.estimate("agv_1",self.agv,ta)
        p=self.estimate("pallet_1",self.pallet,tp,[0,3])
        np.testing.assert_allclose(relative(a,p)["xyz_mm"],delta,atol=1e-5)

    def test_single_marker_rejected(self):
        with self.assertRaises(ValueError):
            self.estimate("agv_1",self.agv,[0.,0.,900.],[220])

    def test_incomplete_geometry_rejected(self):
        partial={i:self.agv[i] for i in (220,221)}
        with self.assertRaises(ValueError):
            self.estimate("agv_1",partial,[0.,0.,900.])

    def test_nonplanar_geometry_rejected(self):
        changed=dict(self.agv)
        changed[222]=square(50,-60,121)
        with self.assertRaises(ValueError):
            self.estimate("agv_1",changed,[0.,0.,900.])


if __name__=="__main__":
    unittest.main()
