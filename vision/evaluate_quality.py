"""Compare saved report predictions before/after suppression with optional truth.
No camera, model loading, calibration, or actuator access.
"""
import argparse
import json
from pathlib import Path
from .evaluation import read_image
from .recognition_diagnostics import Hit
from .recognition_quality import Truth,suppress,evaluate,VALIDATION_SIZE,VALIDATION_CONFIDENCE

def assess(report,frame,labels,*,iou_threshold,center_ratio,match_iou):
    if report.get("image_sha256")!=frame.stamp.frame_id:
        raise ValueError("report does not match source image")
    resolution=frame.stamp.resolution
    truths=None
    if labels is not None:
        if labels.get("image_sha256")!=frame.stamp.frame_id or tuple(labels.get("resolution",()))!=resolution or labels.get("complete_pistil_annotation") is not True:
            raise ValueError("complete annotation for exact source required")
        if not isinstance(labels.get("pistils"),list):
            raise ValueError("pistils array required")
        truths=tuple(Truth(tuple(t["box"]),tuple(t["center"])) for t in labels["pistils"])
    trials=[t for t in report["trials"] if t["method"]=="full" and t["size"]==VALIDATION_SIZE and t["confidence"]==VALIDATION_CONFIDENCE]
    if len(trials)!=1: raise ValueError("exactly one provisional validation trial required")
    hits=tuple(Hit(h["name"],tuple(h["box"]),h["confidence"],h["origin"]) for h in trials[0]["hits"])
    indices,rejected=suppress(hits,resolution,iou_threshold=iou_threshold,center_ratio=center_ratio)
    kept=tuple(hits[i] for i in indices)
    result={"status":"diagnostic_only","image_sha256":frame.stamp.frame_id,
            "resolution":resolution,"size":VALIDATION_SIZE,"confidence":VALIDATION_CONFIDENCE,
            "iou_threshold":iou_threshold,"center_ratio":center_ratio,"match_iou":match_iou,
            "before_pistil_count":sum(h.name=="pistil" for h in hits),
            "after_pistil_count":sum(h.name=="pistil" for h in kept),
            "retained_source_indices":indices,"suppression_candidates":rejected,
            "accuracy":"not_evaluated","before":None,"after":None}
    if truths is not None:
        result["before"]=evaluate(hits,truths,resolution,match_iou=match_iou)
        result["after"]=evaluate(kept,truths,resolution,match_iou=match_iou)
        result["accuracy"]="annotation_relative_only"
    return result

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--report",type=Path,required=True)
    p.add_argument("--image",type=Path,required=True)
    p.add_argument("--labels",type=Path)
    p.add_argument("--iou-threshold",type=float,default=.5)
    p.add_argument("--center-ratio",type=float,default=.25)
    p.add_argument("--match-iou",type=float,default=.5)
    a=p.parse_args()
    frame=read_image(a.image)
    report=json.loads(a.report.read_text(encoding="utf-8-sig"))
    labels=json.loads(a.labels.read_text(encoding="utf-8-sig")) if a.labels else None
    print(json.dumps(assess(report,frame,labels,iou_threshold=a.iou_threshold,
                            center_ratio=a.center_ratio,match_iou=a.match_iou),indent=2,allow_nan=False))

if __name__=="__main__":
    main()
