import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
import json
import cv2
import numpy as np
from vision.aruco_monitor_live import DiagnosticCapture, fourcc_text, save_snapshot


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


if __name__=="__main__":
    unittest.main()
