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

    def test_dshow_observed_manual_flag(self):
        class DirectShowFake(Fake):
            def set(self,p,v):
                return super().set(p,2 if p==1 and v==0 else v)
        backend=DirectShowFake()
        backend.values[2]=512
        c=FocusControl(backend,1,2)
        self.assertEqual(c.snapshot(),{"autofocus_reported":1,"focus_reported":512})
        r=c.toggle()
        self.assertEqual((r["requested"],r["before"],r["after"]),(0,1,2))
        self.assertTrue(r["set_returned_true"])
        self.assertTrue(r["readback_matches"])
        self.assertEqual(switch_label(r),"OK (driver readback)")
        self.assertEqual(autofocus_label(2),"OFF")
        self.assertEqual(c.adjust(10)["after"],522)
        self.assertEqual(c.toggle()["after"],1)

    def test_dshow_manual_flag_not_numeric_focus_match(self):
        self.fake.values[1]=2
        self.fake.values[2]=2
        self.fake.apply=False
        self.assertFalse(self.c.adjust(-1)["readback_matches"])

    def test_unknown_flags_block_manual(self):
        for flag in (-1,3,16,float("nan")):
            self.fake.values[1]=flag
            self.assertEqual(autofocus_label(self.c.snapshot()["autofocus_reported"]),"UNKNOWN")
            self.assertIn("blocked",self.c.adjust(1))
            self.assertIn("blocked",self.c.toggle())
