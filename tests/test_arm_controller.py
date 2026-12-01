"""Controller data contracts and input boundaries (mock only)."""
import unittest
from dataclasses import FrozenInstanceError, replace

from arm.arm_controller import ControllerPolicy, SegmentExecution, PathExecution
from arm.models import Pose, PathDecision, PathStatus, MotionOutcome, MotionStatus


class ControllerModelTests(unittest.TestCase):
    def setUp(self):
        self.policy=ControllerPolicy(True,Pose(0,0,0,0),1,2,0.01,0.5,10)
        self.allowed=PathDecision(PathStatus.ALLOWED)
        self.unknown=PathDecision(PathStatus.UNKNOWN,"unknown")
        self.unsafe=PathDecision(PathStatus.UNSAFE,"obstacle")
        self.unreachable=PathDecision(PathStatus.UNREACHABLE,"outside")
        self.done=SegmentExecution(self.allowed,MotionOutcome(MotionStatus.COMPLETED),True)
        self.failed=SegmentExecution(self.unsafe,MotionOutcome(MotionStatus.FAILED,"obstacle"),False)

    def test_CT02_policy_invalid(self):
        for field in ("standby_speed","operation_timeout","poll_interval","standby_proof_ttl"):
            for value in (True,"1",0,-1,float("nan"),float("inf"),10**400):
                with self.subTest(field=field,value=repr(value)[:40]):
                    with self.assertRaises((TypeError,ValueError)):
                        replace(self.policy,**{field:value})
        for field,value in (("mock_only",False),("mock_only",1),("standby_pose",None),
                            ("max_polls",True),("max_polls",0),("max_polls",1.5),
                            ("poll_interval",2)):
            with self.assertRaises((TypeError,ValueError)):
                replace(self.policy,**{field:value})
        with self.assertRaises(FrozenInstanceError):
            self.policy.max_polls=2

    def test_CT35_segment_types_and_terminal_invariants(self):
        for kwargs in ({"decision":None},{"outcome":None},{"acceptance_may_have_occurred":1}):
            with self.assertRaises(TypeError): replace(self.done,**kwargs)
        with self.assertRaises(FrozenInstanceError): self.done.acceptance_may_have_occurred=False
        for decision,status,accepted in (
            (self.allowed,MotionStatus.PENDING,True),
            (self.allowed,MotionStatus.COMPLETED,False),
            (self.unsafe,MotionStatus.FAILED,True),
            (self.unsafe,MotionStatus.UNKNOWN,False),
            (self.unreachable,MotionStatus.COMPLETED,False),
            (self.unknown,MotionStatus.FAILED,False),
            (self.unknown,MotionStatus.UNKNOWN,True)):
            out=MotionOutcome(status,"reason")
            with self.assertRaises(ValueError): SegmentExecution(decision,out,accepted)
        for status in (MotionStatus.FAILED,MotionStatus.UNKNOWN):
            for accepted in (False,True):
                self.assertEqual(SegmentExecution(self.allowed,MotionOutcome(status,"reason"),accepted).decision,self.allowed)

    def test_CT36_path_prefix_and_strict_types(self):
        full=PathExecution(self.allowed,2,(self.done,self.done),True,"")
        for kwargs in ({"preflight":None},{"requested_count":True},{"results":[self.done]},
                       {"results":(None,)},{"completed":1},{"reason":None}):
            with self.assertRaises(TypeError): replace(full,**kwargs)
        for kwargs in ({"requested_count":0},{"requested_count":1},{"completed":False},
                       {"preflight":self.unsafe},{"results":(self.failed,self.done)},
                       {"results":(self.done,)},{"results":(self.failed,self.failed),"completed":False,"reason":"fail"}):
            with self.assertRaises(ValueError): replace(full,**kwargs)
        with self.assertRaises(ValueError): PathExecution(self.allowed,2,(self.done,),False," ")
        with self.assertRaises(FrozenInstanceError): full.completed=False
        self.assertFalse(PathExecution(self.unsafe,2,(),False,"blocked").completed)
        self.assertFalse(PathExecution(self.allowed,3,(self.done,self.failed),False,"blocked").completed)
        self.assertFalse(PathExecution(self.allowed,3,(self.done,),False,"expired").completed)
        self.assertFalse(PathExecution(self.allowed,3,(),False,"expired").completed)


if __name__=="__main__":
    unittest.main()
