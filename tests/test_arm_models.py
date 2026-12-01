"""MD-01 through MD-40: pure model tests; no device connection."""
import itertools
import subprocess
import sys
import unittest
from dataclasses import FrozenInstanceError, fields, replace
from arm import models as m

V = m.Vector3(1, 2, 3)
P = m.Pose(1, 2, 3, 0)
F = m.FlowerTarget(1, V)
R = m.PollinationResult(1, m.ResultStatus.COMPLETED)
N = m.PollinationResult(2, m.ResultStatus.NOT_EXECUTED, "not started")
U = m.PollinationResult(3, m.ResultStatus.UNREACHABLE, "outside")
S = m.PollinationResult(4, m.ResultStatus.UNSAFE_PATH, "blocked")
X = m.PollinationResult(5, m.ResultStatus.UNKNOWN, "uncertain")
A = m.ArmState
B = m.BatchStatus
M = m.MotionStatus
SS = m.StopSendStatus
SC = m.StopConfirmation
D = m.DeviceMotion
SEG = m.MotionSegment(P, 1, m.MotionPhase.APPROACH)
FIN = m.BatchResult(B.FINISHED, (R, U, S), A.STANDBY, True)
STOP = m.StopOutcome(True, SS.SENT, SC.CONFIRMED)
DEVICE = m.DeviceStatus(True, P, D.STOPPED, False)
OUT = m.PollinationMotionOutcome(M.COMPLETED, True, True)


class ModelTests(unittest.TestCase):
    def check_raises(self, exc, constructor, cases):
        for args in cases:
            with self.subTest(args=args), self.assertRaises(exc):
                constructor(*args)

    def test_md01(self):
        for cls, n in ((m.Vector3, 3), (m.Pose, 4)):
            obj = cls(*([-1, 0, 1.5, -2][:n]))
            for field, value in zip(fields(obj), [-1, 0, 1.5, -2]):
                self.assertIs(type(getattr(obj, field.name)), float)
                self.assertEqual(getattr(obj, field.name), value)

    def test_md02(self):
        for cls, n in ((m.Vector3, 3), (m.Pose, 4)):
            for i, bad in itertools.product(range(n), (float("nan"), float("inf"), -float("inf"), 10**400)):
                args = [0]*n
                args[i] = bad
                with self.assertRaises(ValueError):
                    cls(*args)

    def test_md03(self):
        for cls, n in ((m.Vector3, 3), (m.Pose, 4)):
            for i, bad in itertools.product(range(n), (True, "1", None)):
                args = [0]*n
                args[i] = bad
                with self.assertRaises(TypeError):
                    cls(*args)

    def test_md04(self):
        with self.assertRaises(FrozenInstanceError):
            V.x = 0

    def test_md05(self):
        for i in (-1, 0, 1):
            self.assertEqual(m.FlowerTarget(i, V).flower_id, i)

    def test_md06(self):
        self.check_raises(TypeError, m.FlowerTarget, [(True,V),(1.0,V),(1,P)])

    def test_md07(self):
        names = {
            m.ArmState: "DISCONNECTED INITIALIZING STANDBY BUSY STOPPED FAULT READY",
            m.ResultStatus: "COMPLETED UNREACHABLE UNSAFE_PATH NOT_EXECUTED ABORTED_BEFORE_CONTACT UNKNOWN",
            m.BatchStatus: "FINISHED REJECTED ABORTED",
            m.MotionPhase: "TRANSFER APPROACH POLLEN_CONTACT STROKE RETREAT STANDBY",
            m.PathStatus: "ALLOWED UNREACHABLE UNSAFE UNKNOWN",
            m.MotionStatus: "PENDING COMPLETED FAILED UNKNOWN",
            m.StopSendStatus: "NOT_ATTEMPTED SENT FAILED UNKNOWN",
            m.StopConfirmation: "NOT_CONFIRMED CONFIRMED UNKNOWN",
            m.DeviceMotion: "MOVING STOPPED UNKNOWN",
        }
        for cls, expected in names.items():
            self.assertEqual([(x.name,x.value) for x in cls], [(x,x.lower()) for x in expected.split()])

    def test_md08(self):
        for status in m.ResultStatus:
            for reason in ("", " ", "reason"):
                if status is m.ResultStatus.COMPLETED or reason.strip():
                    self.assertEqual(m.PollinationResult(1,status,reason).reason,reason)
                else:
                    with self.assertRaises(ValueError):
                        m.PollinationResult(1,status,reason)

    def test_md09(self):
        self.check_raises(TypeError,m.OperationResult,[(1,A.READY)])
        self.check_raises(ValueError,m.OperationResult,[(False,A.FAULT),(False,A.FAULT," ")])

    def test_md10(self):
        self.assertEqual(FIN.results,(R,U,S))

    def test_md11(self):
        self.check_raises(ValueError,m.BatchResult,[(B.FINISHED,(X,),A.STANDBY,True),(B.FINISHED,(N,),A.STANDBY,True),(B.FINISHED,(),A.STANDBY,True),(B.FINISHED,(R,),A.READY,False)])

    def test_md12(self):
        self.check_raises(ValueError,m.BatchResult,[(B.FINISHED,(R,R),A.STANDBY,True)])
        self.check_raises(TypeError,m.BatchResult,[(B.FINISHED,[R],A.STANDBY,True),(B.FINISHED,(V,),A.STANDBY,True)])

    def test_md13(self):
        for results in ((),(N,)):
            self.assertEqual(m.BatchResult(B.REJECTED,results,A.READY,False,"invalid").results,results)

    def test_md14(self):
        self.check_raises(ValueError,m.BatchResult,[(B.REJECTED,(R,),A.READY,False,"invalid"),(B.REJECTED,(),A.READY,False)])

    def test_md15(self):
        result=m.BatchResult(B.ABORTED,(R,X,N),A.FAULT,False,"failed")
        self.assertEqual(result.results,(R,X,N))

    def test_md16(self):
        self.check_raises(ValueError,m.BatchResult,[(B.ABORTED,(R,),A.STANDBY,True,"failed"),(B.ABORTED,(),A.FAULT,False,"failed"),(B.ABORTED,(R,),A.BUSY,False,"failed"),(B.ABORTED,(R,),A.FAULT,False)])

    def test_md17(self):
        self.check_raises(ValueError,m.BatchResult,[(B.REJECTED,(),A.STANDBY,False,"invalid"),(B.REJECTED,(),A.READY,True,"invalid")])

    def test_md18(self):
        self.assertIs(type(SEG.speed),float)
        for v in (0,-1,float("nan"),float("inf"),-float("inf")):
            with self.assertRaises(ValueError):
                m.MotionSegment(P,v,m.MotionPhase.APPROACH)
        for v in (True,"1",None):
            with self.assertRaises(TypeError):
                m.MotionSegment(P,v,m.MotionPhase.APPROACH)

    def test_md19(self):
        self.assertEqual(m.MotionPath((SEG,)).segments,(SEG,))
        self.check_raises(ValueError,m.MotionPath,[((),)])
        self.check_raises(TypeError,m.MotionPath,[([SEG],),((P,),)])

    def test_md20(self):
        for cls, enum, optional in ((m.PathDecision,m.PathStatus,{m.PathStatus.ALLOWED}),(m.MotionOutcome,M,{M.PENDING,M.COMPLETED})):
            for status, reason in itertools.product(enum,(""," ","reason")):
                if status in optional or reason.strip():
                    self.assertEqual(cls(status,reason).status,status)
                else:
                    with self.assertRaises(ValueError):
                        cls(status,reason)

    def test_md21(self):
        self.check_raises(ValueError,m.CommandToken,[("",1),("session",-1)])
        self.check_raises(TypeError,m.CommandToken,[("session",True)])

    def test_md22(self):
        self.assertIs(m.StopOutcome(True,SS.SENT,SC.UNKNOWN,"unknown").confirmation,SC.UNKNOWN)

    def test_md23(self):
        self.check_raises(ValueError,m.StopOutcome,[(False,SS.SENT,SC.NOT_CONFIRMED,"x"),(False,SS.NOT_ATTEMPTED,SC.CONFIRMED,"x")])

    def test_md24(self):
        self.assertIs(m.StopOutcome(True,SS.FAILED,SC.CONFIRMED,"independent").send_status,SS.FAILED)

    def test_md25(self):
        self.assertFalse(m.DeviceStatus(False,None,D.UNKNOWN,None).connected)

    def test_md26(self):
        self.check_raises(ValueError,m.DeviceStatus,[(False,P,D.UNKNOWN,None),(False,None,D.STOPPED,None),(False,None,D.MOVING,None),(False,None,D.UNKNOWN,False),(False,None,D.UNKNOWN,True)])

    def test_md27(self):
        self.assertTrue(OUT.retreat_confirmed)

    def test_md28(self):
        self.check_raises(ValueError,m.PollinationMotionOutcome,[(M.COMPLETED,False,True),(M.COMPLETED,True,False),(M.COMPLETED,False,False)])

    def test_md29(self):
        self.assertIs(m.PollinationMotionOutcome(M.UNKNOWN,True,False,"uncertain").status,M.UNKNOWN)

    def test_md30(self):
        code = """
import sys
from arm import models
for name in sys.modules:
    assert name.split('.')[0] not in ('pydobot','serial','calibration','camera_test','test_camera_yolo','train_flower','アーム制御'), name
"""
        result=subprocess.run([sys.executable,"-c",code],capture_output=True,text=True,timeout=10)
        self.assertEqual(result.returncode,0,result.stderr)

    def test_md31(self):
        for pose,motion,fault in itertools.product((None,P),D,(None,False,True)):
            self.assertTrue(m.DeviceStatus(True,pose,motion,fault).connected)
        self.check_raises(TypeError,m.DeviceStatus,[(1,P,D.UNKNOWN,None),(True,V,D.UNKNOWN,None),(True,None,"unknown",None),(True,None,D.UNKNOWN,0)])

    def test_md32(self):
        self.check_raises(TypeError,m.StopOutcome,[(1,SS.SENT,SC.CONFIRMED),(True,"sent",SC.CONFIRMED),(True,SS.SENT,"confirmed"),(True,SS.SENT,SC.CONFIRMED,None)])

    def test_md33(self):
        for requested,send,confirmation,reason in itertools.product((False,True),SS,SC,(""," ","reason")):
            valid_request=requested or (send is SS.NOT_ATTEMPTED and confirmation is SC.NOT_CONFIRMED)
            required=confirmation is not SC.CONFIRMED or send in (SS.FAILED,SS.UNKNOWN)
            with self.subTest(requested=requested,send=send,confirmation=confirmation,reason=reason):
                if valid_request and (not required or reason.strip()):
                    self.assertEqual(m.StopOutcome(requested,send,confirmation,reason).confirmation,confirmation)
                else:
                    with self.assertRaises(ValueError):
                        m.StopOutcome(requested,send,confirmation,reason)

    def test_md34(self):
        for status,c,r in itertools.product(M,(False,True),(False,True)):
            with self.subTest(status=status,c=c,r=r):
                if status is M.PENDING or (status is M.COMPLETED and not(c and r)):
                    with self.assertRaises(ValueError):
                        m.PollinationMotionOutcome(status,c,r,"reason")
                else:
                    self.assertEqual(m.PollinationMotionOutcome(status,c,r,"reason").status,status)

    def test_md35(self):
        self.check_raises(TypeError,m.PollinationMotionOutcome,[("completed",True,True),(M.COMPLETED,1,True),(M.COMPLETED,True,1),(M.COMPLETED,True,True,None)])
        for status,reason in itertools.product((M.FAILED,M.UNKNOWN),(""," ")):
            with self.assertRaises(ValueError):
                m.PollinationMotionOutcome(status,False,False,reason)

    def test_md36(self):
        for state,ok in itertools.product(A,(False,True)):
            self.assertEqual(m.OperationResult(ok,state,"reason" if not ok else "").state,state)
            if not ok:
                with self.assertRaises(ValueError):
                    m.OperationResult(ok,state)
        self.check_raises(TypeError,m.OperationResult,[(True,"ready"),(True,A.READY,None)])

    def test_md37(self):
        cases = [
            (F,{"flower_id":1.0}),(F,{"position":P}),
            (R,{"flower_id":True}),(R,{"status":"completed"}),(R,{"reason":None}),
            (FIN,{"status":"finished"}),(FIN,{"final_state":"standby"}),(FIN,{"standby_confirmed":1}),(FIN,{"reason":None}),
            (SEG,{"command_pose":V}),(SEG,{"phase":"approach"}),
            (m.PathDecision(m.PathStatus.ALLOWED),{"status":"allowed"}),(m.PathDecision(m.PathStatus.ALLOWED),{"reason":None}),
            (m.MotionOutcome(M.PENDING),{"status":"pending"}),(m.MotionOutcome(M.PENDING),{"reason":None}),
        ]
        for obj,kwargs in cases:
            with self.subTest(obj=obj,kwargs=kwargs),self.assertRaises(TypeError):
                replace(obj,**kwargs)

    def test_md38(self):
        for status,state,standby,reason,results in itertools.product(B,A,(False,True),("","reason"),((),(R,),(N,),(X,),(U,S,R),(R,R))):
            distinct=len({r.flower_id for r in results})==len(results)
            consistent=standby==(state is A.STANDBY)
            if status is B.FINISHED:
                valid=bool(results) and standby and all(r.status in (m.ResultStatus.COMPLETED,m.ResultStatus.UNREACHABLE,m.ResultStatus.UNSAFE_PATH) for r in results)
            elif status is B.REJECTED:
                valid=bool(reason) and all(r.status is m.ResultStatus.NOT_EXECUTED for r in results)
            else:
                valid=bool(reason) and bool(results) and state in (A.STOPPED,A.FAULT)
            with self.subTest(status=status,state=state,standby=standby,reason=reason,results=results):
                if distinct and consistent and valid:
                    self.assertEqual(m.BatchResult(status,results,state,standby,reason).results,results)
                else:
                    with self.assertRaises(ValueError):
                        m.BatchResult(status,results,state,standby,reason)

    def test_md39(self):
        objects=(V,P,F,R,m.OperationResult(True,A.READY),FIN,SEG,m.MotionPath((SEG,)),m.PathDecision(m.PathStatus.ALLOWED),m.MotionOutcome(M.PENDING),m.CommandToken("s",0),STOP,DEVICE,OUT)
        for obj in objects:
            for field in fields(obj):
                with self.assertRaises(FrozenInstanceError):
                    setattr(obj,field.name,getattr(obj,field.name))
        self.assertIs(type(FIN.results),tuple)
        self.assertEqual(m.MotionPath((SEG,SEG)).segments,(SEG,SEG))

    def test_md40(self):
        self.assertEqual(m.CommandToken("s",0).command_id,0)
        self.check_raises(ValueError,m.CommandToken,[(" ",0)])
        self.check_raises(TypeError,m.CommandToken,[(None,0),("s",0.0)])


if __name__ == "__main__":
    unittest.main()
