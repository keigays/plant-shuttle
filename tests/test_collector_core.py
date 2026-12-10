import unittest
from types import SimpleNamespace
from vision.collector_core import Schedule,yolo_text

class CollectorTests(unittest.TestCase):
    def test_initial_paused(self):
        self.assertFalse(Schedule().due(999))
    def test_schedule_no_burst(self):
        s=Schedule(3,1)
        s.toggle(0)
        self.assertTrue(s.due(0))
        s.saved(10)
        self.assertFalse(s.due(10))
        self.assertTrue(s.due(11))
    def test_pause(self):
        s=Schedule()
        s.toggle(0)
        s.pause()
        self.assertFalse(s.due(100))
    def test_target_resume(self):
        s=Schedule(3,1,2)
        s.toggle(0)
        s.saved(0)
        self.assertFalse(s.active)
        self.assertFalse(s.due(100))
        with self.assertRaises(ValueError): s.saved(100)
    def test_interval_change(self):
        s=Schedule()
        s.toggle(0)
        s.change(1,0)
        self.assertEqual(s.interval,2)
        self.assertFalse(s.due(1))
        self.assertTrue(s.due(2))
    def test_invalid_target(self):
        for n in (0,10001,True):
            with self.assertRaises(ValueError): Schedule(n)
    def test_yolo_export(self):
        f=SimpleNamespace(stamp=SimpleNamespace(frame_id="a"*64,resolution=(100,100)))
        doc={"complete":True,"image_sha256":"a"*64,"resolution":[100,100],"objects":[{"name":"Front_of_SBflower","box":[10,20,30,40]}]}
        self.assertEqual(yolo_text(doc,f),"1 0.200000000 0.300000000 0.200000000 0.200000000\n")
        doc["complete"]=False
        with self.assertRaises(ValueError): yolo_text(doc,f)
