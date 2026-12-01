"""Regression reproductions for the independent T05 implementation review."""
import unittest
from threading import Event, Thread

from arm.arm_communication import ArmCommunication, Deadlines
from arm.mock_communication import ManualClock, MockCommunication
from arm.communication_backend import CommunicationError, Observation
from arm.models import (CommandToken, MotionPhase, MotionSegment, PathStatus,
                        Pose, Vector3, DeviceStatus, DeviceMotion)
from arm.workspace import (AxisRange, WorkspaceLimits, AABB, WorkspacePolicy,
                           WorkspaceChecker, SegmentAuthorizationIssuer)
from system.motion_interlock import (MotionInterlock, MotionOwner, OperationKind,
                                    CommandKind, TimedEvidence)


def ready_interlock(kind=OperationKind.STANDBY):
    clock = ManualClock(1.0)
    interlock = MotionInterlock(clock=clock)
    for name in interlock.COMMON + interlock.PURPOSE[kind]:
        interlock.update_evidence(name, TimedEvidence(True, 0, 20, "virtual-0", "test"))
    return clock, interlock


class ReviewRegressionTests(unittest.TestCase):
    def test_R05_01_stale_completion_ticket_does_not_revoke_current_owner(self):
        clock, interlock = ready_interlock(OperationKind.INITIALIZE)
        old = interlock.grant_arm(OperationKind.INITIALIZE)
        for name in interlock.ARM_END_REQUIRED:
            interlock.update_evidence(name, TimedEvidence(True, clock(), 20,
                interlock.environment_revision, "end-source"))
        self.assertTrue(interlock.release(old))
        current = interlock.grant_arm(OperationKind.INITIALIZE)
        backend = MockCommunication(clock)
        comm = ArmCommunication(backend, interlock=interlock, clock=clock,
            deadlines=Deadlines(.25, .5, .25), pose_matches=lambda a,b:a==b)
        self.addCleanup(comm.close_worker, 1.0)
        outcome = comm.read_completion(CommandToken("stale", 1), ticket=old)
        self.assertEqual(outcome.status.value, "unknown")
        self.assertEqual(interlock.current_ticket(), current)
        self.assertIsNone(interlock.fault_reason)
        self.assertNotIn("completion", [entry[0] for entry in backend.log])

    def test_R05_01_wrong_purpose_setting_keeps_current_owner_and_skips_backend(self):
        clock, interlock = ready_interlock(OperationKind.STANDBY)
        ticket = interlock.grant_arm(OperationKind.STANDBY)
        backend = MockCommunication(clock)
        comm = ArmCommunication(backend, interlock=interlock, clock=clock,
            deadlines=Deadlines(.25, .5, .25), pose_matches=lambda a,b:a==b)
        self.addCleanup(comm.close_worker, 1.0)
        with self.assertRaises(CommunicationError):
            comm.send_mock_setting(ticket=ticket)
        self.assertEqual(interlock.current_ticket(), ticket)
        self.assertIsNone(interlock.fault_reason)
        self.assertEqual(backend.log, [])

    def test_R05_02_pose_evidence_rejects_moving_and_unknown_fault(self):
        for motion, fault in ((DeviceMotion.MOVING, False), (DeviceMotion.STOPPED, True),
                              (DeviceMotion.STOPPED, None)):
            with self.subTest(motion=motion, fault=fault):
                clock, interlock = ready_interlock(OperationKind.INITIALIZE)
                ticket = interlock.grant_arm(OperationKind.INITIALIZE)
                backend = MockCommunication(clock)
                comm = ArmCommunication(backend, interlock=interlock, clock=clock,
                    deadlines=Deadlines(.25, .5, .25), pose_matches=lambda a,b:a==b)
                self.addCleanup(comm.close_worker, 1.0)
                self.assertTrue(comm.connect(ticket=ticket))
                backend.script("observe", lambda session, deadline:
                    Observation(session, clock(), DeviceStatus(True, backend.pose, motion, fault)))
                with self.assertRaises(CommunicationError):
                    comm.read_pose_evidence(ticket=ticket)
                self.assertIsNone(interlock.latest_pose_evidence())

    def test_R05_05_one_status_evidence_issue_per_context_via_worker(self):
        clock, interlock = ready_interlock(OperationKind.INITIALIZE)
        ticket = interlock.grant_arm(OperationKind.INITIALIZE)
        backend = MockCommunication(clock)
        comm = ArmCommunication(backend, interlock=interlock, clock=clock,
            deadlines=Deadlines(.25, .5, .25), pose_matches=lambda a,b:a==b)
        self.addCleanup(comm.close_worker, 1.0)
        self.assertTrue(comm.connect(ticket=ticket))
        context = interlock.begin_monitor(deadline=clock()+.4)
        first = comm.read_status_evidence(ticket=ticket, context=context)
        self.assertIsNotNone(first)
        with self.assertRaises(CommunicationError):
            comm.read_status_evidence(ticket=ticket, context=context)
        self.assertEqual([entry[0] for entry in backend.log].count("observe"), 1)
        self.assertEqual(interlock.current_ticket(), ticket)

    def test_R05_01_agv_ticket_cannot_drive_arm_status_transport(self):
        clock, interlock = ready_interlock()
        for name in interlock.AGV_REQUIRED:
            interlock.set_evidence_epoch(name, "agv")
            interlock.update_evidence(name, TimedEvidence(True, 0, 20, "virtual-0", "agv"))
        ticket = interlock.grant_agv()
        backend = MockCommunication(clock)
        comm = ArmCommunication(backend, interlock=interlock, clock=clock,
                                deadlines=Deadlines(.25, .5, .25),
                                pose_matches=lambda wanted, seen: wanted == seen)
        self.addCleanup(comm.close_worker, 1.0)
        status=comm.read_status(ticket=ticket)
        self.assertFalse(status.connected)
        self.assertFalse(comm.connect(ticket=ticket))
        with self.assertRaises(Exception): comm.read_pose(ticket=ticket)
        self.assertEqual(comm.read_completion(CommandToken("agv",1),ticket=ticket).status.value,"unknown")
        with self.assertRaises(Exception):
            comm.send_move(MotionSegment(Pose(1,0,0,0),1,MotionPhase.TRANSFER),ticket=ticket)
        with self.assertRaises(Exception): comm.send_mock_setting(ticket=ticket)
        self.assertEqual(backend.log, [], "AGV authorization must not reach ARM backend")
        self.assertEqual(interlock.owner, MotionOwner.AGV)

    def test_R05_04_stale_arm_ticket_is_rejected_without_invalidating_current_owner(self):
        clock,interlock=ready_interlock(OperationKind.INITIALIZE)
        for name in ("position_reference", "route_approved"):
            interlock.update_evidence(name, TimedEvidence(True, 0, 20, "virtual-0", "test"))
        old=interlock.grant_arm(OperationKind.INITIALIZE)
        backend=MockCommunication(clock)
        comm=ArmCommunication(backend,interlock=interlock,clock=clock,
            deadlines=Deadlines(.25,.5,.25),pose_matches=lambda a,b:a==b)
        self.addCleanup(comm.close_worker,1.0)
        self.assertTrue(comm.connect(ticket=old))
        session=interlock.session_id()
        for name in interlock.ARM_END_REQUIRED:
            interlock.set_evidence_epoch(name,session)
        interlock.update_evidence_batch({name:TimedEvidence(True,clock(),20,interlock.environment_revision,session)
                                         for name in interlock.ARM_END_REQUIRED})
        self.assertTrue(interlock.release(old))
        current=interlock.grant_arm(OperationKind.INITIALIZE)
        before=len(backend.log)
        result=comm.read_status(ticket=old)
        # Legacy read_status returns a transport snapshot on rejection; the
        # connected bit describes the already-open session, not command success.
        self.assertTrue(result.connected)
        self.assertEqual(len(backend.log),before)
        self.assertEqual(interlock.current_ticket(),current)
        self.assertIsNone(interlock.fault_reason)

    def test_R05_07_finish_rejects_reservation_not_accepted_for_token(self):
        clock, interlock = ready_interlock(OperationKind.INITIALIZE)
        ticket = interlock.grant_arm(OperationKind.INITIALIZE)
        reservation = interlock.reserve_command(ticket, CommandKind.SETTING, deadline=10)
        self.assertTrue(interlock.accept_command(reservation))
        token = CommandToken("session", 7)
        interlock.finish_command(reservation, resolution="UNRESOLVED", token=token)
        forged = interlock.reserve_command(ticket, CommandKind.READ_STATUS, deadline=10)
        with self.assertRaises((ValueError, RuntimeError, PermissionError)):
            interlock.finish_command(forged, resolution="RESOLVED", token=token)
        self.assertEqual(interlock.snapshot().unresolved, 1)
        self.assertFalse(interlock.release(ticket))

    def test_R05_07_release_requires_fresh_purpose_end_evidence(self):
        clock, interlock = ready_interlock()
        ticket = interlock.grant_arm(OperationKind.STANDBY)
        self.assertFalse(interlock.release(ticket))
        self.assertEqual(interlock.current_ticket(), ticket)

    def test_R05_03_agv_start_continuation_and_end_are_distinct_proofs(self):
        clock=ManualClock(1.0); interlock=MotionInterlock(clock=clock)
        interlock.bind_session("arm-epoch")
        for name in interlock.COMMON:
            interlock.update_evidence(name,TimedEvidence(True,0,30,"virtual-0","shared"))
        for name in interlock.AGV_REQUIRED:
            epoch="arm-epoch" if name.startswith("arm_") else "agv-epoch"
            interlock.set_evidence_epoch(name,epoch)
            interlock.update_evidence(name,TimedEvidence(True,0,30,"virtual-0",epoch))
        ticket=interlock.grant_agv(); self.assertIsNotNone(ticket)
        token=CommandToken("agv-epoch",1)
        reservation=interlock.reserve_agv_start(ticket,deadline=20,command_token=token)
        self.assertIsNotNone(reservation)
        self.assertIsNone(interlock.reserve_agv_start(ticket,deadline=20,
            command_token=CommandToken("agv-epoch",2)))
        self.assertTrue(interlock.accept_agv_start(reservation))
        self.assertIsNone(interlock.reserve_agv_start(ticket,deadline=20,
            command_token=CommandToken("agv-epoch",2)))
        env=f"{interlock.environment_revision}:{interlock.generation+1}"
        continuation={name:TimedEvidence(True,clock(),20,env,
            ("agv-epoch" if name.startswith("agv_") else "shared"))
            for name in interlock.AGV_CONTINUATION_REQUIRED}
        running=interlock.start_agv_motion(ticket,reservation,token,continuation_evidence=continuation)
        self.assertIsNotNone(running); self.assertNotEqual(running.generation,ticket.generation)
        self.assertTrue(interlock.resolve_after_stop(confirmed=True,lower_layer_clear=True))
        self.assertEqual(interlock.snapshot().unresolved,1,
                         "ARM stop confirmation must not clear the AGV command ledger")
        self.assertFalse(interlock.finish_agv_motion(running,token),"start evidence alone is not end proof")
        end={name:TimedEvidence(True,clock(),20,env,
            ("arm-epoch" if name.startswith("arm_") else
             "agv-epoch" if name.startswith("agv_") else "shared"))
            for name in interlock.AGV_END_REQUIRED}
        wrong_session=dict(end)
        wrong_session["arm_stopped"]=TimedEvidence(True,clock(),20,env,"foreign-arm-session")
        interlock.set_evidence_epoch("arm_stopped","foreign-arm-session")
        interlock.update_evidence_batch(wrong_session)
        self.assertFalse(interlock.finish_agv_motion(running,token),
                         "AGV completion must reject ARM end proof from another session")
        interlock.set_evidence_epoch("arm_stopped","arm-epoch")
        interlock.update_evidence_batch(end)
        self.assertTrue(interlock.finish_agv_motion(running,token))
        self.assertTrue(interlock.release(running))

    def test_R05_03_agv_start_after_reservation_deadline_is_rejected(self):
        clock=ManualClock(1.0); interlock=MotionInterlock(clock=clock)
        for name in interlock.COMMON:
            interlock.update_evidence(name,TimedEvidence(True,0,20,"virtual-0","shared"))
        for name in interlock.AGV_REQUIRED:
            epoch="arm-epoch" if name.startswith("arm_") else "agv-epoch"
            interlock.set_evidence_epoch(name,epoch)
            interlock.update_evidence(name,TimedEvidence(True,0,20,"virtual-0",epoch))
        ticket=interlock.grant_agv(); self.assertIsNotNone(ticket)
        reservation=interlock.reserve_agv_start(ticket,deadline=2,
            command_token=CommandToken("agv-epoch",9))
        clock.advance(1)
        self.assertFalse(interlock.accept_agv_start(reservation))
        self.assertEqual(interlock.current_ticket(),ticket)
        self.assertEqual(interlock.snapshot().accepted,0)

    def test_R05_04_current_owner_proof_loss_revokes_both_permissions(self):
        clock,interlock=ready_interlock(OperationKind.STANDBY)
        ticket=interlock.grant_arm(OperationKind.STANDBY)
        self.assertIsNotNone(ticket)
        interlock.update_evidence("route_approved",TimedEvidence(False,clock(),20,
            interlock.environment_revision,"test"))
        self.assertIsNone(interlock.current_ticket())
        self.assertEqual(interlock.owner,MotionOwner.NONE)
        self.assertIsNotNone(interlock.fault_reason)

    def test_R05_04_expired_current_proof_at_acceptance_revokes_owner(self):
        clock,interlock=ready_interlock(OperationKind.STANDBY)
        ticket=interlock.grant_arm(OperationKind.STANDBY)
        reservation=interlock.reserve_command(ticket,CommandKind.READ_POSE,deadline=10)
        clock.advance(20)
        self.assertFalse(interlock.accept_command(reservation))
        self.assertIsNone(interlock.current_ticket())
        self.assertEqual(interlock.owner,MotionOwner.NONE)
        self.assertIsNotNone(interlock.fault_reason)

    def test_R05_08_reservation_deadline_is_capped_by_shortest_required_proof(self):
        clock=ManualClock(1.0); interlock=MotionInterlock(clock=clock)
        for name in interlock.COMMON:
            interlock.update_evidence(name,TimedEvidence(True,0,8 if name=="start_approval" else 20,
                "virtual-0","shared"))
        for name in interlock.PURPOSE[OperationKind.INITIALIZE]:
            interlock.update_evidence(name,TimedEvidence(True,0,20,"virtual-0","purpose"))
        ticket=interlock.grant_arm(OperationKind.INITIALIZE)
        backend=MockCommunication(clock)
        comm=ArmCommunication(backend,interlock=interlock,clock=clock,
            deadlines=Deadlines(10,15,5),pose_matches=lambda a,b:a==b)
        self.addCleanup(comm.close_worker,1.0)
        captured=[]; reserve=interlock.reserve_command
        def inspect(*args,**kwargs):
            result=reserve(*args,**kwargs); captured.append(result); return result
        interlock.reserve_command=inspect
        self.assertTrue(comm.connect(ticket=ticket))
        self.assertTrue(captured)
        self.assertLessEqual(captured[0].deadline,8)
        connect_call=next(entry for entry in backend.log if entry[0]=="connect")
        self.assertEqual(connect_call[2][1], captured[0].deadline)

    def test_R05_02_worker_rechecks_authorization_after_new_pose_observation(self):
        clock,interlock=ready_interlock(OperationKind.INITIALIZE)
        for name in ("position_reference", "route_approved"):
            interlock.update_evidence(name, TimedEvidence(True, 0, 20, "virtual-0", "test"))
        ticket=interlock.grant_arm(OperationKind.INITIALIZE)
        backend=MockCommunication(clock)
        comm=ArmCommunication(backend,interlock=interlock,clock=clock,
            deadlines=Deadlines(.7,2,.4),pose_matches=lambda a,b:a==b)
        self.addCleanup(comm.close_worker,1.0)
        self.assertTrue(comm.connect(ticket=ticket))
        initial=comm.read_pose_evidence(ticket=ticket)
        limits=WorkspaceLimits(AxisRange(-10,10),AxisRange(-10,10),AxisRange(-10,10),AxisRange(-180,180))
        policy=WorkspacePolicy(limits,(),0,5,(MotionPhase.TRANSFER,),interlock.policy_revision)
        issuer=SegmentAuthorizationIssuer(interlock,WorkspaceChecker(policy))
        segment=MotionSegment(Pose(1,0,0,0),1,MotionPhase.TRANSFER)
        authorization=issuer.issue(ticket,initial,segment,valid_until=clock()+1)
        self.assertIsNotNone(authorization)

        entered=Event(); release=Event(); pose_reserved=Event(); move_reserved=Event()
        def block_first_observation(session,deadline):
            entered.set()
            if not release.wait(.8): raise TimeoutError("blocked observation release bound")
            from arm.communication_backend import Observation
            return Observation(session,clock(),DeviceStatus(True,backend.pose,DeviceMotion.STOPPED,False))
        backend.script("observe",block_first_observation)
        original=interlock.reserve_command
        def tracked(ticket_arg,operation,**kwargs):
            reservation=original(ticket_arg,operation,**kwargs)
            if operation is CommandKind.READ_POSE: pose_reserved.set()
            if operation is CommandKind.MOVE: move_reserved.set()
            return reservation
        interlock.reserve_command=tracked
        results=[]
        def capture(name,call):
            try: results.append((name,call()))
            except Exception as exc: results.append((name,exc))
        blocker=Thread(target=lambda:capture("blocker",lambda:comm.read_status(ticket=ticket)))
        pose_reader=Thread(target=lambda:capture("pose",lambda:comm.read_pose_evidence(ticket=ticket)))
        sender=Thread(target=lambda:capture("move",lambda:comm.send_move(segment,ticket=ticket,segment_authorization=authorization)))
        blocker.start(); self.assertTrue(entered.wait(.3)); pose_reader.start(); self.assertTrue(pose_reserved.wait(.3))
        sender.start(); self.assertTrue(move_reserved.wait(.3)); release.set()
        for thread in (blocker,pose_reader,sender): thread.join(1)
        self.assertFalse(any(thread.is_alive() for thread in (blocker,pose_reader,sender)))
        self.assertTrue(any(name=="pose" and type(v).__name__=="PoseEvidence" and
                            v.source_sequence>initial.source_sequence for name,v in results))
        self.assertTrue(any(name=="move" and isinstance(v,Exception) for name,v in results))
        self.assertEqual([entry[0] for entry in backend.log].count("submit"),0)

    def test_R05_02_same_revision_policy_replacement_is_rejected_before_submit(self):
        clock,interlock=ready_interlock(OperationKind.INITIALIZE)
        for name in ("position_reference", "route_approved"):
            interlock.update_evidence(name, TimedEvidence(True, 0, 20, "virtual-0", "test"))
        ticket=interlock.grant_arm(OperationKind.INITIALIZE)
        backend=MockCommunication(clock)
        comm=ArmCommunication(backend,interlock=interlock,clock=clock,
            deadlines=Deadlines(.7,2,.4),pose_matches=lambda a,b:a==b)
        self.addCleanup(comm.close_worker,1.0)
        self.assertTrue(comm.connect(ticket=ticket))
        start=comm.read_pose_evidence(ticket=ticket)
        limits=WorkspaceLimits(AxisRange(-10,10),AxisRange(-10,10),AxisRange(-10,10),AxisRange(-180,180))
        policy=WorkspacePolicy(limits,(),0,5,(MotionPhase.TRANSFER,),interlock.policy_revision)
        checker=WorkspaceChecker(policy)
        issuer=SegmentAuthorizationIssuer(interlock,checker)
        segment=MotionSegment(Pose(1,0,0,0),1,MotionPhase.TRANSFER)
        authorization=issuer.issue(ticket,start,segment,valid_until=clock()+1)
        self.assertIsNotNone(authorization)
        checker.policy=WorkspacePolicy(limits,(),0,4,(MotionPhase.TRANSFER,),interlock.policy_revision)
        with self.assertRaises(CommunicationError):
            comm.send_move(segment,ticket=ticket,segment_authorization=authorization)
        self.assertNotIn("submit",[entry[0] for entry in backend.log])
        self.assertEqual(interlock.current_ticket(),ticket)

    def test_R05_07_actual_worker_reservation_is_cancelled_by_linearized_release(self):
        clock,interlock=ready_interlock(OperationKind.INITIALIZE)
        ticket=interlock.grant_arm(OperationKind.INITIALIZE)
        interlock.update_evidence_batch({name:TimedEvidence(True,clock(),20,interlock.environment_revision,"arm-source")
                                         for name in interlock.ARM_END_REQUIRED})
        backend=MockCommunication(clock)
        comm=ArmCommunication(backend,interlock=interlock,clock=clock,
            deadlines=Deadlines(.5,1,.3),pose_matches=lambda a,b:a==b)
        self.addCleanup(comm.close_worker,1.0)
        reached=Event(); resume=Event(); original=interlock.accept_command
        def blocked_accept(reservation):
            reached.set()
            if not resume.wait(.8): raise TimeoutError("accept gate release bound")
            return original(reservation)
        interlock.accept_command=blocked_accept
        outcomes=[]
        caller=Thread(target=lambda:self._capture(outcomes,lambda:comm.read_pose(ticket=ticket)))
        caller.start(); self.assertTrue(reached.wait(.3))
        self.assertTrue(interlock.release(ticket))
        resume.set(); caller.join(1)
        self.assertFalse(caller.is_alive())
        self.assertTrue(any(isinstance(v,Exception) for v in outcomes))
        self.assertEqual(backend.log,[])
        self.assertIsNone(interlock.current_ticket())

    def test_R05_07_release_cannot_linearize_during_result_publication(self):
        clock,interlock=ready_interlock(OperationKind.INITIALIZE)
        ticket=interlock.grant_arm(OperationKind.INITIALIZE)
        backend=MockCommunication(clock)
        comm=ArmCommunication(backend,interlock=interlock,clock=clock,
            deadlines=Deadlines(.5,1,.3),pose_matches=lambda a,b:a==b)
        self.addCleanup(comm.close_worker,1.0)
        self.assertTrue(comm.connect(ticket=ticket))
        session=interlock.session_id()
        interlock.update_evidence_batch({name:TimedEvidence(True,clock(),20,
            interlock.environment_revision,session) for name in interlock.ARM_END_REQUIRED})
        ledger_finished=Event(); publish_future=Event(); release_during_publication=[]
        original=interlock.finish_command
        def blocked_finish(*args,**kwargs):
            result=original(*args,**kwargs)
            release_during_publication.append(interlock.release(ticket))
            ledger_finished.set()
            if not publish_future.wait(.8): raise TimeoutError("result publication gate release bound")
            return result
        interlock.finish_command=blocked_finish
        result=[]
        caller=Thread(target=lambda:self._capture(result,lambda:comm.read_pose(ticket=ticket)))
        caller.start(); self.assertTrue(ledger_finished.wait(.3))
        publish_future.set(); caller.join(1)
        self.assertFalse(caller.is_alive())
        self.assertTrue(result and type(result[0]).__name__=="Pose")
        self.assertEqual(release_during_publication,[False],"release must be refused while Future publication is pending")
        self.assertFalse(comm.release_blocked)
        self.assertTrue(interlock.release(ticket))

    @staticmethod
    def _capture(results, call):
        try: results.append(call())
        except Exception as exc: results.append(exc)

    def test_R05_09_workspace_checks_all_axis_overflow_even_after_x_miss(self):
        limits = WorkspaceLimits(AxisRange(-1e308, 1e308),
                                 AxisRange(-1.7e308, 1.7e308),
                                 AxisRange(-1e308, 1e308),
                                 AxisRange(-180, 180))
        obstacle = AABB(Vector3(-1, -1, -1), Vector3(1, 1, 1))
        policy = WorkspacePolicy(limits, (obstacle,), 0, 5,
                                 (MotionPhase.TRANSFER,), "review")
        path = __import__("arm.models", fromlist=["MotionPath"]).MotionPath((
            MotionSegment(Pose(100, 1.6e308, 0, 0), 1, MotionPhase.TRANSFER),))
        result = WorkspaceChecker(policy).check_path(path, Pose(100, -1.6e308, 0, 0))
        self.assertIs(result.status, PathStatus.UNKNOWN)


if __name__ == "__main__":
    unittest.main()
