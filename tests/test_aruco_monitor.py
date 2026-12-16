import unittest
import numpy as np
from vision.aruco_monitor_core import group_id, partition, pixel_info, measurements, relative
from vision.models import RigidTransform


class MonitorTests(unittest.TestCase):
    def test_all_allocations(self):
        expected = {0:"pallet_1", 199:"pallet_50", 200:"station_A",
                    207:"station_B", 211:"station_C", 212:"reserved",
                    219:"reserved", 220:"agv_1", 222:"agv_1",
                    223:"agv_2", 249:"agv_10"}
        for i,name in expected.items():
            self.assertEqual(group_id(i),name)
        for i in (-1,250,True):
            with self.assertRaises(ValueError):
                group_id(i)

    def test_partition_duplicate(self):
        groups, conflicts = partition([(0,()),(1,()),(220,()),(0,())])
        self.assertEqual(set(groups),{"pallet_1","agv_1"})
        self.assertEqual(conflicts,{"pallet_1"})

    def test_pixel_info(self):
        info=pixel_info([(10,10),(30,10),(30,30),(10,30)])
        self.assertEqual(info["center_uv_px"],[20.,20.])
        self.assertEqual(info["mean_edge_px"],20.)

    def test_metrics(self):
        m=measurements([30,40,120],np.eye(3))
        self.assertAlmostEqual(m["xy_distance_mm"],50)
        self.assertAlmostEqual(m["distance_mm"],130)
        self.assertAlmostEqual(m["direction_rad"],np.arctan2(40,30))
        self.assertIsNone(measurements([0,0,0],np.eye(3))["direction_rad"])

    def test_relative_rotated_base(self):
        a=np.eye(4)
        a[:2,:2]=[[0,-1],[1,0]]
        a[:3,3]=[10,20,30]
        b=a.copy()
        b[:3,3]=[ -30,50,150]
        ta=RigidTransform("agv_1","C",a.tolist(),"cal","test")
        tb=RigidTransform("pallet_1","C",b.tolist(),"cal","test")
        np.testing.assert_allclose(relative(ta,tb)["xyz_mm"],[30,40,120])
        self.assertAlmostEqual(relative(ta,tb)["yaw_rad"],0.)

    def test_detect_without_calibration(self):
        import cv2
        from vision.aruco_monitor import analyze
        dictionary=cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_250)
        image=np.full((400,600,3),255,np.uint8)
        for i,x in [(0,50),(220,350)]:
            marker=cv2.aruco.generateImageMarker(dictionary,i,120)
            image[100:220,x:x+120]=marker[:,:,None]
        report=analyze(image,base="agv_1")
        self.assertEqual(set(report["groups"]),{"pallet_1","agv_1"})
        self.assertEqual(report["groups"]["pallet_1"]["status"],"未校正")
        self.assertEqual(report["relative"],{})


if __name__=="__main__":
    unittest.main()
