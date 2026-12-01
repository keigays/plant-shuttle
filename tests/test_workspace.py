import unittest

from arm.models import MotionPath, MotionPhase, MotionSegment, PathStatus, Pose, Vector3, PathDecision
from arm.workspace import AABB, AxisRange, MockLinearEvaluator, WorkspaceChecker, WorkspaceLimits, WorkspacePolicy


def make_policy(obstacles=(), clearance=0.0, phases=None):
    return WorkspacePolicy(WorkspaceLimits(AxisRange(-10, 10), AxisRange(-10, 10),
        AxisRange(-10, 10), AxisRange(-180, 180)), tuple(obstacles), clearance, 5.0,
        tuple(phases or (MotionPhase.TRANSFER, MotionPhase.POLLEN_CONTACT)), "test-r1")


def seg(x, y=0, z=0, speed=1, phase=MotionPhase.TRANSFER):
    return MotionSegment(Pose(x, y, z, 0), speed, phase)


class WorkspaceTests(unittest.TestCase):
    def test_WS_01_import_and_create_have_no_communication(self):
        self.assertEqual(WorkspaceChecker(make_policy()).check_path(MotionPath((seg(1),)), Pose(0,0,0,0)).status, PathStatus.ALLOWED)

    def test_WS_02_valid_immutable_policy(self):
        policy = make_policy()
        with self.assertRaises((AttributeError, TypeError)):
            policy.revision = "changed"

    def test_WS_03_invalid_axis_values(self):
        for bounds in ((2, 1), (1, 1), (float("nan"), 2), (0, float("inf")), (False, 1)):
            with self.subTest(bounds=bounds), self.assertRaises((TypeError, ValueError)):
                AxisRange(*bounds)

    def test_WS_04_invalid_policy_fields(self):
        limits = WorkspaceLimits(AxisRange(-1,1), AxisRange(-1,1), AxisRange(-1,1), AxisRange(-1,1))
        for kwargs in ({"clearance_mm": -1}, {"max_speed": 0}, {"revision": " "}, {"mock_only": False}, {"allowed_phases": ()}):
            values = dict(limits=limits, obstacles=(), clearance_mm=0, max_speed=1,
                          allowed_phases=(MotionPhase.TRANSFER,), revision="r")
            values.update(kwargs)
            with self.subTest(kwargs=kwargs), self.assertRaises((TypeError, ValueError)):
                WorkspacePolicy(**values)
        with self.assertRaises(ValueError):
            AABB(Vector3(1,0,0), Vector3(1,1,1))

    def test_WS_05_missing_or_real_policy_is_unknown(self):
        self.assertEqual(WorkspaceChecker(None).check_path(MotionPath((seg(1),)), Pose(0,0,0,0)).status, PathStatus.UNKNOWN)
        with self.assertRaises(ValueError):
            make_policy().__class__(make_policy().limits, (), 0, 1, (MotionPhase.TRANSFER,), "r", False)

    def test_WS_06_invalid_or_outside_current_pose_is_unknown(self):
        checker = WorkspaceChecker(make_policy())
        self.assertEqual(checker.check_path(MotionPath((seg(1),)), Pose(11,0,0,0)).status, PathStatus.UNKNOWN)
        self.assertEqual(checker.check_path(None, Pose(0,0,0,0)).status, PathStatus.UNKNOWN)

    def test_WS_07_current_pose_inside_or_on_inflated_box_unknown(self):
        box = AABB(Vector3(1,1,1), Vector3(2,2,2))
        checker = WorkspaceChecker(make_policy((box,), clearance=1))
        self.assertEqual(checker.check_path(MotionPath((seg(4),)), Pose(0,1,1,0)).status, PathStatus.UNKNOWN)

    def test_WS_08_all_segments_allowed(self):
        self.assertEqual(WorkspaceChecker(make_policy()).check_path(MotionPath((seg(1), seg(2))), Pose(0,0,0,0)).status, PathStatus.ALLOWED)

    def test_WS_09_all_four_axis_outside_classified_unreachable(self):
        for pose in (Pose(11,0,0,0), Pose(0,-11,0,0), Pose(0,0,11,0), Pose(0,0,0,181)):
            self.assertEqual(WorkspaceChecker(make_policy()).check_path(MotionPath((MotionSegment(pose,1,MotionPhase.TRANSFER),)), Pose(0,0,0,0)).status, PathStatus.UNREACHABLE)

    def test_WS_10_axis_boundaries_are_included(self):
        self.assertEqual(WorkspaceChecker(make_policy()).check_path(MotionPath((seg(10),)), Pose(0,0,0,0)).status, PathStatus.ALLOWED)

    def test_WS_11_speed_boundary_and_excess(self):
        c = WorkspaceChecker(make_policy())
        self.assertEqual(c.check_path(MotionPath((seg(1,speed=5),)), Pose(0,0,0,0)).status, PathStatus.ALLOWED)
        self.assertEqual(c.check_path(MotionPath((seg(1,speed=5.01),)), Pose(0,0,0,0)).status, PathStatus.UNSAFE)

    def test_WS_12_disallowed_phase(self):
        self.assertEqual(WorkspaceChecker(make_policy()).check_path(MotionPath((seg(1,phase=MotionPhase.STROKE),)), Pose(0,0,0,0)).status, PathStatus.UNSAFE)

    def test_WS_13_segment_midpoint_collision(self):
        box = AABB(Vector3(4,-1,-1), Vector3(6,1,1))
        self.assertEqual(WorkspaceChecker(make_policy((box,))).check_path(MotionPath((seg(10),)), Pose(0,0,0,0)).status, PathStatus.UNSAFE)

    def test_WS_14_endpoint_inside_obstacle(self):
        box = AABB(Vector3(4,-1,-1), Vector3(6,1,1))
        self.assertEqual(WorkspaceChecker(make_policy((box,))).check_path(MotionPath((seg(5),)), Pose(0,0,0,0)).status, PathStatus.UNSAFE)

    def test_WS_15_closed_face_edge_corner_and_tangent_intersections(self):
        box = AABB(Vector3(4,4,4), Vector3(6,6,6))
        evaluator = MockLinearEvaluator()
        for end in (Pose(4,5,5,0), Pose(4,4,5,0), Pose(4,4,4,0), Pose(8,4,5,0)):
            self.assertTrue(evaluator.intersects(Pose(0,5,5,0), end, box, 0))

    def test_WS_16_parallel_axis_cross_and_miss(self):
        box = AABB(Vector3(4,4,4), Vector3(6,6,6))
        self.assertTrue(MockLinearEvaluator.intersects(Pose(0,5,5,0), Pose(10,5,5,0), box, 0))
        self.assertFalse(MockLinearEvaluator.intersects(Pose(0,2,5,0), Pose(10,2,5,0), box, 0))

    def test_WS_17_zero_length_clear_and_blocked_current(self):
        c = WorkspaceChecker(make_policy())
        path = MotionPath((MotionSegment(Pose(0,0,0,0),1,MotionPhase.TRANSFER),))
        self.assertEqual(c.check_path(path, Pose(0,0,0,0)).status, PathStatus.ALLOWED)
        blocked = WorkspaceChecker(make_policy((AABB(Vector3(-1,-1,-1),Vector3(1,1,1)),)))
        self.assertEqual(blocked.check_path(path, Pose(0,0,0,0)).status, PathStatus.UNKNOWN)

    def test_WS_18_clearance_expansion_causes_collision(self):
        box = AABB(Vector3(4,2,0), Vector3(6,3,1))
        self.assertEqual(WorkspaceChecker(make_policy((box,), clearance=2)).check_path(MotionPath((seg(10),)), Pose(0,0,0,0)).status, PathStatus.UNSAFE)

    def test_WS_19_second_segment_uses_prior_endpoint(self):
        box = AABB(Vector3(4,4,-1), Vector3(6,6,1))
        result = WorkspaceChecker(make_policy((box,))).check_path(MotionPath((seg(3,5),seg(8,5))), Pose(0,0,0,0))
        self.assertEqual(result.status, PathStatus.UNSAFE)
        self.assertIn("segment 1", result.reason)

    def test_WS_20_first_rejection_has_index_and_classification(self):
        result = WorkspaceChecker(make_policy()).check_path(MotionPath((seg(1),seg(12))), Pose(0,0,0,0))
        self.assertEqual(result.status, PathStatus.UNREACHABLE)
        self.assertIn("segment 1", result.reason)

    def test_WS_21_evaluator_exception_invalid_return_and_unknown(self):
        class Bad:
            def __init__(self, result): self.result = result
            def evaluate(self, *args):
                if isinstance(self.result, Exception): raise self.result
                return self.result
        for evaluator in (Bad(RuntimeError()), Bad(None), Bad(PathDecision(PathStatus.UNKNOWN,"unknown"))):
            self.assertEqual(WorkspaceChecker(make_policy(), evaluator).check_path(MotionPath((seg(1),)), Pose(0,0,0,0)).status, PathStatus.UNKNOWN)

    def test_WS_22_nonfinite_intermediate_fails_closed(self):
        box = AABB(Vector3(1,1,1),Vector3(2,2,2))
        with self.assertRaises(ArithmeticError):
            MockLinearEvaluator.intersects(Pose(-1e308,0,0,0),Pose(1e308,0,0,0),box,0)
        class Extreme:
            def evaluate(self, *_): return PathDecision(PathStatus.UNKNOWN,"extreme finite calculation")
        self.assertEqual(WorkspaceChecker(make_policy(),Extreme()).check_path(MotionPath((seg(1),)),Pose(0,0,0,0)).status,PathStatus.UNKNOWN)

    def test_WS_23_contact_phase_still_obstacle_checked(self):
        box=AABB(Vector3(4,-1,-1),Vector3(6,1,1))
        result=WorkspaceChecker(make_policy((box,), phases=(MotionPhase.POLLEN_CONTACT,))).check_path(MotionPath((seg(10,phase=MotionPhase.POLLEN_CONTACT),)),Pose(0,0,0,0))
        self.assertEqual(result.status,PathStatus.UNSAFE)

    def test_WS_24_input_unchanged_and_repeat_deterministic(self):
        policy=make_policy(); path=MotionPath((seg(1),)); pose=Pose(0,0,0,0); checker=WorkspaceChecker(policy)
        a=checker.check_path(path,pose); b=checker.check_path(path,pose)
        self.assertEqual(a,b); self.assertEqual(path.segments[0].command_pose,Pose(1,0,0,0))

    def test_WS_25_empty_obstacles_are_explicit_virtual_policy_only(self):
        self.assertEqual(WorkspaceChecker(make_policy(())).check_path(MotionPath((seg(1),)),Pose(0,0,0,0)).status,PathStatus.ALLOWED)
        self.assertEqual(WorkspaceChecker(None).check_path(MotionPath((seg(1),)),Pose(0,0,0,0)).status,PathStatus.UNKNOWN)

    def test_WS_26_authorization_requires_allowed_decision(self):
        from system.motion_interlock import MotionInterlock, OperationKind, PoseEvidence, TimedEvidence
        from arm.workspace import SegmentAuthorizationIssuer
        policy=make_policy((AABB(Vector3(.5,-1,-1),Vector3(.75,1,1)),))
        i=MotionInterlock(clock=lambda:1.0,policy_revision=policy.revision)
        for n in i.COMMON+i.PURPOSE[OperationKind.STANDBY]: i.update_evidence(n,TimedEvidence(True,0,10,"virtual-0","e"))
        t=i.grant_arm(OperationKind.STANDBY); p=PoseEvidence("p",Pose(0,0,0,0),"s",0,5,"virtual-0","e",0); i._register_pose_evidence(p)
        issuer=SegmentAuthorizationIssuer(i,WorkspaceChecker(policy))
        self.assertIsNone(issuer.issue(t,p,seg(1),valid_until=4))

    def test_WS_27_authorization_rechecks_pose_policy_and_ticket(self):
        from system.motion_interlock import MotionInterlock, OperationKind, PoseEvidence, TimedEvidence
        from arm.workspace import SegmentAuthorizationIssuer
        policy=make_policy(); now=[1.0]; i=MotionInterlock(clock=lambda:now[0],policy_revision=policy.revision)
        for n in i.COMMON+i.PURPOSE[OperationKind.STANDBY]: i.update_evidence(n,TimedEvidence(True,0,10,"virtual-0","e"))
        t=i.grant_arm(OperationKind.STANDBY); p=PoseEvidence("p",Pose(0,0,0,0),"s",0,5,"virtual-0","e",0); i._register_pose_evidence(p)
        class MutatingEvaluator:
            def evaluate(self,*_):
                i.update_policy_revision("changed-during-evaluation")
                return PathDecision(PathStatus.ALLOWED)
        checker=WorkspaceChecker(policy,MutatingEvaluator())
        issuer=SegmentAuthorizationIssuer(i,checker)
        self.assertIsNone(issuer.issue(t,p,seg(1),valid_until=4))

    def test_WS_28_authorization_deadline_boundary(self):
        from system.motion_interlock import MotionInterlock, OperationKind, PoseEvidence, TimedEvidence
        from arm.workspace import SegmentAuthorizationIssuer
        policy=make_policy(); now=[1.0]; i=MotionInterlock(clock=lambda:now[0],policy_revision=policy.revision)
        for n in i.COMMON+i.PURPOSE[OperationKind.STANDBY]: i.update_evidence(n,TimedEvidence(True,0,10,"virtual-0","e"))
        t=i.grant_arm(OperationKind.STANDBY); p=PoseEvidence("p",Pose(0,0,0,0),"s",0,5,"virtual-0","e",0); i._register_pose_evidence(p)
        issuer=SegmentAuthorizationIssuer(i,WorkspaceChecker(policy))
        self.assertIsNone(issuer.issue(t,p,seg(1),valid_until=1))


if __name__ == "__main__": unittest.main()
