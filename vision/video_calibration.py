"""Experimental internal calibration; never activates a calibration or motion."""
import argparse
from collections import Counter
from pathlib import Path
import json
import time
import uuid
import math
import hashlib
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


def view_bins(q, area):
    # Perspective proxies, not physical angles or distances.
    edges=np.linalg.norm(q-np.roll(q,1,axis=0),axis=1)
    ratio=min(edges[0],edges[2])/max(edges[0],edges[2],1e-9)
    ratio=min(ratio,min(edges[1],edges[3])/max(edges[1],edges[3],1e-9))
    tilt='perspective' if ratio<.85 else 'near_parallel'
    scale='small' if area<.06 else 'medium' if area<.15 else 'large'
    return tilt,scale


def point_rms(observed, projected):
    a=np.asarray(observed).reshape(-1,2)
    b=np.asarray(projected).reshape(-1,2)
    if a.shape!=b.shape or not len(a): raise ValueError('Point mismatch')
    return float(np.sqrt(np.mean(np.sum((a-b)**2,axis=1))))


def focus_settings(backend, mode, focus):
    result={'mode':mode,'requested_focus':focus,'verified':False}
    if mode=='manual':
        result['af_set']=bool(backend.set(cv2.CAP_PROP_AUTOFOCUS,0))
        if focus is not None:
            result['focus_set']=bool(backend.set(cv2.CAP_PROP_FOCUS,focus))
    for name,prop in [('af_read',cv2.CAP_PROP_AUTOFOCUS),('focus_read',cv2.CAP_PROP_FOCUS)]:
        value=float(backend.get(prop))
        result[name]=value if math.isfinite(value) else None
    if mode=='manual' and (not result['af_set'] or result['af_read']!=0 or
        (focus is not None and (not result['focus_set'] or result['focus_read'] is None or abs(result['focus_read']-focus)>1))):
        raise RuntimeError('Focus control not confirmed; use --focus-mode external only after checking camera settings')
    return result


class Selector:
    def __init__(self, pattern=(9,6), limit=40, blur=70., novelty=.035):
        self.pattern=pattern
        self.limit=limit
        self.blur=blur
        self.novelty=novelty
        self.samples=[]
        self.rejected=Counter()
        self.size=None

    def add(self, frame, index, *, preserve=False):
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
        if not preserve and sharp<self.blur: return self.reject('blur')
        q,cell,area=describe(c,self.size,self.pattern)
        if not preserve and area<.015: return self.reject('small')
        if not preserve and any(min(np.sqrt(np.mean((q-s['q'])**2)),np.sqrt(np.mean((q-np.roll(s['q'],2,axis=0))**2)))<self.novelty for s in self.samples):
            return self.reject('duplicate')
        tilt,scale=view_bins(q,area)
        sample=dict(frame=frame.copy(),corners=c.astype(np.float32),q=q,cell=cell,area=area,sharp=sharp,index=index,tilt=tilt,scale=scale)
        if len(self.samples)>=self.limit:
            if preserve: return self.reject('limit')
            counts=Counter(x['cell'] for x in self.samples)
            # Replace a sample only when coverage or a missing proxy bin improves.
            missing=cell not in counts or tilt not in {x['tilt'] for x in self.samples} or scale not in {x['scale'] for x in self.samples}
            eligible=[x for x in self.samples if counts[x['cell']]>1 and sum(y['tilt']==x['tilt'] for y in self.samples)>1 and sum(y['scale']==x['scale'] for y in self.samples)>1]
            if not missing or not eligible: return self.reject('limit')
            victim=min(eligible,key=lambda x:x['sharp'])
            self.samples=[x for x in self.samples if x is not victim]
            self.rejected['replaced']+=1
        self.samples.append(sample)
        return 'accepted'

    def reject(self, reason):
        self.rejected[reason]+=1
        return reason

    def ready(self):
        return len(self.samples)>=self.limit and len(self.coverage())==9 and len({s['tilt'] for s in self.samples})==2 and len({s['scale'] for s in self.samples})==3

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
        errors.append(point_rms(p,projected))
    if not math.isclose(float(rms),float(np.sqrt(np.mean(np.square(errors)))),rel_tol=1e-3,abs_tol=1e-4):
        raise ValueError('Per-view RMS inconsistent with global RMS')
    fovx,fovy,*_=cv2.calibrationMatrixValues(k,size,0,0)
    return rms,k,d,errors,(fovx,fovy)


def robust_fit(samples,size,pattern,square):
    active=list(samples)
    initial=fit(active,size,pattern,square)
    current=initial
    removed=[]
    # At most 20% of original views; retain >=15 and original region coverage.
    for _ in range(len(samples)//5):
        errors=np.asarray(current[3])
        i=int(np.argmax(errors))
        cutoff=max(1.,float(np.median(errors)+3*1.4826*np.median(abs(errors-np.median(errors)))))
        if errors[i]<=cutoff or len(active)<=15: break
        trial=active[:i]+active[i+1:]
        if {x['cell'] for x in trial}!={x['cell'] for x in active}: break
        if any({x.get(key) for x in trial}!={x.get(key) for x in active} for key in ('tilt','scale')): break
        candidate=fit(trial,size,pattern,square)
        if candidate[0]>=current[0]: break
        removed.append(dict(frame_index=active[i]['index'],rms_before_removal=float(errors[i])))
        active,current=trial,candidate
    return active,current,removed,float(initial[0]),initial[3]


def save_result(out, selector, square, camera_id, baseline=None, metadata=None, remove_outliers=False):
    from .calibration import load_legacy_intrinsics
    original=list(selector.samples)
    if remove_outliers:
        active,result,removed,initial_rms,initial_errors=robust_fit(original,selector.size,selector.pattern,square)
    else:
        active=original
        result=fit(active,selector.size,selector.pattern,square)
        removed=[]; initial_rms=float(result[0]); initial_errors=result[3]
    rms,k,d,errors,fov=result
    w,h=selector.size
    old=None
    if baseline:
        old=load_legacy_intrinsics(baseline,camera_id=camera_id,calibration_id='baseline',expected_resolution=(w,h),max_rms_px=100.)
    out.mkdir(parents=True,exist_ok=False)
    rows=[]
    for s,e in zip(active,errors):
        name=f"frame_{s['index']:06d}.png"
        write_png(out/name,s['frame'])
        rows.append(dict(image=name,frame_index=s['index'],region=s['cell'],sharpness=s['sharp'],area_fraction=s['area'],tilt_proxy=s['tilt'],scale_proxy=s['scale'],rms_px=e))
    for sample in original:
        if any(x['frame_index']==sample['index'] for x in removed):
            write_png(out/f"excluded_{sample['index']:06d}.png",sample['frame'])
    path=out/'candidate.npz'
    np.savez(path,camera_matrix=k,dist_coeffs=d,image_width=w,image_height=h,rms=rms)
    load_legacy_intrinsics(path,camera_id=camera_id,calibration_id=out.name,expected_resolution=(w,h),max_rms_px=max(1.,float(rms)))
    raw=active[0]['frame']
    write_png(out/'comparison.png',np.hstack([raw,cv2.undistort(raw,k,d)]))
    report=dict(status='candidate_only',physical_accuracy='not_evaluated',camera_identity='user_declared',camera_id=camera_id,resolution=[w,h],pattern=selector.pattern,square_mm=square,rms_px=rms,matrix=k.tolist(),distortion=d.reshape(-1).tolist(),fov_deg=list(fov),coverage=selector.coverage(),rejected=dict(selector.rejected),images=rows,warnings=[])
    report.update(metadata=metadata or {},initial_rms_px=initial_rms,initial_image_errors=[dict(frame_index=x['index'],rms_px=e) for x,e in zip(original,initial_errors)],removed=removed,tilt_bins=sorted({x['tilt'] for x in active}),scale_bins=sorted({x['scale'] for x in active}),region_counts=dict(Counter(x['cell'] for x in active)))
    if not selector.ready(): report['warnings'].append('Full live diversity target not met')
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
    src.add_argument('--video',type=Path); src.add_argument('--camera',type=int); src.add_argument('--images',type=Path)
    p.add_argument('--camera-id',required=True); p.add_argument('--out',type=Path,required=True)
    p.add_argument('--width',type=int,default=1280); p.add_argument('--height',type=int,default=720)
    p.add_argument('--cols',type=int,default=9); p.add_argument('--rows',type=int,default=6); p.add_argument('--square',type=float,default=28.)
    p.add_argument('--limit',type=int,default=40); p.add_argument('--stride',type=int,default=5); p.add_argument('--blur',type=float,default=70.)
    p.add_argument('--focus',type=float); p.add_argument('--approve-camera',action='store_true'); p.add_argument('--baseline',type=Path)
    p.add_argument('--focus-mode',choices=['manual','external','fixed'],default='manual')
    p.add_argument('--record',type=Path,help='New AVI path for acquired live frames')
    p.add_argument('--remove-outliers',action='store_true')
    a=p.parse_args()
    if min(a.cols,a.rows)<3 or not 15<=a.limit<=100 or a.stride<1 or not math.isfinite(a.square) or a.square<=0 or not math.isfinite(a.blur) or a.blur<0 or min(a.width,a.height)<1: p.error('Invalid settings')
    if not a.camera_id.strip() or (a.focus is not None and not math.isfinite(a.focus)): p.error('Invalid camera settings')
    if a.out.exists(): p.error('Output already exists; choose a new directory')
    selector=Selector((a.cols,a.rows),a.limit,a.blur)
    if a.record is not None and (a.camera is None or a.record.suffix.lower()!='.avi' or a.record.exists()): p.error('Recording requires live camera and a new AVI path')
    if a.focus is not None and a.focus_mode!='manual': p.error('Focus value requires manual mode')
    metadata={'source':'images' if a.images is not None else 'video' if a.video is not None else 'live','focus_verified':False}
    if a.images is not None:
        paths=sorted(a.images.glob('frame_*.png'))
        if not paths or len(paths)>100: p.error('Need 1 to 100 saved frame PNGs')
        selector.limit=max(a.limit,len(paths))
        metadata['input_frames']=[]
        for path in paths:
            data=path.read_bytes()
            frame=cv2.imdecode(np.frombuffer(data,np.uint8),cv2.IMREAD_COLOR)
            if frame is None: raise ValueError('Image decode failed: '+path.name)
            index=int(path.stem.split('_')[-1])
            status=selector.add(frame,index,preserve=True)
            metadata['input_frames'].append(dict(name=path.name,sha256=hashlib.sha256(data).hexdigest(),status=status))
        report=save_result(a.out,selector,a.square,a.camera_id,a.baseline,metadata,a.remove_outliers)
        print('Candidate only:',report['rms_px'],report['fov_deg'])
        return
    source=cap=writer=None; live_backend=None; i=0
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
                nonlocal live_backend
                backend=opencv_backend(a.camera,cv2.CAP_DSHOW,(a.width,a.height))
                try:
                    metadata['focus_start']=focus_settings(backend,a.focus_mode,a.focus)
                    metadata['camera_index']=a.camera
                    metadata['focus_readback_changed']=False
                    print('Focus settings (physical lock unverified):',metadata['focus_start'])
                    live_backend=backend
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
            if source is not None and a.record is not None:
                if writer is None:
                    a.record.parent.mkdir(parents=True,exist_ok=True)
                    # Reserve the name before OpenCV opens it.
                    with a.record.open('xb'): pass
                    writer=cv2.VideoWriter(str(a.record),cv2.VideoWriter_fourcc(*'MJPG'),15.,(a.width,a.height))
                    if not writer.isOpened(): raise RuntimeError('Video writer open failed')
                    metadata['recording']={'name':a.record.name,'fps_nominal':15,'timing':'not_sensor_timestamps','codec':'MJPG'}
                writer.write(frame)
                metadata['recording']['frames_written_attempted']=i
            if live_backend is not None and i%a.stride==0:
                readings=focus_settings(live_backend,'external',None)
                start=metadata['focus_start']
                if (readings['af_read'],readings['focus_read'])!=(start['af_read'],start['focus_read']):
                    metadata['focus_readback_changed']=True
                    if a.focus_mode=='manual': raise RuntimeError('Focus readback changed during capture')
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
                cv2.putText(preview,f"Tilt bins: {len({x['tilt'] for x in selector.samples})}/2  Scale bins: {len({x['scale'] for x in selector.samples})}/3",(10,58),cv2.FONT_HERSHEY_SIMPLEX,.6,(0,255,0),2)
                cv2.imshow('Calibration - Q: finish, Esc: cancel',preview)
                key=cv2.waitKey(1)&255
                if key==27: return
                if key in (ord('q'),ord('Q')) or cv2.getWindowProperty('Calibration - Q: finish, Esc: cancel',cv2.WND_PROP_VISIBLE)<1: break
            if source is not None and selector.ready(): break
    finally:
        if writer is not None: writer.release()
        if cap is not None: cap.release()
        if source is not None:
            source.close(); cv2.destroyAllWindows()
    report=save_result(a.out,selector,a.square,a.camera_id,a.baseline,metadata,a.remove_outliers)
    print('Candidate only:',report['rms_px'],report['fov_deg'])


if __name__=='__main__': main()
