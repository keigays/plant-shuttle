import unittest
import numpy as np
import cv2
from vision.video_calibration import object_points
from vision.video_calibration_quality import partition,pool_add,select,coverage,evaluate,replace_bad

def sample(i,sharp=100.,cell=0,offset=0.):
    return dict(index=i,sharp=sharp,cell=cell,tilt='near_parallel',scale='medium',
                q=np.array([[0.,0.],[.2,0.],[.2,.2],[0.,.2]])+offset)

class QualityTests(unittest.TestCase):
    def test_partition(self):
        self.assertEqual(partition(1),'guard')
        self.assertEqual(partition(101),'train')
        self.assertEqual(partition(430),'holdout')
        self.assertEqual(partition(500),'guard')
        self.assertEqual(partition(930),'holdout')

    def test_pool_replaces_sharper_duplicate(self):
        pool=[sample(1),sample(2,offset=.3)]
        pool_add(pool,sample(3,200.,offset=.3))
        self.assertEqual([s['index'] for s in pool],[1,3])

    def test_pool_preserves_joint_conditions(self):
        pool=[sample(1,500.)]
        pool_add(pool,sample(2,100.,cell=1))
        self.assertEqual(len(pool),2)

    def test_select_diverse(self):
        pool=[sample(1,1000.),sample(2,900.,offset=.05),sample(3,100.,cell=1,offset=.3)]
        self.assertEqual({x['cell'] for x in select(pool,2)},{0,1})

    def test_holdout_projection(self):
        obj=object_points((9,6),28.)
        k=np.array([[1000.,0,640],[0,1000.,360],[0,0,1]])
        d=np.zeros(5)
        rows=[]
        for i in range(5):
            p,_=cv2.projectPoints(obj,np.array([.1,.2,.03]),np.array([-110.,-70.,700.+i*20]),k,d)
            rows.append(dict(index=i,cell=i,corners=p))
        result=evaluate(rows,(9,6),28.,k,d)
        self.assertEqual(result['status'],'evaluated')
        self.assertLess(result['rms_px'],.01)
        self.assertEqual(evaluate([], (9,6),28.,k,d)['status'],'insufficient_or_failed')

    def test_replacement(self):
        from unittest.mock import patch
        chosen=[sample(1),sample(2,cell=1,offset=.3)]
        spare=sample(3,300.,offset=.05)
        with patch('vision.video_calibration_quality.fit',side_effect=[(1.,None,None,[1.2,.2],None),(.4,None,None,[.2,.4],None)]):
            active,result,history=replace_bad(chosen,chosen+[spare],(1280,720),(9,6),28.)
        self.assertEqual({s['index'] for s in active},{2,3})
        self.assertEqual(coverage(active),coverage(chosen))
        self.assertEqual(len(history),1)
