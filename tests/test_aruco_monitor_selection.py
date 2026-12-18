import unittest
from vision.aruco_monitor_overlay import pick_display_group


class SelectionTests(unittest.TestCase):
    def setUp(self):
        self.report={"groups":{"agv_1":{"status":"診断用推定",
            "markers":[{"corners_uv_px":[[10,10],[30,10],[30,30],[10,30]]}]}}}
        self.sizes=((700,450),(1400,900),(640,480),(640,480))

    def test_label_click_scaled(self):
        self.assertEqual(pick_display_group(self.report,60,40,*self.sizes,
            [("agv_1",(100,60,160,100))]),"agv_1")

    def test_marker_click_fallback(self):
        self.assertEqual(pick_display_group(self.report,10,10,*self.sizes,[]),"agv_1")

    def test_overlapping_labels_rejected(self):
        rect=(100,60,160,100)
        self.assertIsNone(pick_display_group(self.report,60,40,*self.sizes,
            [("agv_1",rect),("pallet_1",rect)]))

    def test_panel_click_rejected(self):
        self.assertIsNone(pick_display_group(self.report,400,40,*self.sizes,
            [("agv_1",(790,60,850,100))]))


if __name__=="__main__":
    unittest.main()
