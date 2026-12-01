"""T07 mock path tests. Run with unittest discover -s tests."""
import unittest
from dataclasses import replace
from unittest.mock import patch

import test_arm_controller_integration as integration
from arm.arm_controller import PathExecution, SegmentExecution
from arm.models import (FlowerTarget, MotionOutcome, MotionPhase, MotionStatus,
                        PathDecision, PathStatus, Pose, Vector3)
from arm.pollination import MockPollinationPolicy, Pollination
from arm.workspace import AABB
from system.motion_interlock import OperationKind


class PollinationTests(unittest.TestCase):
    def prepare(self, obstacles=(), matcher=None):
        self.fx = integration.ControllerIntegrationTests()
        self.addCleanup(self.fx.doCleanups)
        self.fx.make(obstacles=obstacles, matcher=matcher, timeout=3, max_polls=100)
        self.policy = MockPollinationPolicy(Vector3(.5, -.5, -1), True, False,
                                             0, 0, 2, 1, 0, 1, 4, 1, 4, 2, 1)
        self.flow = Pollination(self.fx.c, self.policy)
        self.target = FlowerTarget(17, Vector3(2, 1, 0))
        self.start = Pose(0, 0, 0, 0)

    def test_p01_all_command_points_have_one_offset(self):
        self.prepare()
        expected = [(0,0,5), (3.5,1.5,5), (3.5,1.5,2), (3.5,1.5,1),
                    (2.5,1.5,1), (1.5,2.5,1), (.5,1.5,1), (1.5,.5,1),
                    (2.5,1.5,1), (2.5,1.5,2)]
        path = self.flow.generate_path(self.target, self.start)
        self.assertEqual(len(path.segments), len(expected))
        for segment, xyz in zip(path.segments, expected):
            for actual, value in zip((segment.command_pose.x, segment.command_pose.y,
                                      segment.command_pose.z), xyz):
                self.assertAlmostEqual(actual, value)

    def test_p02_transfer_and_retreat_for_two_heights(self):
        self.prepare()
        for height in (0, 2):
            target = FlowerTarget(17, Vector3(2, 1, height))
            s = self.flow.generate_path(target, self.start).segments
            self.assertEqual([step.phase for step in s],
                             [MotionPhase.TRANSFER]*2 + [MotionPhase.APPROACH, MotionPhase.POLLEN_CONTACT]
                             + [MotionPhase.STROKE]*5 + [MotionPhase.RETREAT])
            self.assertEqual(s[0].command_pose.z, s[1].command_pose.z)
            self.assertEqual(s[-1].command_pose, replace(s[-2].command_pose, z=height+2))

    def test_p03_invalid_policy_or_pose(self):
        self.prepare()
        for change in (dict(calibrated=False), dict(device_compensation=True),
                       dict(inner_radius=2), dict(turns=float("nan")), dict(divisions=2),
                       dict(divisions=True), dict(contact_speed=0)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                replace(self.policy, **change)
        for pose in (replace(self.start, r=1), replace(self.start, z=8)):
            with self.assertRaises(ValueError):
                self.flow.generate_path(self.target, pose)
        self.assertEqual(self.fx.submits(), [])

    def test_p03b_orientation_uses_mock_pose_predicate(self):
        def matcher(a, b):
            return (a.x == b.x and a.y == b.y and a.z == b.z
                    and abs(a.r - b.r) <= .1)
        self.prepare(matcher=matcher)
        path = self.flow.generate_path(self.target, replace(self.start, r=.05))
        self.assertTrue(all(step.command_pose.r == 0 for step in path.segments))
        with self.assertRaises(ValueError):
            self.flow.generate_path(self.target, replace(self.start, r=.2))
        self.assertEqual(self.fx.submits(), [])

    def test_p04_late_obstacle_blocks_entire_path(self):
        self.prepare((AABB(Vector3(.4,1.4,.9), Vector3(.6,1.6,1.1)),))
        ticket = self.fx.grant()
        before = list(self.fx.submits())
        result = self.flow.execute(self.target, ticket=ticket)
        self.assertIs(result.path_result.preflight.status, PathStatus.UNSAFE)
        self.assertEqual(result.path_result.results, ())
        self.assertFalse(result.outcome.contact_may_have_started)
        self.assertEqual(self.fx.submits(), before)

    def test_p05_contact_acceptance_and_incomplete_retreat(self):
        self.prepare()
        ticket = self.fx.grant()
        allowed = PathDecision(PathStatus.ALLOWED)
        done = SegmentExecution(allowed, MotionOutcome(MotionStatus.COMPLETED), True)
        for index, accepted, expected in ((3, False, False), (3, True, True),
                                           (4, False, True), (9, False, True)):
            failure = SegmentExecution(allowed, MotionOutcome(MotionStatus.UNKNOWN, "interrupted"), accepted)
            detail = PathExecution(allowed, 10, (done,)*index + (failure,), False, "interrupted")
            with patch.object(self.fx.c, "execute_path", return_value=detail) as execute:
                result = self.flow.execute(self.target, ticket=ticket)
                execute.assert_called_once()
            self.assertIs(result.path_result, detail)
            self.assertEqual(result.outcome.contact_may_have_started, expected)
            self.assertFalse(result.outcome.retreat_confirmed)
            self.assertIs(result.outcome.status, MotionStatus.UNKNOWN)

    def test_p06_complete_real_mock_and_reject_wrong_tickets(self):
        self.prepare()
        old = self.fx.initialize()
        standby = self.fx.i.grant_arm(OperationKind.STANDBY)
        before = list(self.fx.b.log)
        for wrong in (None, old, standby):
            with self.assertRaises(ValueError):
                self.flow.execute(self.target, ticket=wrong)
        self.assertEqual(self.fx.b.log, before)
        # Use a separate grant lifecycle for the normal pollination path.
        self.prepare()
        ticket = self.fx.grant()
        path = self.flow.generate_path(self.target, self.start)
        before = len(self.fx.submits())
        for step in path.segments:
            self.fx.scripted_command()
        result = self.flow.execute(self.target, ticket=ticket)
        self.assertEqual([entry[1] for entry in self.fx.submits()[before:]], list(path.segments))
        self.assertTrue(result.path_result.completed)
        self.assertIs(result.outcome.status, MotionStatus.COMPLETED)
        self.assertTrue(result.outcome.contact_may_have_started)
        self.assertTrue(result.outcome.retreat_confirmed)

    def test_p07_midpath_geometry_vs_lost_proof(self):
        self.prepare()
        ticket = self.fx.grant()
        allowed = PathDecision(PathStatus.ALLOWED)
        done = SegmentExecution(allowed, MotionOutcome(MotionStatus.COMPLETED), True)
        for decision, status in ((PathStatus.UNREACHABLE, MotionStatus.FAILED),
                                 (PathStatus.UNKNOWN, MotionStatus.UNKNOWN)):
            failure = SegmentExecution(PathDecision(decision, "refused"), MotionOutcome(status, "refused"), False)
            detail = PathExecution(allowed, 10, (done, failure), False, "refused")
            with patch.object(self.fx.c, "execute_path", return_value=detail):
                result = self.flow.execute(self.target, ticket=ticket)
            self.assertIs(result.path_result.results[-1].decision.status, decision)
            self.assertIs(result.outcome.status, status)
            self.assertFalse(result.outcome.contact_may_have_started)
            self.assertFalse(result.outcome.retreat_confirmed)
