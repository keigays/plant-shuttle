"""T09 offline tests: only memory transport, deterministic clock, no real ports."""
import unittest
from struct import pack
from threading import Event, Thread
from unittest.mock import patch

from arm.arm_communication import ArmCommunication, Deadlines
from arm.communication_backend import CommunicationError
from arm.dobot_frame import Frame, ResponseParser, decode_index
from arm.mock_communication import ManualClock
from arm.models import (CommandToken, MotionPhase, MotionSegment, MotionStatus,
                        Pose, StopConfirmation, StopSendStatus)
from arm.offline_adapter import (Chunk, ExchangePlan, MemoryTransport, OfflineAdapter,
                                 StaticSample)
from arm.safety_manager import SafetyManager, SafetyPolicy
from arm.workspace import (AxisRange, WorkspaceLimits, WorkspacePolicy,
                           WorkspaceChecker, SegmentAuthorizationIssuer)
from system.motion_interlock import (CommandKind, MotionInterlock, MotionOwner,
                                    OperationKind, TimedEvidence)


# Test-side expected bytes. Do not construct them using the production encoder.
# 200..205 are synthetic test IDs, NOT physical device command mappings.
IDENTITY, MOVE, SETTING, STATUS, SETTING_PROOF, STOP = 200, 201, 202, 203, 204, 205
INDEX = 246
ID = b"V2-test"
TARGET = Pose(1, 2, 3, 0)
ORIGIN = Pose(0, 0, 0, 0)
SEGMENT = MotionSegment(TARGET, 1, MotionPhase.TRANSFER)


def wire(command, control, params=b""):
    payload = bytes([command, control]) + params
    checksum = (256 - sum(payload) % 256) % 256
    return bytes([170, 170, len(payload)]) + payload + bytes([checksum])


def index_bytes(value):
    return pack("<Q", value)


def status_bytes(pose=ORIGIN, motion=0, fault=0):
    return pack("<BBdddd", motion, fault, pose.x, pose.y, pose.z, pose.r)


def plan(command, control=0, params=b"", response=b"", *, chunks=None, **kwargs):
    if chunks is None:
        chunks = (Chunk(wire(command, control, response), True),)
    return ExchangePlan(wire(command, control, params), chunks, **kwargs)


def index_plan(index, **kwargs):
    return plan(INDEX, response=index_bytes(index), **kwargs)


def status_plan(pose=ORIGIN, *, motion=0, fault=0, **kwargs):
    return plan(STATUS, response=status_bytes(pose, motion, fault), **kwargs)


def movement_plan(index, **kwargs):
    return plan(MOVE, 3, pack("<5d", 1, 2, 3, 0, 1), index_bytes(index), **kwargs)


def setting_plan(index, **kwargs):
    return plan(SETTING, 3, response=index_bytes(index), **kwargs)


def setting_proof_plan(index, proven, *, reply_index=None):
    return plan(SETTING_PROOF, params=index_bytes(index),
                response=index_bytes(index if reply_index is None else reply_index)
                + bytes([proven]))


def writes(transport, command):
    return [e for e in transport.log if e[0] == "write" and e[2][3] == command]


class OfflineAdapterTests(unittest.TestCase):
    def setUp(self):
        self._session_number = 0

    def direct(self):
        self._session_number += 1
        session = "offline-session-" + str(self._session_number)
        clock = ManualClock(1)
        transport = MemoryTransport(clock)
        adapter = OfflineAdapter(transport, expected_identity=ID, pose_matches=lambda a,b:a==b)
        transport.script(plan(IDENTITY, response=ID))
        self.assertTrue(adapter.connect(session, 10))
        return clock, transport, adapter, CommandToken(session, 0)

    def worker(self, *, connect=True, identity=ID):
        clock = ManualClock(1)
        transport = MemoryTransport(clock)
        matcher = lambda a,b:a==b
        adapter = OfflineAdapter(transport, expected_identity=ID, pose_matches=matcher)
        interlock = MotionInterlock(clock=clock, status_ttl=3)
        kind = OperationKind.INITIALIZE
        for name in set(interlock.COMMON + interlock.PURPOSE[kind]
                        + ("position_reference", "route_approved")):
            interlock.update_evidence(name, TimedEvidence(
                True, 0, 100, interlock.environment_revision, "test"))
        comm = ArmCommunication(adapter, interlock=interlock, clock=clock,
                                deadlines=Deadlines(.5, 2, .5), pose_matches=matcher)
        self.addCleanup(comm.close_worker, timeout=3)
        ticket = None
        if connect:
            ticket = interlock.grant_arm(kind)
            self.assertIsNotNone(ticket)
            transport.script(plan(IDENTITY, response=identity))
            self.assertEqual(comm.connect(ticket=ticket), identity == ID)
        return clock, transport, adapter, interlock, comm, ticket

    def authorize(self, clock, transport, interlock, comm, ticket):
        limits = WorkspaceLimits(AxisRange(-10,10), AxisRange(-10,10),
                                 AxisRange(-10,10), AxisRange(-180,180))
        issuer = SegmentAuthorizationIssuer(interlock, WorkspaceChecker(
            WorkspacePolicy(limits, (), 0, 5, tuple(MotionPhase),
                            interlock.policy_revision)))
        transport.script(status_plan())
        start = comm.read_pose_evidence(ticket=ticket)
        auth = issuer.issue(ticket, start, SEGMENT, valid_until=clock()+1)
        self.assertIsNotNone(auth)
        return auth

    def background(self, function):
        result = []
        def run():
            try:
                result.append(function())
            except Exception as exc:
                result.append(exc)
        thread = Thread(target=run, daemon=True)
        thread.start()
        return thread, result

    def blocked(self, interlock, comm):
        self.assertTrue(comm.both_blocked)
        self.assertIsNotNone(interlock.fault_reason)
        self.assertIs(interlock.owner, MotionOwner.NONE)
        self.assertIsNone(interlock.grant_arm(OperationKind.INITIALIZE))
        self.assertIsNone(interlock.grant_agv())

    def test_OA01_connect_only_after_permission_and_matching_identity(self):
        with self.assertRaises(TypeError):
            OfflineAdapter(object(), expected_identity=ID, pose_matches=lambda a,b:True)
        clock, transport, adapter, i, c, _ = self.worker(connect=False)
        self.assertEqual(transport.log, [])
        self.assertFalse(c.connect())
        self.assertEqual(transport.log, [])
        t = i.grant_arm(OperationKind.INITIALIZE)
        transport.script(plan(IDENTITY, response=ID))
        self.assertTrue(c.connect(ticket=t))
        self.assertEqual([e[0] for e in transport.log].count("open"), 1)
        self.assertEqual([e[2][3] for e in transport.log if e[0]=="write"], [IDENTITY])
        _, bad, _, bad_i, bad_c, _ = self.worker(identity=b"V1-test")
        self.blocked(bad_i, bad_c)
        self.assertEqual([e[2][3] for e in bad.log if e[0]=="write"], [IDENTITY])

    def test_OA02_all_split_boundaries_and_extra_response_rejected(self):
        response = wire(MOVE, 3, index_bytes(8))
        for split in range(1, len(response)):
            with self.subTest(split=split):
                parser = ResponseParser(MOVE, 3, 8)
                self.assertIsNone(parser.feed(response[:split], final=False))
                self.assertEqual(parser.feed(response[split:], final=True), index_bytes(8))
                with self.assertRaises(ValueError):
                    parser.feed(response, final=True)
                clock, tr, a, token = self.direct()
                tr.script(index_plan(7), movement_plan(8, chunks=(
                    Chunk(response[:split], False), Chunk(response[split:], True))))
                self.assertTrue(a.submit(token, SEGMENT, 10))
                self.assertTrue(a.unresolved)
                self.assertEqual(len(writes(tr, MOVE)), 1)
        for chunks in ((Chunk(response+response, True),),
                       (Chunk(response, True), Chunk(response, True)),
                       (Chunk(response, False), Chunk(response, True))):
            with self.subTest(extra=chunks):
                clock, tr, a, token = self.direct()
                tr.script(index_plan(7), movement_plan(8, chunks=chunks))
                with self.assertRaises(CommunicationError):
                    a.submit(token, SEGMENT, 10)
                self.assertTrue(a.blocked and a.unresolved)
                before = list(tr.log)
                with self.assertRaises(CommunicationError):
                    a.submit(CommandToken(token.session_id,1), SEGMENT, 10)
                self.assertEqual(tr.log, before)

    def test_OA03_corruption_and_checksum_boundaries(self):
        self.assertEqual(Frame(0,0).encode(), bytes.fromhex("aaaa02000000"))
        self.assertEqual(Frame(1,0).encode(), bytes.fromhex("aaaa020100ff"))
        self.assertEqual(Frame(246,0).encode(), bytes.fromhex("aaaa02f6000a"))
        for command, raw_hex in ((0,"aaaa02000000"),(1,"aaaa020100ff")):
            with self.subTest(checksum_boundary=command):
                self.assertEqual(ResponseParser(command,0,0).feed(
                    bytes.fromhex(raw_hex),final=True),b"")
        raw = wire(MOVE,3,index_bytes(8))
        corrupt = (b"\x00"+raw[1:], raw[:2]+b"\x09"+raw[3:],
                   wire(MOVE+1,3,index_bytes(8)), wire(MOVE,1,index_bytes(8)),
                   wire(MOVE,3,index_bytes(8)[:-1]), raw[:-1]+bytes([raw[-1]^1]),
                   raw[:-1])
        for bad in corrupt:
            with self.subTest(bad=bad):
                _, tr, a, token = self.direct()
                tr.script(index_plan(7), movement_plan(8, chunks=(Chunk(bad,True),)))
                with self.assertRaises(CommunicationError) as err:
                    a.submit(token, SEGMENT, 10)
                self.assertTrue(err.exception.acceptance_unknown)
                self.assertTrue(a.blocked and a.unresolved)
                before = list(tr.log)
                with self.assertRaises(CommunicationError):
                    a.completion(token,10)
                self.assertEqual(tr.log,before)

    def test_OA04_uint64_and_old_session_or_exchange(self):
        for baseline in ((1<<32)-2, (1<<32)-1, 1<<32, (1<<64)-2):
            with self.subTest(index=baseline):
                self.assertEqual(decode_index(index_bytes(baseline+1)),baseline+1)
                _, tr, a, token = self.direct()
                tr.script(index_plan(baseline), movement_plan(baseline+1),
                          index_plan(baseline+1), status_plan(TARGET))
                self.assertTrue(a.submit(token,SEGMENT,10))
                result = a.completion(token,10)
                self.assertEqual(result.token,token)
                self.assertIs(result.status,MotionStatus.COMPLETED)
                self.assertFalse(a.unresolved)
        for override in ({"session":"old-session"},{"exchange":2}):
            with self.subTest(correlation=override):
                _, tr, a, token = self.direct()
                tr.script(index_plan(7),movement_plan(8),
                          index_plan(8,chunks=(Chunk(wire(INDEX,0,index_bytes(8)),True,**override),)))
                self.assertTrue(a.submit(token,SEGMENT,10))
                with self.assertRaises(CommunicationError):
                    a.completion(token,10)
                self.assertTrue(a.blocked and a.unresolved)

    def test_OA05_revocation_before_acceptance_no_movement_write(self):
        clock,tr,a,i,c,t = self.worker()
        auth = self.authorize(clock,tr,i,c,t)
        tr.script(plan(STOP,1))
        original = i.accept_command
        def revoke_before(reservation):
            if reservation.operation is CommandKind.MOVE:
                i.revoke("test before acceptance")
            return original(reservation)
        with patch.object(i,"accept_command",side_effect=revoke_before):
            with self.assertRaises(CommunicationError) as err:
                c.send_move(SEGMENT,ticket=t,segment_authorization=auth)
        self.assertFalse(err.exception.acceptance_unknown)
        self.assertIs(c.request_stop().confirmation,StopConfirmation.UNKNOWN)
        self.assertEqual(writes(tr,MOVE),[])
        self.assertEqual(writes(tr,INDEX),[])
        self.assertEqual(i.snapshot().unresolved,0)
        self.blocked(i,c)

    def test_OA05_revocation_after_acceptance_retains_unresolved(self):
        clock,tr,a,i,c,t = self.worker()
        auth = self.authorize(clock,tr,i,c,t)
        entered,resume = Event(),Event()
        tr.script(index_plan(7),movement_plan(8,gate=(entered,resume)),plan(STOP,1))
        thread,result = self.background(lambda:c.send_move(
            SEGMENT,ticket=t,segment_authorization=auth))
        try:
            self.assertTrue(entered.wait(.4))
            self.assertEqual(i.snapshot().accepted,1)
            i.revoke("test after acceptance")
        finally:
            resume.set()
            thread.join(2)
        self.assertFalse(thread.is_alive())
        self.assertEqual(len(result),1)
        self.assertIsInstance(result[0],CommunicationError)
        self.assertTrue(result[0].acceptance_unknown)
        stop = c.request_stop()
        self.assertIs(stop.confirmation,StopConfirmation.UNKNOWN)
        self.assertEqual(len(writes(tr,MOVE)),1)
        self.assertEqual(len(writes(tr,STOP)),1)
        self.assertGreater(i.snapshot().unresolved+i.snapshot().accepted,0)
        self.blocked(i,c)
        with self.assertRaises(CommunicationError):
            c.send_move(SEGMENT,ticket=t,segment_authorization=auth)
        self.assertEqual(len(writes(tr,MOVE)),1)

    def test_OA05_revocation_during_index_query_blocks_next_write(self):
        clock,tr,a,i,c,t = self.worker()
        auth = self.authorize(clock,tr,i,c,t)
        entered,resume = Event(),Event()
        tr.script(index_plan(7,gate=(entered,resume)),plan(STOP,1))
        thread,result = self.background(lambda:c.send_move(
            SEGMENT,ticket=t,segment_authorization=auth))
        try:
            self.assertTrue(entered.wait(.4))
            self.assertEqual(i.snapshot().accepted,1)
            i.revoke("test revoke between exchanges")
        finally:
            resume.set()
            thread.join(2)
        self.assertFalse(thread.is_alive())
        self.assertEqual(len(result),1)
        self.assertIsInstance(result[0],CommunicationError)
        self.assertIs(c.request_stop().confirmation,StopConfirmation.UNKNOWN)
        self.assertEqual(len(writes(tr,INDEX)),1)
        self.assertEqual(writes(tr,MOVE),[])
        self.assertEqual(len(writes(tr,STOP)),1)
        self.blocked(i,c)

    def test_OA05_partial_write_and_missing_response(self):
        for kwargs in ({"written":2},{"chunks":()}):
            with self.subTest(failure=kwargs):
                clock,tr,a,i,c,t = self.worker()
                auth = self.authorize(clock,tr,i,c,t)
                tr.script(index_plan(7),movement_plan(8,**kwargs))
                with self.assertRaises(CommunicationError) as err:
                    c.send_move(SEGMENT,ticket=t,segment_authorization=auth)
                self.assertTrue(err.exception.acceptance_unknown)
                self.assertIs(c.request_stop().confirmation,StopConfirmation.UNKNOWN)
                self.assertEqual(len(writes(tr,MOVE)),1)
                self.assertTrue(a.unresolved)
                self.assertGreater(i.snapshot().unresolved+i.snapshot().accepted,0)
                self.blocked(i,c)
                self.assertFalse(c.connect(ticket=t))
                self.assertEqual([e[0] for e in tr.log].count("open"),1)

    def test_OA06_absolute_deadline_and_decreasing_remaining_time(self):
        raw = wire(STATUS,0,status_bytes())
        for delays,ignore,success in (((.25,.25,.25),False,True),
                                      ((.25,.25,.5),False,False),
                                      ((.25,.25,.75),False,False),
                                      ((.25,.25,.75),True,False)):
            with self.subTest(delays=delays,violation=ignore):
                clock,tr,a,token = self.direct()
                end = clock()+1
                tr.script(status_plan(chunks=(
                    Chunk(raw[:3],False,delays[0]),
                    Chunk(raw[3:8],False,delays[1]),
                    Chunk(raw[8:],True,delays[2],ignore_deadline=ignore))))
                if success:
                    obs = a.observe(token.session_id,end)
                    self.assertEqual(obs.observed_at,1.75)
                else:
                    with self.assertRaises(CommunicationError):
                        a.observe(token.session_id,end)
                    self.assertTrue(a.blocked)
                reads = [e[2] for e in tr.log if e[0]=="read" and e[1]==2]
                self.assertEqual(reads,[1,.75,.5])
                if not ignore:
                    self.assertLessEqual(clock(),end)
                else:
                    self.assertGreater(clock(),end)

    def test_OA06_late_lower_write_quarantines_single_worker(self):
        clock,tr,a,i,c,t = self.worker()
        auth = self.authorize(clock,tr,i,c,t)
        entered,resume = Event(),Event()
        tr.script(index_plan(7),movement_plan(8,gate=(entered,resume),ignore_deadline=True))
        thread,result = self.background(lambda:c.send_move(
            SEGMENT,ticket=t,segment_authorization=auth,deadline=clock()+.4))
        try:
            self.assertTrue(entered.wait(.3))
            thread.join(1.5)
            self.assertFalse(thread.is_alive())
            self.assertEqual(len(result),1)
            self.assertIsInstance(result[0],CommunicationError)
            self.assertTrue(result[0].acceptance_unknown)
            self.assertTrue(c.quarantined)
            self.assertEqual(writes(tr,MOVE),[])
            self.blocked(i,c)
            self.assertFalse(c.connect(ticket=t))
            clock.advance(1)
        finally:
            resume.set()
            thread.join(2)
        self.assertTrue(c.wait_until_idle(2))
        self.assertIs(c.request_stop().confirmation,StopConfirmation.UNKNOWN)
        self.assertEqual(len(writes(tr,MOVE)),1)
        self.assertEqual(writes(tr,STOP),[])
        self.assertTrue(c.quarantined)
        self.assertFalse(c.connect(ticket=t))
        self.assertEqual([e[0] for e in tr.log].count("open"),1)

    def test_OA07_normal_pending_then_one_completed_through_worker(self):
        clock,tr,a,i,c,t = self.worker()
        auth = self.authorize(clock,tr,i,c,t)
        tr.script(index_plan(7),movement_plan(8))
        token = c.send_move(SEGMENT,ticket=t,segment_authorization=auth)
        self.assertEqual(i.snapshot().unresolved,1)
        tr.script(index_plan(7),status_plan(motion=1))
        self.assertIs(c.read_completion(token,ticket=t).status,MotionStatus.PENDING)
        tr.script(index_plan(8),status_plan(TARGET),status_plan(TARGET))
        self.assertIs(c.read_completion(token,ticket=t).status,MotionStatus.COMPLETED)
        self.assertTrue(c.wait_until_idle(1))
        self.assertEqual(i.snapshot().unresolved,0)
        self.assertFalse(a.unresolved)
        before = list(tr.log)
        self.assertIs(c.read_completion(token,ticket=t).status,MotionStatus.UNKNOWN)
        self.assertEqual(tr.log,before)

    def test_OA07_pending_until_deadline_is_unknown(self):
        clock,tr,a,i,c,t = self.worker()
        auth = self.authorize(clock,tr,i,c,t)
        tr.script(index_plan(7),movement_plan(8))
        token = c.send_move(SEGMENT,ticket=t,segment_authorization=auth)
        tr.script(index_plan(7),status_plan(motion=1))
        self.assertIs(c.read_completion(token,ticket=t).status,MotionStatus.PENDING)
        # The second completion exchange reaches the absolute command deadline.
        clock.advance(.25)
        tr.script(index_plan(7,chunks=(Chunk(wire(INDEX,0,index_bytes(7)),True,delay=.5),)))
        self.assertIs(c.read_completion(token,ticket=t).status,MotionStatus.UNKNOWN)
        self.assertIs(c.request_stop().confirmation,StopConfirmation.UNKNOWN)
        self.assertTrue(a.unresolved)
        self.assertGreater(i.snapshot().unresolved+i.snapshot().accepted,0)
        self.assertEqual(len(writes(tr,MOVE)),1)
        self.blocked(i,c)

    def test_OA07_later_worker_observation_must_agree_with_completion(self):
        for later in (status_plan(TARGET,motion=1),status_plan(ORIGIN),
                      status_plan(TARGET,motion=2)):
            with self.subTest(later=later):
                clock,tr,a,i,c,t = self.worker()
                auth=self.authorize(clock,tr,i,c,t)
                tr.script(index_plan(7),movement_plan(8))
                token=c.send_move(SEGMENT,ticket=t,segment_authorization=auth)
                tr.script(index_plan(8),status_plan(TARGET),later,plan(STOP,1))
                self.assertIs(c.read_completion(token,ticket=t).status,MotionStatus.UNKNOWN)
                self.assertIs(c.request_stop().confirmation,StopConfirmation.UNKNOWN)
                self.assertGreater(i.snapshot().unresolved+i.snapshot().accepted,0)
                self.assertEqual(len(writes(tr,MOVE)),1)
                self.blocked(i,c)

    def test_OA07_rollback_advance_pose_fault_and_stale_status(self):
        cases = (
            (index_plan(6),), (index_plan(9),),
            (index_plan(8),status_plan(ORIGIN)),
            (index_plan(8),status_plan(TARGET,fault=2)),
            (index_plan(8),status_plan(TARGET,fault=1)),
            (index_plan(8),status_plan(TARGET,motion=2)),
            (index_plan(8),status_plan(TARGET,motion=1)),
            (index_plan(8),status_plan(TARGET,chunks=(
                Chunk(wire(STATUS,0,status_bytes(TARGET)),True,observed_at=0),))))
        for plans in cases:
            with self.subTest(plans=plans):
                clock,tr,a,token = self.direct()
                tr.script(index_plan(7),movement_plan(8),*plans)
                self.assertTrue(a.submit(token,SEGMENT,10))
                with self.assertRaises(CommunicationError):
                    a.completion(token,10)
                self.assertTrue(a.blocked and a.unresolved)
                self.assertEqual(len(writes(tr,MOVE)),1)

    def test_OA08_setting_ack_and_specific_proof_through_worker(self):
        clock,tr,a,i,c,t = self.worker()
        tr.script(index_plan(7),setting_plan(8))
        token = c.send_mock_setting(ticket=t)
        with self.assertRaises(CommunicationError):
            c.send_move(SEGMENT,ticket=t)
        self.assertEqual(writes(tr,MOVE),[])
        tr.script(index_plan(8),status_plan(),setting_proof_plan(8,0),status_plan())
        self.assertIs(c.read_completion(token,ticket=t).status,MotionStatus.PENDING)
        self.assertEqual(writes(tr,MOVE),[])
        tr.script(index_plan(8),status_plan(),setting_proof_plan(8,1),status_plan())
        self.assertIs(c.read_completion(token,ticket=t).status,MotionStatus.COMPLETED)
        self.assertTrue(c.wait_until_idle(1))
        auth = self.authorize(clock,tr,i,c,t)
        tr.script(index_plan(8),movement_plan(9))
        c.send_move(SEGMENT,ticket=t,segment_authorization=auth)
        self.assertEqual(len(writes(tr,MOVE)),1)

    def test_OA08_other_setting_completion_is_not_own_proof(self):
        _,tr,a,token = self.direct()
        tr.script(index_plan(7),setting_plan(8),index_plan(8),
                  status_plan(),setting_proof_plan(8,1,reply_index=7))
        self.assertTrue(a.submit(token,None,10))
        with self.assertRaises(CommunicationError):
            a.completion(token,10)
        self.assertTrue(a.blocked and a.unresolved)
        with self.assertRaises(CommunicationError):
            a.submit(CommandToken(token.session_id,1),SEGMENT,10)
        self.assertEqual(writes(tr,MOVE),[])

    def test_OA09_stop_ack_without_fresh_independent_evidence(self):
        for mode in ("missing","old","old_session","wrong_exchange","queue_unknown"):
            with self.subTest(mode=mode):
                clock,tr,a,i,c,t = self.worker()
                auth = self.authorize(clock,tr,i,c,t)
                tr.script(index_plan(7),movement_plan(8))
                token = c.send_move(SEGMENT,ticket=t,segment_authorization=auth)
                # Identity=1, pose=2, index=3, movement=4, stop=5.
                sample = StaticSample(token.session_id,5,clock(),True,True)
                if mode=="missing":
                    sample=None
                elif mode=="old":
                    sample=StaticSample(token.session_id,5,0,True,True)
                elif mode=="old_session":
                    sample=StaticSample("old-session",5,clock(),True,True)
                elif mode=="wrong_exchange":
                    sample=StaticSample(token.session_id,4,clock(),True,True)
                else:
                    sample=StaticSample(token.session_id,5,clock(),True,False)
                tr.script(plan(STOP,1,static_sample=sample))
                stop=c.request_stop()
                self.assertIs(stop.send_status,StopSendStatus.SENT)
                self.assertIs(stop.confirmation,StopConfirmation.UNKNOWN)
                self.assertTrue(a.unresolved)
                self.blocked(i,c)
                before=list(tr.log)
                self.assertIs(c.read_completion(token,ticket=t).status,MotionStatus.UNKNOWN)
                with self.assertRaises(CommunicationError):
                    c.disconnect()
                self.assertEqual(tr.log,before)
                self.assertEqual(len(writes(tr,STOP)),1)
                self.assertFalse(i.standby_confirmed())

    def test_OA09_communication_loss_does_not_refresh_old_pose(self):
        clock,tr,a,token=self.direct()
        tr.script(status_plan(TARGET))
        obs=a.observe(token.session_id,10)
        clock.advance(1)
        tr.script(status_plan(TARGET,chunks=(Chunk(
            wire(STATUS,0,status_bytes(TARGET)),True,observed_at=obs.observed_at),)))
        with self.assertRaises(CommunicationError):
            a.observe(token.session_id,10)
        stop=a.stop(token.session_id,10)
        self.assertFalse(stop.independently_stopped)
        self.assertIs(stop.send_status,StopSendStatus.NOT_ATTEMPTED)
        self.assertEqual(obs.observed_at,1)
        self.assertEqual(writes(tr,STOP),[])

    def test_OA09_late_completion_response_after_stop_request_is_not_published(self):
        clock,tr,a,i,c,t = self.worker()
        auth=self.authorize(clock,tr,i,c,t)
        tr.script(index_plan(7),movement_plan(8))
        token=c.send_move(SEGMENT,ticket=t,segment_authorization=auth)
        entered,resume=Event(),Event()
        tr.script(index_plan(8,gate=(entered,resume)),plan(STOP,1))
        thread,result=self.background(lambda:c.read_completion(token,ticket=t))
        try:
            self.assertTrue(entered.wait(.4))
            i.revoke("stop during completion response")
        finally:
            resume.set()
            thread.join(2)
        self.assertFalse(thread.is_alive())
        self.assertEqual(len(result),1)
        self.assertIs(result[0].status,MotionStatus.UNKNOWN)
        self.assertIs(c.request_stop().confirmation,StopConfirmation.UNKNOWN)
        self.assertEqual(len(writes(tr,STOP)),1)
        self.assertEqual(len(writes(tr,MOVE)),1)
        self.assertGreater(i.snapshot().unresolved+i.snapshot().accepted,0)
        self.assertFalse(i.standby_confirmed())
        self.blocked(i,c)

    def test_OA10_pending_cannot_be_cleared_by_stop_sample(self):
        clock,tr,a,i,c,t = self.worker()
        auth=self.authorize(clock,tr,i,c,t)
        tr.script(index_plan(7),movement_plan(8))
        token=c.send_move(SEGMENT,ticket=t,segment_authorization=auth)
        self.assertEqual(i.snapshot().unresolved,1)
        tr.script(plan(STOP,1,static_sample=StaticSample(
            token.session_id,5,clock(),True,True)))
        safety=SafetyManager(i,c,clock=clock,policy=SafetyPolicy(.5))
        stop=safety.request_stop("offline stop with pending command")
        self.assertIs(stop.send_status,StopSendStatus.SENT)
        self.assertIs(stop.confirmation,StopConfirmation.UNKNOWN)
        self.assertTrue(a.unresolved)
        self.assertEqual(i.snapshot().unresolved,1)
        with self.assertRaises(CommunicationError):
            c.disconnect()
        self.assertEqual([e[0] for e in tr.log].count("close"),0)
        self.blocked(i,c)

    def test_OA10_positive_stop_without_pending_and_disconnects(self):
        clock,tr,a,i,c,t = self.worker()
        self.assertTrue(c.wait_until_idle(1))
        self.assertFalse(a.unresolved)
        self.assertEqual(i.snapshot().unresolved,0)
        with self.assertRaises(CommunicationError):
            c.disconnect()
        tr.script(plan(STOP,1,static_sample=StaticSample(
            i.session_id(),2,clock(),True,True)))
        safety=SafetyManager(i,c,clock=clock,policy=SafetyPolicy(.5))
        stop=safety.request_stop("offline stop without pending command")
        self.assertIs(stop.confirmation,StopConfirmation.CONFIRMED)
        self.assertFalse(a.unresolved)
        self.assertEqual(i.snapshot().unresolved,0)
        self.blocked(i,c)
        self.assertEqual(c.request_stop(),stop)
        self.assertEqual(len(writes(tr,STOP)),1)
        self.assertIsNone(c.disconnect())
        self.assertEqual([e[0] for e in tr.log].count("close"),1)
        self.assertFalse(c.connect(ticket=t))
        self.assertEqual([e[0] for e in tr.log].count("open"),1)
