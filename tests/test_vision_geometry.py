"""Synthetic independent fixtures; no hardware or external dependencies."""
import math
import unittest
from dataclasses import replace
from vision.models import (FrameStamp,Detection2D,RigidTransform,PlatformPose,
    ViewObservation,CameraIntrinsics,NormalizedMatch,PairContext,GeometryLimits,
    EstimateStatus,FlowerEstimate)
from vision.transforms import apply,inverse,compose,camera_to_arm,platform_point_to_arm
from vision.triangulation import reconstruct


def tf(src,dst,translation=(0,0,0),rotation=((1,0,0),(0,1,0),(0,0,1)),rev="cal"):
    return RigidTransform(src,dst,tuple(tuple(row)+(t,) for row,t in zip(rotation,translation))
                          +((0,0,0,1),),rev,"synthetic")


def view(fid,revision,time,stop,transform,uv,*,platform="table",epoch="epoch"):
    frame=FrameStamp("camera",epoch,fid,time,(1280,720),revision)
    x,y=640+800*uv[0],360+800*uv[1]
    detection=Detection2D(fid,"d","flower",(x-2,y-2,x+2,y+2),(x,y),.9,"manual")
    pose=PlatformPose(platform,transform,fid,"board",0.1,time)
    return ViewObservation(frame,pose,(detection,),stop,"cal","visit")


def fixture():
    # Independently specified point P=(20,30,100).
    # A camera-space=(20,30,500), B=(120,30,500).
    ua,ub=(.04,.06),(.24,.06)
    a=view("a","e1",1,"s1",tf("P","C",(0,0,400)),ua)
    b=view("b","e2",2,"s2",tf("P","C",(100,0,400)),ub)
    match=NormalizedMatch("a","d",ua,"b","d",ub)
    ctx=PairContext("visit","table","cal","a","b","e1","e2","s1","s2","move",3,4)
    k=CameraIntrinsics("camera","cal",(1280,720),800,800,640,360)
    limits=GeometryLimits(10,1,1,0.1,1,0.1)
    return a,b,match,ctx,k,limits


class GeometryTests(unittest.TestCase):
    def assertPoint(self,actual,expected):
        for x,y in zip(actual,expected,strict=True):
            self.assertAlmostEqual(x,y,places=7)

    def test_transform_independent_expected(self):
        t=tf("P","C",(100,20,30),((0,-1,0),(1,0,0),(0,0,1)))
        self.assertPoint(apply(t,(2,3,4)),(97,22,34))
        self.assertPoint(apply(inverse(t),(97,22,34)),(2,3,4))

    def test_compose_order_and_board(self):
        bm=tf("M","B",(10,20,30))
        cm=tf("M","C",(100,200,300))
        bc=camera_to_arm(bm,cm)
        self.assertPoint(apply(bc,(105,207,309)),(15,27,39))

    def test_invalid_transform(self):
        for r in (((-1,0,0),(0,1,0),(0,0,1)),
                  ((2,0,0),(0,1,0),(0,0,1)),
                  ((math.nan,0,0),(0,1,0),(0,0,1))):
            with self.subTest(r=r),self.assertRaises(ValueError):
                tf("P","C",rotation=r)
        with self.assertRaises(ValueError):
            replace(tf("P","C"),units="m")
        with self.assertRaises(ValueError):
            replace(tf("P","C"),matrix=((1,0,0,0),(0,1,0,0),(0,0,1,0),(0,0,1,1)))

    def test_chain_mismatch(self):
        for outer in (tf("M","B"),tf("C","B",rev="other")):
            with self.assertRaises(ValueError):
                compose(outer,tf("P","C"))

    def test_immutable_input_copy(self):
        m=[list(row) for row in tf("P","C").matrix]
        t=RigidTransform("P","C",m,"cal","test")
        m[0][3]=999
        self.assertPoint(apply(t,(1,2,3)),(1,2,3))

    def test_detection_float_center(self):
        d=Detection2D("a","1","flower",(1,2,4,7),(2.5,4.5),.5,"bbox_center")
        self.assertEqual(d.center_uv_px,(2.5,4.5))
        with self.assertRaises(ValueError):
            replace(d,center_uv_px=(2,4))

    def test_invalid_detection(self):
        a,*_=fixture()
        for kwargs in ({"confidence":math.inf},{"confidence":1.1},
                       {"bbox_xyxy_px":(-1,0,4,5)},{"center_uv_px":(0,0)}):
            with self.subTest(kwargs=kwargs),self.assertRaises(ValueError):
                replace(a.detections[0],**kwargs)
        with self.assertRaises(ValueError):
            replace(a,detections=a.detections*2)
        with self.assertRaises(ValueError):
            replace(a,detections=(replace(a.detections[0],frame_id="wrong"),))

    def test_two_views_translation(self):
        estimate=reconstruct(*fixture())
        self.assertIs(estimate.status,EstimateStatus.ESTIMATED)
        self.assertPoint(estimate.point_p_mm,(20,30,100))
        self.assertLess(max(estimate.reprojection_errors_px),1e-7)

    def test_rotation_and_translation(self):
        a,b,match,ctx,k,limits=fixture()
        # Rotation about Z by +90 degrees, translation (100,0,400).
        # P=(20,30,100) -> (70,20,500), independently calculated.
        uv=(.14,.04)
        b=view("b","e2",2,"s2",tf("P","C",(100,0,400),
                                  ((0,-1,0),(1,0,0),(0,0,1))),uv)
        estimate=reconstruct(a,b,replace(match,ray_b=uv),ctx,k,limits)
        self.assertIs(estimate.status,EstimateStatus.ESTIMATED)
        self.assertPoint(estimate.point_p_mm,(20,30,100))

    def test_final_pose_not_initial(self):
        a,b,*_=fixture()
        t=tf("C","B",(10,-20,50))
        self.assertPoint(platform_point_to_arm((20,30,100),t,b.pose),(130,10,550))
        self.assertPoint(platform_point_to_arm((20,30,100),t,a.pose),(30,10,550))

    def test_same_pose_rejected(self):
        a,b,m,c,k,l=fixture()
        result=reconstruct(a,replace(b,pose=replace(b.pose,transform=a.pose.transform)),m,c,k,l)
        self.assertIs(result.status,EstimateStatus.REJECTED)
        self.assertIsNone(result.point_p_mm)

    def test_parallel_rays(self):
        a,b,m,c,k,l=fixture()
        result=reconstruct(a,b,replace(m,ray_b=m.ray_a),c,k,l)
        self.assertIs(result.status,EstimateStatus.REJECTED)

    def test_negative_depth(self):
        a,b,m,c,k,l=fixture()
        # Independent rays intersect at camera depth -500.
        result=reconstruct(a,b,replace(m,ray_b=(-.16,.06)),c,k,l)
        self.assertIs(result.status,EstimateStatus.REJECTED)
        self.assertIn("depth",result.reason)

    def test_skew_rays(self):
        a,b,m,c,k,l=fixture()
        result=reconstruct(a,b,replace(m,ray_b=(.24,.3)),c,k,l)
        self.assertIs(result.status,EstimateStatus.REJECTED)

    def test_reprojection_rejected(self):
        a,b,m,c,k,l=fixture()
        # Allow ray gap, but reject inconsistent y in pixel-equivalent residual.
        result=reconstruct(a,b,replace(m,ray_b=(.24,.065)),c,k,
                           replace(l,max_ray_gap_mm=100))
        self.assertIs(result.status,EstimateStatus.REJECTED)
        self.assertIn("reprojection",result.reason)

    def test_context_mismatches(self):
        a,b,m,c,k,l=fixture()
        for bad in (replace(c,platform_id="other"),replace(c,visit_id="other"),
                    replace(c,revision_b="other"),replace(c,stop_b="other"),
                    replace(c,calibration_id="other"),replace(c,now=1.5)):
            with self.subTest(bad=bad):
                self.assertIs(reconstruct(a,b,m,bad,k,l).status,EstimateStatus.REJECTED)
        with self.assertRaises(ValueError):
            replace(c,valid_until=c.now)

    def test_source_and_board_mismatch(self):
        a,b,m,c,k,l=fixture()
        for bad in (replace(b,frame=replace(b.frame,source_epoch="new")),
                    replace(b,pose=replace(b.pose,board_revision="new"))):
            self.assertIs(reconstruct(a,bad,m,c,k,l).status,EstimateStatus.REJECTED)

    def test_correspondence_and_pose_quality(self):
        a,b,m,c,k,l=fixture()
        self.assertIs(reconstruct(a,b,replace(m,detection_b="missing"),c,k,l).status,
                      EstimateStatus.REJECTED)
        bad=replace(b,pose=replace(b.pose,reprojection_error_px=2))
        self.assertIs(reconstruct(a,bad,m,c,k,l).status,EstimateStatus.REJECTED)

    def test_intrinsics_and_limits(self):
        a,b,m,c,k,l=fixture()
        with self.assertRaises(ValueError):
            replace(k,fx=0)
        with self.assertRaises(ValueError):
            replace(l,min_ray_angle_deg=0)
        self.assertIs(reconstruct(a,b,m,c,replace(k,resolution=(640,480)),l).status,
                      EstimateStatus.REJECTED)

    def test_rejected_estimate_no_target(self):
        with self.assertRaises(ValueError):
            FlowerEstimate(EstimateStatus.REJECTED,"bad",("a","b"),(0,0,0))

    def test_existing_arm_type_compatibility(self):
        # Numeric conversion only; no ArmManager, permit or device.
        from arm.models import FlowerTarget,Vector3
        a,b,m,c,k,l=fixture()
        point=reconstruct(a,b,m,c,k,l).point_p_mm
        p=platform_point_to_arm(point,tf("C","B",(10,-20,50)),b.pose)
        target=FlowerTarget(1,Vector3(*p))
        self.assertEqual(target.flower_id,1)
        self.assertPoint((target.position.x,target.position.y,target.position.z),(130,10,550))


if __name__ == "__main__":
    unittest.main()
