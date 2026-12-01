"""T06-A: observed standby proof only; no hardware or Controller lifecycle."""
import unittest
from dataclasses import replace
from threading import Event, Thread

from arm.arm_communication import ArmCommunication, Deadlines
from arm.mock_communication import ManualClock, MockCommunication
from arm.models import Pose, DeviceMotion, MotionSegment, MotionPhase, MotionStatus, CommandToken
from arm.safety_manager import SafetyManager, SafetyPolicy
from arm.workspace import AxisRange, WorkspaceLimits, WorkspacePolicy, WorkspaceChecker, SegmentAuthorizationIssuer
from system.motion_interlock import MotionInterlock, MotionOwner, OperationKind, TimedEvidence


class StandbyEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.clock = ManualClock(1)
        self.i = MotionInterlock(clock=self.clock, status_ttl=3)
        self.target = Pose(0, 0, 0, 0)
        self.i.configure_arm_standby(self.target, 0.2)
        self.b = MockCommunication(self.clock)
        self.b.independently_stopped = True
        self.com = ArmCommunication(self.b, interlock=self.i, clock=self.clock,
            deadlines=Deadlines(1, 4, 1), pose_matches=lambda a, b: a == b)
        self.addCleanup(self.com.close_worker, timeout=2)
        self.s = SafetyManager(self.i, self.com, clock=self.clock, policy=SafetyPolicy(1))
        for name in set(self.i.COMMON + self.i.PURPOSE[OperationKind.STANDBY] +
                        self.i.PURPOSE[OperationKind.POLLINATION]):
            self.i.update_evidence(name, TimedEvidence(True, 0, 100, self.i.environment_revision, "system"))
        self.t = self.i.grant_arm(OperationKind.INITIALIZE)
        self.assertIsNotNone(self.t)
        self.assertTrue(self.com.connect(ticket=self.t))

    def observe(self, ticket=None):
        ticket = self.t if ticket is None else ticket
        p = self.com.read_pose_evidence(ticket=ticket)
        self.assertTrue(self.s.monitor())
        self.assertTrue(self.com.wait_until_idle(1))
        return p, self.i.latest_status_evidence()

    def publish(self, p=None, q=None, snapshot=None, until=None, ticket=None):
        if p is None or q is None:
            p, q = self.observe(ticket)
        return self.i.publish_arm_standby(self.t if ticket is None else ticket, p, q,
            valid_until=self.clock()+10 if until is None else until,
            expected_snapshot=self.i.snapshot() if snapshot is None else snapshot)

    def agv_ready(self):
        for name in self.i.AGV_REQUIRED:
            if not name.startswith("arm_"):
                self.i.set_evidence_epoch(name, "agv")
                self.i.update_evidence(name, TimedEvidence(True, 0, 100, self.i.environment_revision, "agv"))

    def test_A01_actual_observations_release_and_expiry(self):
        p, q = self.observe()
        self.assertTrue(self.publish(p, q))
        proof = self.i._evidence[self.i.ARM_END_REQUIRED[0]]
        self.assertEqual(proof.observed_at, min(p.observed_at, q.observed_at))
        self.assertLessEqual(proof.valid_until, min(p.valid_until, q.valid_until, p.observed_at+0.2))
        self.assertTrue(all(self.i._evidence[n] is proof for n in self.i.ARM_END_REQUIRED))
        self.assertTrue(self.i.standby_confirmed())
        self.assertFalse(self.publish(p, q))
        self.assertTrue(self.i.release(self.t))
        log = list(self.b.log)
        self.assertTrue(self.i.standby_confirmed())
        self.assertEqual(log, self.b.log)
        self.clock.advance(0.21)
        self.assertFalse(self.i.standby_confirmed())

    def test_A02_direct_true_injection_forbidden(self):
        e = TimedEvidence(True, 0, 100, self.i.environment_revision, self.i.session_id())
        with self.assertRaises(ValueError):
            self.i.update_evidence(self.i.ARM_END_REQUIRED[0], e)
        with self.assertRaises(ValueError):
            self.i.update_evidence_batch({n:e for n in self.i.ARM_END_REQUIRED})
        self.assertFalse(self.i.release(self.t))
        self.assertFalse(self.i.standby_confirmed())

    def test_A03_target_mismatch_and_predicate_errors(self):
        self.b.pose = Pose(1, 0, 0, 0)
        p, q = self.observe()
        self.assertFalse(self.publish(p, q))
        self.b.pose = self.target
        p, q = self.observe()
        for predicate in (lambda a,b: 1, lambda a,b: (_ for _ in ()).throw(ValueError("bad"))):
            self.com.pose_matches = predicate
            self.assertFalse(self.publish(p, q))
        self.assertFalse(self.i.standby_confirmed())

    def test_A04_forged_or_old_evidence_rejected(self):
        p, q = self.observe()
        for bad in (replace(p, session_id="wrong"), replace(p, evidence_id="fake"),
                    replace(p, environment_revision="wrong"), replace(p, observed_at=0)):
            self.assertFalse(self.publish(bad, q))
        for bad in (replace(q, policy_revision="wrong"), replace(q, session_id="wrong"),
                    replace(q, evidence_id="fake"), replace(q, source_sequence=q.source_sequence+1)):
            self.assertFalse(self.publish(p, bad))
        p2, q2 = self.observe()
        self.assertFalse(self.publish(p, q2))
        self.assertFalse(self.publish(p2, q))
        self.assertFalse(self.publish(p2, q2, ticket=replace(self.t, ticket_id="old")))
        self.assertFalse(self.i.standby_confirmed())

    def test_A05_expired_or_changed_snapshot(self):
        p, q = self.observe()
        snapshot = self.i.snapshot()
        self.i.update_evidence("unrelated", TimedEvidence(True, 0, 100, self.i.environment_revision, "system"))
        self.assertFalse(self.publish(p, q, snapshot=snapshot))
        self.assertFalse(self.publish(p, q, until=self.clock()))
        self.clock.advance(3)
        self.assertFalse(self.publish(p, q))
        self.assertFalse(self.i.standby_confirmed())

    def test_A06_revoke_during_predicate(self):
        p, q = self.observe()
        entered, resume = Event(), Event()
        result = []
        errors = []
        def predicate(a, b):
            entered.set()
            if not resume.wait(2):
                raise RuntimeError("test gate timeout")
            return a == b
        def run():
            try:
                result.append(self.publish(p, q))
            except Exception as e:
                errors.append(e)
        self.com.pose_matches = predicate
        worker = Thread(target=run)
        worker.start()
        try:
            self.assertTrue(entered.wait(1))
            self.i.revoke("test race")
        finally:
            resume.set()
            worker.join(2)
        self.assertFalse(worker.is_alive())
        self.assertEqual(errors, [])
        self.assertEqual(result, [False])
        self.assertFalse(self.i.standby_confirmed())
        self.assertIsNone(self.i.grant_agv())

    def test_A07_new_arm_grant_and_move_invalidate(self):
        self.assertTrue(self.publish())
        self.assertTrue(self.i.release(self.t))
        t = self.i.grant_arm(OperationKind.STANDBY)
        self.assertIsNotNone(t)
        self.assertFalse(self.i.standby_confirmed())
        p, q = self.observe(t)
        self.assertTrue(self.publish(p, q, ticket=t))
        limits = WorkspaceLimits(AxisRange(-10,10), AxisRange(-10,10), AxisRange(-10,10), AxisRange(-180,180))
        issuer = SegmentAuthorizationIssuer(self.i, WorkspaceChecker(WorkspacePolicy(
            limits, (), 0, 5, (MotionPhase.TRANSFER,), self.i.policy_revision)))
        seg = MotionSegment(Pose(1,0,0,0), 1, MotionPhase.TRANSFER)
        auth = issuer.issue(t, p, seg, valid_until=self.clock()+1)
        self.assertIsNotNone(auth)
        tok = self.com.send_move(seg, ticket=t, segment_authorization=auth)
        self.assertFalse(self.i.standby_confirmed())
        self.assertFalse(self.publish(p, q, ticket=t))
        self.b.command_status[tok] = MotionStatus.COMPLETED
        self.b.pose = seg.command_pose
        self.b.motion = DeviceMotion.STOPPED
        self.assertEqual(self.com.read_completion(tok, ticket=t).status, MotionStatus.COMPLETED)
        p2, q2 = self.observe(t)
        self.assertFalse(self.publish(p2, q2, ticket=t))

    def test_A08_session_and_policy_invalidate(self):
        self.assertTrue(self.publish())
        self.assertTrue(self.i.release(self.t))
        self.i.unbind_session(self.i.session_id())
        self.assertFalse(self.i.standby_confirmed())
        self.agv_ready()
        self.assertIsNone(self.i.grant_agv())

    def test_A09_agv_grant_uses_real_proof(self):
        self.assertTrue(self.publish())
        self.assertTrue(self.i.release(self.t))
        self.agv_ready()
        t = self.i.grant_agv()
        self.assertIsNotNone(t)
        self.assertEqual(t.owner, MotionOwner.AGV)
        self.assertTrue(self.i.validate_agv_start(t))
        self.clock.advance(0.21)
        self.assertFalse(self.i.validate_agv_start(t))

    def test_A10_policy_change_after_release(self):
        self.assertTrue(self.publish())
        self.assertTrue(self.i.release(self.t))
        self.i.update_policy_revision("virtual-1")
        self.assertFalse(self.i.standby_confirmed())
        self.agv_ready()
        self.assertIsNone(self.i.grant_agv())

    def test_A11_later_pose_change_invalidates_without_refresh(self):
        self.assertTrue(self.publish())
        proof = self.i._evidence[self.i.ARM_END_REQUIRED[0]]
        self.observe()
        self.assertIs(self.i._evidence[self.i.ARM_END_REQUIRED[0]], proof)
        self.b.pose = Pose(1,0,0,0)
        self.com.read_pose_evidence(ticket=self.t)
        self.assertFalse(self.i.standby_confirmed())
        self.assertFalse(self.i.release(self.t))

    def test_A12_agv_start_invalidates_old_environment_proof(self):
        self.assertTrue(self.publish())
        self.assertTrue(self.i.release(self.t))
        self.agv_ready()
        ticket = self.i.grant_agv()
        self.assertIsNotNone(ticket)
        old_environment = self.i.environment_revision
        token = CommandToken("agv", 1)
        reservation = self.i.reserve_agv_start(ticket, deadline=self.clock()+0.1, command_token=token)
        self.assertIsNotNone(reservation)
        self.assertTrue(self.i.accept_agv_start(reservation))
        new_environment = f"{old_environment}:{self.i.generation+1}"
        continuation = {
            name: TimedEvidence(True, self.clock(), self.clock()+1, new_environment,
                                self.i._evidence_epochs.get(name, "agv"))
            for name in self.i.AGV_CONTINUATION_REQUIRED
        }
        continued = self.i.start_agv_motion(ticket, reservation, token,
                                           continuation_evidence=continuation)
        self.assertIsNotNone(continued)
        self.assertNotEqual(self.i.environment_revision, old_environment)
        self.assertFalse(self.i.standby_confirmed())
        self.assertTrue(all(name not in self.i._evidence for name in self.i.ARM_END_REQUIRED))
        self.assertTrue(self.i.validate_agv_continuation(continued))
        self.assertIsNone(self.i.grant_arm(OperationKind.STANDBY))

    def test_A13_old_pair_cannot_republish_after_invalidation(self):
        p, q = self.observe()
        self.assertTrue(self.publish(p, q, until=self.clock()+0.05))
        self.i.set_evidence_epoch(self.i.ARM_END_REQUIRED[0], self.i.session_id())
        self.assertFalse(self.i.standby_confirmed())
        self.assertFalse(self.publish(p, q))
        # One new status is not enough: both observations must be new.
        self.assertTrue(self.s.monitor())
        self.assertTrue(self.com.wait_until_idle(1))
        self.assertFalse(self.publish(p, self.i.latest_status_evidence()))
        p2, q2 = self.observe()
        self.assertTrue(self.publish(p2, q2))

    def test_A14_status_must_follow_pose_even_at_same_clock_time(self):
        self.assertTrue(self.s.monitor())
        q = self.i.latest_status_evidence()
        p = self.com.read_pose_evidence(ticket=self.t)
        self.assertTrue(self.com.wait_until_idle(1))
        self.assertEqual(p.observed_at, q.observed_at)
        self.assertFalse(self.publish(p, q))
        self.assertTrue(self.s.monitor())
        self.assertTrue(self.com.wait_until_idle(1))
        self.assertTrue(self.publish(p, self.i.latest_status_evidence()))

    def test_A15_actual_move_completion_requires_new_observations(self):
        p, q = self.observe()
        limits = WorkspaceLimits(AxisRange(-10,10), AxisRange(-10,10), AxisRange(-10,10), AxisRange(-180,180))
        issuer = SegmentAuthorizationIssuer(self.i, WorkspaceChecker(WorkspacePolicy(
            limits, (), 0, 5, (MotionPhase.STANDBY,), self.i.policy_revision)))
        seg = MotionSegment(self.target, 1, MotionPhase.STANDBY)
        auth = issuer.issue(self.t, p, seg, valid_until=self.clock()+1)
        self.assertIsNotNone(auth)
        token = self.com.send_move(seg, ticket=self.t, segment_authorization=auth)
        self.b.command_status[token] = MotionStatus.COMPLETED
        self.assertEqual(self.com.read_completion(token, ticket=self.t).status, MotionStatus.COMPLETED)
        self.assertTrue(self.com.wait_until_idle(1))
        self.assertFalse(self.publish(p, q))
        p2, q2 = self.observe()
        self.assertTrue(self.publish(p2, q2))
        self.assertTrue(self.i.release(self.t))
        self.assertTrue(self.i.standby_confirmed())


if __name__ == "__main__":
    unittest.main()
