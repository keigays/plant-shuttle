"""Offline synthetic integration; never opens a camera or arm."""
import unittest
from dataclasses import replace
from unittest.mock import Mock
import numpy as np
from vision.models import (FrameStamp,Detection2D,RigidTransform,PlatformPose,ViewObservation,
                           PairContext,GeometryLimits,CameraIntrinsics)
from vision.camera import CapturedFrame
from vision.calibration import IntrinsicCalibration
from vision.calibration_store import InstallationKey,CalibrationCandidate
from vision.markers import MarkerDefinition,MarkerBoard,PoseLimits,MarkerPoseEstimator,PoseCandidate
from vision.association import ViewMatcher
from vision.identity import FlowerIdRegistry
from vision.vision_manager import VisionManager,OfflineObservation


def tf(src,dst,t,rotation=False):
    r=((0,-1,0),(1,0,0),(0,0,1)) if rotation else ((1,0,0),(0,1,0),(0,0,1))
    return RigidTransform(src,dst,tuple(row+(x,) for row,x in zip(r,t))+((0,0,0,1),),"cal","synthetic")


def setup():
    i=IntrinsicCalibration(CameraIntrinsics("cam","cal",(640,480),800,800,320,240),
                           (0,0,0,0,0),.1,"a"*64)
    c=CalibrationCandidate(InstallationKey("site","installation","cam","arm","fixed","tool","cal"),
                           i,tf("M","B",(10,20,30)),tf("M","C",(0,0,400)))
    board=MarkerBoard("table","board","platform",0,(MarkerDefinition(0,
                 ((0,0,0),(40,0,0),(40,40,0),(0,40,0))),))
    marker=MarkerPoseEstimator(board,PoseLimits(1,1,.01))
    matcher=ViewMatcher(GeometryLimits(10,1,1,.1,1,.1),max_roundtrip_error_px=.0001)
    registry=FlowerIdRegistry(platform_id="table",visit_id="visit",calibration_id="cal",
                              board_revision="board",match_radius_mm=5)
    detector=Mock()
    return VisionManager(calibration=c,detector=detector,marker_estimator=marker,
                         matcher=matcher,registry=registry)


def view(n,points,tx,rotation=False):
    stamp=FrameStamp("cam","epoch",str(n),float(n),(640,480),"env"+str(n))
    f=CapturedFrame.from_array(stamp,np.zeros((480,640,3),np.uint8),"synthetic",n,n)
    ds=[]
    for j,(x,y,z) in enumerate(points):
        # Independent projection, not the production transform.
        if rotation:
            x,y=-y,x
        u=320+800*(x+tx)/(z+400)
        v=240+800*y/(z+400)
        ds.append(Detection2D(str(n),str(j),"flower",(u-2,v-2,u+2,v+2),(u,v),.9,"manual"))
    pose=PlatformPose("table",tf("P","C",(tx,0,400),rotation),str(n),"board",.1,n)
    return OfflineObservation(f,ViewObservation(stamp,pose,tuple(ds),"s"+str(n),"cal","visit"))


def context(a,b):
    x,y=a.view,b.view
    return PairContext("visit","table","cal",x.frame.frame_id,y.frame.frame_id,
        x.frame.environment_revision,y.frame.environment_revision,x.stop_evidence_id,
        y.stop_evidence_id,"move",y.frame.captured_at+.1,y.frame.captured_at+1)


P=(20,30,100)
Q=(-20,-40,100)


class IntegrationTests(unittest.TestCase):
    def test_two_flowers_reordered(self):
        m=setup()
        a,b=view(1,(P,Q),0),view(2,(Q,P),100)
        result=m.reconstruct(a,b,context(a,b))
        self.assertEqual(result.status,"OK")
        self.assertEqual(len(result.candidates),2)
        for actual,expected in zip(result.candidates[0].point_b_mm,(130,50,130)):
            self.assertAlmostEqual(actual,expected,places=6)
        self.assertEqual(result.final_frame_id,"2")

    def test_rotation_preserves_ids(self):
        m=setup()
        a,b=view(1,(P,Q),0),view(2,(Q,P),100)
        r=m.reconstruct(a,b,context(a,b))
        c,d=view(3,(Q,P),0,True),view(4,(P,Q),100,True)
        s=m.reconstruct(c,d,context(c,d))
        self.assertEqual(s.status,"OK")
        self.assertEqual(tuple(x.flower_id for x in r.candidates),(1,2))
        self.assertEqual(tuple(x.flower_id for x in s.candidates),(2,1))

    def test_ambiguous_geometry(self):
        m=setup()
        # Two points on the same epipolar line, multiple feasible pairs.
        a,b=view(1,((0,0,100),(20,0,100)),0),view(2,((0,0,100),(20,0,100)),100)
        r=m.reconstruct(a,b,context(a,b))
        self.assertEqual(r.status,"PARTIAL")
        self.assertEqual(r.candidates,())
        self.assertEqual(set(r.association.ambiguous_a),{"0","1"})

    def test_unmatched(self):
        m=setup()
        a,b=view(1,(P,Q),0),view(2,(P,),100)
        r=m.reconstruct(a,b,context(a,b))
        self.assertEqual(r.status,"PARTIAL")
        self.assertEqual(r.association.unmatched_a,("1",))

    def test_empty_not_complete(self):
        m=setup()
        a,b=view(1,(),0),view(2,(),100)
        self.assertEqual(m.reconstruct(a,b,context(a,b)).status,"EMPTY")

    def test_empty_wrong_context(self):
        m=setup()
        a,b=view(1,(),0),view(2,(),100)
        with self.assertRaises(ValueError):
            m.reconstruct(a,b,replace(context(a,b),platform_id="other"))

    def test_replay(self):
        m=setup()
        a,b=view(1,(P,),0),view(2,(P,),100)
        m.reconstruct(a,b,context(a,b))
        with self.assertRaises(ValueError):
            m.reconstruct(a,b,context(a,b))

    def test_live_rejected(self):
        m=setup()
        a=view(1,(P,),0)
        f=replace(a.frame,provenance="live_unverified")
        with self.assertRaises(ValueError):
            m.observe(f,visit_id="visit",stop_reference="stop")
        m.detector.detect.assert_not_called()

    def test_observe_connects_detector_and_pose(self):
        m=setup()
        a=view(1,(P,),0)
        pose=a.view.pose
        from unittest.mock import patch
        candidate=PoseCandidate("1",m.marker_estimator.board,pose.transform,.1,.2,(0,))
        m.detector.detect.return_value=a.view.detections
        with patch.object(m.marker_estimator,"detect",return_value=candidate):
            result=m.observe(a.frame,visit_id="visit",stop_reference="s1")
        self.assertEqual(result.view,a.view)

    def test_identity_new_point_held(self):
        r=setup().registry
        self.assertEqual(r.associate((P,),scope=r.scope).assigned,((0,1),))
        self.assertEqual(r.associate((Q,),scope=r.scope).unresolved,(0,))
        self.assertEqual(r.associate((P,),scope=r.scope).assigned,((0,1),))

    def test_identity_initial_duplicate(self):
        r=setup().registry
        self.assertEqual(r.associate((P,P),scope=r.scope).assigned,())
        self.assertEqual(r.associate((P,),scope=r.scope).assigned,((0,1),))

    def test_identity_competing_points(self):
        r=setup().registry
        r.associate((P,),scope=r.scope)
        self.assertEqual(r.associate((P,(21,30,100)),scope=r.scope).assigned,())

    def test_identity_scope(self):
        r=setup().registry
        with self.assertRaises(ValueError):
            r.associate((P,),scope=("other","visit","cal","board"))

    def test_identity_anchors_do_not_drift(self):
        r=setup().registry
        r.associate((P,),scope=r.scope)
        self.assertEqual(r.associate(((24,30,100),),scope=r.scope).assigned,((0,1),))
        self.assertEqual(r.associate(((28,30,100),),scope=r.scope).assigned,())


if __name__=="__main__":
    unittest.main()
