import unittest
from types import SimpleNamespace
from vision.models import CameraIntrinsics,RigidTransform,GeometryLimits,FrameStamp
from vision.calibration import IntrinsicCalibration
from vision.xyz_evaluation import reconstruct_point,validate_pair,assess

CAL=IntrinsicCalibration(CameraIntrinsics("cam","cal",(640,480),800,800,320,240),(0,0,0,0,0),.1,"a"*64)
LIMITS=GeometryLimits(10,.1,1,1,1,1)

def pose(x):
    return SimpleNamespace(rms_px=.1,transform=RigidTransform("P","C",
        ((1,0,0,x),(0,1,0,0),(0,0,1,400),(0,0,0,1)),"cal","synthetic"))

def pair():
    board=SimpleNamespace(board_id="board",revision="r")
    def snap(n,x):
        frame=SimpleNamespace(stamp=FrameStamp("cam","epoch",str(n),n,(640,480),"env"))
        return frame,CAL,board,"limits",pose(x),str(n)*64
    return snap(1,0),snap(2,50)

class XYZTests(unittest.TestCase):
    def test_known_point(self):
        r=reconstruct_point(CAL,pose(0),pose(50),(340,260),(440,260),LIMITS,.1)
        for actual,expected in zip(r["point_p_mm"],(10,10,0)):
            self.assertAlmostEqual(actual,expected,places=7)
        self.assertAlmostEqual(r["baseline_mm"],50)

    def test_no_baseline(self):
        with self.assertRaisesRegex(ValueError,"baseline"):
            reconstruct_point(CAL,pose(0),pose(0),(340,260),(340,260),LIMITS,.1)

    def test_parallel_rays(self):
        with self.assertRaisesRegex(ValueError,"parallax"):
            reconstruct_point(CAL,pose(0),pose(50),(340,260),(340,260),LIMITS,.1)

    def test_ray_gap(self):
        with self.assertRaises(ValueError):
            reconstruct_point(CAL,pose(0),pose(50),(340,260),(440,300),LIMITS,.1)

    def test_pair_replay_rejected(self):
        a,b=pair()
        with self.assertRaises(ValueError): validate_pair(a,a)
        with self.assertRaises(ValueError): validate_pair(b,a)
        with self.assertRaises(ValueError): validate_pair(a,b[:-1]+(a[-1],))

    def test_measurement_identity_and_errors(self):
        a,b=pair()
        data={"image_a_sha256":a[-1],"image_b_sha256":b[-1],"board_id":"board","board_revision":"r",
              "points":[{"point_id":"p","uv_a_px":[340,260],"uv_b_px":[440,260],"measured_p_mm":[10,10,2]},
                        {"point_id":"bad","uv_a_px":[340,260],"uv_b_px":[340,260],"measured_p_mm":[0,0,0]}]}
        r=assess(a,b,data,limits=LIMITS,roundtrip=.1)
        self.assertEqual((r["estimated"],r["rejected"]),(1,1))
        self.assertAlmostEqual(r["mean_3d_mm"],2,places=7)
        with self.assertRaises(ValueError):
            assess(a,b,dict(data,image_a_sha256="bad"),limits=LIMITS,roundtrip=.1)
