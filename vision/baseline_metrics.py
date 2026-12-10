"""Offline baseline evaluation; no camera, training or motion."""
import math
from .recognition_diagnostics import CLASSES, Hit
from .recognition_quality import Truth, evaluate, validate_hits, _box, _number
from .compare_detection import iou

FLOWERS = ("Front_of_SBflower","Back_of_SBflower")
GROUPS = {"flower":FLOWERS, **{c:(c,) for c in CLASSES}}

def validate_labels(doc, frame):
    if (doc.get("complete") is not True or doc.get("image_sha256") != frame.stamp.frame_id
            or tuple(doc.get("resolution",())) != frame.stamp.resolution):
        raise ValueError("complete labels for exact raw image required")
    rows=doc.get("objects")
    if not isinstance(rows,list):
        raise ValueError("objects required")
    checked=[]
    for row in rows:
        name=row["name"]
        if name not in CLASSES:
            raise ValueError("unknown class")
        box=_box(row["box"],frame.stamp.resolution)
        center=row.get("center")
        if name=="pistil":
            if not isinstance(center,(list,tuple)) or len(center)!=2:
                raise ValueError("independent pistil center required")
            center=tuple(map(_number,center))
            if not (box[0]<=center[0]<=box[2] and box[1]<=center[1]<=box[3]):
                raise ValueError("center outside box")
        else:
            if center is not None:
                raise ValueError("flower center not evaluated")
            center=((box[0]+box[2])/2,(box[1]+box[3])/2)
        item=(name,Truth(box,center))
        if item in checked:
            raise ValueError("duplicate truth")
        checked.append(item)
    return tuple(checked)

def score_image(hits,truths,resolution):
    hits=validate_hits(hits,resolution)
    result={}
    for group,names in GROUPS.items():
        pred=[h for h in hits if h.name in names]
        truth=[t for n,t in truths if n in names]
        score=evaluate(tuple(Hit("pistil",h.box,h.confidence,h.origin) for h in pred),
                       truth,resolution,match_iou=.5)
        score["duplicate_fp_candidates"]=sum(
            any(iou(pred[i].box,t.box)>=.5 for t in truth)
            for i in score["false_positive_indices"])
        if group!="pistil":
            for k in ("center_mean_px","center_rmse_px","center_max_px"):
                score.pop(k)
            for m in score["matches"]:
                m.pop("center_error_px")
        result[group]=score
    return result

def aggregate(rows):
    result={}
    for group in GROUPS:
        scores=[r[group] for r in rows]
        tp,fp,fn=(sum(s[k] for s in scores) for k in ("tp","fp","fn"))
        item={"tp":tp,"fp":fp,"fn":fn,
              "precision":tp/(tp+fp) if tp+fp else None,
              "recall":tp/(tp+fn) if tp+fn else None,
              "duplicate_fp_candidates":sum(s["duplicate_fp_candidates"] for s in scores)}
        if group=="pistil":
            errors=[m["center_error_px"] for s in scores for m in s["matches"]]
            item.update(center_mean_px=sum(errors)/len(errors) if errors else None,
                        center_rmse_px=math.sqrt(sum(e*e for e in errors)/len(errors)) if errors else None,
                        center_max_px=max(errors) if errors else None)
        result[group]=item
    return result
