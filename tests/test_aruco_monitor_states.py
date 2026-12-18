"""Review No.6, 9, 10, 11: lift-state geometry, selection, lost base, duplicate IDs.

Offline only: synthetic images and in-memory reports, no window or camera.
"""
import unittest
import cv2
import numpy as np
from vision.aruco_monitor_core import parse_lift_states, resolve_geometry, estimate_group
from vision.aruco_monitor import analyze
from vision.aruco_monitor_demo import scene, evaluate
from vision.aruco_monitor_view import Selection, group_state
from vision.aruco_monitor_live import handle_key
from vision.markers import PoseLimits


def square(x,y,z,s=40):
    return [[x,y+s,z],[x+s,y+s,z],[x+s,y,z],[x,y,z]]


def agv(z):
    return {"220":square(-20,70,z),"221":square(-90,-60,z),"222":square(50,-60,z)}


PALLET={"0":square(0,160,0),"1":square(160,160,0),"2":square(0,0,0),"3":square(160,0,0)}


class LiftStateTests(unittest.TestCase):
    def raw(self):
        return {"agv_1":{"lift_states":{"down":agv(120),"up":agv(150)}},"pallet_1":PALLET}

    def test_selected_state_used(self):
        g=resolve_geometry(self.raw(),{"agv_1":"up"})
        self.assertEqual(g["agv_1"][220][0][2],150)
        self.assertEqual(set(g["pallet_1"]),{0,1,2,3})

    def test_invalid_declarations_rejected(self):
        for raw,states in ((self.raw(),{}),
                           (self.raw(),{"agv_1":"middle"}),
                           (self.raw(),{"agv_1":"up","agv_2":"up"}),
                           ({"agv_1":agv(120)},{"agv_1":"down"}),
                           ({"pallet_1":{"01":PALLET["0"]}},{}),
                           ({"pallet_1":{"x":PALLET["0"]}},{}),
                           ({"agv_1":{"lift_states":{"down":agv(120)},"extra":1}},{"agv_1":"down"})):
            with self.assertRaises(ValueError,msg=(raw.keys(),states)):
                resolve_geometry(raw,states)

    def test_parse_cli(self):
        self.assertEqual(parse_lift_states(["agv_1=down","agv_2=up"]),
                         {"agv_1":"down","agv_2":"up"})
        for bad in (["agv_1"],["pallet_1=down"],["agv_1=down","agv_1=up"],["agv_1="]):
            with self.assertRaises(ValueError,msg=bad):
                parse_lift_states(bad)

    def test_height_changes_floor_origin(self):
        image,cal,_,_=scene()
        from vision.camera import CapturedFrame
        from vision.models import FrameStamp
        from vision.aruco_monitor_core import detect
        frame=CapturedFrame.from_array(FrameStamp("synthetic","demo","1",0.,(1280,720),"t"),
                                       image,"synthetic",0.,0.)
        obs=tuple(o for o in detect(image) if o[0]>=220)
        limits=PoseLimits(2,3.,0.001)
        origins={}
        for state in ("down","up"):
            g=resolve_geometry(self.raw(),{"agv_1":state})
            tf=estimate_group(frame,cal,"agv_1",g["agv_1"],obs,limits)[0]
            m=np.array(tf.matrix)
            origins[state]=(m[:3,3],m[:3,2])
        # Same image, markers declared 30 mm higher above the floor ("up"):
        # the floor origin lies 30 mm further along -Z, so down - up = +30 Z.
        diff=origins["down"][0]-origins["up"][0]
        np.testing.assert_allclose(diff,30*origins["up"][1],atol=1e-6)


class SelectionTests(unittest.TestCase):
    def report(self):
        _,_,r=evaluate()
        return r

    def test_target_equal_to_base_rejected(self):
        s=Selection()
        r=s.apply(self.report())
        self.assertEqual((s.base,s.target),("agv_1","pallet_1"))
        s.click("target","agv_1",r)
        self.assertIn("同じ",s.message)
        self.assertEqual(s.target,"pallet_1")

    def test_non_estimable_base_rejected(self):
        s=Selection()
        r=s.apply(self.report())
        r["groups"]["pallet_1"]["status"]="未校正"
        s.click("base","pallet_1",r)
        self.assertEqual(s.base,"agv_1")
        self.assertIn("基準にできません",s.message)

    def test_clear_then_restore_auto(self):
        s=Selection()
        s.apply(self.report())
        s.clear_target()
        self.assertIsNone(s.apply(self.report())["selected_target"])
        s.restore_auto()
        self.assertEqual(s.apply(self.report())["selected_target"],"pallet_1")

    def test_lost_base_is_reported_not_reused(self):
        s=Selection()
        s.apply(self.report())
        empty=analyze(np.full((720,1280,3),255,np.uint8))
        s.apply(empty)
        self.assertEqual(empty["base"],"agv_1")
        self.assertEqual(empty["base_state"],"今フレーム未検出")
        self.assertEqual(empty["relative"],{})
        self.assertIsNone(empty["selected_measurement"])

    def test_group_state_reason(self):
        r={"groups":{"a":{"status":"推定不可","reason":"insufficient visible markers"}}}
        self.assertEqual(group_state(r,"a"),"推定不可: insufficient visible markers")

    def test_keys(self):
        state={"selection":Selection(),"advance":False,"axes":True,"distances":True,
               "angles":True,"detail":False}
        self.assertEqual(handle_key(ord("q"),state),"quit")
        self.assertEqual(handle_key(27,state),"quit")
        self.assertEqual(handle_key(ord("s"),state),"save")
        handle_key(ord("c"),state)
        self.assertFalse(state["selection"].auto_target)
        handle_key(ord("r"),state)
        self.assertTrue(state["selection"].auto_target)
        handle_key(ord("b"),state)
        self.assertTrue(state["advance"])
        self.assertEqual(handle_key(ord("["),state),"focus_down")
        self.assertEqual(handle_key(ord("a"),state),"autofocus")


class AnalyzeAbnormalTests(unittest.TestCase):
    def test_duplicate_id_blocks_pose_and_relative(self):
        image,cal,geometry,_=scene()
        marker=cv2.aruco.generateImageMarker(
            cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_250),0,80)
        image=image.copy()
        image[620:700,1180:1260]=marker[:,:,None]
        r=analyze(image,calibration=cal,geometry=geometry,limits=PoseLimits(2,3.,0.001),
                  base="agv_1")
        row=r["groups"]["pallet_1"]
        self.assertEqual(row["status"],"ID重複")
        self.assertNotIn("T_cam_board",row)
        self.assertNotIn("pallet_1",r["relative"])
        self.assertEqual(r["groups"]["agv_1"]["status"],"診断用推定")

    def test_calibration_resolution_mismatch(self):
        image,cal,geometry,_=scene()
        small=cv2.resize(image,(960,540),interpolation=cv2.INTER_AREA)
        r=analyze(small,calibration=cal,geometry=geometry,limits=PoseLimits(2,3.,0.001))
        for row in r["groups"].values():
            self.assertEqual(row["status"],"推定不可")
            self.assertIn("mismatch",row["reason"])


if __name__=="__main__":
    unittest.main()
