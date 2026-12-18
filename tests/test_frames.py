"""C0 common functions (teacher's design 8.1-8.5). Pure math, no hardware."""
import math
import unittest
import numpy as np
from vision import frames as F
from vision.models import RigidTransform
from vision.transforms import apply as rigid_apply


def rand_T(rng):
    import cv2
    r,_=cv2.Rodrigues(rng.uniform(-1,1,3))
    return F.make_T(r,rng.uniform(-500,500,3))


class FramesTests(unittest.TestCase):
    def setUp(self):
        self.rng=np.random.default_rng(7)

    def test_inverse_is_identity(self):
        for _ in range(5):
            T=rand_T(self.rng)
            np.testing.assert_allclose(F.inv_T(T)@T,np.eye(4),atol=1e-12)
            np.testing.assert_allclose(T@F.inv_T(T),np.eye(4),atol=1e-12)

    def test_design_7_1_numeric_example(self):
        # Design 7.1: T_s_pallet = Rz(90 deg), origin (500,300,150);
        # T_s_arm = Rz(180 deg), origin (800,500,0); P = (200,180,350).
        T_s_pallet=F.make_T(F.rot_z(math.pi/2),(500,300,150))
        T_s_arm=F.make_T(F.rot_z(math.pi),(800,500,0))
        P=(200,180,350)
        np.testing.assert_allclose(F.apply(T_s_pallet,P),(320,500,500),atol=1e-9)
        P_a=F.apply(F.inv_T(T_s_arm)@T_s_pallet,P)
        np.testing.assert_allclose(P_a,(480,0,500),atol=1e-9)

    def test_composition_order(self):
        a,b=rand_T(self.rng),rand_T(self.rng)
        p=self.rng.uniform(-100,100,3)
        np.testing.assert_allclose(F.apply(a@b,p),F.apply(a,F.apply(b,p)),atol=1e-9)

    def test_direction_ignores_translation(self):
        T=F.make_T(F.rot_z(math.pi/2),(100,200,300))
        np.testing.assert_allclose(F.apply_dir(T,(1,0,0)),(0,1,0),atol=1e-12)
        np.testing.assert_allclose(F.apply(T,(1,0,0)),(100,201,300),atol=1e-12)
        np.testing.assert_allclose(F.apply(T,[[0,0,0],[1,0,0]]),[[100,200,300],[100,201,300]],atol=1e-12)

    def test_rot_z_counter_clockwise(self):
        np.testing.assert_allclose(F.rot_z(math.pi/2)@[1,0,0],[0,1,0],atol=1e-12)

    def test_turn_about_keeps_centre(self):
        c=(50,-20,0)
        T=F.turn_about(c,0.7)
        np.testing.assert_allclose(F.apply(T,c),c,atol=1e-12)
        np.testing.assert_allclose(F.apply(T,(60,-20,0)),
            (50+10*math.cos(0.7),-20+10*math.sin(0.7),0),atol=1e-12)

    def test_average_is_proper_rotation(self):
        base=rand_T(self.rng)
        Ts=[base@F.make_T(F.rot_z(e),(e*10,0,0)) for e in (-0.01,0.,0.01)]
        m=F.average_T(Ts)
        np.testing.assert_allclose(m,base,atol=1e-4)
        np.testing.assert_allclose(m[:3,:3].T@m[:3,:3],np.eye(3),atol=1e-12)
        self.assertAlmostEqual(np.linalg.det(m[:3,:3]),1.,places=12)
        with self.assertRaises(ValueError):
            F.average_T([])

    def test_fit_rigid_recovers_transform(self):
        T=rand_T(self.rng)
        Q=self.rng.uniform(-200,200,(6,3))
        np.testing.assert_allclose(F.fit_rigid(Q,F.apply(T,Q)),T,atol=1e-9)
        planar=Q.copy(); planar[:,2]=0
        np.testing.assert_allclose(F.fit_rigid(planar,F.apply(T,planar)),T,atol=1e-9)

    def test_fit_rigid_rejects_bad_input(self):
        Q=self.rng.uniform(-200,200,(5,3))
        for q,p in ((Q[:2],Q[:2]),(np.outer(range(4),(1,2,3)),np.outer(range(4),(1,2,3))),
                    (Q,Q*np.array([1,1,-1]))):
            with self.assertRaises(ValueError):
                F.fit_rigid(q,p)

    def test_fit_circle(self):
        angles=np.radians([0,30,70,95])
        pts=np.c_[120+80*np.cos(angles),-40+80*np.sin(angles),np.full(4,5.)]
        c,r=F.fit_circle_xy(pts)
        np.testing.assert_allclose(c,(120,-40),atol=1e-9)
        self.assertAlmostEqual(r,80.,places=9)
        with self.assertRaises(ValueError):
            F.fit_circle_xy([(0,0),(1,1),(2,2)])
        with self.assertRaises(ValueError):
            F.fit_circle_xy([(0,0),(1,1)])

    def test_wrap(self):
        self.assertAlmostEqual(F.wrap(3*math.pi/2),-math.pi/2)
        self.assertAlmostEqual(F.wrap(-3*math.pi/2),math.pi/2)
        self.assertAlmostEqual(F.wrap(math.pi),-math.pi)
        self.assertAlmostEqual(F.wrap(0.),0.)
        with self.assertRaises(ValueError):
            F.wrap(float("nan"))

    def test_pose2d_round_trip(self):
        for theta in (0.,0.5,-2.,math.pi-1e-6):
            x,y,t=F.pose2d_from_T(F.T_from_pose2d(10.,-20.,theta))
            self.assertAlmostEqual(x,10.); self.assertAlmostEqual(y,-20.)
            self.assertAlmostEqual(F.wrap(t-theta),0.,places=9)
        import cv2
        tilted=F.make_T(cv2.Rodrigues(np.array([0.2,0,0]))[0],(0,0,0))
        F.pose2d_from_T(tilted)
        with self.assertRaises(ValueError):
            F.pose2d_from_T(tilted,max_tilt_rad=0.1)

    def test_rotation_angle(self):
        self.assertAlmostEqual(F.rotation_angle(F.rot_z(0.3)),0.3)
        self.assertAlmostEqual(F.rotation_angle(F.rot_z(math.pi)),math.pi)

    def test_invalid_matrices_rejected(self):
        bad=np.eye(4); bad[0,0]=2
        mirror=np.diag([1.,1.,-1.,1.])
        lastrow=np.eye(4); lastrow[3,0]=1
        nan=np.eye(4); nan[0,3]=float("nan")
        for m in (bad,mirror,lastrow,nan,np.eye(3)):
            with self.assertRaises(ValueError):
                F.inv_T(m)
        with self.assertRaises(ValueError):
            F.apply(np.eye(4),(1,2))

    def test_rigid_boundary_and_legacy_names(self):
        T=rand_T(self.rng)
        r=F.to_rigid(T,from_frame="M",to_frame="B",revision="r1",source="test")
        self.assertIsInstance(r,RigidTransform)
        p=(1.,2.,3.)
        np.testing.assert_allclose(rigid_apply(r,p),F.apply(T,p),atol=1e-9)
        np.testing.assert_allclose(F.from_rigid(r),T,atol=1e-12)
        self.assertEqual(F.LEGACY_FRAME_NAMES["B"],"a")
        self.assertFalse(hasattr(F,"pose_error"))


if __name__=="__main__":
    unittest.main()
