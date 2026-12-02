"""Offline numerical and temporary-file tests; no device or model loading."""
import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
import numpy as np
from vision.calibration import load_legacy_npz,fit_rigid,verify_independent,external_candidate
from vision.calibration_store import InstallationCandidate,save_candidate,load_candidate
from vision.transforms import apply

A=((0,0,0),(10,0,0),(0,20,0),(0,0,30))
B=((100,20,30),(100,30,30),(80,20,30),(100,20,60))
CHECK=((3,4,5),(7,8,9),(2,1,3))
CHECK_B=((96,23,35),(92,27,39),(99,22,33))

class CalibrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.npz=self.root/"camera.npz"
        self.data=dict(camera_matrix=np.array([[800.,0,640],[0,810,360],[0,0,1]]),
                       dist_coeffs=np.array([[.1,-.02,0,0,0]]),
                       image_width=1280,image_height=720,rms=.4)
        np.savez(self.npz,**self.data)
    def intrinsic(self):
        return load_legacy_npz(self.npz,camera_id="cam",calibration_id="cal",expected_resolution=(1280,720))
    def fit(self,a=A,b=B,**kwargs):
        return fit_rigid(a,b,from_frame="M",to_frame="B",revision="cal",max_fit_error_mm=.001,**kwargs)
    def candidate(self):
        c=fit_rigid(A,A,from_frame="M",to_frame="C",revision="cal",max_fit_error_mm=.001)
        return InstallationCandidate("site","env","arm","board","tool",self.intrinsic(),self.fit().transform,c.transform)
    def load(self,path,**kwargs):
        expected=dict(installation_id="site",environment_revision="env",camera_id="cam",
                      arm_id="arm",board_revision="board",tool_revision="tool",calibration_id="cal",resolution=(1280,720))
        expected.update(kwargs)
        return load_candidate(path,**expected)
    def test_intrinsic(self):
        c=self.intrinsic()
        self.assertEqual(c.intrinsics.fx,800)
        self.assertEqual(c.intrinsics.fy,810)
        self.assertEqual(c.distortion,(.1,-.02,0,0,0))
        self.assertEqual(len(c.source_sha256),64)
    def test_wrong_resolution(self):
        with self.assertRaises(ValueError):
            load_legacy_npz(self.npz,camera_id="cam",calibration_id="cal",expected_resolution=(640,480))
    def test_invalid_npz(self):
        for changes in ({"dist_coeffs":np.zeros(8)},{"rms":np.nan},
                        {"camera_matrix":np.eye(2)},{"dist_coeffs":np.array([object()]*5)},
                        {"image_width":1280.0},{"rms":-1.}):
            with self.subTest(changes=changes):
                np.savez(self.npz,**(self.data|changes))
                with self.assertRaises(ValueError):
                    self.intrinsic()
    def test_rigid(self):
        f=self.fit()
        for x,y in zip(apply(f.transform,(3,4,5)),CHECK_B[0]):
            self.assertAlmostEqual(x,y,places=8)
        self.assertLess(max(f.fit_errors_mm),1e-8)
    def test_degenerate(self):
        with self.assertRaises(ValueError):
            self.fit(((0,0,0),(1,0,0),(2,0,0)),((0,0,0),(1,0,0),(2,0,0)))
    def test_reflection(self):
        with self.assertRaises(ValueError):
            self.fit(A,tuple((-x,y,z) for x,y,z in A))
    def test_residual(self):
        with self.assertRaises(ValueError):
            self.fit(A,B[:-1]+((100,20,90),))
    def test_independent(self):
        errors=verify_independent(self.fit().transform,CHECK,CHECK_B,fit_source_points=A,max_error_mm=.001)
        self.assertLess(max(errors),1e-8)
    def test_independent_wrong(self):
        with self.assertRaises(ValueError):
            verify_independent(self.fit().transform,CHECK,CHECK,fit_source_points=A,max_error_mm=.001)
    def test_independent_overlap(self):
        with self.assertRaises(ValueError):
            verify_independent(self.fit().transform,A,B,fit_source_points=A,max_error_mm=.001)
    def test_roundtrip(self):
        p=self.root/"candidate.json"
        c=self.candidate()
        save_candidate(p,c)
        self.assertEqual(self.load(p),c)
        for x,y in zip(apply(self.load(p).camera_to_arm,(3,4,5)),CHECK_B[0]):
            self.assertAlmostEqual(x,y,places=8)
    def test_revision_mismatch(self):
        p=self.root/"candidate.json"
        save_candidate(p,self.candidate())
        for kw in ({"environment_revision":"other"},{"camera_id":"other"},{"tool_revision":"other"},{"calibration_id":"other"},{"resolution":(640,480)}):
            with self.subTest(kw=kw),self.assertRaises(ValueError):
                self.load(p,**kw)
    def test_tamper(self):
        p=self.root/"candidate.json"
        save_candidate(p,self.candidate())
        obj=json.loads(p.read_text(encoding="utf-8"))
        obj["payload"]["arm_id"]="wrong"
        p.write_text(json.dumps(obj),encoding="utf-8")
        with self.assertRaises(ValueError):
            self.load(p)
    def test_not_active(self):
        p=self.root/"candidate.json"
        save_candidate(p,self.candidate())
        obj=json.loads(p.read_text(encoding="utf-8"))
        obj["kind"]="active"
        p.write_text(json.dumps(obj),encoding="utf-8")
        with self.assertRaises(ValueError):
            self.load(p)
    def test_chain_revision(self):
        c=self.candidate()
        with self.assertRaises(ValueError):
            replace(c,camera_from_board=replace(c.camera_from_board,revision="other"))
if __name__=="__main__":
    unittest.main()
