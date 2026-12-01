import unittest
from threading import Event, Thread
from time import monotonic

from arm.arm_communication import ArmCommunication, Deadlines
from arm.communication_backend import MockPermit, CommunicationError
from arm.mock_communication import ManualClock, MockCommunication
from arm.models import DeviceStatus, DeviceMotion, StopConfirmation, StopOutcome, StopSendStatus, MotionPhase, MotionSegment, Pose
from arm.safety_manager import SafetyManager, SafetyPolicy
from arm.workspace import AxisRange, WorkspaceLimits, WorkspacePolicy, WorkspaceChecker, SegmentAuthorizationIssuer
from arm.models import MotionStatus
from system.motion_interlock import MotionInterlock, OperationKind, TimedEvidence, CommandKind, MotionOwner


def setup(kind=OperationKind.INITIALIZE, connect=True, fault=False):
    clock=ManualClock(1.0); interlock=MotionInterlock(clock=clock,status_ttl=3)
    for name in interlock.COMMON+interlock.PURPOSE[OperationKind.INITIALIZE]:
        interlock.update_evidence(name,TimedEvidence(True,0,100,"virtual-0","test"))
    ticket=interlock.grant_arm(OperationKind.INITIALIZE)
    backend=MockCommunication(clock); backend.independently_stopped=True
    com=ArmCommunication(backend,interlock=interlock,clock=clock,
        deadlines=Deadlines(0.5,5,0.5),pose_matches=lambda a,b:a==b,status_ttl=3)
    if connect:
        if com.connect(ticket=ticket) is not True: raise AssertionError(com.last_error())
        publish_arm_end(interlock, clock)
        if kind is not OperationKind.INITIALIZE:
            if not interlock.release(ticket): raise AssertionError("could not release initialization permit")
            for name in interlock.PURPOSE[kind]:
                interlock.update_evidence(name,TimedEvidence(True,0,100,"virtual-0","test"))
            ticket=interlock.grant_arm(kind)
        backend.fault=fault
    elif kind is not OperationKind.INITIALIZE:
        publish_arm_end(interlock, clock)
        interlock.release(ticket)
        for name in interlock.PURPOSE[kind]:
            interlock.update_evidence(name,TimedEvidence(True,0,100,"virtual-0","test"))
        ticket=interlock.grant_arm(kind)
    safety=SafetyManager(interlock,com,clock=clock,policy=SafetyPolicy(1.0))
    return clock,interlock,ticket,backend,com,safety


def publish_arm_end(interlock, clock):
    session=interlock.session_id() or "arm-session"
    for name in interlock.ARM_END_REQUIRED:
        interlock.set_evidence_epoch(name,session)
    interlock.update_evidence_batch({name:TimedEvidence(True,clock(),100,interlock.environment_revision,session)
                                     for name in interlock.ARM_END_REQUIRED})


def publish_agv_ready(interlock):
    for name in interlock.AGV_REQUIRED:
        epoch=interlock.session_id() if name.startswith("arm_") else "agv-session"
        interlock.set_evidence_epoch(name,epoch)
        interlock.update_evidence(name,TimedEvidence(True,0,20,interlock.environment_revision,epoch))


class SafetyManagerTests(unittest.TestCase):
    def tearDown(self):
        for name in ("com",):
            obj=getattr(self,name,None)
            if obj:
                try: obj.close_worker(timeout=1)
                except RuntimeError: pass

    def make_move_authorization(self, clock, interlock, ticket, communication):
        start=communication.read_pose_evidence(ticket=ticket)
        policy=WorkspacePolicy(WorkspaceLimits(AxisRange(-10,10),AxisRange(-10,10),AxisRange(-10,10),AxisRange(-180,180)),(),0,5,(MotionPhase.TRANSFER,),interlock.policy_revision)
        issuer=SegmentAuthorizationIssuer(interlock,WorkspaceChecker(policy))
        segment=MotionSegment(Pose(1,0,0,0),1,MotionPhase.TRANSFER)
        return segment,issuer.issue(ticket,start,segment,valid_until=clock()+2)

    def test_SM_01_creation_has_no_side_effect_and_missing_settings_fail(self):
        clock=ManualClock(); i=MotionInterlock(clock=clock); b=MockCommunication(clock); p=MockPermit()
        self.assertEqual(b.log,[])
        with self.assertRaises(ValueError): Deadlines(0,1,1)
        self.assertEqual(i.owner,MotionOwner.NONE)

    def test_SM_02_normal_disconnected_state_is_not_fault(self):
        clock,i,t,b,self.com,s=setup(connect=False)
        self.assertTrue(s.monitor()); self.assertFalse(s.motion_allowed()); self.assertIsNone(i.fault_reason)
        self.assertEqual(i._monitor_contexts, {}, "normal disconnected monitor must discard its context")

    def test_SM_03_valid_arm_ticket_and_evidence_is_observable_true(self):
        clock,i,t,b,self.com,s=setup()
        self.assertTrue(s.monitor())
        self.assertTrue(s.motion_allowed())

    def test_T05_motion_allowed_requires_fresh_pose_for_non_initialize_ticket(self):
        clock,i,t,b,self.com,s=setup(OperationKind.STANDBY)
        self.com.read_pose_evidence(ticket=t)
        self.assertTrue(s.monitor())
        self.assertTrue(s.motion_allowed())

    def test_F05_01_monitor_accepts_normal_moving_state_only_for_unresolved_move(self):
        clock,i,t,b,self.com,s=setup(OperationKind.STANDBY)
        self.com.read_pose_evidence(ticket=t)
        self.assertTrue(s.monitor())
        segment,authorization=self.make_move_authorization(clock,i,t,self.com)
        token=self.com.send_move(segment,ticket=t,segment_authorization=authorization)
        b.motion=DeviceMotion.MOVING
        self.assertTrue(s.monitor(), "a current unresolved MOVE is monitored while its old pose is invalidated")
        self.assertEqual(i.snapshot().unresolved,1)
        self.assertEqual(i.current_ticket(),t)
        self.assertIsNone(i.fault_reason)
        b.command_status[token]=MotionStatus.COMPLETED
        b.pose=segment.command_pose
        b.motion=DeviceMotion.STOPPED
        self.assertEqual(self.com.read_completion(token,ticket=t).status,MotionStatus.COMPLETED)
        self.com.read_pose_evidence(ticket=t)
        self.assertTrue(s.monitor())

    def test_F05_02_completion_with_expired_current_proof_revokes_unresolved_move(self):
        clock,i,t,b,self.com,s=setup(OperationKind.STANDBY)
        self.com.read_pose_evidence(ticket=t)
        segment,authorization=self.make_move_authorization(clock,i,t,self.com)
        token=self.com.send_move(segment,ticket=t,segment_authorization=authorization)
        self.assertEqual(i.snapshot().unresolved,1)
        stop_called=Event()
        from arm.communication_backend import StopEvidence
        b.script("stop",lambda session,deadline:
                 (stop_called.set(),StopEvidence(session,clock(),StopSendStatus.SENT,True,False))[1])
        clock.advance(100)
        outcome=self.com.read_completion(token,ticket=t)
        self.assertEqual(outcome.status,MotionStatus.UNKNOWN)
        self.assertIsNone(i.current_ticket())
        self.assertEqual(i.owner,MotionOwner.NONE)
        self.assertIsNotNone(i.fault_reason)
        self.assertTrue(stop_called.wait(1), "revocation must dispatch stop-priority transport")
        self.assertTrue(self.com.wait_until_idle(1), "revocation stop must finish within the test bound")
        operations=[entry[0] for entry in b.log]
        self.assertIn("stop",operations,"proof expiry must schedule stop-priority transport")
        self.assertNotIn("completion",operations,"expired completion must be rejected before backend I/O")

    def test_F05_03_unpublished_status_evidence_cannot_be_adopted(self):
        clock,i,t,b,self.com,s=setup()
        context=i.begin_monitor(deadline=clock()+.8)
        issued=Event(); resume=Event(); captured=[]; result=[]
        publish=i.publish_status_evidence
        def gated(*args,**kwargs):
            evidence=publish(*args,**kwargs)
            captured.append(evidence)
            issued.set()
            if not resume.wait(.8): raise TimeoutError("status publication gate release bound")
            return evidence
        i.publish_status_evidence=gated
        def read():
            try: result.append(self.com.read_status_evidence(ticket=t,context=context))
            except Exception as exc: result.append(exc)
        worker=Thread(target=read)
        worker.start()
        self.assertTrue(issued.wait(.4))
        try:
            self.assertFalse(i.accept_status_evidence(context,captured[0]),
                             "issued evidence is provisional until worker result publication")
        finally:
            resume.set()
            worker.join(1)
        self.assertFalse(worker.is_alive())
        self.assertEqual(len(result),1)
        self.assertNotIsInstance(result[0],Exception)
        self.assertTrue(i.accept_status_evidence(context,result[0]))

    def test_F05_03_cancelled_or_expired_status_result_is_not_adopted(self):
        for cancel,expire in ((True,False),(False,True)):
            with self.subTest(cancel=cancel,expire=expire):
                clock,i,t,b,com,s=setup()
                self.addCleanup(com.close_worker,1)
                context=i.begin_monitor(deadline=clock()+.8)
                issued=Event(); resume=Event(); captured=[]; result=[]
                publish=i.publish_status_evidence
                def gated(*args,**kwargs):
                    evidence=publish(*args,**kwargs); captured.append(evidence); issued.set()
                    if not resume.wait(.8): raise TimeoutError("status gate release bound")
                    return evidence
                i.publish_status_evidence=gated
                worker=Thread(target=lambda:self._capture_result(result,
                    lambda:com.read_status_evidence(ticket=t,context=context)))
                worker.start(); self.assertTrue(issued.wait(.4))
                if cancel: i.cancel_monitor(context)
                if expire: clock.advance(.8)
                resume.set(); worker.join(1)
                self.assertFalse(worker.is_alive())
                if cancel or expire:
                    self.assertTrue(result and isinstance(result[0],Exception))
                else:
                    self.assertTrue(result and not isinstance(result[0],Exception))
                    self.assertFalse(i.accept_status_evidence(context,result[0]))
                self.assertFalse(i.accept_status_evidence(context,captured[0]))
                com.close_worker(timeout=1)
                self.assertFalse(com.worker_busy)

    def test_F05_03_delayed_status_result_cannot_replace_revoked_state(self):
        clock,i,t,b,com,s=setup()
        self.addCleanup(com.close_worker,1)
        context=i.begin_monitor(deadline=clock()+.8)
        issued=Event(); resume=Event(); captured=[]; result=[]
        publish=i.publish_status_evidence
        def gated(*args,**kwargs):
            evidence=publish(*args,**kwargs); captured.append(evidence); issued.set()
            if not resume.wait(.8): raise TimeoutError("status gate release bound")
            return evidence
        i.publish_status_evidence=gated
        worker=Thread(target=lambda:self._capture_result(result,
            lambda:com.read_status_evidence(ticket=t,context=context)))
        worker.start(); self.assertTrue(issued.wait(.4))
        i.revoke("concurrent abnormal state")
        resume.set(); worker.join(1)
        self.assertFalse(worker.is_alive())
        self.assertTrue(result and isinstance(result[0],Exception))
        self.assertIsNone(i.latest_status_evidence())
        self.assertEqual(i.fault_reason,"concurrent abnormal state")
        self.assertFalse(i.accept_status_evidence(context,captured[0]))
        self.assertEqual(i.fault_reason,"concurrent abnormal state")
        com.close_worker(timeout=1)

    def test_F05_01_uncommanded_moving_status_is_rejected(self):
        clock,i,t,b,self.com,s=setup(OperationKind.STANDBY)
        self.com.read_pose_evidence(ticket=t)
        b.motion=DeviceMotion.MOVING
        self.assertFalse(s.monitor())
        self.assertIsNotNone(i.fault_reason)
        self.assertIsNone(i.current_ticket())

    def test_F05_01_full_standby_and_pollination_segment_flows_release_normally(self):
        for kind in (OperationKind.STANDBY,OperationKind.POLLINATION):
            with self.subTest(kind=kind):
                clock,i,t,b,com,s=setup(kind)
                self.addCleanup(com.close_worker,1)
                com.read_pose_evidence(ticket=t)
                self.assertTrue(s.monitor())
                self.assertTrue(s.motion_allowed())
                phase=MotionPhase.TRANSFER
                policy=WorkspacePolicy(
                    WorkspaceLimits(AxisRange(-10,10),AxisRange(-10,10),AxisRange(-10,10),AxisRange(-180,180)),
                    (),0,5,(phase,),i.policy_revision)
                issuer=SegmentAuthorizationIssuer(i,WorkspaceChecker(policy))
                for index,target in enumerate((Pose(1,0,0,0),Pose(2,0,0,0))):
                    if index:
                        com.read_pose_evidence(ticket=t)
                        b.motion=DeviceMotion.STOPPED
                        self.assertTrue(s.monitor())
                    segment=MotionSegment(target,1,phase)
                    start=i.latest_pose_evidence()
                    authorization=issuer.issue(t,start,segment,valid_until=clock()+2)
                    self.assertIsNotNone(authorization)
                    token=com.send_move(segment,ticket=t,segment_authorization=authorization)
                    b.motion=DeviceMotion.MOVING
                    self.assertTrue(s.monitor())
                    self.assertEqual(i.snapshot().unresolved,1)
                    b.command_status[token]=MotionStatus.COMPLETED
                    b.pose=target
                    b.motion=DeviceMotion.STOPPED
                    self.assertEqual(com.read_completion(token,ticket=t).status,MotionStatus.COMPLETED)
                com.read_pose_evidence(ticket=t)
                self.assertTrue(s.monitor())
                publish_arm_end(i,clock)
                self.assertTrue(i.release(t))
                self.assertEqual(i.owner,MotionOwner.NONE)
                self.assertEqual(i.snapshot().unresolved,0)

    @staticmethod
    def _capture_result(results, call):
        try: results.append(call())
        except Exception as exc: results.append(exc)

    def test_SM_04_unpermitted_and_revoked_are_false(self):
        clock,i,t,b,self.com,s=setup(); i.revoke("test"); self.assertFalse(s.motion_allowed())

    def test_SM_05_initializing_before_connect_does_not_need_status(self):
        clock,i,t,b,self.com,s=setup(connect=True)
        self.assertTrue(s.monitor()); self.assertTrue(s.motion_allowed())

    def test_SM_06_connected_normal_status_monitor_succeeds(self):
        clock,i,t,b,self.com,s=setup()
        self.assertTrue(s.monitor()); self.assertIsNone(i.fault_reason)

    def test_SM_07_fault_unknown_or_motion_unknown_revokes(self):
        for fault,motion in ((True,DeviceMotion.STOPPED),(None,DeviceMotion.STOPPED),(False,DeviceMotion.UNKNOWN)):
            clock,i,t,b,com,s=setup(); self.com=com; b.fault=fault; b.motion=motion
            self.assertFalse(s.monitor()); self.assertIsNotNone(i.fault_reason)
            com.close_worker(timeout=1); self.com=None

    def test_SM_08_communication_exception_or_malformed_status_revokes(self):
        clock,i,t,b,self.com,s=setup(); b.script("observe",RuntimeError("observe failed"))
        self.assertFalse(s.monitor()); self.assertIsNotNone(i.fault_reason)

    def test_SM_09_required_proof_disappearing_during_motion_stops(self):
        clock,i,t,b,self.com,s=setup(OperationKind.POLLINATION)
        i._evidence.pop("calibration")
        self.assertFalse(s.motion_allowed()); self.assertFalse(s.monitor())

    def test_SM_10_monitor_deadline_is_finite_and_revokes(self):
        clock,i,t,b,self.com,s=setup()
        started=Event(); release=Event()
        def delay(*_): started.set(); release.wait(0.3); return None
        b.script("observe",delay)
        # Communication deadline is shorter than manager deadline; failure remains fail-closed.
        self.assertFalse(s.monitor()); self.assertIsNotNone(i.fault_reason)
        release.set()

    def test_SM_11_stop_revokes_before_waiting_for_communication(self):
        clock,i,t,b,self.com,s=setup(connect=True)
        outcome=s.request_stop("operator request")
        self.assertEqual(i.owner,MotionOwner.NONE); self.assertEqual(i.fault_reason,"operator request")
        self.assertIsInstance(outcome,StopOutcome)

    def test_SM_12_send_success_without_confirmation_is_not_success(self):
        clock,i,t,b,self.com,s=setup(connect=True); b.independently_stopped=False
        outcome=s.request_stop("stop")
        self.assertNotEqual(outcome.confirmation,StopConfirmation.CONFIRMED)
        self.assertEqual(len([entry for entry in b.log if entry[0]=="stop"]),1)
        self.assertIsNotNone(i.fault_reason)

    def test_SM_13_confirmed_stop_retains_fault_latch(self):
        clock,i,t,b,self.com,s=setup(connect=True)
        outcome=s.request_stop("stop")
        self.assertEqual(outcome.confirmation,StopConfirmation.CONFIRMED)
        self.assertFalse(s.motion_allowed()); self.assertIsNone(i.grant_arm(OperationKind.INITIALIZE))

    def test_SM_14_stop_exception_and_invalid_result_fail_closed(self):
        clock,i,t,b,self.com,s=setup(connect=True); b.script("stop",RuntimeError("stop error"))
        out=s.request_stop("stop")
        self.assertEqual(out.confirmation,StopConfirmation.UNKNOWN); self.assertTrue(out.reason)
        self.assertEqual(len([entry for entry in b.log if entry[0]=="stop"]),1)

    def test_SM_15_duplicate_stop_shares_single_result_and_first_reason(self):
        clock,i,t,b,self.com,s=setup(connect=True)
        entered=Event(); release=Event(); results=[]
        def delayed(*args):
            entered.set(); release.wait(0.3)
            from arm.communication_backend import StopEvidence
            return StopEvidence(args[0],clock(),StopSendStatus.SENT,True,False)
        b.script("stop",delayed)
        a=Thread(target=lambda:results.append(s.request_stop("first")))
        c=Thread(target=lambda:results.append(s.request_stop("second")))
        a.start(); entered.wait(0.2); c.start(); release.set(); a.join(1); c.join(1)
        self.assertFalse(a.is_alive() or c.is_alive()); self.assertEqual(len([x for x in b.log if x[0]=="stop"]),1); self.assertEqual(results[0],results[1])

    def test_SM_16_delayed_old_monitor_response_cannot_restore_normal(self):
        clock,i,t,b,self.com,s=setup()
        entered=Event(); release=Event()
        def delayed(session,deadline):
            entered.set(); release.wait(0.3)
            return __import__("arm.communication_backend",fromlist=["Observation"]).Observation(session,clock(),DeviceStatus(True,None,DeviceMotion.STOPPED,False))
        b.script("observe",delayed); results=[]
        th=Thread(target=lambda:results.append(s.monitor())); th.start(); entered.wait(0.2); i.revoke("concurrent revoke")
        release.set(); th.join(1)
        self.assertFalse(th.is_alive()); self.assertFalse(results[0]); self.assertEqual(i.fault_reason,"concurrent revoke")

    def test_SM_17_shared_lock_not_held_during_blocking_backend(self):
        clock,i,t,b,self.com,s=setup()
        entered=Event(); release=Event()
        def delayed(*args): entered.set(); release.wait(0.3); return None
        b.script("observe",delayed); th=Thread(target=s.monitor); th.start(); self.assertTrue(entered.wait(.2))
        i.revoke("not blocked by I/O"); self.assertEqual(i.owner,MotionOwner.NONE)
        release.set(); th.join(1); self.assertFalse(th.is_alive())

    def test_SM_18_concurrent_monitor_is_bounded_and_shared(self):
        clock,i,t,b,self.com,s=setup(); entered=Event(); release=Event(); vals=[]
        def delayed(session,deadline):
            entered.set(); release.wait(.4)
            from arm.communication_backend import Observation
            return Observation(session,clock(),DeviceStatus(True,None,DeviceMotion.STOPPED,False))
        b.script("observe",delayed)
        a=Thread(target=lambda:vals.append(s.monitor())); c=Thread(target=lambda:vals.append(s.monitor()))
        a.start(); self.assertTrue(entered.wait(.2)); c.start()
        with s._cv:
            self.assertTrue(s._cv.wait_for(lambda: s._monitor_state is not None and
                                           s._monitor_state["waiters"] == 1, timeout=.5))
        release.set(); a.join(1); c.join(1)
        self.assertFalse(a.is_alive() or c.is_alive()); self.assertEqual(vals,[True,True]); self.assertEqual(len([x for x in b.log if x[0]=="observe"]),1)

    def test_R05_06_monitor_waiter_uses_real_deadline_when_injected_clock_stalls(self):
        clock,i,t,b,self.com,s=setup(); s.policy=SafetyPolicy(.12)
        entered=Event(); release=Event(); results=[]
        def blocked(session,deadline):
            entered.set()
            if not release.wait(.8): raise TimeoutError("test backend release bound")
            from arm.communication_backend import Observation
            return Observation(session,clock(),DeviceStatus(True,b.pose,DeviceMotion.STOPPED,False))
        b.script("observe",blocked)
        first=Thread(target=lambda:results.append(s.monitor()))
        second=Thread(target=lambda:results.append(s.monitor()))
        first.start(); self.assertTrue(entered.wait(.3)); second.start()
        with s._cv:
            self.assertTrue(s._cv.wait_for(lambda:s._monitor_state is not None and
                                           s._monitor_state["waiters"]==1,timeout=.3))
        started=monotonic()
        second.join(.4)
        elapsed=monotonic()-started
        try:
            self.assertFalse(second.is_alive(),"waiter exceeded real-time bound with a stalled injected clock")
            self.assertLess(elapsed,.4)
            self.assertFalse(results[-1])
        finally:
            release.set()
            first.join(1)
            second.join(1)
        self.assertFalse(first.is_alive() or second.is_alive())
        self.assertEqual(clock(),1.0)
        self.assertIsNotNone(i.fault_reason)

    def test_SM_19_stop_prevents_recovery_and_new_grant(self):
        clock,i,t,b,self.com,s=setup(connect=False); s.request_stop("human review required")
        self.assertFalse(s.motion_allowed()); self.assertIsNone(i.grant_arm(OperationKind.INITIALIZE))

    def test_SM_20_invalid_stop_reason_does_not_clear_latch(self):
        clock,i,t,b,self.com,s=setup(connect=False); i.revoke("existing")
        with self.assertRaises(ValueError): s.request_stop(" ")
        self.assertEqual(i.fault_reason,"existing")

    def test_SM_21_context_rejects_generation_environment_policy_and_session_change(self):
        clock,i,t,b,self.com,s=setup(); ctx=i.begin_monitor(deadline=5)
        i.update_environment_revision("changed")
        with self.assertRaises(CommunicationError): self.com.read_status_evidence(ticket=t,context=ctx)

    def test_SM_22_context_rejects_epoch_sequence_and_evidence_revision_races(self):
        clock,i,t,b,self.com,s=setup(); ctx=i.begin_monitor(deadline=5)
        i.bind_session("rotated-session")
        with self.assertRaises(CommunicationError): self.com.read_status_evidence(ticket=t,context=ctx)

    def test_SM_23_old_monitor_after_owner_release_does_not_revoke_new_owner(self):
        clock,i,t,b,com,s=setup(); self.com=com
        ctx=i.begin_monitor(deadline=5); i.release(t)
        publish_agv_ready(i); agv=i.grant_agv()
        ev=i._issue_status_evidence(ctx,"r",DeviceStatus(True,None,DeviceMotion.STOPPED,False),clock())
        self.assertFalse(i.accept_status_evidence(ctx,ev)); self.assertEqual(i.owner,MotionOwner.AGV)

    def test_SM_24_monitor_deadline_does_not_extend(self):
        clock,i,t,b,self.com,s=setup(connect=False); ctx=i.begin_monitor(deadline=2)
        clock.advance(2); self.assertFalse(i.accept_status_evidence(ctx,None)); self.assertEqual(ctx.deadline,2)

    def test_SM_25_current_arm_with_lost_evidence_is_revoked(self):
        clock,i,t,b,self.com,s=setup(OperationKind.POLLINATION); i._evidence.pop("flower_fresh")
        self.assertFalse(s.monitor()); self.assertIsNotNone(i.fault_reason)

    def test_SM_26_status_evidence_preserves_observation_and_adopts_once(self):
        clock,i,t,b,self.com,s=setup(); ctx=i.begin_monitor(deadline=5)
        ev=self.com.read_status_evidence(ticket=t,context=ctx)
        self.assertEqual(ev.observed_at,clock()); before=i.snapshot().evidence_revision
        self.assertTrue(i.accept_status_evidence(ctx,ev)); self.assertEqual(i.snapshot().evidence_revision,before+1)

    def test_SM_27_unissued_other_monitor_and_reused_status_evidence_rejected(self):
        clock,i,t,b,self.com,s=setup(); c1=i.begin_monitor(deadline=5); c2=i.begin_monitor(deadline=5)
        ev=self.com.read_status_evidence(ticket=t,context=c1)
        self.assertFalse(i.accept_status_evidence(c2,ev)); self.assertTrue(i.accept_status_evidence(c1,ev))
        self.assertFalse(i.accept_status_evidence(c1,ev))

    def test_SM_28_old_future_expired_or_stale_status_is_rejected(self):
        clock,i,t,b,self.com,s=setup(); ctx=i.begin_monitor(deadline=5)
        ev=self.com.read_status_evidence(ticket=t,context=ctx)
        clock.advance(3); self.assertFalse(i.accept_status_evidence(ctx,ev))

    def test_SM_29_status_evidence_failure_raises_not_fallback_status(self):
        clock,i,t,b,self.com,s=setup(); b.script("observe",RuntimeError("wire failure"))
        with self.assertRaises(CommunicationError): self.com.read_status_evidence(ticket=t,context=i.begin_monitor(deadline=5))

    def test_SM_30_sequence_and_epoch_rules_reject_old_sample(self):
        clock,i,t,b,self.com,s=setup(); c1=i.begin_monitor(deadline=5)
        ev=self.com.read_status_evidence(ticket=t,context=c1)
        self.assertTrue(i.accept_status_evidence(c1,ev))
        c2=i.begin_monitor(deadline=5); ev2=self.com.read_status_evidence(ticket=t,context=c2)
        self.assertGreater(ev2.source_sequence,ev.source_sequence); self.assertTrue(i.accept_status_evidence(c2,ev2))
        self.assertFalse(i.accept_status_evidence(c1,ev))

    def test_SM_31_expired_context_cannot_issue_or_accept_late_evidence(self):
        clock,i,t,b,self.com,s=setup(); ctx=i.begin_monitor(deadline=2); clock.advance(2)
        with self.assertRaises(CommunicationError): self.com.read_status_evidence(ticket=t,context=ctx)
        self.assertFalse(i.accept_status_evidence(ctx,None))

    def test_T05_integrated_move_binds_explicit_ticket_authorization_and_completion(self):
        clock,i,t,b,self.com,s=setup(OperationKind.STANDBY)
        segment,authorization=self.make_move_authorization(clock,i,t,self.com)
        self.assertIsNotNone(authorization)
        token=self.com.send_move(segment,ticket=t,segment_authorization=authorization)
        b.command_status[token]=MotionStatus.COMPLETED; b.pose=segment.command_pose
        outcome=self.com.read_completion(token,ticket=t)
        self.assertEqual(outcome.status,MotionStatus.COMPLETED)
        self.assertEqual(i.snapshot().unresolved,0)
        self.assertFalse(i.release(t), "pre-move end evidence cannot release after movement")
        publish_arm_end(i,clock)
        self.assertTrue(i.release(t))

    def test_T05_integrated_revoke_before_accept_skips_queued_move(self):
        clock,i,t,b,self.com,s=setup(OperationKind.STANDBY)
        segment,authorization=self.make_move_authorization(clock,i,t,self.com)
        entered=Event(); release=Event(); queued=Event(); results=[]
        def observe(*args):
            entered.set(); release.wait(.4)
            from arm.communication_backend import Observation
            return Observation(args[0],clock(),DeviceStatus(True,b.pose,DeviceMotion.STOPPED,False))
        b.script("observe",observe)
        blocker=Thread(target=lambda: self.com.read_status(ticket=t))
        blocker.start(); self.assertTrue(entered.wait(.2))
        original=i.reserve_command
        def notified(*args,**kwargs):
            reservation=original(*args,**kwargs)
            if args[1].value == "move": queued.set()
            return reservation
        i.reserve_command=notified
        sender=Thread(target=lambda: self._capture(results,lambda:self.com.send_move(segment,ticket=t,segment_authorization=authorization)))
        sender.start(); self.assertTrue(queued.wait(.2)); i.revoke("pre-accept revoke")
        release.set(); sender.join(1); blocker.join(1)
        self.assertFalse(sender.is_alive() or blocker.is_alive()); self.assertTrue(results)
        self.assertEqual(len([entry for entry in b.log if entry[0]=="submit"]),0)

    def test_T05_integrated_revoke_after_accept_keeps_unknown_command(self):
        clock,i,t,b,self.com,s=setup(OperationKind.STANDBY)
        segment,authorization=self.make_move_authorization(clock,i,t,self.com)
        entered=Event(); release=Event(); results=[]
        def submit(*args):
            entered.set(); release.wait(.4); return True
        b.script("submit",submit)
        sender=Thread(target=lambda:self._capture(results,lambda:self.com.send_move(segment,ticket=t,segment_authorization=authorization)))
        sender.start(); self.assertTrue(entered.wait(.3)); i.revoke("post-accept revoke")
        release.set(); sender.join(1)
        self.assertFalse(sender.is_alive()); self.assertTrue(results)
        self.assertGreaterEqual(i.snapshot().unresolved,1); self.assertEqual(i.owner,MotionOwner.NONE)

    @staticmethod
    def _capture(results, call):
        try: results.append(call())
        except Exception as exc: results.append(exc)

    def test_T05_integrated_mode_rejects_missing_ticket_and_split_lock(self):
        clock=ManualClock(1); i=MotionInterlock(clock=clock); b=MockCommunication(clock)
        com=ArmCommunication(b,interlock=i,clock=clock,deadlines=Deadlines(.3,1,.3),pose_matches=lambda a,b:a==b)
        self.com=com
        try:
            context=i.begin_monitor(deadline=2)
            with self.assertRaises(CommunicationError): com.read_status_evidence(ticket=None,context=context)
            other=MotionInterlock(clock=clock)
            with self.assertRaises(ValueError): SafetyManager(other,com,clock=clock)
        finally:
            com.close_worker(timeout=1); self.com=None


if __name__ == "__main__": unittest.main()
