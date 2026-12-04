import unittest
from unittest.mock import Mock
from types import SimpleNamespace
import numpy as np
from vision.compare_detection import SizedModel,compare,suspicious_pairs
from vision.models import FrameStamp,CameraIntrinsics,Detection2D
from vision.camera import CapturedFrame
from vision.calibration import IntrinsicCalibration
from vision.markers import MarkerDefinition,MarkerBoard,PoseLimits,MarkerPoseEstimator
from vision.marker_evaluation import observe,save_observation

def frame():
    return CapturedFrame.from_array(FrameStamp("cam","epoch","f",1,(640,480),"env"),
        np.zeros((480,640,3),np.uint8),"synthetic",1,1)

class DiagnosticTests(unittest.TestCase):
    def test_size_forwarded(self):
        m=Mock()
        m.names={0:"pistil"}
        m.predict.return_value=[SimpleNamespace(names=m.names,boxes=[],orig_shape=(480,640))]
        rows=list(compare(frame(),m,sizes=[640,1280],thresholds=[.5,.1],device="cpu"))
        self.assertEqual(len(rows),4)
        self.assertEqual([c.kwargs["imgsz"] for c in m.predict.call_args_list],[640,640,1280,1280])
        self.assertEqual([c.kwargs["conf"] for c in m.predict.call_args_list],[.5,.1,.5,.1])

    def test_invalid_size(self):
        with self.assertRaises(ValueError): SizedModel(Mock(),641)

    def test_overlap_not_suppressed(self):
        a=Detection2D("f","a","pistil",(0,0,10,10),(5,5),.9,"bbox_center")
        b=Detection2D("f","b","pistil",(2,0,12,10),(7,5),.8,"bbox_center")
        pairs=suspicious_pairs((a,b))
        self.assertAlmostEqual(pairs[0]["iou"],2/3)
        self.assertEqual(pairs[0]["center_distance_px"],2)

    def test_no_marker(self):
        c=IntrinsicCalibration(CameraIntrinsics("cam","cal",(640,480),800,800,320,240),(0,0,0,0,0),.1,"a"*64)
        board=MarkerBoard("table","rev","platform",0,(MarkerDefinition(0,((0,0,0),(40,0,0),(40,40,0),(0,40,0))),))
        e=MarkerPoseEstimator(board,PoseLimits(1,1,.01))
        canvas,obs,pose,status=observe(frame(),c,e,20)
        self.assertEqual(obs,())
        self.assertIsNone(pose)
        self.assertTrue(np.any(canvas))
        self.assertFalse(np.any(frame().image()))

    def test_no_pose_no_save(self):
        with self.assertRaises(ValueError):
            save_observation("unused","A",frame(),None,None,(),None)
