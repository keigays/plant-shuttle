import unittest
import numpy as np
from vision.aruco_monitor_overlay import (
    pick_group, display_to_image, project, draw_overlay)
from vision.models import CameraIntrinsics
from vision.calibration import IntrinsicCalibration


class OverlayTests(unittest.TestCase):
    def setUp(self):
        self.cal=IntrinsicCalibration(
            CameraIntrinsics("synthetic","test",(640,480),500.,500.,320.,240.),
            (0.,)*5,0.,"0"*64)
        self.image=np.zeros((480,640,3),np.uint8)
        self.report={"metric_enabled":True,"base":"agv_1","relative":{},
            "groups":{"agv_1":{"status":"診断用推定",
                "T_cam_board":[[1,0,0,0],[0,1,0,0],[0,0,1,500],[0,0,0,1]],
                "markers":[{"corners_uv_px":[[10,10],[30,10],[30,30],[10,30]]}]}}}

    def test_pick_inside_and_outside(self):
        self.assertEqual(pick_group(self.report,(20,20)),"agv_1")
        self.assertIsNone(pick_group(self.report,(50,50)))

    def test_conflict_not_selectable(self):
        self.report["groups"]["agv_1"]["status"]="ID重複"
        self.assertIsNone(pick_group(self.report,(20,20)))

    def test_ambiguous_click(self):
        self.report["groups"]["pallet_1"]=dict(self.report["groups"]["agv_1"])
        self.assertIsNone(pick_group(self.report,(20,20)))

    def test_preview_mapping(self):
        args=((700,450),(1400,900),(640,480),(1280,960))
        self.assertEqual(display_to_image(100,100,*args),(400.,400.))
        self.assertIsNone(display_to_image(400,100,*args))
        self.assertIsNone(display_to_image(100,300,*args))

    def test_projection_and_negative_depth(self):
        np.testing.assert_allclose(project([[0,0,500],[100,0,500]],self.cal),
                                   [[320,240],[420,240]])
        self.assertIsNone(project([[0,0,-1]],self.cal))

    def test_axes_draw_without_mutating_original(self):
        out=draw_overlay(self.image,self.report,self.cal)
        self.assertTrue(np.any(out))
        self.assertFalse(np.any(self.image))

    def test_disabled_metric_and_axes(self):
        out=draw_overlay(self.image,self.report,self.cal,axes=False)
        np.testing.assert_array_equal(out,self.image)
        self.report["metric_enabled"]=False
        np.testing.assert_array_equal(draw_overlay(self.image,self.report,self.cal),self.image)


if __name__=="__main__":
    unittest.main()
