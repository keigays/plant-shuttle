import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
import json
import cv2
import numpy as np
from vision.aruco_monitor_live import (DiagnosticCapture, fourcc_text, save_snapshot,
    work_area, fit_display, status_lines, WINDOW_MARGIN)


class FakeCapture:
    def __init__(self, frame=None, opened=True, accept=True):
        self.frame=frame
        self.opened=opened
        self.accept=accept
        self.properties={}
        self.calls=[]
        self.releases=0
    def isOpened(self):
        return self.opened
    def set(self, prop, value):
        self.calls.append((prop,value))
        if self.accept:
            self.properties[prop]=value
        return self.accept
    def get(self, prop):
        return self.properties.get(prop,0.)
    def read(self):
        return self.frame is not None,self.frame
    def release(self):
        self.releases+=1


class LiveTests(unittest.TestCase):
    def test_no_open_without_approval(self):
        def fail():
            self.fail("factory called")
        with self.assertRaises(PermissionError):
            DiagnosticCapture(fail,live=True)

    def test_request_4k_and_report_actual(self):
        f=FakeCapture(np.zeros((720,1280,3),np.uint8))
        s=DiagnosticCapture(lambda:f,live=True,approved=True,fourcc="MJPG")
        try:
            m=s.metadata(s.read())
            self.assertEqual(m["requested_resolution"],[3840,2160])
            self.assertEqual(m["actual_resolution"],[1280,720])
            self.assertEqual(m["fourcc"],"MJPG")
        finally:
            s.close()
        self.assertEqual(f.releases,1)

    def test_failed_open_releases(self):
        f=FakeCapture(opened=False)
        with self.assertRaises(RuntimeError):
            DiagnosticCapture(lambda:f,live=False)
        self.assertEqual(f.releases,1)

    def test_failed_live_read_releases(self):
        f=FakeCapture()
        s=DiagnosticCapture(lambda:f,live=True,approved=True)
        with self.assertRaises(RuntimeError):
            s.read()
        s.close()
        self.assertEqual(f.releases,1)

    def test_video_eof_and_no_setting(self):
        f=FakeCapture()
        s=DiagnosticCapture(lambda:f,live=False)
        try:
            self.assertIsNone(s.read())
            self.assertEqual(f.calls,[])
            with self.assertRaises(ValueError):
                s.focus(auto=True)
        finally:
            s.close()

    def test_manual_focus_reports_raw_values(self):
        f=FakeCapture()
        s=DiagnosticCapture(lambda:f,live=True,approved=True)
        try:
            result=s.focus(auto=False,value=515)
            self.assertTrue(result["auto_set_ok"])
            self.assertTrue(result["focus_set_ok"])
            self.assertEqual(result["focus_raw"],515)
            self.assertEqual(result["auto_raw"],0)
        finally:
            s.close()

    def test_failed_auto_request_does_not_set_focus(self):
        f=FakeCapture(accept=False)
        s=DiagnosticCapture(lambda:f,live=True,approved=True)
        try:
            result=s.focus(auto=False,value=515)
            self.assertFalse(result["auto_set_ok"])
            self.assertIsNone(result["focus_set_ok"])
            self.assertNotIn(cv2.CAP_PROP_FOCUS,[p for p,v in f.calls])
        finally:
            s.close()

    def test_fourcc_invalid(self):
        self.assertIsNone(fourcc_text(0))
        self.assertIsNone(fourcc_text(float("nan")))
        self.assertEqual(fourcc_text(cv2.VideoWriter_fourcc(*"MJPG")),"MJPG")

    def test_snapshot_no_overwrite(self):
        from PIL import Image
        with TemporaryDirectory() as root:
            folder=Path(root)/"one"
            frame=np.zeros((10,10,3),np.uint8)
            preview=Image.new("RGB",(10,10))
            save_snapshot(folder,frame,preview,{"diagnostic_only":True})
            self.assertTrue((folder/"raw.png").is_file())
            self.assertTrue((folder/"preview.png").is_file())
            self.assertTrue(json.loads((folder/"report.json").read_text(encoding="utf-8"))["diagnostic_only"])
            with self.assertRaises(FileExistsError):
                save_snapshot(folder,frame,preview,{})


class DisplayFitTests(unittest.TestCase):
    """Approved 2026-12-17: whole window visible at 125% scaling; display-only."""
    PANEL=(1460,870)  # compose() size for a 4K frame (960x540 preview + 500 side)

    def test_old_limit_overflowed_125_percent_work_area(self):
        area=(0,0,1536,816)  # 1920x1080 at 125% minus taskbar, logical pixels
        old=min(1.,1400/self.PANEL[0],900/self.PANEL[1])
        self.assertGreater(self.PANEL[1]*old+WINDOW_MARGIN[1],area[3])
        s=fit_display(self.PANEL,area)
        self.assertLessEqual(self.PANEL[0]*s+WINDOW_MARGIN[0],area[2])
        self.assertLessEqual(self.PANEL[1]*s+WINDOW_MARGIN[1],area[3])
        self.assertGreater(s,0.8)  # text stays readable (18px font -> >14px)

    def test_never_enlarges_and_rejects_bad_area(self):
        self.assertEqual(fit_display((640,480),(0,0,3840,2160)),1.)
        with self.assertRaises(ValueError):
            fit_display(self.PANEL,(0,0,10,10))

    def test_work_area_shape(self):
        x,y,w,h=work_area()
        self.assertTrue(w>0 and h>0)

    def test_status_lines_show_unreadable_as_unverified(self):
        a,b=status_lines({"actual_resolution":[3840,2160],"observed_loop_fps":29.5,
            "backend":"msmf","fourcc":"MJPG","autofocus_raw":0.,"focus_raw":30.,"zoom_raw":None})
        self.assertIn("3840×2160",a)
        self.assertIn("29.5",a)
        self.assertIn("msmf MJPG",a)
        self.assertIn("焦点 30",b)
        self.assertIn("ズーム 未確認",b)
        a,b=status_lines({"actual_resolution":None,"observed_loop_fps":None})
        self.assertIn("解像度 未確認",a)
        self.assertIn("AF 未確認",b)


class ZoomReadTests(unittest.TestCase):
    def test_zoom_read_never_set(self):
        f=FakeCapture(np.zeros((4,4,3),np.uint8))
        f.properties[cv2.CAP_PROP_ZOOM]=100.
        s=DiagnosticCapture(lambda:f,live=True,approved=True,fourcc="MJPG")
        try:
            s.focus(auto=False,value=30)
            m=s.metadata(s.read())
            self.assertEqual(m["zoom_raw"],100.)
            self.assertNotIn(cv2.CAP_PROP_ZOOM,[p for p,v in f.calls])
            f.properties[cv2.CAP_PROP_ZOOM]=float("nan")
            self.assertIsNone(s.metadata(s.read())["zoom_raw"])
        finally:
            s.close()

    def test_video_has_no_zoom(self):
        f=FakeCapture(np.zeros((4,4,3),np.uint8))
        s=DiagnosticCapture(lambda:f,live=False)
        try:
            self.assertIsNone(s.metadata(s.read())["zoom_raw"])
        finally:
            s.close()


if __name__=="__main__":
    unittest.main()
