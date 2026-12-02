"""Synthetic arrays and temporary files only; no hardware or legacy scripts."""
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from dataclasses import replace
import numpy as np
from vision.models import CameraIntrinsics, RigidTransform
from vision.calibration import (IntrinsicCalibration, PointPair, load_legacy_intrinsics,
    normalized_ray, fit_arm_board, verify_independent, external_candidate)
from vision.calibration_store import InstallationKey, CalibrationCandidate, save_candidate, load_candidate
from vision.transforms import apply


def tf(src,dst,t=(0,0,0)):
    return RigidTransform(src,dst,((1,0,0,t[0]),(0,1,0,t[1]),(0,0,1,t[2]),(0,0,0,1)),"cal","synthetic")


def pairs(points, prefix="f"):
    return tuple(PointPair(prefix+str(i),p,(100-p[1],20+p[0],30+p[2])) for i,p in enumerate(points))


def candidate():
    k=InstallationKey("site","env","cam","arm","board","tool","cal")
    i=IntrinsicCalibration(CameraIntrinsics("cam","cal",(640,480),800,800,320,240),
                           (0,0,0,0,0),.2,"a"*64)
    return CalibrationCandidate(k,i,tf("M","B",(10,20,30)),tf("M","C",(100,200,300)))


class CalibrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.fit=pairs(((0,0,0),(10,0,0),(0,10,0),(0,0,10)))
        self.check=pairs(((5,5,5),(20,0,8),(0,20,12)),"v")

    def npz(self, **changes):
        p=self.root/"camera.npz"
        fields=dict(camera_matrix=np.array(((800.,0,320),(0,800,240),(0,0,1))),
                    dist_coeffs=np.zeros((1,5)),image_width=640,image_height=480,rms=.2)
        fields.update(changes)
        np.savez(p,**fields)
        return p

    def load(self,p):
        return load_legacy_intrinsics(p,camera_id="cam",calibration_id="cal",
                                      expected_resolution=(640,480),max_rms_px=.5)

    def test_npz_valid(self):
        i=self.load(self.npz())
        self.assertEqual(i.intrinsics.fx,800)
        self.assertEqual(i.intrinsics.resolution,(640,480))
        self.assertEqual(len(i.source_digest),64)

    def test_npz_bad_resolution(self):
        with self.assertRaises(ValueError):
            self.load(self.npz(image_width=1280))

    def test_npz_bad_rms(self):
        for rms in (math.nan,-1,.6):
            with self.subTest(rms=rms),self.assertRaises(ValueError):
                self.load(self.npz(rms=rms))

    def test_npz_invalid_matrix(self):
        for k in (np.eye(2),np.array(((0,0,320),(0,800,240),(0,0,1))),
                  np.array(((800,1,320),(0,800,240),(0,0,1)))):
            with self.subTest(k=k),self.assertRaises(ValueError):
                self.load(self.npz(camera_matrix=k))

    def test_npz_object_rejected(self):
        with self.assertRaises(ValueError):
            self.load(self.npz(dist_coeffs=np.array([object()]*5,dtype=object)))

    def test_npz_bad_distortion(self):
        for d in (np.zeros(8),np.array([0,0,0,0,math.inf])):
            with self.subTest(d=d),self.assertRaises(ValueError):
                self.load(self.npz(dist_coeffs=d))

    def test_zero_distortion_ray(self):
        ray=normalized_ray(candidate().intrinsic,(400,280),max_roundtrip_error_px=1e-6)
        self.assertAlmostEqual(ray[0],.1)
        self.assertAlmostEqual(ray[1],.05)

    def test_distorted_ray_independent_formula(self):
        # x=.1,y=.2,r2=.05,k1=.1 => radial=1.005.
        i=replace(candidate().intrinsic,distortion=(.1,0,0,0,0))
        ray=normalized_ray(i,(400.4,400.8),max_roundtrip_error_px=1e-5)
        self.assertAlmostEqual(ray[0],.1,places=7)
        self.assertAlmostEqual(ray[1],.2,places=7)

    def test_outside_pixel(self):
        with self.assertRaises(ValueError):
            normalized_ray(candidate().intrinsic,(640,0),max_roundtrip_error_px=.1)

    def test_fit_known_rotation(self):
        t=fit_arm_board(self.fit,calibration_id="cal",max_fit_error_mm=1e-6)
        for x,y in zip(apply(t,(2,3,4)),(97,22,34)):
            self.assertAlmostEqual(x,y,places=7)

    def test_fit_planar(self):
        p=pairs(((0,0,0),(10,0,0),(0,10,0),(10,10,0)))
        t=fit_arm_board(p,calibration_id="cal",max_fit_error_mm=1e-6)
        for x,y in zip(apply(t,(2,3,4)),(97,22,34)):
            self.assertAlmostEqual(x,y,places=7)

    def test_collinear_rejected(self):
        with self.assertRaises(ValueError):
            fit_arm_board(pairs(((0,0,0),(1,0,0),(2,0,0))),calibration_id="cal",max_fit_error_mm=1)

    def test_reflection_rejected(self):
        p=tuple(PointPair(str(i),q,(-q[0],q[1],q[2])) for i,q in
                enumerate(((0,0,0),(10,0,0),(0,10,0),(0,0,10))))
        with self.assertRaises(ValueError):
            fit_arm_board(p,calibration_id="cal",max_fit_error_mm=100)

    def test_fit_error(self):
        p=self.fit[:-1]+(replace(self.fit[-1],target_mm=(100,20,60)),)
        with self.assertRaises(ValueError):
            fit_arm_board(p,calibration_id="cal",max_fit_error_mm=.01)

    def test_independent_points(self):
        t=fit_arm_board(self.fit,calibration_id="cal",max_fit_error_mm=1e-6)
        self.assertLess(max(verify_independent(t,self.fit,self.check,max_error_mm=1e-6)),1e-6)

    def test_independent_overlap(self):
        t=fit_arm_board(self.fit,calibration_id="cal",max_fit_error_mm=1e-6)
        with self.assertRaises(ValueError):
            verify_independent(t,self.fit,self.fit,max_error_mm=1)

    def test_independent_bad_error(self):
        t=fit_arm_board(self.fit,calibration_id="cal",max_fit_error_mm=1e-6)
        p=self.check[:-1]+(replace(self.check[-1],target_mm=(0,0,0)),)
        with self.assertRaises(ValueError):
            verify_independent(t,self.fit,p,max_error_mm=1)

    def test_external_composition(self):
        c=candidate()
        t=external_candidate(c.arm_from_board,c.camera_from_board)
        self.assertEqual(apply(t,(105,207,309)),(15,27,39))

    def test_store_roundtrip(self):
        c=candidate()
        p=self.root/"candidate.json"
        save_candidate(p,c)
        self.assertEqual(load_candidate(p,expected_key=c.key),c)
        self.assertEqual(json.loads(p.read_text())["payload"]["status"],"candidate")

    def test_store_revision_mismatch(self):
        c=candidate()
        p=self.root/"candidate.json"
        save_candidate(p,c)
        for name in c.key.__dataclass_fields__:
            with self.subTest(name=name),self.assertRaises(ValueError):
                load_candidate(p,expected_key=replace(c.key,**{name:"different"}))

    def test_store_corruption(self):
        c=candidate()
        p=self.root/"candidate.json"
        save_candidate(p,c)
        doc=json.loads(p.read_text())
        doc["payload"]["status"]="active"
        p.write_text(json.dumps(doc))
        with self.assertRaises(ValueError):
            load_candidate(p,expected_key=c.key)

    def test_store_interrupted_replace(self):
        c=candidate()
        p=self.root/"candidate.json"
        save_candidate(p,c)
        previous=p.read_bytes()
        with patch("vision.calibration_store.os.replace",side_effect=OSError("simulated")):
            with self.assertRaises(OSError):
                save_candidate(p,c)
        self.assertEqual(p.read_bytes(),previous)
        self.assertEqual(list(self.root.iterdir()),[p])

    def test_candidate_identity_mismatch(self):
        c=candidate()
        with self.assertRaises(ValueError):
            replace(c,key=replace(c.key,camera_id="other"))


if __name__=="__main__":
    unittest.main()
