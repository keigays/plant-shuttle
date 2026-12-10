import unittest
import numpy as np
import cv2
from vision.video_calibration import object_points, describe, Selector, fit

class VideoCalibrationTests(unittest.TestCase):
    def test_board(self):
        p=object_points((9,6),28)
        self.assertEqual(p.shape,(54,3))
        np.testing.assert_array_equal(p[-1],[224,140,0])
    def test_blank(self):
        s=Selector(); self.assertEqual(s.add(np.zeros((720,1280,3),np.uint8),1),'corners')
    def test_mixed_size(self):
        s=Selector(); s.size=(1280,720)
        with self.assertRaises(ValueError): s.add(np.zeros((480,640,3),np.uint8),1)
    def test_insufficient(self):
        with self.assertRaises(ValueError): fit([], (1280,720),(9,6),28)
    def test_synthetic_fit(self):
        p=object_points((9,6),28); k=np.array([[1000.,0,640],[0,1010,360],[0,0,1]])
        samples=[]
        for j in range(24):
            r=np.array([.12*(j%5-2),.13*(j%7-3),.04*j]); t=np.array([-112.+(j%4-1.5)*100,-70.+(j%3-1)*100,650.+j*8])
            c,_=cv2.projectPoints(p,r,t,k,np.zeros(5)); q,cell,area=describe(c,(1280,720),(9,6))
            samples.append(dict(corners=c,cell=cell))
        rms,actual,*_=fit(samples,(1280,720),(9,6),28)
        self.assertLess(rms,.01); np.testing.assert_allclose(actual,k,atol=1)
