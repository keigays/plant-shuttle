import unittest
from types import SimpleNamespace
from vision.baseline_metrics import validate_labels,score_image,aggregate
from vision.recognition_diagnostics import Hit

class BaselineTests(unittest.TestCase):
    def setUp(self):
        self.frame=SimpleNamespace(stamp=SimpleNamespace(frame_id="a"*64,resolution=(100,100)))
        self.doc={"complete":True,"image_sha256":"a"*64,"resolution":[100,100],"objects":[
            {"name":"Front_of_SBflower","box":[0,0,20,20]},
            {"name":"pistil","box":[8,8,12,12],"center":[9,10]}]}
    def test_missing(self):
        t=validate_labels(self.doc,self.frame)
        s=score_image([],t,(100,100))
        self.assertEqual(s["flower"]["fn"],1)
        self.assertEqual(s["pistil"]["recall"],0)
        self.assertIsNone(s["pistil"]["precision"])
    def test_class_and_duplicate(self):
        t=validate_labels(self.doc,self.frame)
        h=[Hit("Back_of_SBflower",(0,0,20,20),.9,"full"),
           Hit("pistil",(8,8,12,12),.9,"full"),Hit("pistil",(8,8,12,12),.8,"full")]
        s=score_image(h,t,(100,100))
        self.assertEqual(s["flower"]["tp"],1)
        self.assertEqual(s["Front_of_SBflower"]["fn"],1)
        self.assertEqual(s["pistil"]["duplicate_fp_candidates"],1)
        self.assertEqual(s["pistil"]["center_mean_px"],1)
    def test_aggregate(self):
        t=validate_labels(self.doc,self.frame)
        a=score_image([Hit("pistil",(8,8,12,12),.9,"full")],t,(100,100))
        b=score_image([],t,(100,100))
        s=aggregate([a,b])
        self.assertEqual(s["pistil"]["recall"],.5)
        self.assertEqual(s["pistil"]["center_rmse_px"],1)
    def test_incomplete_and_wrong_hash(self):
        for changes in ({"complete":False},{"image_sha256":"b"*64},{"resolution":[10,10]}):
            with self.assertRaises(ValueError): validate_labels(dict(self.doc,**changes),self.frame)
    def test_invalid_center(self):
        self.doc["objects"][1]["center"]=[0,0]
        with self.assertRaises(ValueError): validate_labels(self.doc,self.frame)
    def test_empty_truth(self):
        self.doc["objects"]=[]
        s=score_image([],validate_labels(self.doc,self.frame),(100,100))
        self.assertIsNone(s["flower"]["recall"])
