"""T08 manager tests using the in-process T06/T07 mock fixture."""
import unittest
from dataclasses import replace
from threading import Event, Thread
from unittest.mock import patch

import test_pollination as pollination_tests
from arm.arm_manager import ArmManager
from arm.models import (ArmState, BatchStatus, OperationResult, ResultStatus, Vector3)


class ManagerTests(unittest.TestCase):
    def setUp(self):
        fixture = pollination_tests.PollinationTests()
        self.addCleanup(fixture.doCleanups)
        fixture.prepare()
        self.fx = fixture.fx
        self.flow = fixture.flow
        self.target = fixture.target
        self.manager = ArmManager(self.flow)

    def initialize(self):
        self.fx.scripted_command()
        self.assertTrue(self.manager.initialize().ok)

    def queue_flower(self):
        path = self.flow.generate_path(self.target, self.fx.b.pose)
        for _ in path.segments:
            self.fx.scripted_command()

    def test_normal_input_order_and_return(self):
        self.initialize()
        self.queue_flower()
        self.queue_flower()
        self.fx.scripted_command()
        result = self.manager.pollinate_batch([self.target, replace(self.target, flower_id=2)])
        self.assertIs(result.status, BatchStatus.FINISHED)
        self.assertEqual([r.flower_id for r in result.results], [17, 2])
        self.assertTrue(all(r.status is ResultStatus.COMPLETED for r in result.results))
        self.assertTrue(result.standby_confirmed)
        self.assertIsNone(self.fx.i.current_ticket())

    def test_skip_then_complete(self):
        self.initialize()
        self.queue_flower()
        self.fx.scripted_command()
        far = replace(self.target, flower_id=8, position=Vector3(30,1,0))
        result = self.manager.pollinate_batch([far, self.target])
        self.assertIs(result.status, BatchStatus.FINISHED)
        self.assertEqual([r.status for r in result.results], [ResultStatus.UNREACHABLE, ResultStatus.COMPLETED])

    def test_invalid_and_missing_permission(self):
        self.initialize()
        before = list(self.fx.b.log)
        for invalid in ([], [self.target, self.target], [None]):
            rejected = self.manager.pollinate_batch(invalid)
            self.assertIs(rejected.status, BatchStatus.REJECTED)
            self.assertEqual(rejected.results, ())
        with patch.object(self.fx.i, "grant_arm", return_value=None):
            denied = self.manager.pollinate_batch([self.target])
        self.assertIs(denied.results[0].status, ResultStatus.NOT_EXECUTED)
        self.assertEqual(self.fx.b.log, before)

    def test_return_failure_preserves_completed(self):
        self.initialize()
        self.queue_flower()
        with patch.object(self.fx.c, "move_to_standby", return_value=OperationResult(False, ArmState.FAULT, "return failed")):
            result = self.manager.pollinate_batch([self.target])
        self.assertIs(result.status, BatchStatus.ABORTED)
        self.assertIs(result.results[0].status, ResultStatus.COMPLETED)
        self.assertFalse(result.standby_confirmed)
        self.assertIsNone(self.fx.i.grant_agv())

    def test_stop_interrupts_busy_batch_without_auto_return(self):
        self.initialize()
        entered, resume = Event(), Event()
        results = []
        def interrupted(*args, **kwargs):
            entered.set()
            if not resume.wait(3):
                raise RuntimeError("test timeout")
            raise RuntimeError("contact status unavailable")
        with patch.object(self.flow, "execute", side_effect=interrupted), patch.object(self.fx.c, "move_to_standby") as home:
            thread = Thread(target=lambda: results.append(self.manager.pollinate_batch(
                [self.target, replace(self.target, flower_id=3)])))
            thread.start()
            try:
                self.assertTrue(entered.wait(2))
                self.assertIs(self.manager.get_state(), ArmState.BUSY)
                self.assertIs(self.manager.pollinate_batch([self.target]).status, BatchStatus.REJECTED)
                stopped = self.manager.stop()
                self.assertIs(stopped.state, ArmState.STOPPED if stopped.ok else ArmState.FAULT)
            finally:
                resume.set()
                thread.join(4)
            self.assertFalse(thread.is_alive())
            home.assert_not_called()
        self.assertIs(results[0].status, BatchStatus.ABORTED)
        self.assertEqual([r.status for r in results[0].results], [ResultStatus.UNKNOWN, ResultStatus.NOT_EXECUTED])
        self.assertIsNone(self.fx.i.grant_agv())

    def test_diagnostic_no_io_and_standby_expires(self):
        self.initialize()
        before = list(self.fx.b.log)
        self.assertTrue(self.manager.can_pollinate(self.target))
        self.assertFalse(self.manager.can_pollinate(replace(self.target, position=Vector3(30,0,0))))
        self.fx.clock.advance(10)
        self.assertFalse(self.manager.is_standby_confirmed())
        self.assertFalse(self.manager.can_pollinate(self.target))
        self.assertIs(self.manager.get_state(), ArmState.READY)
        self.assertEqual(self.fx.b.log, before)

    def test_explicit_standby_and_close(self):
        self.initialize()
        self.assertTrue(self.manager.move_to_standby().ok)
        self.assertTrue(self.manager.close().ok)
        self.assertTrue(self.manager.close().ok)
        self.assertIs(self.manager.get_state(), ArmState.DISCONNECTED)

    def test_plan_failure_before_submit_preserves_no_contact(self):
        self.initialize()
        before = list(self.fx.submits())
        high = replace(self.target, position=Vector3(2, 1, 9))
        result = self.manager.pollinate_batch([high, replace(self.target, flower_id=3)])
        self.assertIs(result.status, BatchStatus.ABORTED)
        self.assertEqual([row.status for row in result.results],
                         [ResultStatus.ABORTED_BEFORE_CONTACT, ResultStatus.NOT_EXECUTED])
        self.assertEqual(self.fx.submits(), before)
        self.assertIsNone(self.fx.i.grant_agv())
