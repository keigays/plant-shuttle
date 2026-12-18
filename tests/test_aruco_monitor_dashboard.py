import unittest
from pathlib import Path
import numpy as np
from PIL import ImageFont
from vision.aruco_monitor_dashboard import (
    display_name, board_polygons, grid_step, camera_preview, topdown, compose)

FONT="C:/Windows/Fonts/meiryo.ttc"


class DashboardTests(unittest.TestCase):
    def setUp(self):
        a=np.eye(4)
        b=a.copy()
        b[:3,3]=[100,50,20]
        self.report={"base":"agv_1","groups":{
            "agv_1":{"status":"診断用推定","T_cam_board":a.tolist(),"markers":[]},
            "pallet_1":{"status":"診断用推定","T_cam_board":b.tolist(),"markers":[]}},
            "relative":{"pallet_1":{"xyz_mm":[100,50,20],"yaw_rad":0.}}}
        self.geometry={"pallet_1":{0:[[0,10,0],[10,10,0],[10,0,0],[0,0,0]]}}

    def test_names(self):
        self.assertEqual(display_name("agv_1"),"AGV1")
        self.assertEqual(display_name("pallet_2"),"パレット2")
        self.assertEqual(display_name(None),"未選択")

    def test_registered_polygon_coordinates(self):
        p=board_polygons(self.report,self.geometry)
        np.testing.assert_allclose(p[("pallet_1",0)],[[100,60],[110,60],[110,50],[100,50]])

    def test_missing_base(self):
        del self.report["groups"]["agv_1"]
        self.assertEqual(board_polygons(self.report,self.geometry),{})

    def test_grid_step(self):
        self.assertEqual(grid_step(1.),50.)
        self.assertEqual(grid_step(2.),100.)
        with self.assertRaises(ValueError):
            grid_step(0.)

    def test_preview_size_and_raw_preservation(self):
        im=np.zeros((720,1280,3),np.uint8)
        result=camera_preview(im,self.report,ImageFont.load_default())
        self.assertEqual(result.size,(960,540))
        self.assertFalse(np.any(im))

    def test_topdown_render(self):
        result=topdown(self.report,self.geometry,ImageFont.load_default())
        self.assertEqual(result.size,(500,350))
        self.assertGreater(len(result.getcolors(200000)),1)

    @unittest.skipUnless(Path(FONT).is_file(),"Japanese font not available")
    def test_unverified_note_drawn_on_its_own_line(self):
        im=np.zeros((720,1280,3),np.uint8)
        gate={"allowed":True,"status":"校正条件と読取値一致（物理的固定は未証明）","reasons":[]}
        from vision.aruco_monitor import analyze
        report=analyze(im)  # complete pixel-only report (no markers)
        plain,_=compose(im,dict(report,metric_gate=dict(gate,unverified=[])),FONT)
        noted,_=compose(im,dict(report,metric_gate=dict(gate,unverified=["ズーム未確認（読取不可）"])),FONT)
        self.assertEqual(plain.size,noted.size)
        self.assertNotEqual(plain.tobytes(),noted.tobytes())


if __name__=="__main__":
    unittest.main()
