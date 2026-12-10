"""Experimental internal calibration; never activates a calibration or motion."""
import argparse
from collections import Counter
from pathlib import Path
import json
import time
import uuid
import math
import numpy as np
import cv2


def object_points(pattern, square):
    p = np.zeros((pattern[0]*pattern[1], 3), np.float32)
    p[:, :2] = np.mgrid[:pattern[0], :pattern[1]].T.reshape(-1, 2)*square
    return p


def describe(corners, size, pattern):
    w,h = size
    p = corners.reshape(-1,2).astype(float)
    grid = p.reshape(pattern[1],pattern[0],2)
    q = grid[[0,0,-1,-1],[0,-1,-1,0]] / [w,h]
    center = p.mean(0)/[w,h]
    area = abs(cv2.contourArea(q.astype(np.float32)))
    cell = min(2,int(center[0]*3))+3*min(2,int(center[1]*3))
    return q, cell, area


class Selector:
    def __init__(self, pattern=(9,6), limit=40, blur=70., novelty=.035):
        self.pattern=pattern
        self.limit=limit
        self.blur=blur
        self.novelty=novelty
        self.samples=[]
        self.rejected=Counter()
        self.size=None

    def add(self, frame, index):
        h,w=frame.shape[:2]
        if self.size is None: self.size=(w,h)
        if self.size != (w,h): raise ValueError('Mixed resolutions')
        gray=cv2.cvtColor(frame,cv2.COLOR_BGR2GRAY)
        ok,c=cv2.findChessboardCornersSB(gray,self.pattern)
        if not ok or c is None or len(c)!=self.pattern[0]*self.pattern[1]:
            return self.reject('corners')
        p=c.reshape(-1,2)
        if not np.isfinite(p).all() or (p.min(0)<3).any() or (p.max(0)>[w-4,h-4]).any():
            return self.reject('edge')
        x,y,bw,bh=cv2.boundingRect(p.astype(np.float32))
        sharp=float(cv2.Laplacian(gray[y:y+bh,x:x+bw],cv2.CV_64F).var())
        if sharp<self.blur: return self.reject('blur')
        q,cell,area=describe(c,self.size,self.pattern)
        if area<.015: return self.reject('small')
        if any(min(np.sqrt(np.mean((q-s['q'])**2)),np.sqrt(np.mean((q-np.roll(s['q'],2,axis=0))**2)))<self.novelty for s in self.samples):
            return self.reject('duplicate')
        if len(self.samples)>=self.limit: return self.reject('limit')
        self.samples.append(dict(frame=frame.copy(),corners=c.astype(np.float32),q=q,cell=cell,area=area,sharp=sharp,index=index))
        return 'accepted'

    def reject(self, reason):
        self.rejected[reason]+=1
        return reason

    def coverage(self):
        return sorted({s['cell'] for s in self.samples})


def fit(samples, size, pattern, square):
    obj=object_points(pattern,square)
    if len(samples)<15: raise ValueError('Need at least 15 distinct views')
    if len({s['cell'] for s in samples})<4: raise ValueError('Need at least 4 board-center regions')
    points=[s['corners'] for s in samples]
    rms,k,d,rv,tv=cv2.calibrateCamera([obj.copy() for _ in points],points,size,None,None)
    if not all(np.isfinite(x).all() for x in (k,d,np.array(rms))) or min(k[0,0],k[1,1])<=0 or d.size!=5:
        raise ValueError('Invalid calibration')
    errors=[]
    for p,r,t in zip(points,rv,tv):
        projected,_=cv2.projectPoints(obj,r,t,k,d)
        errors.append(float(np.sqrt(np.mean(np.sum((p-projected)**2,axis=2)))))
    fovx,fovy,*_=cv2.calibrationMatrixValues(k,size,0,0)
    return rms,k,d,errors,(fovx,fovy)


def save_result(out, selector, square, camera_id, baseline=None):
    from .calibration import load_legacy_intrinsics
    rms,k,d,errors,fov=fit(selector.samples,selector.size,selector.pattern,square)
    w,h=selector.size
    old=None
    if baseline:
        old=load_legacy_intrinsics(baseline,camera_id=camera_id,calibration_id='baseline',expected_resolution=(w,h),max_rms_px=100.)
    out.mkdir(parents=True,exist_ok=False)
    rows=[]
    for s,e in zip(selector.samples,errors):
        name=f"frame_{s['index']:06d}.png"
        write_png(out/name,s['frame'])
        rows.append(dict(image=name,frame_index=s['index'],region=s['cell'],sharpness=s['sharp'],area_fraction=s['area'],rms_px=e))
    path=out/'candidate.npz'
    np.savez(path,camera_matrix=k,dist_coeffs=d,image_width=w,image_height=h,rms=rms)
    load_legacy_intrinsics(path,camera_id=camera_id,calibration_id=out.name,expected_resolution=(w,h),max_rms_px=max(1.,float(rms)))
    raw=selector.samples[0]['frame']
    write_png(out/'comparison.png',np.hstack([raw,cv2.undistort(raw,k,d)]))
    report=dict(status='candidate_only',physical_accuracy='not_evaluated',camera_identity='user_declared',camera_id=camera_id,resolution=[w,h],pattern=selector.pattern,square_mm=square,rms_px=rms,matrix=k.tolist(),distortion=d.reshape(-1).tolist(),fov_deg=list(fov),coverage=selector.coverage(),rejected=dict(selector.rejected),images=rows,warnings=[])
    if rms>.5: report['warnings'].append('RMS exceeds provisional 0.5 px target')
    if len(selector.coverage())<9: report['warnings'].append('Not all board-center regions sampled')
    if old is not None:
        report['baseline']={'rms_px':old.rms_px,'fx':old.intrinsics.fx,'fy':old.intrinsics.fy,'identity':'unverified'}
    (out/'report.json').write_text(json.dumps(report,indent=2,allow_nan=False),encoding='utf-8')
    (out/'report.md').write_text(f'# Internal calibration candidate\n\nRMS: {rms:.4f} px\n\nFOV: {fov[0]:.2f} x {fov[1]:.2f} degrees\n\nViews: {len(rows)}; regions: {len(selector.coverage())}/9\n\nPhysical accuracy not evaluated. Do not activate automatically.\n\n![Raw / corrected](comparison.png)\n\n'+ '\n'.join(f"- {r['image']}: {r['rms_px']:.3f} px" for r in rows),encoding='utf-8')
    return report


def write_png(path, image):
    ok,encoded=cv2.imencode('.png',image)
    if not ok: raise IOError('PNG encoding failed')
    path.write_bytes(encoded.tobytes())


def main():
    p=argparse.ArgumentParser(description=__doc__)
    src=p.add_mutually_exclusive_group(required=True)
    src.add_argument('--video',type=Path); src.add_argument('--camera',type=int)
    p.add_argument('--camera-id',required=True); p.add_argument('--out',type=Path,required=True)
    p.add_argument('--width',type=int,default=1280); p.add_argument('--height',type=int,default=720)
    p.add_argument('--cols',type=int,default=9); p.add_argument('--rows',type=int,default=6); p.add_argument('--square',type=float,default=28.)
    p.add_argument('--limit',type=int,default=40); p.add_argument('--stride',type=int,default=5); p.add_argument('--blur',type=float,default=70.)
    p.add_argument('--focus',type=float); p.add_argument('--approve-camera',action='store_true'); p.add_argument('--baseline',type=Path)
    a=p.parse_args()
    if min(a.cols,a.rows)<3 or not 15<=a.limit<=100 or a.stride<1 or not math.isfinite(a.square) or a.square<=0 or not math.isfinite(a.blur) or a.blur<0 or min(a.width,a.height)<1: p.error('Invalid settings')
    if not a.camera_id.strip() or (a.focus is not None and not math.isfinite(a.focus)): p.error('Invalid camera settings')
    if a.out.exists(): p.error('Output already exists; choose a new directory')
    selector=Selector((a.cols,a.rows),a.limit,a.blur)
    source=cap=None; i=0
    try:
        if a.video is not None:
            if not a.video.is_file(): p.error('Video file not found')
            cap=cv2.VideoCapture(str(a.video))
            if not cap.isOpened(): raise RuntimeError('Video open failed')
        else:
            if not a.approve_camera: p.error('Explicit camera approval required')
            from .camera import CameraSource,opencv_backend
            source=CameraSource(camera_id=a.camera_id,resolution=(a.width,a.height),source_epoch=uuid.uuid4().hex)
            def factory():
                backend=opencv_backend(a.camera,cv2.CAP_DSHOW,(a.width,a.height))
                try:
                    if not backend.set(cv2.CAP_PROP_AUTOFOCUS,0): raise RuntimeError('Cannot disable autofocus')
                    if a.focus is not None and not backend.set(cv2.CAP_PROP_FOCUS,a.focus): raise RuntimeError('Cannot set focus')
                    print('Reported AF/focus:',backend.get(cv2.CAP_PROP_AUTOFOCUS),backend.get(cv2.CAP_PROP_FOCUS))
                    return backend
                except Exception:
                    backend.release(); raise
            source.open(factory,approved=True)
        status='waiting'
        while True:
            if cap is not None:
                ok,frame=cap.read()
                if not ok: break
            else:
                frame=source.capture(environment_revision='calibration_candidate',deadline=time.monotonic()+5).image()
            i+=1
            if i%a.stride==0:
                status=selector.add(frame,i)
                print(f'Frame {i}: {status}; {len(selector.samples)}/{a.limit}; regions {selector.coverage()}')
            if source is not None:
                preview=frame.copy(); missing=sorted(set(range(9))-set(selector.coverage()))
                cv2.putText(preview,f'{len(selector.samples)}/{a.limit} {status} missing regions: {missing}',(10,30),cv2.FONT_HERSHEY_SIMPLEX,.6,(0,255,0),2)
                h,w=preview.shape[:2]
                for n in range(9):
                    x,y=(n%3)*w//3,(n//3)*h//3
                    cv2.rectangle(preview,(x,y),((n%3+1)*w//3-1,(n//3+1)*h//3-1),(0,0,255) if n in missing else (0,255,0),1)
                cv2.imshow('Calibration - Q: finish, Esc: cancel',preview)
                key=cv2.waitKey(1)&255
                if key==27: return
                if key in (ord('q'),ord('Q')) or cv2.getWindowProperty('Calibration - Q: finish, Esc: cancel',cv2.WND_PROP_VISIBLE)<1: break
            if len(selector.samples)>=a.limit: break
    finally:
        if cap is not None: cap.release()
        if source is not None:
            source.close(); cv2.destroyAllWindows()
    report=save_result(a.out,selector,a.square,a.camera_id,a.baseline)
    print('Candidate only:',report['rms_px'],report['fov_deg'])


if __name__=='__main__': main()
