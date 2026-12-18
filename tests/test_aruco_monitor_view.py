import csv
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import numpy as np
from vision.aruco_monitor_view import select_base, rebase, map_points, write_csv


def report():
    a=np.eye(4)
    b=a.copy()
    b[:3,3]=[30,40,120]
    return {"frame_number":1,"groups":{
        "agv_1":{"status":"診断用推定","T_cam_board":a.tolist()},
        "pallet_1":{"status":"診断用推定","T_cam_board":b.tolist()},
        "station_A":{"status":"未校正"}},"relative":{}}


class ViewTests(unittest.TestCase):
    def test_base_cycle(self):
        r=report()
        self.assertEqual(select_base(r),"agv_1")
        self.assertEqual(select_base(r,"agv_1",True),"pallet_1")
        self.assertEqual(select_base(r,"pallet_1",True),"agv_1")

    def test_rebase(self):
        r=rebase(report(),"agv_1")
        self.assertEqual(r["relative"]["pallet_1"]["distance_mm"],130.)
        self.assertEqual(map_points(r),{"agv_1":(0.,0.),"pallet_1":(30.,40.)})
        rebase(r,"pallet_1")
        self.assertEqual(map_points(r)["agv_1"],(-30.,-40.))

    def test_missing_base_clears_values(self):
        r=rebase(report(),"agv_1")
        del r["groups"]["agv_1"]
        rebase(r,"agv_1")
        self.assertEqual(r["relative"],{})
        self.assertEqual(map_points(r),{})

    def test_csv_blank_invalid_and_no_overwrite(self):
        r=rebase(report(),"agv_1")
        with TemporaryDirectory() as root:
            path=Path(root)/"data.csv"
            write_csv(path,r)
            with path.open(encoding="utf-8-sig",newline="") as f:
                rows={x["target"]:x for x in csv.DictReader(f)}
            self.assertEqual(float(rows["pallet_1"]["distance_mm"]),130.)
            self.assertEqual(rows["station_A"]["distance_mm"],"")
            with self.assertRaises(FileExistsError):
                write_csv(path,r)

    def test_no_valid_pose(self):
        r={"groups":{"a":{"status":"未校正"}},"relative":{}}
        self.assertIsNone(select_base(r))
        self.assertEqual(map_points(rebase(r,None)),{})


if __name__=="__main__":
    unittest.main()
