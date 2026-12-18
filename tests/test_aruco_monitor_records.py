"""Review No.2-5, 7, 8, 13: conditions gate, records, atomic save, 4K calibration record.

Offline only: fake capture objects, synthetic images and temporary folders.
"""
import csv
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import cv2
import numpy as np
from PIL import Image
from vision.aruco_monitor_record import (metric_gate, load_conditions_record, save_snapshot,
    validate_conditions)
from vision.aruco_calibration_record import (calibrate_snapshots, build_record,
    collect_snapshots)
from vision.aruco_monitor_demo import evaluate, scene
from vision.aruco_monitor import compare_refinements
from vision.aruco_monitor_view import rebase
from vision.aruco_monitor_live import DiagnosticCapture
from vision.calibration import load_legacy_intrinsics

CAPTURE={"source":"live_unverified","backend":"dshow","fourcc":"MJPG",
         "focus_requested":30.0,"focus_raw":30.0,"autofocus_raw":0.0}


def record(sha="a"*64):
    return {"format":"plant-shuttle.aruco-calibration-conditions","version":1,
            "camera_id":"cam","calibration_id":"cal4k","calibration_sha256":sha,
            "resolution":[1280,720],"rms_px":0.4,"capture":dict(CAPTURE),
            "created_at_utc":"2026-12-16T00:00:00+00:00"}


def meta(**kw):
    m={"actual_resolution":[1280,720],"backend":"dshow","fourcc":"MJPG",
       "focus_raw":30.0,"autofocus_raw":0.0}
    m.update(kw)
    return m


FOCUS={"auto_requested":False,"auto_set_ok":True,"focus_set_ok":True,"focus_requested":30.0}


class GateTests(unittest.TestCase):
    def gate(self,**kw):
        args=dict(mode="live",metric=True,expected_resolution=(1280,720),meta=meta(),
                  focus_result=dict(FOCUS),record=record(),requested_focus=30.0)
        args.update(kw)
        return metric_gate(**args)

    def test_matching_conditions_allowed(self):
        g=self.gate()
        self.assertTrue(g["allowed"])
        self.assertIn("物理的固定は未証明",g["status"])

    def test_zero_readbacks_and_provisional_are_flagged(self):
        rec=record()
        rec["capture"]["focus_raw"]=0.0
        rec["purpose"]="provisional"
        g=self.gate(record=rec,meta=meta(focus_raw=0.0))
        self.assertTrue(g["allowed"])          # existing rule unchanged; only notes added
        zero=[n for n in g["unverified"] if "0同士" in n]
        self.assertEqual(len(zero),1)
        self.assertIn("焦点",zero[0])
        self.assertIn("AF",zero[0])
        self.assertIn("仮校正の記録（参考値）",g["unverified"])
        bad=record()
        bad["purpose"]="formal"
        with self.assertRaises(ValueError):
            validate_conditions(bad)

    def test_each_mismatch_disables_metric(self):
        cases={"解像度":dict(meta=meta(actual_resolution=[1920,1080])),
               "焦点読取値":dict(meta=meta(focus_raw=35.0)),
               "AF読取値":dict(meta=meta(autofocus_raw=1.0)),
               "取得方式":dict(meta=meta(backend="msmf")),
               "映像形式":dict(meta=meta(fourcc="YUY2")),
               "手動焦点":dict(focus_result={"auto_requested":True,"auto_set_ok":True,
                                          "focus_set_ok":None,"focus_requested":None}),
               "焦点要求値":dict(requested_focus=35.0),
               "記録なし":dict(record=None)}
        for word,kw in cases.items():
            g=self.gate(**kw)
            self.assertFalse(g["allowed"],word)
            self.assertTrue(any(word in r for r in g["reasons"]),(word,g["reasons"]))

    def test_zoom_readback(self):
        rec=record()
        rec["capture"]["zoom_raw"]=100.
        g=self.gate(record=rec,meta=meta(zoom_raw=100.))
        self.assertTrue(g["allowed"])
        self.assertFalse(any("ズーム" in n for n in g["unverified"]),g["unverified"])
        self.assertNotIn("ズーム",g["status"])
        g=self.gate(record=rec,meta=meta(zoom_raw=120.))
        self.assertFalse(g["allowed"])
        self.assertIn("ズーム読取値が校正時と不一致",g["reasons"])
        # Unreadable now, unreadable at calibration, or not recorded: never "fixed".
        for r,m in ((rec,meta(zoom_raw=None)),(dict(record(),capture=dict(CAPTURE,zoom_raw=None)),
                     meta(zoom_raw=100.)),(record(),meta(zoom_raw=100.))):
            g=self.gate(record=r,meta=m)
            self.assertTrue(g["allowed"])
            zoom=[n for n in g["unverified"] if "ズーム" in n]
            self.assertEqual(len(zoom),1)
            self.assertIn("ズーム未確認",zoom[0])
            self.assertNotIn("ズーム",g["status"])

    def test_video_marked_unverified_and_pixel_only(self):
        g=self.gate(mode="video",record=None,focus_result=None)
        self.assertTrue(g["allowed"])
        self.assertIn("未確認",g["status"])
        self.assertFalse(self.gate(metric=False)["allowed"])
        self.assertTrue(self.gate(mode="synthetic")["allowed"])


class RecordFileTests(unittest.TestCase):
    def cal(self,root,w=1280,h=720):
        path=Path(root)/"c.npz"
        np.savez(path,camera_matrix=np.array([[900.,0,640],[0,900.,360],[0,0,1]]),
                 dist_coeffs=np.zeros((1,5)),image_width=np.int64(w),image_height=np.int64(h),
                 rms=np.float64(0.4))
        return load_legacy_intrinsics(path,camera_id="cam",calibration_id="cal4k",
                                      expected_resolution=(w,h),max_rms_px=1.)

    def test_binding_to_npz_identity_and_resolution(self):
        with TemporaryDirectory() as root:
            cal=self.cal(root)
            path=Path(root)/"r.json"
            path.write_text(json.dumps(record(cal.source_digest)),encoding="utf-8")
            self.assertEqual(len(load_conditions_record(path,cal)["record_sha256"]),64)
            for change in ({"calibration_sha256":"b"*64},{"camera_id":"other"},
                           {"resolution":[3840,2160]}):
                bad=dict(record(cal.source_digest),**change)
                path.write_text(json.dumps(bad),encoding="utf-8")
                with self.assertRaises(ValueError,msg=change):
                    load_conditions_record(path,cal)

    def test_schema_rejects_missing_or_nan_capture(self):
        bad=record()
        bad["capture"]=dict(CAPTURE,focus_raw=float("nan"))
        with self.assertRaises(ValueError):
            validate_conditions(bad)
        bad=record()
        bad["capture"]["zoom_raw"]=float("inf")
        with self.assertRaises(ValueError):
            validate_conditions(bad)
        ok=record()
        ok["capture"]["zoom_raw"]=None
        validate_conditions(ok)
        bad=record()
        del bad["capture"]["autofocus_raw"]
        with self.assertRaises(ValueError):
            validate_conditions(bad)


class ReportTests(unittest.TestCase):
    def test_report_and_csv_provenance(self):
        _,_,r=evaluate()
        rec=r["record"]
        self.assertEqual(rec["detector"]["corner_refinement"],"none")
        self.assertEqual(rec["camera_identity"],"declared_unverified")
        self.assertEqual(rec["calibration"]["identity"],"declared_unverified")
        self.assertIn("T",rec["captured_at_utc"])
        self.assertEqual(rec["limits"]["min_markers"],2)
        self.assertEqual(r["groups"]["agv_1"]["expected_markers"],3)
        self.assertEqual(r["groups"]["pallet_1"]["expected_markers"],4)
        with TemporaryDirectory() as root:
            folder=save_snapshot(Path(root)/"s",np.zeros((4,4,3),np.uint8),
                                 Image.new("RGB",(4,4)),r)
            with (folder/"measurements.csv").open(encoding="utf-8-sig",newline="") as f:
                rows={x["target"]:x for x in csv.DictReader(f)}
        self.assertEqual(rows["agv_1"]["is_base"],"True")
        self.assertEqual(rows["pallet_1"]["marker_count"],"4")
        self.assertEqual(rows["pallet_1"]["corner_refinement"],"none")
        self.assertTrue(float(rows["pallet_1"]["rms_px"])>=0)

    def test_rebase_keeps_revision_and_rejects_mixing(self):
        _,_,r=evaluate()
        self.assertEqual(r["groups"]["pallet_1"]["pose_revision"],"demo")
        r["groups"]["pallet_1"]["pose_revision"]="other"
        with self.assertRaises(ValueError):
            rebase(r,"agv_1")

    def test_refinement_comparison(self):
        image,_,_,_=scene()
        c=compare_refinements(image)
        self.assertEqual(set(c["methods"]),{"none","subpix","contour","apriltag"})
        for m in c["methods"].values():
            self.assertEqual(len(m["detected_ids"]),7)
            self.assertTrue(all(math.isfinite(v) for v in m["max_corner_shift_vs_none_px"].values()))
        self.assertIn("not an accuracy",c["note"])


class SaveTests(unittest.TestCase):
    def test_nan_leaves_nothing(self):
        with TemporaryDirectory() as root:
            folder=Path(root)/"s"
            with self.assertRaises(ValueError):
                save_snapshot(folder,np.zeros((4,4,3),np.uint8),Image.new("RGB",(4,4)),
                              {"x":float("nan")})
            self.assertEqual(list(Path(root).iterdir()),[])

    def test_write_failure_removes_partial(self):
        class BadPreview:
            def save(self,f,format=None):
                raise OSError("disk full (simulated)")
        with TemporaryDirectory() as root:
            with self.assertRaises(OSError):
                save_snapshot(Path(root)/"s",np.zeros((4,4,3),np.uint8),BadPreview(),{})
            self.assertEqual(list(Path(root).iterdir()),[])

    def test_existing_folder_untouched(self):
        with TemporaryDirectory() as root:
            folder=Path(root)/"s"
            folder.mkdir()
            (folder/"keep.txt").write_text("evidence")
            with self.assertRaises(FileExistsError):
                save_snapshot(folder,np.zeros((4,4,3),np.uint8),Image.new("RGB",(4,4)),{})
            self.assertEqual([p.name for p in folder.iterdir()],["keep.txt"])


class FakeCapture:
    def __init__(self,values):
        self.values=values
    def isOpened(self):
        return True
    def set(self,prop,value):
        return True
    def get(self,prop):
        return self.values.get(prop,0.)
    def release(self):
        pass


class CaptureRecordTests(unittest.TestCase):
    def test_nan_readback_becomes_none_and_backend_recorded(self):
        f=FakeCapture({cv2.CAP_PROP_FOCUS:float("nan"),cv2.CAP_PROP_AUTOFOCUS:float("inf")})
        s=DiagnosticCapture(lambda:f,live=True,approved=True,backend="dshow",fourcc="MJPG")
        try:
            r=s.focus(auto=False,value=30)
            self.assertIsNone(r["focus_raw"])
            self.assertIsNone(r["auto_raw"])
            self.assertEqual(r["focus_requested"],30.)
            json.dumps(r,allow_nan=False)
            m=s.metadata(np.zeros((2,2,3),np.uint8))
            self.assertEqual((m["backend"],m["fourcc_requested"]),("dshow","MJPG"))
        finally:
            s.close()


def chess_image(k,r,t,size=(1280,720),px=20,sq=28.,cols=9,rows=6):
    pattern=np.full(((rows+3)*px,(cols+3)*px),255,np.uint8)
    for i in range(rows+1):
        for j in range(cols+1):
            if (i+j)%2==0:
                pattern[(i+1)*px:(i+2)*px,(j+1)*px:(j+2)*px]=0
    s=np.array([[sq/px,0,-2*sq],[0,sq/px,-2*sq],[0,0,1]])
    h=k@np.column_stack([r[:,0],r[:,1],t])@s
    return cv2.warpPerspective(pattern,h,size,flags=cv2.INTER_LINEAR,borderValue=255)


class CalibrationRecordTests(unittest.TestCase):
    k=np.array([[900.,0,640],[0,900.,360],[0,0,1]])

    def write_snapshots(self,root,n=8,**override):
        rng=np.random.default_rng(3)
        for idx in range(n):
            ang=np.radians(rng.uniform(-25,25,3))
            ang[2]=np.radians(rng.uniform(-10,10))
            r,_=cv2.Rodrigues(ang)
            t=np.array([rng.uniform(-200,-60),rng.uniform(-120,-40),rng.uniform(550,700)])
            image=cv2.cvtColor(chess_image(self.k,r,t),cv2.COLOR_GRAY2BGR)
            folder=Path(root)/f"{idx:03d}"
            folder.mkdir()
            (folder/"raw.png").write_bytes(cv2.imencode(".png",image)[1].tobytes())
            rep={"source":"live_unverified","actual_resolution":[1280,720],"backend":"dshow",
                 "fourcc":"MJPG","focus_raw":30.0,"autofocus_raw":0.0,
                 "focus_request_result":dict(FOCUS)}
            if idx==n-1:
                rep.update(override)
            (folder/"report.json").write_text(json.dumps(rep),encoding="utf-8")

    def test_compute_and_bind_record(self):
        with TemporaryDirectory() as root:
            self.write_snapshots(root)
            (Path(root)/"999.partial").mkdir()
            folders=collect_snapshots(root)
            self.assertEqual(len(folders),8)
            data,summary=calibrate_snapshots(folders,inner_corners=(9,6),square_mm=28.,
                                             min_images=6)
            self.assertGreaterEqual(len(summary["used"]),6)
            rec=build_record(data,summary,camera_id="cam",calibration_id="cal4k",
                             inner_corners=(9,6),square_mm=28.)
            npz=Path(root)/"new.npz"
            npz.write_bytes(data)
            cal=load_legacy_intrinsics(npz,camera_id="cam",calibration_id="cal4k",
                                       expected_resolution=(1280,720),max_rms_px=1.)
            self.assertAlmostEqual(cal.intrinsics.fx,900.,delta=9.)
            path=Path(root)/"rec.json"
            path.write_text(json.dumps(rec,allow_nan=False),encoding="utf-8")
            loaded=load_conditions_record(path,cal)
            self.assertEqual(loaded["capture"]["focus_requested"],30.)
            self.assertEqual(loaded["capture"]["fourcc"],"MJPG")
            self.assertIsNone(loaded["capture"]["zoom_raw"])  # snapshots had no zoom readback
            self.assertIn("zoom",loaded["limitations"])

    def test_mixed_conditions_rejected(self):
        for override in ({"focus_raw":31.0},{"autofocus_raw":1.0},{"backend":"msmf"},
                         {"focus_request_result":dict(FOCUS,auto_requested=True)},
                         {"source":"saved_video"},{"zoom_raw":100.0}):
            with TemporaryDirectory() as root:
                self.write_snapshots(root,n=4,**override)
                with self.assertRaises(ValueError,msg=override):
                    calibrate_snapshots(collect_snapshots(root),inner_corners=(9,6),
                                        square_mm=28.,min_images=3)

    def test_too_few_images(self):
        with TemporaryDirectory() as root:
            self.write_snapshots(root,n=3)
            with self.assertRaisesRegex(ValueError,"usable images"):
                calibrate_snapshots(collect_snapshots(root),inner_corners=(9,6),
                                    square_mm=28.,min_images=5)


if __name__=="__main__":
    unittest.main()
