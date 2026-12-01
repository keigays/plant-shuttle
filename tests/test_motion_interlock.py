import unittest
from threading import Barrier, Thread

from arm.models import MotionPhase, MotionSegment, Pose, PathDecision, PathStatus, CommandToken, DeviceStatus, DeviceMotion
from arm.workspace import WorkspaceChecker, WorkspacePolicy, WorkspaceLimits, AxisRange
from arm.arm_communication import ArmCommunication, Deadlines
from arm.mock_communication import ManualClock, MockCommunication
from arm.safety_manager import SafetyManager
from system.motion_interlock import (MotionInterlock, MotionOwner, OperationKind, CommandKind,
    TimedEvidence, PermitTicket, PoseEvidence, StatusEvidence)


class MutableClock:
    def __init__(self, value=1): self.value=value
    def __call__(self): return self.value


def setup_interlock(kind=OperationKind.STANDBY):
    clock=MutableClock(); i=MotionInterlock(clock=clock)
    for name in i.COMMON + i.PURPOSE[kind]:
        i.update_evidence(name,TimedEvidence(True,0,20,"virtual-0","source"))
    for name in i.ARM_END_REQUIRED:
        i.update_evidence(name,TimedEvidence(True,0,20,"virtual-0","arm-source"))
    return i,clock


def publish_agv_ready(interlock):
    # AGV start also depends on the common environment/approval proofs.
    for name in interlock.COMMON:
        if name == "agv_stopped":
            continue
        epoch=interlock._evidence_epochs.get(name,"shared-source")
        interlock.update_evidence(name,TimedEvidence(True,0,20,interlock.environment_revision,epoch))
    for name in interlock.AGV_REQUIRED:
        existing=interlock._evidence.get(name)
        epoch=("agv-session" if name.startswith("agv_") and interlock.owner is MotionOwner.NONE else
               (existing.source_epoch if existing is not None else
                ("arm-session" if name.startswith("arm_") else "agv-session")))
        if existing is None or (name.startswith("agv_") and interlock.owner is MotionOwner.NONE):
            interlock.set_evidence_epoch(name,epoch)
        interlock.update_evidence(name,TimedEvidence(True,0,20,interlock.environment_revision,epoch))


def start_agv(interlock, ticket):
    token=CommandToken("agv-session",1)
    reservation=interlock.reserve_agv_start(ticket,deadline=10,command_token=token)
    if reservation is None or not interlock.accept_agv_start(reservation):
        raise AssertionError("AGV start reservation was not accepted")
    env=f"{interlock.environment_revision}:{interlock.generation+1}"
    evidence={name:TimedEvidence(True,interlock.clock(),20,env,
                                 interlock._evidence_epochs.get(name,"agv-session"))
              for name in interlock.AGV_CONTINUATION_REQUIRED}
    return interlock.start_agv_motion(ticket,reservation,token,continuation_evidence=evidence),token


class InterlockTests(unittest.TestCase):
    def test_IL_01_initial_both_prohibited(self):
        i=MotionInterlock(clock=MutableClock()); snap=i.snapshot()
        self.assertEqual(snap.owner,MotionOwner.NONE); self.assertIsNone(snap.fault_reason)
        self.assertIsNone(i.grant_arm(OperationKind.STANDBY))

    def test_IL_02_arm_common_evidence_gate(self):
        i,_=setup_interlock(); t=i.grant_arm(OperationKind.STANDBY)
        self.assertIsNotNone(t); self.assertTrue(i.validate(t,CommandKind.READ_POSE))
        i2,_=setup_interlock(); i2._evidence.pop("agv_stopped")
        self.assertIsNone(i2.grant_arm(OperationKind.STANDBY))

    def test_IL_03_operation_purposes_have_distinct_required_evidence(self):
        for kind,missing in ((OperationKind.STANDBY,"position_reference"),(OperationKind.POLLINATION,"calibration")):
            i,_=setup_interlock(kind)
            if missing: i._evidence.pop(missing)
            self.assertIsNone(i.grant_arm(kind))
        i,_=setup_interlock(OperationKind.INITIALIZE); self.assertEqual(i.grant_arm(OperationKind.INITIALIZE).kind,OperationKind.INITIALIZE)

    def test_IL_04_agv_stopped_missing_expired_or_unknown_blocks_arm(self):
        for ev in (None,TimedEvidence(None,0,20,"virtual-0","e"),TimedEvidence(True,0,1,"virtual-0","e")):
            i,c=setup_interlock()
            if ev is None: i._evidence.pop("agv_stopped")
            else: i._evidence["agv_stopped"]=ev
            self.assertIsNone(i.grant_arm(OperationKind.STANDBY))

    def test_IL_05_agv_owner_rejects_arm(self):
        c=MutableClock(); i=MotionInterlock(clock=c); publish_agv_ready(i)
        self.assertIsNotNone(i.grant_agv()); self.assertIsNone(i.grant_arm(OperationKind.INITIALIZE))

    def test_IL_06_arm_owner_rejects_agv(self):
        i,_=setup_interlock(); i.grant_arm(OperationKind.STANDBY)
        publish_agv_ready(i)
        self.assertIsNone(i.grant_agv())

    def test_IL_07_concurrent_grants_have_one_owner(self):
        i,_=setup_interlock(OperationKind.POLLINATION); publish_agv_ready(i)
        b=Barrier(3); results=[]
        def a(): b.wait(timeout=1); results.append(i.grant_arm(OperationKind.POLLINATION))
        def g(): b.wait(timeout=1); results.append(i.grant_agv())
        ts=[Thread(target=a),Thread(target=g)]
        [t.start() for t in ts]; b.wait(timeout=1); [t.join(1) for t in ts]
        self.assertTrue(all(not t.is_alive() for t in ts)); self.assertEqual(sum(x is not None for x in results),1)

    def test_IL_08_agv_requires_fresh_ready_evidence(self):
        i,_=setup_interlock(); self.assertIsNone(i.grant_agv())
        publish_agv_ready(i); self.assertIsNotNone(i.grant_agv())

    def test_IL_09_normal_release_changes_generation_without_fault(self):
        i,_=setup_interlock(); t=i.grant_arm(OperationKind.STANDBY); g=i.generation
        i.update_evidence_batch({name:TimedEvidence(True,i.clock(),20,i.environment_revision,
                                 i._evidence_epochs[name]) for name in i.ARM_END_REQUIRED})
        self.assertTrue(i.release(t)); self.assertGreater(i.generation,g); self.assertIsNone(i.fault_reason)

    def test_IL_10_unresolved_blocks_release_and_agv(self):
        i,_=setup_interlock(OperationKind.INITIALIZE); t=i.grant_arm(OperationKind.INITIALIZE)
        r=i.reserve_command(t,CommandKind.SETTING,deadline=10); self.assertTrue(i.accept_command(r))
        tok=CommandToken("s",1); i.finish_command(r,resolution="UNRESOLVED",token=tok)
        self.assertFalse(i.release(t)); publish_agv_ready(i)
        self.assertIsNone(i.grant_agv())

    def test_IL_11_old_ticket_owner_and_environment_rejected(self):
        i,_=setup_interlock(); t=i.grant_arm(OperationKind.STANDBY)
        forged=PermitTicket(MotionOwner.ARM,t.generation,t.kind,t.environment_revision,"foreign",t.ticket_id)
        self.assertFalse(i.validate(forged,CommandKind.READ_STATUS)); i.revoke("test")
        self.assertFalse(i.validate(t,CommandKind.READ_STATUS))

    def test_IL_12_timed_evidence_strict_values_and_epoch(self):
        with self.assertRaises(TypeError): TimedEvidence(1,0,2,"e","s")
        with self.assertRaises(ValueError): TimedEvidence(True,2,2,"e","s")
        i,c=setup_interlock(); i._evidence["agv_stopped"]=TimedEvidence(True,2,20,"virtual-0","e")
        self.assertIsNone(i.grant_arm(OperationKind.STANDBY))

    def test_IL_13_agv_motion_invalidates_flower_and_standby_proofs(self):
        c=MutableClock(); i=MotionInterlock(clock=c); publish_agv_ready(i)
        ticket=i.grant_agv(); continued,_=start_agv(i,ticket)
        self.assertNotEqual(ticket,continued); self.assertEqual(i.environment_revision,continued.environment_revision)
        self.assertFalse(i.validate(ticket,CommandKind.MOVE)); self.assertEqual(i.owner,MotionOwner.AGV)

    def test_IL_14_revoke_before_accept_cancels_reservation(self):
        i,_=setup_interlock(); t=i.grant_arm(OperationKind.STANDBY); r=i.reserve_command(t,CommandKind.READ_POSE,deadline=10)
        i.revoke("before accept"); self.assertFalse(i.accept_command(r)); self.assertEqual(i.owner,MotionOwner.NONE)

    def test_IL_15_accept_then_revoke_preserves_unresolved_and_fault(self):
        i,_=setup_interlock(OperationKind.INITIALIZE); t=i.grant_arm(OperationKind.INITIALIZE); r=i.reserve_command(t,CommandKind.SETTING,deadline=10)
        self.assertTrue(i.accept_command(r)); i.finish_command(r,resolution="UNRESOLVED",token=CommandToken("s",1))
        i.revoke("after accept"); self.assertEqual(i.snapshot().unresolved,1); self.assertIsNotNone(i.fault_reason)

    def test_IL_16_communication_fault_reason_propagates(self):
        i,_=setup_interlock(); i.revoke("communication I/O failed")
        self.assertEqual(i.fault_reason,"communication I/O failed"); self.assertEqual(i.owner,MotionOwner.NONE)

    def test_IL_17_duplicate_revoke_keeps_first_reason_and_no_regrant(self):
        i,_=setup_interlock(); i.revoke("first"); i.revoke("second")
        self.assertEqual(i.fault_reason,"first"); self.assertIsNone(i.grant_arm(OperationKind.INITIALIZE))

    def test_IL_18_stop_resolution_never_clears_fault_or_grants_agv(self):
        i,_=setup_interlock(); i.revoke("fault")
        i.resolve_after_stop(confirmed=True,lower_layer_clear=True)
        publish_agv_ready(i)
        self.assertEqual(i.fault_reason,"fault"); self.assertIsNone(i.grant_agv())

    def test_IL_19_unresolved_deadline_blocks_following_grants(self):
        i,_=setup_interlock(OperationKind.INITIALIZE); t=i.grant_arm(OperationKind.INITIALIZE)
        r=i.reserve_command(t,CommandKind.SETTING,deadline=10); i.accept_command(r)
        i.finish_command(r,resolution="UNRESOLVED",token=CommandToken("s",10))
        self.assertFalse(i.release(t)); self.assertIsNone(i.grant_agv())

    def test_IL_20_reservation_is_not_transferred_to_new_generation(self):
        i,_=setup_interlock(); t=i.grant_arm(OperationKind.STANDBY); r=i.reserve_command(t,CommandKind.READ_POSE,deadline=10)
        i.revoke("race"); self.assertFalse(i.accept_command(r))

    def test_IL_21_unresolved_agv_command_blocks_arm(self):
        i,_=setup_interlock(); publish_agv_ready(i); t=i.grant_agv(); start_agv(i,t)
        self.assertIsNone(i.grant_arm(OperationKind.INITIALIZE))

    def test_IL_22_agv_fault_revokes_both_owners(self):
        i,_=setup_interlock(); i.report_agv_fault("agv alarm")
        self.assertEqual(i.owner,MotionOwner.NONE); self.assertEqual(i.fault_reason,"agv alarm")

    def test_IL_23_agv_start_and_continue_ticket_are_distinct(self):
        i=MotionInterlock(clock=MutableClock()); publish_agv_ready(i)
        old=i.grant_agv(); continued,_=start_agv(i,old)
        self.assertNotEqual(old.generation,continued.generation); self.assertTrue(i.validate_agv_continuation(continued))

    def _authorized(self, i, t, now):
        from system.motion_interlock import PoseEvidence
        i.bind_session("s"); p=PoseEvidence("p",Pose(0,0,0,0),"s",0,9,i.environment_revision,"epoch",0)
        i._register_pose_evidence(p)
        lim=WorkspaceLimits(AxisRange(-10,10),AxisRange(-10,10),AxisRange(-10,10),AxisRange(-180,180))
        policy=WorkspacePolicy(lim,(),0,5,(MotionPhase.TRANSFER,),i.policy_revision)
        checker=WorkspaceChecker(policy); i.register_workspace_policy(policy)
        seg=MotionSegment(Pose(1,0,0,0),1,MotionPhase.TRANSFER)
        auth=i._issue_segment_authorization(t,p,seg,checker,valid_until=8)
        return p,seg,auth

    def test_IL_24_authorization_one_time_and_cancel_invalidates(self):
        i,c=setup_interlock(); t=i.grant_arm(OperationKind.STANDBY); p,s,a=self._authorized(i,t,c)
        r=i.reserve_command(t,CommandKind.MOVE,deadline=7,segment=s,authorization=a)
        with self.assertRaises((PermissionError,RuntimeError)): i.reserve_command(t,CommandKind.MOVE,deadline=7,segment=s,authorization=a)
        self.assertTrue(i.accept_command(r)); self.assertFalse(i.cancel_reservation(r))

    def test_IL_25_authorization_binds_full_segment_and_start_evidence(self):
        i,c=setup_interlock(); t=i.grant_arm(OperationKind.STANDBY); p,s,a=self._authorized(i,t,c)
        changed=MotionSegment(Pose(1,0,0,0),2,MotionPhase.TRANSFER)
        with self.assertRaises(PermissionError): i.reserve_command(t,CommandKind.MOVE,deadline=7,segment=changed,authorization=a)

    def test_IL_26_authorization_deadline_boundaries_and_evidence_cap(self):
        i,c=setup_interlock(); t=i.grant_arm(OperationKind.STANDBY); p,s,a=self._authorized(i,t,c)
        self.assertLessEqual(a.valid_until,p.valid_until)
        c.value=a.valid_until
        with self.assertRaises(PermissionError): i.reserve_command(t,CommandKind.MOVE,deadline=9,segment=s,authorization=a)

    def test_IL_27_foreign_issuer_policy_and_environment_rejected(self):
        i,c=setup_interlock(); t=i.grant_arm(OperationKind.STANDBY); p,s,a=self._authorized(i,t,c)
        i.policy_revision="other"
        with self.assertRaises(PermissionError): i.reserve_command(t,CommandKind.MOVE,deadline=7,segment=s,authorization=a)

    def test_IL_28_old_authorization_cannot_be_replaced_by_new_generation(self):
        i,c=setup_interlock(); t=i.grant_arm(OperationKind.STANDBY); p,s,a=self._authorized(i,t,c)
        i.revoke("rotate")
        with self.assertRaises(PermissionError): i.reserve_command(t,CommandKind.MOVE,deadline=7,segment=s,authorization=a)

    def test_IL_29_release_cancels_unaccepted_and_accept_linearizes(self):
        i,_=setup_interlock(); t=i.grant_arm(OperationKind.STANDBY); r=i.reserve_command(t,CommandKind.READ_POSE,deadline=10)
        i.update_evidence_batch({name:TimedEvidence(True,i.clock(),20,i.environment_revision,
                                 i._evidence_epochs[name]) for name in i.ARM_END_REQUIRED})
        self.assertTrue(i.release(t)); self.assertFalse(i.accept_command(r))

    def test_IL_30_release_refused_until_command_resolved(self):
        i,_=setup_interlock(OperationKind.INITIALIZE); t=i.grant_arm(OperationKind.INITIALIZE); r=i.reserve_command(t,CommandKind.SETTING,deadline=10)
        self.assertTrue(i.accept_command(r)); i.finish_command(r,resolution="UNRESOLVED",token=CommandToken("s",4))
        self.assertFalse(i.release(t)); r2=i.reserve_command(t,CommandKind.COMPLETION,deadline=10,command_token=CommandToken("s",4))
        self.assertTrue(i.accept_command(r2)); i.finish_command(r2,resolution="RESOLVED",token=CommandToken("s",4))
        # End-of-operation proof must be observed after the final completion.
        i.update_evidence_batch({name:TimedEvidence(True,i.clock(),20,i.environment_revision,
                                 i._evidence_epochs.get(name, "test"))
                                 for name in i.ARM_END_REQUIRED})
        self.assertTrue(i.release(t))

    def test_IL_31_share_lock_identity_is_exposed(self):
        i,c=setup_interlock(OperationKind.INITIALIZE); t=i.grant_arm(OperationKind.INITIALIZE)
        com=ArmCommunication(MockCommunication(c),interlock=i,clock=c,
            deadlines=Deadlines(.25,.5,.25),pose_matches=lambda a,b:a==b)
        manager=SafetyManager(i,com,clock=c)
        self.addCleanup(com.close_worker,1.0)
        other,_=setup_interlock()
        self.assertIs(i.sync_lock,com.sync_lock)
        self.assertIs(i.sync_lock,manager._cv._lock)
        self.assertIsNot(i.sync_lock,other.sync_lock)

    def test_IL_32_ticket_and_authorization_arguments_are_not_optional(self):
        i,_=setup_interlock(); t=i.grant_arm(OperationKind.STANDBY)
        with self.assertRaises(PermissionError): i.reserve_command(t,CommandKind.MOVE,deadline=9)

    def test_IL_33_exception_after_accept_keeps_unresolved(self):
        i,_=setup_interlock(OperationKind.INITIALIZE); t=i.grant_arm(OperationKind.INITIALIZE); r=i.reserve_command(t,CommandKind.SETTING,deadline=9)
        i.accept_command(r); i.finish_command(r,resolution="UNRESOLVED",token=CommandToken("s",9))
        self.assertEqual(i.snapshot().unresolved,1); self.assertFalse(i.release(t))

    def test_IL_34_new_pose_observation_invalidates_old_authorization(self):
        i,c=setup_interlock(); t=i.grant_arm(OperationKind.STANDBY); p,s,a=self._authorized(i,t,c)
        newer=PoseEvidence("p2",p.pose,p.session_id,1,9,i.environment_revision,p.source_epoch,1)
        self.assertTrue(i._register_pose_evidence(newer))
        with self.assertRaises(PermissionError): i.reserve_command(t,CommandKind.MOVE,deadline=7,segment=s,authorization=a)

    def test_IL_35_command_kind_and_purpose_are_checked(self):
        i,_=setup_interlock(OperationKind.INITIALIZE); t=i.grant_arm(OperationKind.INITIALIZE)
        self.assertIsNotNone(i.reserve_command(t,CommandKind.READ_POSE,deadline=9))
        with self.assertRaises(PermissionError): i.reserve_command(t,CommandKind.MOVE,deadline=9,segment=MotionSegment(Pose(1,0,0,0),1,MotionPhase.TRANSFER))

    def test_IL_36_agv_environment_rotation_invalidates_old_ticket(self):
        i=MotionInterlock(clock=MutableClock()); publish_agv_ready(i)
        old=i.grant_agv(); new,_=start_agv(i,old)
        self.assertNotEqual(old.environment_revision,new.environment_revision); self.assertFalse(i.validate(old,CommandKind.READ_STATUS))

    def test_IL_37_old_ticket_rejection_does_not_revoke_current_owner(self):
        i,_=setup_interlock(); current=i.grant_arm(OperationKind.STANDBY)
        forged=PermitTicket(MotionOwner.ARM,current.generation,current.kind,current.environment_revision,"foreign","id")
        self.assertFalse(i.validate(forged,CommandKind.READ_STATUS)); self.assertTrue(i.validate(current,CommandKind.READ_STATUS))


if __name__ == "__main__": unittest.main()
