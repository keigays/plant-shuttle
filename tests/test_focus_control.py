import unittest
from vision.focus_control import FocusControl, autofocus_label, switch_label

class Fake:
    def __init__(self):
        self.values={1:1,2:50}
        self.accept=True
        self.apply=True
    def get(self,p): return self.values[p]
    def set(self,p,v):
        if self.accept and self.apply: self.values[p]=v
        return self.accept

class FocusTests(unittest.TestCase):
    def setUp(self):
        self.fake=Fake()
        self.c=FocusControl(self.fake,1,2)
    def test_initial(self):
        self.assertEqual(self.c.snapshot(),{"autofocus_reported":1,"focus_reported":50})
    def test_manual_gate(self):
        self.assertIn("blocked",self.c.adjust(1))
        self.assertTrue(self.c.autofocus(False)["readback_matches"])
        self.assertEqual(self.c.adjust(10)["after"],60)
    def test_rejected(self):
        self.fake.accept=False
        self.assertFalse(self.c.autofocus(False)["set_returned_true"])
        self.assertIn("blocked",self.c.adjust(1))
    def test_ignored_write(self):
        self.fake.apply=False
        r=self.c.autofocus(False)
        self.assertTrue(r["set_returned_true"])
        self.assertFalse(r["readback_matches"])
    def test_invalid_read(self):
        self.fake.values[2]=float("nan")
        self.c.autofocus(False)
        self.assertIsNone(self.c.snapshot()["focus_reported"])
        self.assertIn("blocked",self.c.adjust(1))
    def test_invalid_step(self):
        with self.assertRaises(ValueError): self.c.adjust(100)
    def test_clamped_lower(self):
        self.c.autofocus(False)
        self.fake.values[2]=2
        self.assertEqual(self.c.adjust(-10)["after"],0)

    def test_toggle_both_directions(self):
        self.assertEqual(self.c.toggle()["after"],0)
        self.assertEqual(self.c.toggle()["after"],1)
    def test_toggle_unknown(self):
        self.fake.values[1]=-1
        self.assertIn("blocked",self.c.toggle())
        self.assertEqual(self.fake.values[1],-1)
    def test_toggle_failure_not_reported_as_success(self):
        self.fake.apply=False
        self.assertEqual(switch_label(self.c.toggle()),"FAILED / NOT VERIFIED")
        self.assertEqual(autofocus_label(self.c.snapshot()["autofocus_reported"]),"ON")
    def test_labels(self):
        self.assertEqual(autofocus_label(0),"OFF")
        self.assertEqual(autofocus_label(1),"ON")
        self.assertEqual(autofocus_label(None),"UNKNOWN")
        self.assertEqual(switch_label(self.c.toggle()),"OK (driver readback)")
