"""Offline video quality selection with a frozen temporal holdout.
No camera access, no activation. Same-video validation is not physical truth.
"""
import argparse
from pathlib import Path
from collections import Counter
import hashlib
import json
import math
import cv2
import numpy as np
from .video_calibration import Selector, fit, object_points, point_rms, save_result, write_png


def bins(s):
    return (('cell',s['cell']),('tilt',s['tilt']),('scale',s['scale']))


def coverage(samples):
    return {b for s in samples for b in bins(s)}


def distance(a,b):
    return float(min(np.sqrt(np.mean((a['q']-b['q'])**2)),
                     np.sqrt(np.mean((a['q']-np.roll(b['q'],2,axis=0))**2))))


def partition(index, block=100, guard=15):
    # Every fifth block is reserved, with guard frames on both sides.
    phase=(index-1)%(5*block)
    if 4*block+guard<=phase<5*block-guard: return 'holdout'
    if guard<=phase<4*block-guard: return 'train'
    return 'guard'


def pool_add(pool,s,limit=240):
    # Retain sharper near-duplicates only within the same joint condition.
    near=[x for x in pool if bins(x)==bins(s) and distance(x,s)<.018]
    if near:
        victim=min(near,key=lambda x:distance(x,s))
        if s['sharp']>victim['sharp']:
            pool[next(i for i,x in enumerate(pool) if x is victim)]=s
        return
    if len(pool)<limit:
        pool.append(s)
        return
    same=[(i,x) for i,x in enumerate(pool) if bins(x)==bins(s)]
    if same:
        i,x=min(same,key=lambda p:p[1]['sharp'])
        if s['sharp']>x['sharp']: pool[i]=s
    else:
        counts=Counter(bins(x) for x in pool)
        eligible=[(i,x) for i,x in enumerate(pool) if counts[bins(x)]>1]
        if eligible:
            i,_=min(eligible,key=lambda p:p[1]['sharp']); pool[i]=s


def select(pool,limit):
    remaining=list(pool); chosen=[]; counts=Counter()
    while remaining and len(chosen)<limit:
        def score(s):
            novelty=min((distance(s,x) for x in chosen),default=.1)
            return (sum(counts[b]==0 for b in bins(s)),
                    sum(1/(1+counts[b]) for b in bins(s))+
                    min(novelty,.15)*5+.12*math.log1p(s['sharp']))
        i=max(range(len(remaining)),key=lambda i:score(remaining[i]))
        s=remaining.pop(i)
        if any(distance(s,x)<.025 for x in chosen): continue
        chosen.append(s); counts.update(bins(s))
    return chosen


def replace_bad(chosen,pool,size,pattern,square,max_rounds=8):
    active=list(chosen); result=fit(active,size,pattern,square)
    history=[]; used={s['index'] for s in active}
    for _ in range(max_rounds):
        improved=False
        for i in np.argsort(result[3])[::-1][:5]:
            i=int(i); old=active[i]
            if result[3][i]<=.5: continue
            rest=active[:i]+active[i+1:]
            alternatives=[s for s in pool if s['index'] not in used and bins(s)==bins(old)
                          and all(distance(s,x)>=.025 for x in rest)]
            for s in sorted(alternatives,key=lambda x:x['sharp'],reverse=True)[:3]:
                trial=rest+[s]
                try: candidate=fit(trial,size,pattern,square)
                except (ValueError,cv2.error): continue
                if candidate[0]+.005<result[0]:
                    history.append(dict(removed=old['index'],added=s['index'],before=float(result[0]),after=float(candidate[0])))
                    active,result=trial,candidate; used.add(s['index']); improved=True; break
            if improved: break
        if not improved: break
    return active,result,history


def evaluate(samples,pattern,square,k,d):
    obj=object_points(pattern,square)
    # Estimate pose from alternating corners, score remaining corners only.
    mask=np.arange(len(obj))%2==0
    rows=[]
    for s in samples:
        p=s['corners'].reshape(-1,2)
        try:
            ok,r,t=cv2.solvePnP(obj[mask],p[mask].copy(),k,d,flags=cv2.SOLVEPNP_ITERATIVE)
            if not ok: raise ValueError('pose failed')
            xyz=(cv2.Rodrigues(r)[0]@obj.T+t.reshape(3,1)).T
            if np.min(xyz[:,2])<=0: raise ValueError('negative depth')
            projected,_=cv2.projectPoints(obj[~mask],r,t,k,d)
            error=point_rms(p[~mask],projected)
            if not math.isfinite(error): raise ValueError('nonfinite error')
            rows.append(dict(frame_index=s['index'],rms_px=error,region=s['cell']))
        except (ValueError,cv2.error):
            rows.append(dict(frame_index=s['index'],rms_px=None,region=s['cell']))
    good=[x['rms_px'] for x in rows if x['rms_px'] is not None]
    return dict(status='evaluated' if len(good)>=5 and len(good)==len(rows) else 'insufficient_or_failed',
                count=len(good),failed=len(rows)-len(good),rms_px=float(np.sqrt(np.mean(np.square(good)))) if good else None,
                rows=rows,scope='same_video_temporal_holdout_not_physical_truth')


def stability(samples,size,pattern,square,reference):
    # Training-only leave-one-temporal-block-out; never uses holdout.
    rows=[]
    for block in sorted({(x['index']-1)//100 for x in samples}):
        subset=[x for x in samples if (x['index']-1)//100!=block]
        try:
            _,k,d,_,_=fit(subset,size,pattern,square)
        except (ValueError,cv2.error): continue
        rows.append(dict(block=block,parameters=[float(k[0,0]),float(k[1,1]),float(k[0,2]),float(k[1,2])],distortion=d.reshape(-1).tolist()))
    ref=reference
    return dict(status='evaluated' if len(rows)>=3 else 'insufficient',
                parameter_order=['fx','fy','cx','cy'],runs=rows,
                max_abs_delta_px=np.max(np.abs(np.array([x['parameters'] for x in rows])-ref),axis=0).tolist() if rows else None)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--video',type=Path,required=True); p.add_argument('--out',type=Path,required=True)
    p.add_argument('--camera-id',required=True); p.add_argument('--limit',type=int,default=40)
    p.add_argument('--stride',type=int,default=5); p.add_argument('--blur',type=float,default=70.)
    p.add_argument('--baseline',type=Path)
    a=p.parse_args()
    if not a.video.is_file() or a.out.exists() or not 15<=a.limit<=60 or a.stride<1 or not math.isfinite(a.blur) or a.blur<0: p.error('Invalid input or output')
    pattern=(9,6); square=28.
    train=[]; hold=[]; counts=Counter(); size=None
    cap=cv2.VideoCapture(str(a.video))
    i=0
    try:
        if not cap.isOpened(): raise RuntimeError('Video open failed')
        while True:
            ok,frame=cap.read()
            if not ok: break
            i+=1
            if i%a.stride: continue
            group=partition(i)
            if group=='guard': continue
            detector=Selector(pattern,limit=1,blur=a.blur)
            status=detector.add(frame,i)
            counts[group+'_'+status]+=1
            if size is None: size=detector.size
            if detector.size!=size: raise ValueError('Mixed resolution')
            if status!='accepted': continue
            s=detector.samples[0]
            pool_add(train if group=='train' else hold,s,240 if group=='train' else 80)
            if i%100==0: print('Frame',i,'train pool',len(train),'holdout pool',len(hold),flush=True)
    finally: cap.release()
    chosen=select(train,a.limit)
    # Freeze holdout before any fit. Exclude near-duplicates against entire train pool.
    holdout=select([x for x in hold if all(distance(x,y)>=.025 for y in train)],20)
    initial=fit(chosen,size,pattern,square)
    active,result,history=replace_bad(chosen,train,size,pattern,square)
    rms,k,d,_,_=result
    evaluation=evaluate(holdout,pattern,square,k,d)
    initial_evaluation=evaluate(holdout,pattern,square,initial[1],initial[2])
    stable=stability(active,size,pattern,square,np.array([k[0,0],k[1,1],k[0,2],k[1,2]]))
    selector=Selector(pattern,a.limit,a.blur); selector.size=size; selector.samples=active
    metadata=dict(source='video_quality',focus_verified=False,decoded_frames=i,pool_counts=dict(train=len(train),holdout=len(hold)),scan_counts=dict(counts),
                  initial_selected=[x['index'] for x in chosen],initial_rms_px=float(initial[0]),replacement_history=history,
                  holdout_initial=initial_evaluation,holdout_final=evaluation,stability=stable,
                  partition='100-frame blocks; fifth reserved; 15-frame guards; near-duplicate exclusion',
                  thresholds='experimental_not_acceptance')
    report=save_result(a.out,selector,square,a.camera_id,a.baseline,metadata)
    for s in holdout: write_png(a.out/f"holdout_{s['index']:06d}.png",s['frame'])
    print('Training RMS:',report['rms_px'],'Holdout RMS:',evaluation['rms_px'],'Holdout count:',evaluation['count'])
    print('Stability:',stable['max_abs_delta_px'])


if __name__=='__main__': main()
