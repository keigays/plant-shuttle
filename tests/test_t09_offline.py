"""T09 offline wire and evidence tests. All inputs are synthetic."""
import unittest

from arm.mock_communication import ManualClock
from arm.models import MotionStatus, Pose, StopConfirmation
from arm.offline_adapter import OfflineAdapter, Sample


# Synthetic response fixtures, ID 84 / ctrl 3. Check bytes precomputed
# independently; fixtures are never transmitted.
ONE = bytes.fromhex("aa aa 0a 54 03 01 00 00 00 00 00 00 00 a8")
WIDE = bytes.fromhex("aa aa 0a 54 03 01 00 00 00 01 00 00 00 a7")
TARGET = Pose(1, 2, 3, 0)


class OfflineTests(unittest.TestCase):
    def fresh(self):
        self.clock = ManualClock()
        self.a = OfflineAdapter("session-1", self.clock)
        self.assertTrue(self.a.connect(True, "fixture", "fixture"))

    def start(self, target=TARGET):
        self.fresh()
        self.a.submit(target, 5)

    def feed(self, data, session="session-1"):
        return self.a.feed_ack(data, source_session=session)

    def sample(self, *, time=None, pose=TARGET, stationary=True, fault=False):
        return Sample("session-1", self.clock() if time is None else time, pose, stationary, fault)

    def test_oa01_connect(self):
        a = OfflineAdapter("session-1", ManualClock())
        self.assertEqual(a.events, [])
        self.assertFalse(a.connect(False, "fixture", "fixture"))
        self.assertEqual(a.events, [])
        self.assertFalse(a.connect(True, "fixture", "other"))
        self.assertEqual(a.events, ["open", "identify"])
        self.fresh()
        self.assertEqual(self.a.events, ["open", "identify"])

    def test_oa02_fragmentation_and_concatenation(self):
        for split in range(1, len(ONE)):
            self.start()
            self.assertIsNone(self.feed(ONE[:split]))
            self.assertEqual(self.feed(ONE[split:]), self.a.pending)
            self.assertEqual(self.a.events.count("ack"), 1)
        self.start()
        self.assertIsNone(self.feed(ONE + WIDE))
        self.assertTrue(self.a.fenced)
        self.assertNotIn("ack", self.a.events)

    def test_oa03_invalid_frames_and_checksum_edges(self):
        for pos in (0, 1, 2, 3, 4, 13):
            self.start()
            frame = bytearray(ONE)
            frame[pos] ^= 1
            if pos in (3, 4):
                frame[-1] = (-sum(frame[3:-1])) % 256
            self.assertIsNone(self.feed(frame))
            self.assertTrue(self.a.fenced)
        for value, check in ((169, 0), (170, 255)):
            self.start()
            frame = bytes([170,170,10,84,3,value,0,0,0,0,0,0,0,check])
            self.assertIsNotNone(self.feed(frame))
            self.assertEqual(self.a.number, value)
        self.start()
        self.assertIsNone(self.feed(ONE[:-2]))
        self.clock.advance(5)
        self.a.tick()
        self.assertTrue(self.a.fenced)

    def test_oa04_full_width_and_old_session(self):
        for wire, number in ((ONE,1), (WIDE,2**32+1),
                             (bytes.fromhex("aa aa 0a 54 03 ff ff ff ff 00 00 00 00 ad"), 2**32-1)):
            self.start()
            self.assertIsNotNone(self.feed(wire))
            self.assertEqual(self.a.number, number)
        self.start()
        self.assertIsNone(self.feed(ONE, "previous"))
        self.assertTrue(self.a.quarantined)

    def test_oa05_revocation_order_and_partial_write(self):
        self.fresh()
        self.a.submit(TARGET, 5, permitted=False)
        self.assertIsNone(self.a.pending)
        self.assertNotIn("write", self.a.events)
        for option, writes in (("revoke_after_accept", []), ("partial_write", ["partial-write"])):
            self.fresh()
            self.a.submit(TARGET, 5, **{option: True})
            self.assertIsNotNone(self.a.pending)
            self.a.submit(TARGET, 5)
            self.assertEqual(self.a.events[2:], writes)
            self.assertTrue(self.a.quarantined)
            self.assertIs(self.a.stop(), StopConfirmation.UNKNOWN)

    def test_oa06_absolute_deadline_and_late_reply(self):
        for elapsed, accepted in ((4.9,True), (5,False), (5.1,False)):
            self.start()
            self.clock.advance(2)
            self.feed(ONE[:3])
            self.clock.advance(elapsed - 2)
            self.assertEqual(self.feed(ONE[3:]) is not None, accepted)
            if not accepted:
                self.assertIsNone(self.feed(ONE))
                self.assertFalse(self.a.connect(True, "fixture", "fixture"))
                self.assertEqual(self.a.events.count("write"), 1)

    def test_oa07_completion_evidence(self):
        self.start()
        token = self.feed(WIDE)
        self.assertIs(self.a.poll(token, 2, self.sample()), MotionStatus.PENDING)
        self.assertIs(self.a.poll(token, 1, self.sample()), MotionStatus.UNKNOWN)
        for evidence, expected in (({}, MotionStatus.COMPLETED),
                                   ({"pose":Pose(0,0,0,0)}, MotionStatus.PENDING),
                                   ({"stationary":False}, MotionStatus.PENDING),
                                   ({"time":-1}, MotionStatus.UNKNOWN),
                                   ({"fault":None}, MotionStatus.UNKNOWN)):
            self.start()
            token = self.feed(ONE)
            self.assertIs(self.a.poll(token, 1, self.sample(**evidence)), expected)
            if expected is not MotionStatus.COMPLETED:
                self.assertIsNotNone(self.a.pending)
                self.assertNotIn("completed", self.a.events)

    def test_oa08_setting_confirmation(self):
        self.start(target=None)
        token = self.feed(ONE)
        self.assertIs(self.a.poll(token, 1, self.sample()), MotionStatus.PENDING)
        self.a.submit(TARGET, 5)
        self.assertEqual(self.a.events.count("write"), 1)
        self.assertIs(self.a.poll(token, 1, self.sample(), setting_applied=True), MotionStatus.COMPLETED)
        self.a.submit(TARGET, 5)
        self.assertEqual(self.a.events.count("write"), 2)
        self.start(target=None)
        from arm.models import CommandToken
        self.assertIsNotNone(self.feed(ONE))
        self.assertIs(self.a.poll(CommandToken("other",1), 1, self.sample(), setting_applied=True),
                      MotionStatus.UNKNOWN)

    def test_oa09_stop_without_evidence_and_delayed_ack(self):
        self.start()
        self.assertIs(self.a.stop(), StopConfirmation.UNKNOWN)
        self.assertIsNone(self.feed(ONE))
        self.assertTrue(self.a.fenced)
        self.assertFalse(self.a.disconnect())
        self.assertNotIn("completed", self.a.events)
        self.fresh()
        stale = self.sample()
        self.clock.advance(2)
        self.a.connected = False  # Inject link loss; cached sample survives.
        self.assertIs(self.a.stop(stale), StopConfirmation.UNKNOWN)
        self.assertNotIn("stop-write", self.a.events)

    def test_oa10_stop_control_and_disconnect(self):
        self.start()
        self.assertIs(self.a.stop(self.sample()), StopConfirmation.UNKNOWN)
        self.assertFalse(self.a.disconnect())
        self.fresh()
        self.assertFalse(self.a.disconnect())
        self.assertIs(self.a.stop(self.sample()), StopConfirmation.CONFIRMED)
        self.assertTrue(self.a.fenced)
        self.a.submit(TARGET, 5)
        self.assertNotIn("write", self.a.events)
        self.assertTrue(self.a.disconnect())
