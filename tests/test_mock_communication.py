"""MC-01 through MC-05: tests for the virtual backend only."""
import unittest
from threading import Event, Thread, get_ident
from arm.mock_communication import ManualClock, MockCommunication
from arm.communication_backend import Evidence, Observation, StopEvidence
from arm.models import CommandToken, MotionStatus, Pose, StopSendStatus

class MockTests(unittest.TestCase):
    def setUp(self):
        self.clock=ManualClock()
        self.backend=MockCommunication(self.clock)
        self.token=CommandToken("session",0)

    def test_mc01(self):
        b=self.backend
        self.assertTrue(b.connect("session",1))
        self.assertTrue(b.submit(self.token,None,1))
        self.assertIs(b.completion(self.token,1).status,MotionStatus.PENDING)
        b.command_status[self.token]=MotionStatus.COMPLETED
        self.assertIs(b.completion(self.token,1).status,MotionStatus.COMPLETED)
        self.assertEqual(b.observe("session",1).status.pose,Pose(0,0,0,0))
        b.pose=Pose(1,2,3,4)
        self.assertEqual(b.observe("session",1).status.pose,b.pose)

    def test_mc02(self):
        b=self.backend
        for response in (None,"corrupted"):
            b.script("connect",response)
            self.assertEqual(b.connect("session",1),response)
        b.script("connect",RuntimeError("injected"))
        with self.assertRaises(RuntimeError):
            b.connect("session",1)

    def test_mc03(self):
        b=self.backend
        entered,release=Event(),Event()
        result=[]
        def delayed(*args):
            entered.set()
            if not release.wait(1):
                return None
            return True
        b.script("submit",delayed)
        thread=Thread(target=lambda:result.append(b.submit(self.token,None,1)),daemon=True)
        thread.start()
        try:
            self.assertTrue(entered.wait(1))
            b.unresolved=True
            b.independently_stopped=False
        finally:
            release.set()
            thread.join(2)
        self.assertFalse(thread.is_alive())
        self.assertEqual(result,[True])
        stopped=b.stop("session",1)
        self.assertTrue(stopped.unresolved)
        self.assertFalse(stopped.independently_stopped)

    def test_mc04(self):
        b=self.backend
        b.connect("session",1)
        b.submit(self.token,None,1)
        b.stop("session",1)
        self.assertEqual([x[0] for x in b.log],["connect","submit","stop"])
        self.assertEqual({x[1] for x in b.log},{get_ident()})

    def test_mc05(self):
        b=self.backend
        b.connect("session",1)
        self.clock.advance(0.25)
        self.assertEqual(b.observe("session",1).observed_at,0.25)
        self.clock.advance(0.25)
        self.assertEqual(b.observe("session",1).observed_at,0.5)
        self.assertEqual([x[2][-1] for x in b.log],[1,1,1])
        with self.assertRaises(ValueError):
            self.clock.advance(-1)

    def test_mc06_disconnect_acknowledgement(self):
        b=self.backend
        self.assertTrue(b.connect("session",1))
        self.assertIs(b.disconnect(1),True)
        self.assertFalse(b.connected)
        for response in (None,False,"corrupted"):
            b.script("disconnect",response)
            self.assertIs(b.disconnect(1),response)

if __name__ == "__main__":
    unittest.main()
