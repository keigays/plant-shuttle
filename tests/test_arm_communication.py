"""T04 mock-only contract tests. No hardware imports or connections."""
import unittest
import subprocess
import sys
from threading import Event, Thread
from arm.arm_communication import ArmCommunication, Deadlines
from arm.communication_backend import CommunicationError, MockPermit, Evidence, Observation, StopEvidence
from arm.mock_communication import MockCommunication, ManualClock
from arm.models import (Pose, MotionSegment, MotionPhase, MotionStatus, DeviceStatus,
                        DeviceMotion, CommandToken, StopConfirmation, StopSendStatus)

TARGET = Pose(10, 20, 30, 0)
SEG = MotionSegment(TARGET, 1, MotionPhase.APPROACH)
M = MotionStatus
SC = StopConfirmation
SS = StopSendStatus

class CommunicationTests(unittest.TestCase):
    def make(self, *, grant=True, connect=True, predicate=None, deadlines=None):
        clock = ManualClock()
        backend = MockCommunication(clock)
        permit = MockPermit()
        if grant:
            permit.grant()
        comm = ArmCommunication(backend, permit=permit, clock=clock,
                                deadlines=deadlines or Deadlines(0.5, 2, 0.5),
                                pose_matches=predicate or (lambda a,b:a==b))
        self.addCleanup(comm.close_worker)
        if connect:
            self.assertTrue(comm.connect())
        return comm, backend, permit, clock

    def completed(self, comm, backend):
        token = comm.send_move(SEG)
        backend.command_status[token] = M.COMPLETED
        backend.pose = TARGET
        return token

    def operations(self, backend, name):
        return [entry for entry in backend.log if entry[0] == name]

    def background(self, fn):
        result = []
        def run():
            try:
                result.append(fn())
            except Exception as exc:
                result.append(exc)
        thread = Thread(target=run, daemon=True)
        thread.start()
        return thread, result

    def join(self, thread):
        thread.join(2)
        self.assertFalse(thread.is_alive())

    def test_ac01(self):
        with self.assertRaises(ValueError):
            ArmCommunication()
        c,b,p,k = self.make(connect=False)
        self.assertEqual(b.log,[])
        check = subprocess.run([sys.executable, '-c', 'import sys; import arm.arm_communication; assert not any(n.split(chr(46))[0] in ("pydobot", "serial") for n in sys.modules)'], capture_output=True, text=True, timeout=10)
        self.assertEqual(check.returncode, 0, check.stderr)

    def test_ac02(self):
        c,b,p,k = self.make(grant=False,connect=False)
        self.assertFalse(c.connect())
        self.assertFalse(self.operations(b,"connect"))
        self.assertFalse(c.last_error().acceptance_unknown)

    def test_ac03(self):
        c,b,p,k = self.make()
        self.assertEqual(len(self.operations(b,"connect")),1)
        self.assertIsNotNone(c._session)

    def test_ac04(self):
        for failure in (False, RuntimeError("failure"), lambda *args: True):
            c,b,p,k = self.make(connect=False)
            if callable(failure):
                def expired(*args):
                    k.advance(1)
                    return True
                b.script("connect",expired)
            else:
                b.script("connect",failure)
            self.assertFalse(c.connect())
            self.assertTrue(c.fault_latched)
            self.assertTrue(c.last_error().reason)
            self.assertEqual(len(self.operations(b,"connect")),1)

    def test_ac05(self):
        c,b,p,k=self.make()
        self.assertEqual(c.read_pose(), b.pose)
        self.assertEqual(c.read_status(),DeviceStatus(True,b.pose,DeviceMotion.STOPPED,False))

    def test_ac06(self):
        for response in (None, "bad", RuntimeError("lost")):
            c,b,p,k=self.make()
            b.script("observe",response)
            status=c.read_status()
            self.assertIsNone(status.pose)
            self.assertIs(status.motion,DeviceMotion.UNKNOWN)
            self.assertTrue(c.fault_latched)

    def test_ac07(self):
        c,b,p,k=self.make()
        t=c.send_move(SEG)
        self.assertIsInstance(t,CommandToken)
        self.assertIs(c.read_completion(t).status,M.PENDING)

    def test_ac08(self):
        c,b,p,k=self.make()
        c.send_move(SEG)
        with self.assertRaises(CommunicationError):
            c.send_move(SEG)
        self.assertEqual(len(self.operations(b,"submit")),1)

    def test_ac09(self):
        c,b,p,k=self.make()
        t=c.send_mock_setting()
        with self.assertRaises(CommunicationError):
            c.send_move(SEG)
        self.assertIs(c.read_completion(t).status,M.PENDING)

    def test_ac10(self):
        for response,expected in ((False,False),(None,True)):
            c,b,p,k=self.make()
            b.script("submit",response)
            with self.assertRaises(CommunicationError) as caught:
                c.send_move(SEG)
            self.assertEqual(caught.exception.acceptance_unknown,expected)
            self.assertEqual(len(self.operations(b,"submit")),1)

    def test_ac11(self):
        c,b,p,k=self.make()
        t=c.send_move(SEG)
        self.assertIs(c.read_completion(t).status,M.PENDING)
        b.command_status[t]=M.COMPLETED
        b.pose=TARGET
        self.assertIs(c.read_completion(t).status,M.COMPLETED)

    def test_ac12(self):
        c,b,p,k=self.make()
        t=c.send_move(SEG)
        b.command_status[t]=M.COMPLETED
        self.assertIs(c.read_completion(t).status,M.PENDING)

    def test_ac13(self):
        c,b,p,k=self.make()
        t=c.send_move(SEG)
        k.advance(3)
        self.assertIs(c.read_completion(t).status,M.UNKNOWN)
        c,b,p,k=self.make()
        t=c.send_move(SEG)
        self.assertIs(c.read_completion(CommandToken("old",t.command_id)).status,M.UNKNOWN)

    def test_ac14(self):
        for state in (M.FAILED,M.UNKNOWN):
            c,b,p,k=self.make()
            t=c.send_move(SEG)
            b.command_status[t]=state
            result=c.read_completion(t)
            self.assertIs(result.status,state)
            self.assertTrue(result.reason)

    def test_ac15(self):
        c,b,p,k=self.make()
        result=c.request_stop()
        self.assertIs(result.send_status,SS.SENT)
        self.assertIs(result.confirmation,SC.UNKNOWN)

    def test_ac16(self):
        c,b,p,k=self.make()
        b.script("stop",lambda s,d: StopEvidence(s,k(),SS.FAILED,False,False))
        self.assertIs(c.request_stop().send_status,SS.FAILED)
        self.assertTrue(c.both_blocked)

    def test_ac17(self):
        c,b,p,k=self.make()
        b.independently_stopped=True
        self.assertIs(c.request_stop().confirmation,SC.CONFIRMED)
        self.assertTrue(c.fault_latched)

    def test_ac18(self):
        c,b,p,k=self.make()
        b.independently_stopped=True
        b.unresolved=True
        self.assertIs(c.request_stop().confirmation,SC.UNKNOWN)
        self.assertTrue(c.both_blocked)

    def test_ac19(self):
        c,b,p,k=self.make()
        with self.assertRaises(CommunicationError):
            c.disconnect()
        b.independently_stopped=True
        self.assertIs(c.request_stop().confirmation,SC.CONFIRMED)
        c.disconnect()
        self.assertFalse(b.connected)

    def test_ac20(self):
        c,b,p,k=self.make()
        entered,release=Event(),Event()
        def late(*args):
            entered.set()
            if not release.wait(2):
                raise RuntimeError("test timeout")
            return True
        b.script("submit",late)
        thread,result=self.background(lambda:c.send_move(SEG))
        try:
            self.assertTrue(entered.wait(1))
            self.join(thread)
            self.assertIsInstance(result[0],CommunicationError)
            error=c.last_error()
            self.assertIsNotNone(error)
            release.set()
            with c._cv:
                self.assertTrue(c._cv.wait_for(lambda:c._active is None,timeout=1))
            self.assertTrue(c.fault_latched)
            self.assertTrue(c.both_blocked)
            self.assertEqual(c.last_error().reason,error.reason)
            self.assertIsNotNone(c._command)
            self.assertEqual(len(self.operations(b,"submit")),1)
        finally:
            release.set()

    def test_ac21(self):
        c,b,p,k=self.make()
        p.revoke()
        with self.assertRaises(CommunicationError):
            c.send_move(SEG)
        self.assertFalse(self.operations(b,"submit"))

    def test_ac22(self):
        # The backend entrance is after logical acceptance, before simulated write.
        c,b,p,k=self.make()
        def revoke_before_write(*args):
            p.revoke()
            return True
        b.script("submit",revoke_before_write)
        with self.assertRaises(CommunicationError) as caught:
            c.send_move(SEG)
        self.assertTrue(caught.exception.acceptance_unknown)
        c.request_stop()
        self.assertEqual([x[0] for x in b.log if x[0] in ("submit","stop")],["submit","stop"])

    def test_ac23(self):
        c,b,p,k=self.make()
        entered,release=Event(),Event()
        def blocked(*args):
            entered.set()
            if not release.wait(2):
                raise RuntimeError("test timeout")
            return True
        b.script("submit",blocked)
        thread,result=self.background(lambda:c.send_move(SEG))
        try:
            self.assertTrue(entered.wait(1))
            p.revoke()
        finally:
            release.set()
            self.join(thread)
        self.assertIsInstance(result[0],CommunicationError)
        c.request_stop()
        self.assertEqual(len({x[1] for x in b.log}),1)

    def test_ac24(self):
        c,b,p,k=self.make()
        c.request_stop()
        with self.assertRaises(CommunicationError):
            c.send_move(SEG)
        self.assertFalse(self.operations(b,"submit"))

    def test_ac25(self):
        c,b,p,k=self.make(deadlines=Deadlines(0.05,2,0.05))
        entered,release=Event(),Event()
        def delayed(*args):
            entered.set()
            if not release.wait(2):
                raise RuntimeError("test timeout")
            return True
        b.script("submit",delayed)
        thread,result=self.background(lambda:c.send_move(SEG))
        try:
            self.assertTrue(entered.wait(1))
            self.join(thread)
            self.assertIsInstance(result[0],CommunicationError)
            self.assertIs(c.request_stop().confirmation,SC.UNKNOWN)
            self.assertTrue(c.both_blocked)
        finally:
            release.set()
        c.close_worker()
        self.assertFalse(self.operations(b,"stop"))
        self.assertEqual(len({x[1] for x in b.log}),1)

    def test_ac26(self):
        c,b,p,k=self.make()
        entered,release=Event(),Event()
        def wait_observe(s,d):
            entered.set()
            if not release.wait(2):
                raise RuntimeError("test timeout")
            return Observation(s,k(),DeviceStatus(True,b.pose,DeviceMotion.STOPPED,False))
        b.script("observe",wait_observe)
        t1,r1=self.background(c.read_pose)
        t2=None
        try:
            self.assertTrue(entered.wait(1))
            old=p.generation
            t2,r2=self.background(lambda:c.send_move(SEG))
            with c._cv:
                self.assertTrue(c._cv.wait_for(lambda:any(r.kind=="submit" for r in c._queue),timeout=1))
                p.grant()
                self.assertFalse(p.valid(old))
        finally:
            release.set()
            self.join(t1)
            if t2 is not None:
                self.join(t2)
        self.assertIsInstance(r2[0],CommunicationError)
        self.assertFalse(self.operations(b,"submit"))

    def test_ac27(self):
        c,b,p,k=self.make()
        entered,release=Event(),Event()
        def stop(s,d):
            entered.set()
            if not release.wait(2):
                raise RuntimeError("test timeout")
            return StopEvidence(s,k(),SS.SENT,True,False)
        b.script("stop",stop)
        t1,r1=self.background(c.request_stop)
        try:
            self.assertTrue(entered.wait(1))
            t2,r2=self.background(c.request_stop)
        finally:
            release.set()
            self.join(t1)
        self.join(t2)
        self.assertEqual(r1,r2)
        self.assertEqual(len(self.operations(b,"stop")),1)

    def test_ac28(self):
        c,b,p,k=self.make()
        entered,release=Event(),Event()
        def stop(s,d):
            entered.set()
            if not release.wait(2):
                raise RuntimeError("test timeout")
            return StopEvidence(s,k(),SS.SENT,False,False)
        b.script("stop",stop)
        thread,result=self.background(c.request_stop)
        try:
            self.assertTrue(entered.wait(1))
            with self.assertRaises(CommunicationError):
                c.send_move(SEG)
        finally:
            release.set()
            self.join(thread)
        self.assertFalse(self.operations(b,"submit"))

    def test_ac29(self):
        c,b,p,k=self.make()
        t=self.completed(c,b)
        b.script("completion",lambda token,d:(p.revoke(),Evidence(token,k(),M.COMPLETED))[1])
        self.assertIs(c.read_completion(t).status,M.UNKNOWN)
        self.assertTrue(c.fault_latched)

    def test_ac30(self):
        c,b,p,k=self.make()
        c.request_stop()
        self.assertFalse(c.connect())
        self.assertEqual(len(self.operations(b,"connect")),1)

    def test_ac31(self):
        c,b,p,k=self.make(connect=False)
        self.assertIsNone(c.last_error())
        b.script("connect",False)
        self.assertFalse(c.connect())
        error=c.last_error()
        reason=error.reason
        error.reason="modified"
        self.assertEqual(c.last_error().reason,reason)
        self.assertFalse(c.connect())
        self.assertEqual(c.last_error().reason,reason)
        self.assertEqual(len(self.operations(b,"connect")),1)
        c.request_stop()
        before=len(b.log)
        c.last_error()
        self.assertEqual(len(b.log),before)

    def test_ac32(self):
        c,b,p,k=self.make(grant=False,connect=False)
        self.assertFalse(c.connect())
        self.assertFalse(c.last_error().acceptance_unknown)
        c,b,p,k=self.make(connect=False)
        b.script("connect",None)
        self.assertFalse(c.connect())
        self.assertTrue(c.last_error().acceptance_unknown)

    def test_ac33(self):
        for mode in ("other","session","old","future","deadline"):
            c,b,p,k=self.make()
            t=self.completed(c,b)
            k.advance(0.1)
            token=CommandToken(t.session_id,t.command_id+1) if mode=="other" else CommandToken("other",t.command_id) if mode=="session" else t
            stamp={"old":0,"future":1,"deadline":2}.get(mode,k())
            b.script("completion",Evidence(token,stamp,M.COMPLETED))
            self.assertIs(c.read_completion(t).status,M.UNKNOWN)

    def test_ac34(self):
        for mode in ("old","session","missing"):
            c,b,p,k=self.make()
            t=self.completed(c,b)
            k.advance(0.1)
            b.script("observe",Observation("other" if mode=="session" else t.session_id,
                         0 if mode=="old" else k(),DeviceStatus(True,None if mode=="missing" else TARGET,DeviceMotion.STOPPED,False)))
            expected=M.PENDING if mode=="missing" else M.UNKNOWN
            self.assertIs(c.read_completion(t).status,expected)

    def test_ac35(self):
        def bad(*args):
            raise RuntimeError("predicate failure")
        for predicate,expected in ((lambda a,b:True,M.COMPLETED),(lambda a,b:False,M.PENDING),(lambda a,b:1,M.UNKNOWN),(bad,M.UNKNOWN)):
            c,b,p,k=self.make(predicate=predicate)
            t=self.completed(c,b)
            self.assertIs(c.read_completion(t).status,expected)

    def test_ac36(self):
        called=[]
        c,b,p,k=self.make(predicate=lambda a,b:called.append(1))
        t=c.send_mock_setting()
        self.assertIs(c.read_completion(t).status,M.PENDING)
        b.command_status[t]=M.COMPLETED
        self.assertIs(c.read_completion(t).status,M.COMPLETED)
        self.assertEqual(called,[])
        c.send_move(SEG)

    def test_ac37(self):
        for fault,expected in ((True,M.FAILED),(None,M.UNKNOWN)):
            c,b,p,k=self.make()
            t=self.completed(c,b)
            b.fault=fault
            self.assertIs(c.read_completion(t).status,expected)
            self.assertTrue(c.both_blocked)
        c,b,p,k=self.make()
        t=self.completed(c,b)
        k.advance(2)
        self.assertIs(c.read_completion(t).status,M.UNKNOWN)
        c,b,p,k=self.make()
        t=self.completed(c,b)
        p.revoke()
        self.assertIs(c.read_completion(t).status,M.UNKNOWN)

    def test_ac38(self):
        c,b,p,k=self.make()
        c.pose_matches=lambda a,b:(p.revoke(),True)[1]
        t=self.completed(c,b)
        self.assertIs(c.read_completion(t).status,M.UNKNOWN)
        self.assertTrue(c.both_blocked)

if __name__ == "__main__":
    unittest.main()
