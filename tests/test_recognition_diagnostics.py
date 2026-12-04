import unittest
from unittest.mock import patch
from tempfile import TemporaryDirectory
from pathlib import Path
import numpy as np
from vision.camera import CapturedFrame
from vision.models import FrameStamp
from vision.recognition_diagnostics import Hit,tiles,translate,overlapping,run_method,save_raw,draw

def frame():
    return CapturedFrame.from_array(FrameStamp("cam","epoch","f",1,(100,80),"env"),
        np.zeros((80,100,3),np.uint8),"synthetic",1,1)

class RecognitionTests(unittest.TestCase):
    def test_tiles_cover_edges(self):
        regions=tiles(100,80,tile_size=40,overlap=10)
        mask=np.zeros((80,100),bool)
        for x,y,r,b in regions: mask[y:b,x:r]=True
        self.assertTrue(mask.all())

    def test_invalid_overlap(self):
        with self.assertRaises(ValueError): tiles(100,80,tile_size=40,overlap=40)

    def test_translate(self):
        a=Hit("pistil",(1,2,5,6),.8,"tile")
        self.assertEqual(translate(a,10,20).box,(11,22,15,26))

    def test_cross_class_not_duplicate(self):
        a=Hit("pistil",(1,2,5,6),.8,"a")
        b=Hit("Front_of_SBflower",a.box,.9,"b")
        self.assertEqual(overlapping((a,b)),[])
        self.assertEqual(len(overlapping((a,a))),1)

    def test_two_stage_offsets(self):
        with patch("vision.recognition_diagnostics.infer",side_effect=[
            (Hit("Front_of_SBflower",(20,30,40,50),.9,"full"),),
            (Hit("pistil",(2,3,6,7),.8,"crop"),)]):
            hits=run_method(None,frame(),method="two-stage",size=640,confidence=.25,device="cpu",padding=0)
        self.assertEqual(hits[1].box,(22,33,26,37))

    def test_raw_not_overlay_and_no_overwrite(self):
        import cv2
        f=frame()
        with TemporaryDirectory() as tmp:
            p=Path(tmp)/"raw.png"
            canvas=draw(f,(Hit("pistil",(10,10,20,20),.9,"full"),))
            self.assertTrue(np.any(canvas))
            save_raw(p,f)
            self.assertFalse(np.any(cv2.imdecode(np.frombuffer(p.read_bytes(),np.uint8),cv2.IMREAD_COLOR)))
            with self.assertRaises(FileExistsError): save_raw(p,f)
