"""T06-B authorized close and shutdown: real mock worker, no hardware."""
import unittest
from dataclasses import replace
from threading import Event, Thread
from time import monotonic
from unittest.mock import patch

from arm.arm_communication import ArmCommunication, Deadlines
from arm.arm_controller import ArmController, ControllerPolicy
from arm.communication_backend import CommunicationError, StopEvidence
from arm.mock_communication import ManualClock, MockCommunication
from arm.models import (ArmState, CommandToken, MotionPhase, MotionSegment, Pose,
                        StopConfirmation, StopSendStatus)
from arm.safety_manager import SafetyManager, SafetyPolicy
from arm.workspace import AxisRange, WorkspaceLimits, WorkspacePolicy, WorkspaceChecker
from system.motion_interlock import MotionInterlock, MotionOwner, OperationKind, TimedEvidence


class CloseTests(unittest.TestCase):
    def setUp(self):
        self.clock = ManualClock(1)
        self.i = MotionInterlock(clock=self.clock, status_ttl=3)
        self.b = MockCommunication(self.clock)
        self.b.independently_stopped = True
        self.com = ArmCommunication(self.b, interlock=self.i, clock=self.clock,
            deadlines=Deadlines(0.5, 2, 0.5), pose_matches=lambda a,b: a==b)
        self.addCleanup(self.com.close_worker, timeout=2)
        self.s = SafetyManager(self.i, self.com, clock=self.clock, policy=SafetyPolicy(0.5))
        limits = WorkspaceLimits(AxisRange(-10,10), AxisRange(-10,10),
                                 AxisRange(-10,10), AxisRange(-180,180))
        checker = WorkspaceChecker(WorkspacePolicy(limits, (), 0, 5,
            (MotionPhase.STANDBY, MotionPhase.TRANSFER), self.i.policy_revision))
        self.c = ArmController(self.com, checker, self.s, self.i, clock=self.clock,
            policy=ControllerPolicy(True, Pose(0,0,0,0), 1, 1, 0.01, 0.4, 10))
        for name in set(self.i.COMMON + self.i.PURPOSE[OperationKind.STANDBY]):
            self.i.update_evidence(name, TimedEvidence(True, 0, 100, self.i.environment_revision, "system"))

    def connect(self):
        t = self.i.grant_arm(OperationKind.INITIALIZE)
        self.assertIsNotNone(t)
        self.assertTrue(self.com.connect(ticket=t))
        self.assertTrue(self.com.wait_until_idle(1))
        return t

    def ready_agv(self):
        t = self.connect()
        p = self.com.read_pose_evidence(ticket=t)
        self.assertTrue(self.s.monitor())
        self.assertTrue(self.com.wait_until_idle(1))
        self.assertTrue(self.i.publish_arm_standby(t,p,self.i.latest_status_evidence(),
            valid_until=self.clock()+1, expected_snapshot=self.i.snapshot()))
        self.assertTrue(self.i.release(t))
        for name in self.i.AGV_REQUIRED:
            if not name.startswith("arm_"):
                self.i.set_evidence_epoch(name,"agv")
                self.i.update_evidence(name,TimedEvidence(True,0,100,self.i.environment_revision,"agv"))
        return t

    def ops(self):
        return [x[0] for x in self.b.log]

    def assert_closed(self):
        self.assertFalse(self.com._worker.is_alive())
        self.assertFalse(self.i.connected)
        self.assertTrue(self.i.arm_closing)
        self.assertIsNone(self.i.grant_arm(OperationKind.INITIALIZE))
        self.assertIsNone(self.i.grant_agv())

    def test_B01_unused_close_no_backend_calls(self):
        r = self.c.close()
        self.assertTrue(r.ok, r.reason)
        self.assertIs(r.state, ArmState.DISCONNECTED)
        self.assertEqual(self.ops(), [])
        self.assert_closed()
        self.assertTrue(self.c.close().ok)
        self.com.shutdown(timeout=1)
        self.assertEqual(self.ops(), [])

    def test_B02_connected_arm_close_order(self):
        t = self.connect()
        gen = self.i.generation
        r = self.c.close(ticket=t)
        self.assertTrue(r.ok, r.reason)
        self.assertEqual(self.ops(), ["connect","stop","disconnect"])
        self.assertEqual(self.i.generation, gen+1)
        self.assert_closed()
        self.assertIs(self.s.request_stop("repeat").confirmation, StopConfirmation.CONFIRMED)
        self.assertTrue(self.c.close().ok)
        self.assertEqual(self.ops(), ["connect","stop","disconnect"])

    def test_B03_connected_none_owner_close(self):
        self.ready_agv()
        self.assertIs(self.i.owner, MotionOwner.NONE)
        r = self.c.close()
        self.assertTrue(r.ok, r.reason)
        self.assertEqual(self.ops()[-2:], ["stop","disconnect"])
        self.assert_closed()

    def test_B04_wrong_ticket_pure_refusal_then_valid_close(self):
        t = self.connect()
        before = self.i.snapshot()
        log = list(self.b.log)
        for wrong in (None, replace(t,ticket_id="old"), replace(t,generation=t.generation+1)):
            self.assertFalse(self.c.close(ticket=wrong).ok)
            self.assertEqual(self.i.snapshot(), before)
            self.assertEqual(self.b.log,log)
        self.assertTrue(self.s.monitor())
        self.assertTrue(self.c.close(ticket=t).ok)

    def test_B05_agv_first_close_refuses_without_effect(self):
        old = self.ready_agv()
        t = self.i.grant_agv()
        self.assertIsNotNone(t)
        before, log = self.i.snapshot(), list(self.b.log)
        for expected in (None, old, t):
            self.assertFalse(self.c.close(ticket=expected).ok)
            self.assertEqual(self.i.snapshot(),before)
            self.assertEqual(self.b.log,log)
        self.assertFalse(self.i.arm_closing)
        self.assertTrue(self.i.validate_agv_start(t))

    def test_B06_close_first_fences_grant_during_stop(self):
        self.ready_agv()
        entered,resume = Event(),Event()
        def stop(session,deadline):
            entered.set()
            if not resume.wait(1):
                raise RuntimeError("test gate expired")
            return StopEvidence(session,self.clock(),StopSendStatus.SENT,True,False)
        self.b.script("stop",stop)
        results=[]
        worker=Thread(target=lambda:results.append(self.c.close()))
        worker.start()
        try:
            self.assertTrue(entered.wait(0.4))
            self.assertTrue(self.i.arm_closing)
            self.assertIsNone(self.i.grant_agv())
            self.assertIsNone(self.i.grant_arm(OperationKind.STANDBY))
        finally:
            resume.set()
            worker.join(2)
        self.assertFalse(worker.is_alive())
        self.assertEqual(len(results),1)
        self.assertTrue(results[0].ok,results[0].reason)
        self.assert_closed()

    def test_B07_stop_unconfirmed_never_disconnects(self):
        t=self.connect()
        self.b.independently_stopped=False
        r=self.c.close(ticket=t)
        self.assertFalse(r.ok)
        self.assertIs(r.state,ArmState.FAULT)
        self.assertEqual(self.ops(),["connect","stop"])
        self.assertFalse(self.c.close(ticket=t).ok)
        with self.assertRaises(CommunicationError): self.com.disconnect()
        self.assertFalse(self.c.initialize(ticket=t).ok)
        self.assertEqual(self.ops(),["connect","stop"])

    def test_B08_disconnect_exception_no_shutdown_success(self):
        t=self.connect()
        self.b.script("disconnect",RuntimeError("test failure"))
        r=self.c.close(ticket=t)
        self.assertFalse(r.ok)
        self.assertIs(r.state,ArmState.FAULT)
        self.assertFalse(self.com._shutdown_complete)
        self.assertEqual(self.ops(),["connect","stop","disconnect"])
        with self.assertRaises(CommunicationError): self.com.disconnect()
        self.assertFalse(self.c.close(ticket=t).ok)

    def test_B09_disconnect_false_not_success(self):
        t=self.connect()
        self.b.script("disconnect",False)
        r=self.c.close(ticket=t)
        self.assertFalse(r.ok)
        self.assertFalse(self.com._shutdown_complete)
        self.assertTrue(self.i.connected)
        self.assertTrue(self.i.arm_closing)

    def test_B19_disconnect_none_not_success(self):
        t=self.connect()
        self.b.script("disconnect",None)
        r=self.c.close(ticket=t)
        self.assertFalse(r.ok)
        self.assertIs(r.state,ArmState.FAULT)
        self.assertFalse(self.com._shutdown_complete)
        self.assertTrue(self.i.connected)
        self.assertEqual(self.ops(),["connect","stop","disconnect"])

    def test_B10_shutdown_rejects_bad_timeout_and_missing_permission(self):
        for timeout in (False,0,-1,float("inf"),float("nan"),"1"):
            with self.assertRaises(ValueError): self.com.shutdown(timeout=timeout)
        with self.assertRaises(CommunicationError): self.com.shutdown(timeout=0.1)
        self.assertEqual(self.ops(),[])
        self.assertFalse(self.i.arm_closing)
        self.assertTrue(self.c.close().ok)

    def test_B11_shutdown_not_disconnect_substitute(self):
        t=self.connect()
        self.assertTrue(self.i.begin_arm_close(ticket=t))
        self.assertIs(self.s.request_close_stop().confirmation,StopConfirmation.CONFIRMED)
        with self.assertRaises(CommunicationError): self.com.shutdown(timeout=0.5)
        self.assertTrue(self.i.connected)
        self.assertEqual(self.ops(),["connect","stop"])
        with self.assertRaises(CommunicationError): self.com.disconnect()

    def test_B12_shutdown_worker_join_failure_seals(self):
        t=self.connect()
        with patch.object(self.com._worker,"join",side_effect=RuntimeError("join failure")):
            r=self.c.close(ticket=t)
        self.assertFalse(r.ok)
        self.assertIs(r.state,ArmState.FAULT)
        self.assertFalse(self.com._shutdown_complete)
        self.assertFalse(self.c.close(ticket=t).ok)
        with self.assertRaises(CommunicationError): self.com.shutdown(timeout=1)
        self.assertEqual(self.ops(),["connect","stop","disconnect"])

    def test_B13_shutdown_wait_budget_while_disconnect_running(self):
        t=self.connect()
        self.assertTrue(self.i.begin_arm_close(ticket=t))
        self.assertIs(self.s.request_close_stop().confirmation,StopConfirmation.CONFIRMED)
        entered,resume=Event(),Event()
        errors=[]
        def disconnect(deadline):
            entered.set()
            if not resume.wait(1):
                raise RuntimeError("test gate timeout")
            return True
        def run():
            try: self.com.disconnect()
            except CommunicationError as exc: errors.append(exc)
        self.b.script("disconnect",disconnect)
        worker=Thread(target=run)
        worker.start()
        try:
            self.assertTrue(entered.wait(0.4))
            start=monotonic()
            with self.assertRaises(CommunicationError): self.com.shutdown(timeout=0.05)
            self.assertLess(monotonic()-start,0.5)
            self.assertFalse(self.com._shutdown_complete)
        finally:
            resume.set()
            worker.join(2)
        self.assertFalse(worker.is_alive())
        with self.assertRaises(CommunicationError): self.com.shutdown(timeout=1)

    def test_B14_shutdown_after_close_never_calls_backend(self):
        t=self.connect()
        self.assertTrue(self.c.close(ticket=t).ok)
        log=list(self.b.log)
        self.assertFalse(self.com.connect(ticket=t))
        with self.assertRaises(CommunicationError): self.com.send_mock_setting(ticket=t)
        with self.assertRaises(CommunicationError): self.com.disconnect()
        self.com.request_stop()
        self.com.shutdown(timeout=1)
        self.assertEqual(self.b.log,log)

    def test_B15_agv_unresolved_after_revoke_blocks_close(self):
        self.ready_agv()
        ticket=self.i.grant_agv()
        token=CommandToken("agv",1)
        reservation=self.i.reserve_agv_start(ticket,deadline=self.clock()+0.2,command_token=token)
        self.assertIsNotNone(reservation)
        self.assertTrue(self.i.accept_agv_start(reservation))
        env=f"{self.i.environment_revision}:{self.i.generation+1}"
        proof={n:TimedEvidence(True,self.clock(),self.clock()+1,env,self.i._evidence_epochs.get(n,"agv"))
               for n in self.i.AGV_CONTINUATION_REQUIRED}
        continued=self.i.start_agv_motion(ticket,reservation,token,continuation_evidence=proof)
        self.assertIsNotNone(continued)
        self.i.revoke("test AGV fault")
        self.assertTrue(self.com.wait_until_idle(1))
        before=self.i.snapshot()
        self.assertEqual(before.unresolved,1)
        self.assertFalse(self.c.close().ok)
        self.assertEqual(self.i.snapshot(),before)
        self.assertFalse(self.i.arm_closing)

    def test_B16_busy_gate_rejects_close_without_effect(self):
        t=self.connect()
        self.assertTrue(self.c._gate.acquire(False))
        try:
            snap=self.i.snapshot()
            self.assertFalse(self.c.close(ticket=t).ok)
            self.assertEqual(snap,self.i.snapshot())
            self.assertEqual(self.ops(),["connect"])
        finally:
            self.c._gate.release()
        self.assertTrue(self.c.close(ticket=t).ok)

    def test_B17_quarantine_blocks_shutdown_and_disconnect(self):
        t=self.connect()
        with self.com.sync_lock:
            self.com._quarantined=True
        r=self.c.close(ticket=t)
        self.assertFalse(r.ok)
        self.assertNotIn("disconnect",self.ops())
        self.assertFalse(self.com._shutdown_complete)
        self.assertTrue(self.i.arm_closing)

    def test_B18_unresolved_move_confirmed_stop_clears_arm_only(self):
        t=self.connect()
        p=self.com.read_pose_evidence(ticket=t)
        seg=MotionSegment(Pose(1,0,0,0),1,MotionPhase.TRANSFER)
        auth=self.c.issuer.issue(t,p,seg,valid_until=self.clock()+0.4)
        self.assertIsNotNone(auth)
        self.com.send_move(seg,ticket=t,segment_authorization=auth)
        self.assertTrue(self.com.wait_until_idle(1))
        self.assertEqual(self.i.snapshot().unresolved,1)
        r=self.c.close(ticket=t)
        self.assertTrue(r.ok,r.reason)
        self.assertEqual(self.i.snapshot().unresolved,0)
        self.assertEqual(self.ops()[-2:],["stop","disconnect"])
        self.assert_closed()



    def test_B20_agv_grant_linearizes_before_concurrent_close(self):
        self.ready_agv()
        granted,release_grant,close_entered=Event(),Event(),Event()
        results,tickets=[],[]
        original=self.i.grant_agv
        before=list(self.b.log)
        def grant():
            with self.i.sync_lock:
                tickets.append(original())
                granted.set()
                if not release_grant.wait(2):
                    raise RuntimeError("test gate expired")
        def close():
            close_entered.set()
            results.append(self.c.close())
        agv=Thread(target=grant)
        closing=Thread(target=close)
        agv.start()
        try:
            self.assertTrue(granted.wait(.8))
            self.assertIsNotNone(tickets[0])
            closing.start()
            self.assertTrue(close_entered.wait(.8))
        finally:
            release_grant.set()
            agv.join(3)
            if closing.ident is not None:
                closing.join(3)
        self.assertFalse(agv.is_alive())
        self.assertFalse(closing.is_alive())
        self.assertEqual(len(results),1)
        self.assertFalse(results[0].ok)
        self.assertEqual(self.i.current_ticket(),tickets[0])
        self.assertIsNone(self.i.fault_reason)
        self.assertFalse(self.i.arm_closing)
        self.assertEqual(self.b.log,before)

    def test_B21_shutdown_wait_and_join_share_one_real_deadline(self):
        t=self.connect()
        self.assertTrue(self.i.begin_arm_close(ticket=t))
        self.assertIs(self.s.request_close_stop().confirmation,StopConfirmation.CONFIRMED)
        self.assertTrue(self.com.wait_until_idle(1))
        entered,resume,waiting=Event(),Event(),Event()
        errors=[]
        join_args=[]
        def disconnect(deadline):
            entered.set()
            if not resume.wait(2):
                raise RuntimeError("test gate expired")
            return True
        def run_disconnect():
            try:
                self.com.disconnect()
            except Exception as exc:
                errors.append(exc)
        original_wait=self.com._cv.wait
        original_join=self.com._worker.join
        def wait(timeout=None):
            # Only the shutdown caller has this thread name.
            from threading import current_thread
            if current_thread().name=="test-shutdown-budget":
                waiting.set()
            return original_wait(timeout)
        def join(timeout=None):
            join_args.append(timeout)
            return original_join(timeout)
        self.b.script("disconnect",disconnect)
        disconnector=Thread(target=run_disconnect)
        def shutdown():
            try:
                self.com.shutdown(timeout=.4)
            except Exception as exc:
                errors.append(exc)
        closer=Thread(target=shutdown,name="test-shutdown-budget")
        disconnector.start()
        try:
            self.assertTrue(entered.wait(.8))
            with patch.object(self.com._cv,"wait",side_effect=wait), patch.object(self.com._worker,"join",side_effect=join):
                closer.start()
                self.assertTrue(waiting.wait(.8))
                # Hold the started management operation for a measurable part
                # of shutdown's single budget, then let it finish normally.
                Event().wait(.08)
                resume.set()
                closer.join(2)
            self.assertFalse(closer.is_alive())
        finally:
            resume.set()
            disconnector.join(3)
            if closer.ident is not None:
                closer.join(3)
        self.assertEqual(errors,[])
        self.assertEqual(len(join_args),1)
        self.assertGreater(join_args[0],0)
        self.assertLess(join_args[0],.36)
        self.assertTrue(self.com._shutdown_complete)
        self.assert_closed()

if __name__=="__main__":
    unittest.main()
