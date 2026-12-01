"""Integrated controller tests using actual mock worker and interlock."""
import unittest
from dataclasses import replace
from threading import Event, Thread
from time import monotonic
from unittest.mock import patch

from arm.arm_controller import ArmController, ControllerPolicy
from arm.arm_communication import ArmCommunication, Deadlines
from arm.communication_backend import CommunicationError, Evidence, Observation, MockPermit
from arm.mock_communication import ManualClock, MockCommunication
from arm.models import (Pose, Vector3, MotionPath, MotionSegment, MotionPhase, PathStatus,
                        MotionStatus, DeviceMotion, DeviceStatus, ArmState, CommandToken)
from arm.safety_manager import SafetyManager, SafetyPolicy
from arm.workspace import WorkspaceChecker, WorkspacePolicy, WorkspaceLimits, AxisRange, AABB
from system.motion_interlock import MotionInterlock, OperationKind, MotionOwner, TimedEvidence


class ControllerIntegrationTests(unittest.TestCase):
    def make(self, *, start=Pose(0,0,0,0), obstacles=(), matcher=None, timeout=1.0,
             max_polls=20, wait=None):
        self.clock=ManualClock(1)
        self.i=MotionInterlock(clock=self.clock,status_ttl=3)
        self.b=MockCommunication(self.clock)
        self.b.pose=start
        self.b.independently_stopped=True
        self.com=ArmCommunication(self.b,interlock=self.i,clock=self.clock,
            deadlines=Deadlines(.5,2,.5),pose_matches=matcher or (lambda a,b:a==b))
        self.addCleanup(self.com.close_worker,timeout=2)
        self.s=SafetyManager(self.i,self.com,clock=self.clock,policy=SafetyPolicy(.5))
        limits=WorkspaceLimits(AxisRange(-10,10),AxisRange(-10,10),AxisRange(-10,10),AxisRange(-180,180))
        self.w=WorkspaceChecker(WorkspacePolicy(limits,obstacles,0,5,tuple(MotionPhase),self.i.policy_revision))
        self.policy=ControllerPolicy(True,Pose(0,0,0,0),1,timeout,.01,.3,max_polls)
        self.c=ArmController(self.com,self.w,self.s,self.i,policy=self.policy,clock=self.clock,wait_interval=wait)
        for name in set(self.i.COMMON+self.i.PURPOSE[OperationKind.STANDBY]+self.i.PURPOSE[OperationKind.POLLINATION]):
            self.i.update_evidence(name,TimedEvidence(True,0,100,self.i.environment_revision,"system"))
        self.assertEqual(self.b.log,[])
        self.assertIs(self.i.owner,MotionOwner.NONE)

    def segment(self,x,y=0,phase=MotionPhase.TRANSFER):
        return MotionSegment(Pose(x,y,0,0),1,phase)

    def scripted_command(self, *, pending=False, terminal=MotionStatus.COMPLETED, actual=None, moving_after=False):
        def submit(token,segment,deadline):
            self.b.command_status[token]=MotionStatus.PENDING
            self.b.motion=DeviceMotion.MOVING if segment is not None else DeviceMotion.STOPPED
            return True
        self.b.script("submit",submit)
        if pending:
            self.b.script("completion",lambda token,deadline: Evidence(token,self.clock(),MotionStatus.PENDING))
        def complete(token,deadline):
            submits=[entry for entry in self.b.log if entry[0]=="submit"]
            segment=submits[-1][2][1]
            if segment is not None and terminal is MotionStatus.COMPLETED:
                self.b.pose=actual if actual is not None else segment.command_pose
                self.b.motion=DeviceMotion.MOVING if moving_after else DeviceMotion.STOPPED
            return Evidence(token,self.clock(),terminal)
        self.b.script("completion",complete)

    def ops(self):
        return [x[0] for x in self.b.log]

    def submits(self):
        return [x[2] for x in self.b.log if x[0]=="submit"]

    def initialize(self, *, release=True, pending=False):
        ticket=self.i.grant_arm(OperationKind.INITIALIZE)
        self.assertIsNotNone(ticket)
        self.scripted_command(pending=pending)
        if self.b.pose != self.policy.standby_pose:
            self.scripted_command(pending=pending)
        r=self.c.initialize(ticket=ticket)
        self.assertTrue(r.ok,r.reason)
        self.assertIs(r.state,ArmState.STANDBY)
        self.assertTrue(self.c.is_standby_confirmed())
        if release:
            self.assertTrue(self.i.release(ticket))
        return ticket

    def grant(self,kind=OperationKind.POLLINATION):
        self.initialize()
        ticket=self.i.grant_arm(kind)
        self.assertIsNotNone(ticket)
        return ticket

    def test_CT01_CT03_construction_validation(self):
        self.make()
        self.assertEqual(self.ops(),[])
        for kwargs in ({"clock":ManualClock(1)},{"policy":None},{"interlock":MotionInterlock(clock=self.clock)},
                       {"workspace":WorkspaceChecker(None)},
                       {"workspace":WorkspaceChecker(replace(self.w.policy,revision="other"))}):
            args=dict(communication=self.com,workspace=self.w,safety=self.s,interlock=self.i,
                      policy=self.policy,clock=self.clock)
            args.update(kwargs)
            with self.assertRaises((TypeError,ValueError,RuntimeError)): ArmController(**args)
        legacy=ArmCommunication(MockCommunication(self.clock),permit=MockPermit(),clock=self.clock,
            deadlines=Deadlines(.5,2,.5),pose_matches=lambda a,b:a==b)
        self.addCleanup(legacy.close_worker,timeout=2)
        with self.assertRaises(ValueError):
            ArmController(legacy,self.w,self.s,self.i,policy=self.policy,clock=self.clock)
        self.assertEqual(self.ops(),[])

    def test_CI01_CT06_CT10_initialization_setting_and_standby(self):
        self.make(start=Pose(1,0,0,0))
        t=self.initialize(release=False,pending=True)
        commands=self.submits()
        self.assertEqual(len(commands),2)
        self.assertIsNone(commands[0][1])
        self.assertIs(commands[1][1].phase,MotionPhase.STANDBY)
        polls=[x[2][0] for x in self.b.log if x[0]=="completion"]
        self.assertEqual(polls,[commands[0][0]]*2+[commands[1][0]]*2)
        log=list(self.b.log)
        self.assertFalse(self.c.initialize(ticket=t).ok)
        self.assertEqual(self.b.log,log)
        self.assertTrue(self.i.release(t))
        self.assertTrue(self.c.is_standby_confirmed())
        self.assertTrue(self.i.connected)

    def test_CI02_both_operation_kinds_and_ordered_two_segments(self):
        for kind in (OperationKind.STANDBY,OperationKind.POLLINATION):
            with self.subTest(kind=kind):
                self.make()
                t=self.grant(kind)
                a,b=self.segment(1),self.segment(2,phase=MotionPhase.POLLEN_CONTACT)
                self.scripted_command(pending=True)
                self.scripted_command(pending=True)
                observations = []
                observe = self.b.observe

                def record_observation(session_id, deadline):
                    observation = observe(session_id, deadline)
                    observations.append((len(self.submits()), self.b.motion, self.b.pose))
                    return observation

                with patch.object(self.b, "observe", side_effect=record_observation):
                    r=self.c.execute_path(MotionPath((a,b)),ticket=t)
                self.assertTrue(r.completed,r.reason)
                tokens = [entry[0] for entry in self.submits()[1:]]
                self.assertEqual(
                    [entry[2][0] for entry in self.b.log
                     if entry[0] == "completion" and entry[2][0] in tokens],
                    [tokens[0], tokens[0], tokens[1], tokens[1]],
                )
                for submit_count, segment in enumerate((a, b), start=2):
                    self.assertIn((submit_count, DeviceMotion.MOVING), [
                        (count, motion) for count, motion, _ in observations
                    ])
                    self.assertIn(
                        (submit_count, DeviceMotion.STOPPED, segment.command_pose),
                        observations,
                    )
                self.assertEqual(len(r.results),2)
                self.assertTrue(all(x.acceptance_may_have_occurred for x in r.results))
                self.assertEqual([x[1] for x in self.submits()[1:]],[a,b])
                self.scripted_command()
                standby=self.c.move_to_standby(ticket=t)
                self.assertTrue(standby.ok,standby.reason)
                self.assertTrue(self.i.release(t))

    def test_CT04_stale_missing_and_wrong_purpose_no_io(self):
        self.make()
        old=self.initialize()
        t=self.i.grant_arm(OperationKind.POLLINATION)
        log=list(self.b.log)
        for wrong in (None,old,replace(t,ticket_id="other")):
            self.assertFalse(self.c.move_to(self.segment(1),ticket=wrong).acceptance_may_have_occurred)
            self.assertFalse(self.c.move_to_standby(ticket=wrong).ok)
            with self.assertRaises(CommunicationError): self.c.get_pose(ticket=wrong)
        self.assertFalse(self.c.initialize(ticket=t).ok)
        self.assertEqual(self.b.log,log)
        self.assertEqual(self.i.current_ticket(),t)
        self.assertIsNone(self.i.fault_reason)

    def test_CT07_connect_false_exception_and_unknown(self):
        for response in (False,None,RuntimeError("injected")):
            with self.subTest(response=response):
                self.make()
                t=self.i.grant_arm(OperationKind.INITIALIZE)
                self.b.script("connect",response)
                r=self.c.initialize(ticket=t)
                self.assertFalse(r.ok)
                self.assertTrue(r.reason)
                self.assertEqual(self.ops().count("connect"),1)
                self.assertNotIn("submit",self.ops())
                self.assertIsNotNone(self.i.fault_reason)

    def test_CT08_missing_position_reference(self):
        self.make()
        self.i.set_evidence_epoch("position_reference","new")
        t=self.i.grant_arm(OperationKind.INITIALIZE)
        r=self.c.initialize(ticket=t)
        self.assertFalse(r.ok)
        self.assertNotIn("connect",self.ops())
        self.assertNotIn("submit",self.ops())
        self.assertIsNotNone(self.i.fault_reason)

    def test_CT09_setting_failed_unknown(self):
        for status in (MotionStatus.FAILED,MotionStatus.UNKNOWN):
            with self.subTest(status=status):
                self.make()
                t=self.i.grant_arm(OperationKind.INITIALIZE)
                self.scripted_command(terminal=status)
                r=self.c.initialize(ticket=t)
                self.assertFalse(r.ok)
                self.assertEqual(len(self.submits()),1)
                self.assertIsNone(self.submits()[0][1])
                self.assertIn("stop",self.ops())

    def test_CT11_get_pose_and_moving_rejection(self):
        self.make()
        t=self.grant()
        self.assertEqual(self.c.get_pose(ticket=t),Pose(0,0,0,0))
        self.b.motion=DeviceMotion.MOVING
        with self.assertRaises(CommunicationError): self.c.get_pose(ticket=t)
        self.assertIsNotNone(self.i.fault_reason)

    def test_CI03A_CT12_CT13_CT23_fixed_preflight_rejection(self):
        box=AABB(Vector3(2,-.2,-.2),Vector3(3,.2,.2))
        self.make(obstacles=(box,))
        t=self.grant()
        path=MotionPath((self.segment(1),self.segment(4)))
        before=len(self.submits())
        self.assertIs(self.c.check_path(path,ticket=t).status,PathStatus.UNSAFE)
        r=self.c.execute_path(path,ticket=t)
        self.assertIs(r.preflight.status,PathStatus.UNSAFE)
        self.assertEqual(r.results,())
        single=self.c.move_to(self.segment(11),ticket=t)
        self.assertIs(single.decision.status,PathStatus.UNREACHABLE)
        self.assertIs(single.outcome.status,MotionStatus.FAILED)
        self.assertFalse(single.acceptance_may_have_occurred)
        self.assertEqual(len(self.submits()),before)
        self.assertIsNone(self.i.fault_reason)

    def test_CI03B_CT24_actual_pose_changes_second_segment_geometry(self):
        box=AABB(Vector3(1.8,.8,-.2),Vector3(2.2,1.2,.2))
        def matcher(a,b):
            return abs(a.x-b.x)<=.01 and abs(a.y-b.y)<=2 and a.z==b.z and a.r==b.r
        self.make(obstacles=(box,),matcher=matcher)
        t=self.grant()
        a,b,c=self.segment(1),self.segment(3),self.segment(4)
        self.scripted_command(actual=Pose(1,2,0,0))
        r=self.c.execute_path(MotionPath((a,b,c)),ticket=t)
        self.assertIs(r.preflight.status,PathStatus.ALLOWED)
        self.assertFalse(r.completed)
        self.assertEqual(len(r.results),2)
        self.assertIs(r.results[0].outcome.status,MotionStatus.COMPLETED)
        self.assertIs(r.results[1].decision.status,PathStatus.UNSAFE)
        self.assertFalse(r.results[1].acceptance_may_have_occurred)
        self.assertEqual([x[1] for x in self.submits()[1:]],[a])

    def test_CT14_unknown_workspace_and_authorization_refusal(self):
        for mode in ("unknown","auth"):
            with self.subTest(mode=mode):
                self.make()
                t=self.grant()
                before=len(self.submits())
                if mode=="unknown":
                    self.b.pose=Pose(11,0,0,0)
                    r=self.c.move_to(self.segment(1),ticket=t)
                else:
                    with patch.object(self.c.issuer,"issue",return_value=None):
                        r=self.c.move_to(self.segment(1),ticket=t)
                self.assertIs(r.outcome.status,MotionStatus.UNKNOWN)
                self.assertFalse(r.acceptance_may_have_occurred)
                self.assertEqual(len(self.submits()),before)
                self.assertIsNotNone(self.i.fault_reason)

    def test_CT19_CI11_rejected_vs_uncertain_submit(self):
        for response,accepted in ((False,False),(None,True),(RuntimeError("wire error"),True)):
            with self.subTest(response=response):
                self.make()
                t=self.grant()
                self.b.script("submit",response)
                r=self.c.move_to(self.segment(1,phase=MotionPhase.POLLEN_CONTACT),ticket=t)
                self.assertIs(r.decision.status,PathStatus.ALLOWED)
                self.assertIs(r.acceptance_may_have_occurred,accepted)
                self.assertIs(r.outcome.status,MotionStatus.UNKNOWN if accepted else MotionStatus.FAILED)
                self.assertIsNotNone(self.i.fault_reason)

    def test_CT20_terminal_failure_preserves_prefix(self):
        self.make()
        t=self.grant()
        self.scripted_command()
        self.scripted_command(terminal=MotionStatus.FAILED)
        r=self.c.execute_path(MotionPath((self.segment(1),self.segment(2),self.segment(3))),ticket=t)
        self.assertFalse(r.completed)
        self.assertEqual(len(r.results),2)
        self.assertIs(r.results[0].outcome.status,MotionStatus.COMPLETED)
        self.assertIs(r.results[1].outcome.status,MotionStatus.FAILED)
        self.assertTrue(r.results[1].acceptance_may_have_occurred)
        self.assertEqual(len(self.submits()),3)

    def test_CI06_CT18_completed_but_still_moving(self):
        self.make()
        t=self.grant()
        self.scripted_command(moving_after=True)
        r=self.c.execute_path(MotionPath((self.segment(1),self.segment(2))),ticket=t)
        self.assertFalse(r.completed)
        self.assertEqual(len(r.results),1)
        self.assertIs(r.results[0].outcome.status,MotionStatus.UNKNOWN)
        self.assertTrue(r.results[0].acceptance_may_have_occurred)
        self.assertFalse(self.c.is_standby_confirmed())
        self.assertIsNone(self.i.grant_agv())

    def test_CT21_poll_budget_stops_pending(self):
        self.make(max_polls=3)
        t=self.grant()
        r=self.c.move_to(self.segment(1),ticket=t)
        self.assertIs(r.outcome.status,MotionStatus.UNKNOWN)
        self.assertTrue(r.acceptance_may_have_occurred)
        self.assertEqual(len(self.submits()),2)
        token=self.submits()[-1][0]
        self.assertEqual([x[2][0] for x in self.b.log if x[0]=="completion"].count(token),3)

    def test_CI12_short_deadline_caps_backend_and_real_wait(self):
        self.make(timeout=.08)
        t=self.grant()
        entered,resume=Event(),Event()
        def blocked(token,segment,deadline):
            entered.set()
            if not resume.wait(1):
                raise RuntimeError("test gate timeout")
            return True
        self.b.script("submit",blocked)
        start=monotonic()
        try:
            r=self.c.move_to(self.segment(1),ticket=t)
            self.assertTrue(entered.is_set())
            self.assertIs(r.outcome.status,MotionStatus.UNKNOWN)
            self.assertTrue(r.acceptance_may_have_occurred)
            self.assertLess(monotonic()-start,1.5)
            self.assertLessEqual(self.submits()[-1][-1],1.08)
            self.assertTrue(self.com.quarantined)
        finally:
            resume.set()
        self.assertTrue(self.com.wait_until_idle(1))
        self.assertFalse(self.c.is_standby_confirmed())

    def test_CI04_CT05_stop_while_submit_and_competing_operation(self):
        self.make()
        t=self.grant()
        entered,resume=Event(),Event()
        def submit(token,segment,deadline):
            entered.set()
            if not resume.wait(1): raise RuntimeError("test gate timeout")
            return True
        self.b.script("submit",submit)
        results=[]
        worker=Thread(target=lambda:results.append(self.c.execute_path(MotionPath((self.segment(1),self.segment(2))),ticket=t)))
        worker.start()
        try:
            self.assertTrue(entered.wait(.4))
            refused=self.c.move_to(self.segment(3),ticket=t)
            self.assertFalse(refused.acceptance_may_have_occurred)
            self.i.revoke("external stop")
        finally:
            resume.set()
            worker.join(2)
        self.assertFalse(worker.is_alive())
        self.assertEqual(len(results),1)
        self.assertFalse(results[0].completed)
        self.assertEqual(len(results[0].results),1)
        self.assertTrue(results[0].results[0].acceptance_may_have_occurred)
        self.assertEqual(len(self.submits()),2)
        self.assertIn("stop",self.ops())

    def test_CI07_standby_release_agv_and_stale_arm(self):
        self.make()
        old=self.initialize()
        for name in self.i.AGV_REQUIRED:
            if not name.startswith("arm_"):
                self.i.set_evidence_epoch(name,"agv")
                self.i.update_evidence(name,TimedEvidence(True,0,100,self.i.environment_revision,"agv"))
        t=self.i.grant_agv()
        self.assertIsNotNone(t)
        token=CommandToken("agv",1)
        reservation=self.i.reserve_agv_start(t,deadline=self.clock()+.1,command_token=token)
        self.assertIsNotNone(reservation)
        self.assertTrue(self.i.accept_agv_start(reservation))
        env=f"{self.i.environment_revision}:{self.i.generation+1}"
        evidence={n:TimedEvidence(True,self.clock(),self.clock()+1,env,self.i._evidence_epochs.get(n,"agv"))
                  for n in self.i.AGV_CONTINUATION_REQUIRED}
        continued=self.i.start_agv_motion(t,reservation,token,continuation_evidence=evidence)
        self.assertIsNotNone(continued)
        self.assertFalse(self.c.is_standby_confirmed())
        log=list(self.b.log)
        self.assertFalse(self.c.move_to_standby(ticket=old).ok)
        self.assertFalse(self.c.move_to_standby(ticket=continued).ok)
        self.assertEqual(self.i.current_ticket(),continued)
        self.assertEqual(self.b.log,log)

    def test_CT29_CT30_standby_failure_stop_result_mapping(self):
        for confirmed in (True,False):
            with self.subTest(confirmed=confirmed):
                self.make()
                t=self.grant()
                self.scripted_command()
                done=self.c.move_to(self.segment(1),ticket=t)
                self.assertIs(done.outcome.status,MotionStatus.COMPLETED)
                self.b.independently_stopped=confirmed
                self.b.script("submit",False)
                r=self.c.move_to_standby(ticket=t)
                self.assertFalse(r.ok)
                self.assertIs(r.state,ArmState.STOPPED if confirmed else ArmState.FAULT)
                self.assertFalse(self.c.is_standby_confirmed())
                self.assertEqual(len(self.submits()),3)
                self.assertIsNone(self.i.grant_agv())

    def test_CI10_stop_during_final_pose_predicate(self):
        self.make()
        t=self.grant()
        self.scripted_command()
        entered,resume=Event(),Event()
        original=self.com.pose_matches
        calls=[]
        def matcher(a,b):
            calls.append((a,b))
            if len(calls)==2:
                entered.set()
                if not resume.wait(1): raise RuntimeError("test gate timeout")
            return original(a,b)
        self.com.pose_matches=matcher
        results=[]
        worker=Thread(target=lambda:results.append(self.c.move_to(self.segment(1),ticket=t)))
        worker.start()
        try:
            self.assertTrue(entered.wait(.4))
            self.i.revoke("stop before controller completion")
        finally:
            resume.set()
            worker.join(2)
        self.assertFalse(worker.is_alive())
        self.assertEqual(len(results),1)
        self.assertIs(results[0].outcome.status,MotionStatus.UNKNOWN)
        self.assertTrue(results[0].acceptance_may_have_occurred)
        self.assertFalse(self.c.is_standby_confirmed())

    def test_CI03C_expiry_after_first_completed_preserves_prefix(self):
        self.make()
        t=self.grant()
        self.scripted_command()
        original_require=self.c._require
        calls=[]
        def require(ticket,operation,budget):
            # The next segment's outer guard runs after the first result
            # has already been published to the path's completed prefix.
            if operation.value=="move" and len(self.submits())==2:
                calls.append(operation)
                # Completion and path-publication guards precede this one.
                if len(calls)==3:
                    self.clock.advance(100)
            return original_require(ticket,operation,budget)
        with patch.object(self.c,"_require",side_effect=require):
            r=self.c.execute_path(MotionPath((self.segment(1),self.segment(2))),ticket=t)
        self.assertFalse(r.completed)
        self.assertEqual(len(r.results),1)
        self.assertIs(r.results[0].outcome.status,MotionStatus.COMPLETED)
        self.assertIsNotNone(self.i.fault_reason)

    def test_CT15_CI04_revoke_before_send(self):
        self.make()
        t=self.grant()
        issue=self.c.issuer.issue
        def revoke_after_issue(*args,**kwargs):
            authorization=issue(*args,**kwargs)
            self.assertIsNotNone(authorization)
            self.i.revoke("before send")
            return authorization
        with patch.object(self.c.issuer,"issue",side_effect=revoke_after_issue):
            r=self.c.move_to(self.segment(1),ticket=t)
        self.assertIs(r.outcome.status,MotionStatus.UNKNOWN)
        self.assertFalse(r.acceptance_may_have_occurred)
        self.assertEqual(len(self.submits()),1)

    def test_CI08_controller_standby_publication_race(self):
        self.make()
        t=self.grant()
        original=self.i.publish_arm_standby
        def revoke_before_publish(*args,**kwargs):
            self.i.revoke("before standby publication")
            return original(*args,**kwargs)
        with patch.object(self.i,"publish_arm_standby",side_effect=revoke_before_publish):
            r=self.c.move_to_standby(ticket=t)
        self.assertFalse(r.ok)
        self.assertFalse(self.c.is_standby_confirmed())
        self.assertIsNone(self.i.grant_agv())

    def test_D01_timeout_after_ledger_acceptance_before_worker_flag(self):
        self.make(timeout=.12)
        t=self.grant()
        accepted,resume=Event(),Event()
        original=self.i.accept_command
        def accept(reservation):
            result=original(reservation)
            if reservation.operation.value=="move" and result:
                accepted.set()
                if not resume.wait(2):
                    raise RuntimeError("test gate expired")
            return result
        before=len(self.submits())
        try:
            with patch.object(self.i,"accept_command",side_effect=accept):
                r=self.c.move_to(self.segment(1,phase=MotionPhase.POLLEN_CONTACT),ticket=t)
                self.assertTrue(accepted.is_set())
                self.assertIs(r.outcome.status,MotionStatus.UNKNOWN)
                self.assertTrue(r.acceptance_may_have_occurred)
                self.assertTrue(self.com.quarantined)
                self.assertIsNotNone(self.i.fault_reason)
        finally:
            resume.set()
        self.assertTrue(self.com.wait_until_idle(2))
        self.assertEqual(len(self.submits()),before)
        self.assertIsNone(self.i.grant_agv())

    def test_D02_obsolete_unaccepted_timeout_does_not_revoke_current_owner(self):
        # Isolate the timeout boundary using a synthetic expired request.
        # No hardware or worker submission; current owner is a real issued ticket.
        from concurrent.futures import Future
        from arm.arm_communication import _Request
        from system.motion_interlock import CommandKind
        self.make()
        old=self.initialize(release=False)
        reservation=self.i.reserve_command(old,CommandKind.READ_POSE,deadline=self.clock()+.1)
        self.assertIsNotNone(reservation)
        self.assertTrue(self.i.cancel_reservation(reservation))
        self.assertTrue(self.i.release(old))
        new=self.i.grant_arm(OperationKind.STANDBY)
        self.assertIsNotNone(new)
        req=_Request(old.generation,self.clock(),lambda _:None,Future(),"pose_evidence",
                     reservation=reservation,real_deadline=monotonic()-1)
        before=self.i.snapshot()
        log=list(self.b.log)
        with self.assertRaises(CommunicationError) as error:
            self.com._wait(req)
        self.assertFalse(error.exception.acceptance_unknown)
        self.assertEqual(self.i.snapshot(),before)
        self.assertEqual(self.b.log,log)
        self.assertFalse(self.com.quarantined)
        self.assertIsNone(self.i.fault_reason)

    def test_D03_pose_fault_missing_disconnect(self):
        for mode in ("fault","unknown_fault","missing","disconnect"):
            with self.subTest(mode=mode):
                self.make()
                t=self.grant()
                status={
                    "fault":DeviceStatus(True,Pose(0,0,0,0),DeviceMotion.STOPPED,True),
                    "unknown_fault":DeviceStatus(True,Pose(0,0,0,0),DeviceMotion.STOPPED,None),
                    "missing":DeviceStatus(True,None,DeviceMotion.STOPPED,False),
                    "disconnect":DeviceStatus(False,None,DeviceMotion.UNKNOWN,None)
                }[mode]
                self.b.script("observe",lambda session,deadline: Observation(session,self.clock(),status))
                with self.assertRaises(CommunicationError):
                    self.c.get_pose(ticket=t)
                self.assertIsNotNone(self.i.fault_reason)

    def test_D04_pending_deadline_and_monitor_cap(self):
        self.make(timeout=.12, max_polls=100,
                  wait=lambda duration,event:self.clock.advance(.13))
        t=self.grant()
        r=self.c.move_to(self.segment(1),ticket=t)
        self.assertIs(r.outcome.status,MotionStatus.UNKNOWN)
        self.assertTrue(r.acceptance_may_have_occurred)
        self.assertIsNotNone(self.i.fault_reason)
        self.assertIsNone(self.i.grant_agv())
        token=self.submits()[-1][0]
        self.assertEqual([x[2][0] for x in self.b.log if x[0]=="completion"].count(token),1)
        # All normal backend deadlines in the movement are capped, not the
        # independent stop deadline.
        for op,_,args in self.b.log:
            if op in ("observe","submit","completion"):
                self.assertLessEqual(args[-1],1.12+1e-9)

    def test_D05_setting_pending_expires_without_move(self):
        self.make(timeout=.12, max_polls=100,
                  wait=lambda duration,event:self.clock.advance(.13))
        t=self.i.grant_arm(OperationKind.INITIALIZE)
        r=self.c.initialize(ticket=t)
        self.assertFalse(r.ok)
        self.assertEqual(len(self.submits()),1)
        self.assertIsNone(self.submits()[0][1])
        self.assertIsNotNone(self.i.fault_reason)

    def test_D06_poll_budget_shared_across_segments(self):
        self.make(max_polls=3)
        t=self.grant()
        self.scripted_command(pending=True)
        self.scripted_command(pending=True)
        r=self.c.execute_path(MotionPath((self.segment(1),self.segment(2))),ticket=t)
        self.assertFalse(r.completed)
        self.assertEqual(len(r.results),2)
        self.assertIs(r.results[0].outcome.status,MotionStatus.COMPLETED)
        self.assertIs(r.results[1].outcome.status,MotionStatus.UNKNOWN)
        self.assertTrue(r.results[1].acceptance_may_have_occurred)
        tokens=[x[0] for x in self.submits()[1:]]
        self.assertEqual([x[2][0] for x in self.b.log if x[0]=="completion" and x[2][0] in tokens],
                         [tokens[0],tokens[0],tokens[1]])

    def test_D07_diagnostic_unknown_and_current_expired_proof(self):
        self.make()
        t=self.grant()
        before=len(self.submits())
        self.b.pose=Pose(11,0,0,0)
        d=self.c.check_path(MotionPath((self.segment(1),)),ticket=t)
        self.assertIs(d.status,PathStatus.UNKNOWN)
        self.assertEqual(len(self.submits()),before)
        self.assertIsNotNone(self.i.fault_reason)

    def test_D08_pose_predicate_exception_and_nonbool_at_standby(self):
        for predicate in (lambda a,b:1,lambda a,b:(_ for _ in ()).throw(ValueError("bad predicate"))):
            with self.subTest(predicate=predicate):
                self.make()
                t=self.grant()
                self.com.pose_matches=predicate
                r=self.c.move_to_standby(ticket=t)
                self.assertFalse(r.ok)
                self.assertFalse(self.c.is_standby_confirmed())
                self.assertIsNone(self.i.grant_agv())

    def test_D09_deadline_boundary_before_equal_after(self):
        for elapsed,expected in ((.0625,True),(.125,False),(.1875,False)):
            with self.subTest(elapsed=elapsed):
                self.make(timeout=.5)
                t=self.grant()
                original=self.c._budget
                def budget():
                    result=original()
                    result.logical=self.clock()+.125
                    return result
                def completion(token,deadline):
                    self.clock.advance(elapsed)
                    self.b.pose=Pose(1,0,0,0)
                    self.b.motion=DeviceMotion.STOPPED
                    return Evidence(token,self.clock(),MotionStatus.COMPLETED)
                self.b.script("completion",completion)
                with patch.object(self.c,"_budget",side_effect=budget):
                    result=self.c.move_to(self.segment(1),ticket=t)
                self.assertEqual(result.outcome.status is MotionStatus.COMPLETED,expected)
                if not expected:
                    self.assertIsNotNone(self.i.fault_reason)

    def test_D10_postcompletion_contact_observation_invalid(self):
        self.make()
        t=self.grant()
        self.scripted_command(moving_after=True)
        r=self.c.move_to(self.segment(1,phase=MotionPhase.POLLEN_CONTACT),ticket=t)
        self.assertIs(r.outcome.status,MotionStatus.UNKNOWN)
        self.assertTrue(r.acceptance_may_have_occurred)
        self.assertFalse(self.c.is_standby_confirmed())
        self.assertIsNone(self.i.grant_agv())

    def test_D11_current_proof_expired_before_motion(self):
        self.make()
        t=self.grant()
        before=len(self.submits())
        self.clock.advance(100)
        r=self.c.move_to(self.segment(1),ticket=t)
        self.assertIs(r.outcome.status,MotionStatus.UNKNOWN)
        self.assertFalse(r.acceptance_may_have_occurred)
        self.assertEqual(len(self.submits()),before)
        self.assertIsNotNone(self.i.fault_reason)

    def test_D12_token_completion_exception_stops_suffix(self):
        self.make()
        t=self.grant()
        self.scripted_command()
        self.b.script("completion",RuntimeError("completion transport failure"))
        r=self.c.execute_path(MotionPath((self.segment(1),self.segment(2),self.segment(3))),ticket=t)
        self.assertFalse(r.completed)
        self.assertEqual(len(r.results),2)
        self.assertIs(r.results[0].outcome.status,MotionStatus.COMPLETED)
        self.assertIs(r.results[1].outcome.status,MotionStatus.UNKNOWN)
        self.assertTrue(r.results[1].acceptance_may_have_occurred)
        self.assertEqual(len(self.submits()),3)
        self.assertIsNotNone(self.i.fault_reason)





    def test_D13_controller_import_has_no_worker_or_device(self):
        import subprocess
        import sys
        code = ("import threading, sys; before=tuple(threading.enumerate()); "
                "import arm.arm_controller; "
                "assert tuple(threading.enumerate()) == before; "
                "assert 'pydobot' not in sys.modules; "
                "assert 'serial' not in sys.modules")
        result=subprocess.run([sys.executable,"-c",code],capture_output=True,text=True,timeout=10)
        self.assertEqual(result.returncode,0,result.stderr)

    def test_D14_same_revision_distinct_policy_rejected_at_construction(self):
        self.make()
        policy=replace(self.w.policy,max_speed=self.w.policy.max_speed+1)
        checker=WorkspaceChecker(policy)
        before=self.i.snapshot()
        with self.assertRaises((ValueError,RuntimeError)):
            ArmController(self.com,checker,self.s,self.i,policy=self.policy,clock=self.clock)
        self.assertEqual(self.i.snapshot(),before)
        self.assertEqual(self.b.log,[])

    def test_D15_missing_route_approval_alone_blocks_initialize(self):
        self.make()
        self.i.set_evidence_epoch("route_approved","changed")
        t=self.i.grant_arm(OperationKind.INITIALIZE)
        self.assertIsNotNone(t)
        result=self.c.initialize(ticket=t)
        self.assertFalse(result.ok)
        self.assertNotIn("connect",self.ops())
        self.assertNotIn("submit",self.ops())
        self.assertIsNotNone(self.i.fault_reason)

    def test_D16_check_path_outside_workspace_is_unreachable_without_submit(self):
        self.make()
        t=self.grant()
        before=len(self.submits())
        d=self.c.check_path(MotionPath((self.segment(11),)),ticket=t)
        self.assertIs(d.status,PathStatus.UNREACHABLE)
        self.assertEqual(len(self.submits()),before)
        self.assertIsNone(self.i.fault_reason)

    def test_D17_authorization_environment_and_policy_change_before_send(self):
        for mode in ("environment","policy"):
            with self.subTest(mode=mode):
                self.make()
                t=self.grant()
                original=self.c.issuer.issue
                captured=[]
                def issue(*args,**kwargs):
                    auth=original(*args,**kwargs)
                    self.assertIsNotNone(auth)
                    captured.append(auth)
                    if mode=="environment":
                        self.i.update_environment_revision("changed-environment")
                    else:
                        self.i.update_policy_revision("changed-policy")
                    return auth
                before=len(self.submits())
                with patch.object(self.c.issuer,"issue",side_effect=issue):
                    r=self.c.move_to(self.segment(1),ticket=t)
                self.assertEqual(len(captured),1)
                self.assertIs(r.outcome.status,MotionStatus.UNKNOWN)
                self.assertFalse(r.acceptance_may_have_occurred)
                self.assertEqual(len(self.submits()),before)
                self.assertIsNotNone(self.i.fault_reason)
                self.assertIsNone(self.i.grant_agv())

    def test_D18_postcompletion_pose_mismatch_and_fault(self):
        for mode in ("mismatch","fault"):
            with self.subTest(mode=mode):
                self.make(max_polls=3)
                t=self.grant()
                def complete(token,deadline):
                    self.b.pose=Pose(2 if mode=="mismatch" else 1,0,0,0)
                    self.b.motion=DeviceMotion.STOPPED
                    if mode=="fault":
                        self.b.fault=True
                    return Evidence(token,self.clock(),MotionStatus.COMPLETED)
                for _ in range(3):
                    self.b.script("completion",complete)
                result=self.c.execute_path(MotionPath((self.segment(1),self.segment(3))),ticket=t)
                self.assertFalse(result.completed)
                self.assertEqual(len(result.results),1)
                self.assertIsNot(result.results[0].outcome.status,MotionStatus.COMPLETED)
                self.assertTrue(result.results[0].acceptance_may_have_occurred)
                self.assertEqual(len(self.submits()),2)
                self.assertFalse(self.c.is_standby_confirmed())
                self.assertIsNone(self.i.grant_agv())

    def test_D19_delayed_completion_cannot_publish_success(self):
        self.make(timeout=.15)
        t=self.grant()
        entered,resume=Event(),Event()
        def complete(token,deadline):
            entered.set()
            if not resume.wait(2):
                raise RuntimeError("test gate expired")
            self.b.pose=Pose(1,0,0,0)
            self.b.motion=DeviceMotion.STOPPED
            return Evidence(token,self.clock(),MotionStatus.COMPLETED)
        self.b.script("completion",complete)
        try:
            r=self.c.execute_path(MotionPath((self.segment(1),self.segment(2))),ticket=t)
            self.assertTrue(entered.is_set())
            self.assertFalse(r.completed)
            self.assertIs(r.results[0].outcome.status,MotionStatus.UNKNOWN)
            self.assertTrue(r.results[0].acceptance_may_have_occurred)
            self.assertEqual(len(self.submits()),2)
        finally:
            resume.set()
        self.assertTrue(self.com.wait_until_idle(2))
        self.assertFalse(self.c.is_standby_confirmed())
        self.assertIsNone(self.i.grant_agv())


    def test_D20_final_publication_and_shared_stop(self):
        self.make(timeout=2)
        t=self.grant()
        self.scripted_command()
        entered,resume=Event(),Event()
        original=self.com.pose_matches
        calls=[]
        def matcher(a,b):
            calls.append((a,b))
            if len(calls)==2:
                entered.set()
                if not resume.wait(2):
                    raise RuntimeError("test gate expired")
            return original(a,b)
        self.com.pose_matches=matcher
        results,stops=[],[]
        movement=Thread(target=lambda:results.append(self.c.move_to(self.segment(1),ticket=t)))
        stop1=Thread(target=lambda:stops.append(self.s.request_stop("external stop one")))
        stop2=Thread(target=lambda:stops.append(self.s.request_stop("external stop two")))
        movement.start()
        try:
            self.assertTrue(entered.wait(1))
            stop1.start()
            stop2.start()
            stop1.join(2)
            stop2.join(2)
            self.assertFalse(stop1.is_alive())
            self.assertFalse(stop2.is_alive())
            self.assertEqual(len(stops),2)
            self.assertEqual(stops[0],stops[1])
            self.assertIsNotNone(self.i.fault_reason)
        finally:
            resume.set()
            movement.join(3)
            for worker in (stop1,stop2):
                if worker.ident is not None:
                    worker.join(3)
        self.assertFalse(movement.is_alive())
        self.assertEqual(len(results),1)
        self.assertIs(results[0].outcome.status,MotionStatus.UNKNOWN)
        self.assertTrue(results[0].acceptance_may_have_occurred)
        self.assertEqual(self.ops().count("stop"),1)
        self.assertFalse(self.c.is_standby_confirmed())

    def test_D21_pose_observation_changes_after_authorization(self):
        self.make()
        t=self.grant()
        original=self.c.issuer.issue
        captured=[]
        def issue(*args,**kwargs):
            auth=original(*args,**kwargs)
            self.assertIsNotNone(auth)
            captured.append(auth)
            self.b.pose=Pose(.5,0,0,0)
            self.com.read_pose_evidence(ticket=t)
            self.assertTrue(self.com.wait_until_idle(.5))
            return auth
        before=len(self.submits())
        with patch.object(self.c.issuer,"issue",side_effect=issue):
            r=self.c.move_to(self.segment(1),ticket=t)
        self.assertEqual(len(captured),1)
        self.assertIsNot(r.outcome.status,MotionStatus.COMPLETED)
        self.assertFalse(r.acceptance_may_have_occurred)
        self.assertEqual(len(self.submits()),before)
        self.assertIsNotNone(self.i.fault_reason)

if __name__=="__main__":
    unittest.main()
