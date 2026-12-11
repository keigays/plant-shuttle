import unittest
import numpy as np
import cv2
from vision.video_calibration import object_points, describe, Selector, fit, point_rms, focus_settings, view_bins, robust_fit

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
        rms,actual,_,errors,_=fit(samples,(1280,720),(9,6),28)
        self.assertLess(max(errors),.01)
        self.assertLess(rms,.01); np.testing.assert_allclose(actual,k,atol=1)

    def test_point_rms_shapes(self):
        a=np.array([[0.,0.],[10.,20.],[30.,40.]])
        b=a+np.array([3.,4.])
        self.assertAlmostEqual(point_rms(a,b.reshape(-1,1,2)),5.)
        self.assertEqual(point_rms(a,a.reshape(-1,1,2)),0.)
        with self.assertRaises(ValueError): point_rms(a,b[:1])

    def test_focus_modes(self):
        class Backend:
            def set(self,prop,value): return True
            def get(self,prop): return 2. if prop==cv2.CAP_PROP_AUTOFOCUS else 515.
        with self.assertRaises(RuntimeError): focus_settings(Backend(),'manual',None)
        self.assertFalse(focus_settings(Backend(),'external',None)['verified'])
        self.assertFalse(focus_settings(Backend(),'fixed',None)['verified'])

    def test_diversity_gate(self):
        s=Selector(limit=15)
        s.samples=[dict(cell=i%9,tilt='near_parallel',scale='medium') for i in range(15)]
        self.assertFalse(s.ready())
        s.samples[0].update(tilt='perspective',scale='small')
        s.samples[1].update(scale='large')
        self.assertTrue(s.ready())

    def test_proxy_bins(self):
        q=np.array([[0.,0.],[.4,0.],[.4,.3],[0.,.3]])
        self.assertEqual(view_bins(q,.12),('near_parallel','medium'))

    def test_robust_fit_keeps_coverage(self):
        from unittest.mock import patch
        samples=[dict(index=i,cell=i%4,tilt='near_parallel',scale='medium') for i in range(20)]
        errors=[3.]+[.2]*19
        good=(.2,None,None,[.2]*19,None)
        with patch('vision.video_calibration.fit',side_effect=[(.7,None,None,errors,None),good]):
            active,result,removed,initial,_=robust_fit(samples,(1280,720),(9,6),28.)
        self.assertEqual(len(active),19)
        self.assertEqual(removed[0]['frame_index'],0)
        self.assertEqual(initial,.7)
        self.assertEqual(result[0],.2)
