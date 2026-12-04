"""Experimental recognition methods; never produces motion targets."""
from dataclasses import dataclass
import math
from itertools import combinations
from .compare_detection import iou
from .detection import _names
from .models import finite, vector
from .camera import CapturedFrame

CLASSES=("Back_of_SBflower","Front_of_SBflower","pistil")
SIZES=(640,960,1280)

@dataclass(frozen=True)
class Hit:
    name: str
    box: tuple
    confidence: float
    origin: str

    @property
    def center(self):
        a,b,c,d=self.box
        return ((a+c)/2,(b+d)/2)

def infer(model,image,*,size,confidence,device,origin="full"):
    if size not in SIZES or not 0<finite(confidence)<=1:
        raise ValueError("invalid diagnostic settings")
    if device!="cpu" and not (device.startswith("cuda:") and device[5:].isdigit()):
        raise ValueError("explicit device required")
    names=_names(model.names)
    if len(names)!=3 or set(names.values())!=set(CLASSES):
        raise ValueError("unexpected model classes")
    results=model.predict(source=image.copy(),imgsz=size,conf=confidence,device=device,
                          verbose=False,save=False,stream=False)
    if len(results)!=1:
        raise ValueError("expected one prediction")
    result=results[0]
    h,w=image.shape[:2]
    if _names(result.names)!=names or tuple(result.orig_shape)!=(h,w) or result.boxes is None:
        raise ValueError("invalid prediction response")
    hits=[]
    for box in result.boxes:
        xy=vector(box.xyxy[0].tolist(),4)
        c=finite(box.cls[0].item())
        score=finite(box.conf[0].item())
        if not c.is_integer() or int(c) not in names or not 0<=score<=1:
            raise ValueError("invalid prediction values")
        a,b,d,e=xy
        if not (0<=a<d<=w and 0<=b<e<=h):
            raise ValueError("invalid bounding box")
        if score>=confidence:
            hits.append(Hit(names[int(c)],xy,score,origin))
    return tuple(hits)

def tiles(width,height,*,tile_size,overlap):
    if type(tile_size) is not int or tile_size<=0 or type(overlap) is not int or not 0<=overlap<tile_size:
        raise ValueError("invalid tile geometry")
    def starts(length):
        end=max(0,length-tile_size)
        return sorted(set(range(0,end+1,tile_size-overlap))|{end})
    return tuple((x,y,min(width,x+tile_size),min(height,y+tile_size))
                 for y in starts(height) for x in starts(width))

def translate(hit,x,y):
    a,b,c,d=hit.box
    return Hit(hit.name,(a+x,b+y,c+x,d+y),hit.confidence,hit.origin)

def overlapping(hits):
    return [{"indices":[i,j],"class":a.name,"iou":iou(a.box,b.box),
             "center_distance_px":math.dist(a.center,b.center)}
            for (i,a),(j,b) in combinations(enumerate(hits),2)
            if a.name==b.name and iou(a.box,b.box)>0]

def run_method(model,frame,*,method,size,confidence,device,tile_size=640,overlap=160,padding=0.15):
    if type(frame) is not CapturedFrame:
        raise TypeError("captured frame required")
    image=frame.image()
    h,w=image.shape[:2]
    def run(im,origin):
        return infer(model,im,size=size,confidence=confidence,device=device,origin=origin)
    if method=="full":
        return run(image,"full")
    if method=="tiles":
        hits=[]
        for i,(x,y,x1,y1) in enumerate(tiles(w,h,tile_size=tile_size,overlap=overlap)):
            hits.extend(translate(a,x,y) for a in run(image[y:y1,x:x1],f"tile:{i}"))
        return tuple(hits)
    if method=="two-stage":
        if not 0<=finite(padding)<=1:
            raise ValueError("invalid crop padding")
        initial=run(image,"full")
        hits=[a for a in initial if a.name!="pistil"]
        for i,a in enumerate(initial):
            if a.name!="Front_of_SBflower":
                continue
            x,y,x1,y1=a.box
            px,py=(x1-x)*padding,(y1-y)*padding
            l,t=max(0,math.floor(x-px)),max(0,math.floor(y-py))
            r,b=min(w,math.ceil(x1+px)),min(h,math.ceil(y1+py))
            hits.extend(translate(v,l,t) for v in run(image[t:b,l:r],f"crop:{i}") if v.name=="pistil")
        return tuple(hits)
    raise ValueError("unknown method")

def draw(frame,hits,*,title="DIAGNOSTIC ONLY"):
    import cv2
    import numpy as np
    im=frame.image().copy()
    h,w=im.shape[:2]
    colors={CLASSES[0]:(255,130,40),CLASSES[1]:(0,220,255),CLASSES[2]:(0,220,0)}
    for i,a in enumerate(hits):
        x,y,x1,y1=a.box
        color=colors[a.name]
        cv2.rectangle(im,(round(x),round(y)),(min(w-1,round(x1)),min(h-1,round(y1))),color,2)
        u,v=a.center
        cv2.drawMarker(im,(min(w-1,round(u)),min(h-1,round(v))),color,cv2.MARKER_CROSS,12,2)
        label=f"{i} {a.name} {a.confidence:.2f}"
        (tw,th),_=cv2.getTextSize(label,cv2.FONT_HERSHEY_SIMPLEX,.45,1)
        lx=max(0,min(w-tw-6,round(x)))
        ly=max(th+4,min(h-4,round(y)-3))
        cv2.rectangle(im,(lx,ly-th-3),(min(w-1,lx+tw+5),ly+3),(15,15,15),-1)
        cv2.putText(im,label,(lx+2,ly),cv2.FONT_HERSHEY_SIMPLEX,.45,color,1,cv2.LINE_AA)
    panel=np.zeros((max(h,150),w+390,3),np.uint8)
    panel[:h,:w]=im
    lines=[title,"NO MOTION / counts are not accuracy"]+[f"{n}: {sum(a.name==n for a in hits)}" for n in CLASSES]+["1/2/3: size  S: raw save  Q: quit"]
    for i,line in enumerate(lines):
        cv2.putText(panel,line,(w+10,22+i*23),cv2.FONT_HERSHEY_SIMPLEX,.48,(230,230,230),1,cv2.LINE_AA)
    return panel

def save_raw(path,frame):
    import cv2
    ok,data=cv2.imencode(".png",frame.image())
    if not ok:
        raise ValueError("PNG encoding failed")
    with path.open("xb") as f:
        f.write(data.tobytes())
