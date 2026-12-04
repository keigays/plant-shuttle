"""Offline pistil-only quality evaluation; never produces motion targets."""
import math
from dataclasses import dataclass
from .recognition_diagnostics import Hit
from .compare_detection import iou

VALIDATION_SIZE=1280
VALIDATION_CONFIDENCE=.25

@dataclass(frozen=True)
class Truth:
    box: tuple
    center: tuple

def _number(v):
    if type(v) not in (int,float) or not math.isfinite(v):
        raise ValueError("finite number required")
    return float(v)

def _box(v,resolution):
    if not isinstance(v,(tuple,list)) or len(v)!=4:
        raise ValueError("box requires four coordinates")
    a,b,c,d=map(_number,v)
    w,h=resolution
    if not (0<=a<c<=w and 0<=b<d<=h):
        raise ValueError("box outside source image")
    return (a,b,c,d)

def _resolution(v):
    if not isinstance(v,(tuple,list)) or len(v)!=2 or any(type(n) is not int or n<=0 for n in v):
        raise ValueError("positive integer resolution required")
    return tuple(v)

def _threshold(v):
    v=_number(v)
    if not 0<v<=1: raise ValueError("threshold outside (0,1]")
    return v

def validate_hits(hits,resolution):
    resolution=_resolution(resolution)
    result=[]
    for h in hits:
        if type(h) is not Hit or h.name not in ("pistil","Front_of_SBflower","Back_of_SBflower"):
            raise ValueError("unknown hit")
        box=_box(h.box,resolution)
        confidence=_number(h.confidence)
        if not 0<=confidence<=1 or not isinstance(h.origin,str) or not h.origin:
            raise ValueError("invalid hit metadata")
        result.append(Hit(h.name,box,confidence,h.origin))
    return tuple(result)

def suppress(hits,resolution,*,iou_threshold,center_ratio):
    """Conservative experimental NMS: both IoU and relative center proximity.
    Preserve source indices and all rejected candidates for audit.
    Non-pistil detections are untouched. No transitive clustering.
    """
    hits=validate_hits(hits,resolution)
    iou_threshold=_threshold(iou_threshold)
    center_ratio=_threshold(center_ratio)
    order=sorted((i for i,h in enumerate(hits) if h.name=="pistil"),
                 key=lambda i:(-hits[i].confidence,i))
    kept=[]
    rejected=[]
    for i in order:
        h=hits[i]
        for j in kept:
            k=hits[j]
            overlap=iou(h.box,k.box)
            distance=math.dist(h.center,k.center)
            scale=min(h.box[2]-h.box[0],h.box[3]-h.box[1],
                      k.box[2]-k.box[0],k.box[3]-k.box[1])
            if overlap>=iou_threshold and distance<=center_ratio*scale:
                rejected.append({"index":i,"kept_index":j,"iou":overlap,
                                 "center_distance_px":distance})
                break
        else:
            kept.append(i)
    indices=sorted(kept+[i for i,h in enumerate(hits) if h.name!="pistil"])
    return tuple(indices),tuple(rejected)

def evaluate(hits,truths,resolution,*,match_iou):
    """Confidence-ranked, one-to-one IoU matching, independently marked centers."""
    hits=validate_hits(hits,resolution)
    threshold=_threshold(match_iou)
    checked=[]
    for t in truths:
        if type(t) is not Truth: raise ValueError("Truth required")
        box=_box(t.box,resolution)
        if not isinstance(t.center,(list,tuple)) or len(t.center)!=2:
            raise ValueError("center requires two coordinates")
        x,y=map(_number,t.center)
        if not (box[0]<=x<=box[2] and box[1]<=y<=box[3]):
            raise ValueError("truth center outside box")
        checked.append(Truth(box,(x,y)))
    order=sorted((i for i,h in enumerate(hits) if h.name=="pistil"),
                 key=lambda i:(-hits[i].confidence,i))
    unmatched=set(range(len(checked)))
    matches=[]
    fp=[]
    for i in order:
        candidates=sorted(((iou(hits[i].box,checked[j].box),j) for j in unmatched),
                          key=lambda p:(-p[0],p[1]))
        if not candidates or candidates[0][0]<threshold:
            fp.append(i)
            continue
        score,j=candidates[0]
        unmatched.remove(j)
        matches.append({"prediction_index":i,"truth_index":j,"iou":score,
                        "center_error_px":math.dist(hits[i].center,checked[j].center)})
    tp=len(matches)
    errors=[m["center_error_px"] for m in matches]
    return {"tp":tp,"fp":len(fp),"fn":len(unmatched),
            "precision":tp/len(order) if order else None,
            "recall":tp/len(checked) if checked else None,
            "center_mean_px":sum(errors)/tp if tp else None,
            "center_rmse_px":math.sqrt(sum(e*e for e in errors)/tp) if tp else None,
            "center_max_px":max(errors) if tp else None,
            "matches":matches,"false_positive_indices":fp,
            "missed_truth_indices":sorted(unmatched)}
