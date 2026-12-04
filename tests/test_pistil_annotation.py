import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from vision.annotation import Annotation,save_annotation
from vision.evaluate_quality import assess

SHA="a"*64

def annotated():
    s=Annotation((100,80))
    s.begin((30,40))
    s.move((10,20))
    s.end((10,20))
    s.center((21,32))
    return s

class AnnotationTests(unittest.TestCase):
    def test_reverse_drag_and_independent_center(self):
        s=annotated()
        self.assertEqual(s.truths[0].box,(10,20,30,40))
        self.assertEqual(s.truths[0].center,(21,32))

    def test_outside_and_degenerate(self):
        s=Annotation((100,80))
        with self.assertRaises(ValueError): s.begin((100,1))
        s.begin((5,5))
        with self.assertRaises(ValueError): s.end((5,10))
        self.assertIsNone(s.preview)
        s.begin((10,10))
        s.end((20,20))
        with self.assertRaises(ValueError): s.center((30,30))
        self.assertIsNotNone(s.pending)

    def test_undo_pending_then_completed(self):
        s=annotated()
        s.begin((40,40))
        s.end((50,50))
        s.undo()
        self.assertIsNone(s.pending)
        self.assertEqual(len(s.truths),1)
        s.undo()
        self.assertEqual(s.truths,())

    def test_incomplete_and_edit_invalidation(self):
        s=annotated()
        with self.assertRaises(ValueError): s.document(SHA)
        s.confirm_complete()
        self.assertTrue(s.complete)
        s.begin((40,40))
        self.assertFalse(s.complete)
        with self.assertRaises(ValueError): s.confirm_complete()
        s.undo()
        with self.assertRaises(ValueError): s.document(SHA)

    def test_duplicate_rejected(self):
        s=annotated()
        s.begin((10,20))
        s.end((30,40))
        with self.assertRaises(ValueError): s.center((21,32))
        self.assertEqual(len(s.truths),1)
        self.assertIsNotNone(s.pending)

    def test_exclusive_save_and_empty_confirmation(self):
        with TemporaryDirectory() as d:
            p=Path(d)/"labels.json"
            s=Annotation((100,80))
            with self.assertRaises(ValueError): save_annotation(p,s,SHA)
            self.assertFalse(p.exists())
            s.confirm_complete()
            save_annotation(p,s,SHA)
            before=p.read_bytes()
            self.assertEqual(json.loads(before)["pistils"],[])
            with self.assertRaises(FileExistsError): save_annotation(p,s,SHA)
            self.assertEqual(before,p.read_bytes())

    def test_annotation_round_trip_quality(self):
        s=annotated()
        s.confirm_complete()
        f=SimpleNamespace(stamp=SimpleNamespace(frame_id=SHA,resolution=(100,80)))
        report={"image_sha256":SHA,"trials":[{"method":"full","size":1280,"confidence":.25,
            "hits":[{"name":"pistil","box":[10,20,30,40],"confidence":.9,"origin":"full"},
                    {"name":"pistil","box":[11,21,31,41],"confidence":.8,"origin":"full"}]}]}
        labels=json.loads(json.dumps(s.document(SHA)))
        result=assess(report,f,labels,iou_threshold=.5,center_ratio=.25,match_iou=.5)
        self.assertEqual(result["before"]["tp"],1)
        self.assertEqual(result["before"]["fp"],1)
        self.assertEqual(result["after"]["tp"],1)
        self.assertEqual(result["after"]["fp"],0)
        self.assertAlmostEqual(result["after"]["center_mean_px"],5**.5)
