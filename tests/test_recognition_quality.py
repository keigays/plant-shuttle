import unittest
from types import SimpleNamespace
from vision.recognition_diagnostics import Hit
from vision.recognition_quality import Truth,suppress,evaluate
from vision.evaluate_quality import assess

RES=(100,100)
def hit(box,score=.8,name="pistil"):
    return Hit(name,box,score,"full")

class QualityTests(unittest.TestCase):
    def test_duplicate_keeps_high_confidence(self):
        hits=(hit((10,10,30,30),.6),hit((11,11,31,31),.9))
        ids,removed=suppress(hits,RES,iou_threshold=.5,center_ratio=.25)
        self.assertEqual(ids,(1,))
        self.assertEqual(removed[0]["index"],0)
        self.assertEqual(removed[0]["kept_index"],1)

    def test_distinct_overlapping_centers_preserved(self):
        hits=(hit((10,10,40,40)),hit((18,10,48,40)))
        ids,removed=suppress(hits,RES,iou_threshold=.5,center_ratio=.25)
        self.assertEqual(ids,(0,1))
        self.assertEqual(removed,())

    def test_cross_class_preserved_and_tie_stable(self):
        hits=(hit((10,10,30,30)),hit((10,10,30,30)),hit((10,10,30,30),name="Front_of_SBflower"))
        ids,_=suppress(hits,RES,iou_threshold=.5,center_ratio=.25)
        self.assertEqual(ids,(0,2))

    def test_one_to_one_and_error(self):
        hits=(hit((10,10,30,30),.9),hit((10,10,30,30),.8),hit((70,70,80,80)))
        truths=(Truth((10,10,30,30),(23,24)),Truth((40,40,50,50),(45,45)))
        result=evaluate(hits,truths,RES,match_iou=.5)
        self.assertEqual((result["tp"],result["fp"],result["fn"]),(1,2,1))
        self.assertEqual(result["center_mean_px"],5)
        self.assertEqual(result["recall"],.5)
        self.assertAlmostEqual(result["precision"],1/3)

    def test_empty_metrics(self):
        r=evaluate((),(),RES,match_iou=.5)
        self.assertIsNone(r["precision"])
        self.assertIsNone(r["recall"])
        self.assertIsNone(r["center_rmse_px"])

    def test_invalid_inputs(self):
        with self.assertRaises(ValueError):
            suppress((hit((-1,0,5,5)),),RES,iou_threshold=.5,center_ratio=.25)
        with self.assertRaises(ValueError):
            evaluate((),(Truth((10,10,20,20),(30,30)),),RES,match_iou=.5)
        with self.assertRaises(ValueError):
            suppress((),RES,iou_threshold=float("nan"),center_ratio=.25)

    def test_report_identity_and_annotation_gate(self):
        f=SimpleNamespace(stamp=SimpleNamespace(frame_id="a",resolution=RES))
        report={"image_sha256":"a","trials":[{"method":"full","size":1280,"confidence":.25,"hits":[]}]}
        args=dict(iou_threshold=.5,center_ratio=.25,match_iou=.5)
        self.assertEqual(assess(report,f,None,**args)["accuracy"],"not_evaluated")
        with self.assertRaises(ValueError):
            assess(report,f,{"image_sha256":"b","resolution":RES,"complete_pistil_annotation":True,"pistils":[]},**args)
        with self.assertRaises(ValueError):
            assess(report,f,{"image_sha256":"a","resolution":RES,"pistils":[]},**args)
        with self.assertRaises(ValueError):
            assess(dict(report,image_sha256="b"),f,None,**args)
        good={"image_sha256":"a","resolution":RES,"complete_pistil_annotation":True,"pistils":[]}
        self.assertEqual(assess(report,f,good,**args)["accuracy"],"annotation_relative_only")
