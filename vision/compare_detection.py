"""Offline comparison of inference settings; never opens a camera."""
import argparse
import json
import math
from itertools import combinations
from pathlib import Path
from time import perf_counter
from .evaluation import read_image, digest, render_detections
from .evaluate_saved import KNOWN_SHA
from .detection import FlowerDetector

class SizedModel:
    def __init__(self, model, size):
        if type(size) is not int or size < 32 or size % 32:
            raise ValueError("imgsz must be a positive multiple of 32")
        self.model, self.size = model, size
        self.names = model.names

    def predict(self, **kwargs):
        return self.model.predict(imgsz=self.size, **kwargs)

def iou(a,b):
    x=max(0,min(a[2],b[2])-max(a[0],b[0]))
    y=max(0,min(a[3],b[3])-max(a[1],b[1]))
    inter=x*y
    return inter/((a[2]-a[0])*(a[3]-a[1])+(b[2]-b[0])*(b[3]-b[1])-inter)

def suspicious_pairs(detections):
    return [{"ids":[a.detection_id,b.detection_id],
             "iou":iou(a.bbox_xyxy_px,b.bbox_xyxy_px),
             "center_distance_px":math.dist(a.center_uv_px,b.center_uv_px)}
            for a,b in combinations(detections,2)
            if iou(a.bbox_xyxy_px,b.bbox_xyxy_px)>0]

def compare(frame,model,*,sizes,thresholds,device):
    for size in sizes:
        for conf in thresholds:
            detector=FlowerDetector(SizedModel(model,size),class_name="pistil",device=device,confidence=conf)
            start=perf_counter()
            ds=detector.detect(frame)
            elapsed=perf_counter()-start
            yield {"imgsz":size,"confidence":conf,"count":len(ds),
                   "elapsed_s":elapsed,"overlapping_pairs":suspicious_pairs(ds),
                   "detections":[{"id":d.detection_id,"bbox":d.bbox_xyxy_px,
                     "center":d.center_uv_px,"confidence":d.confidence} for d in ds]},ds

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--weights",type=Path,required=True)
    p.add_argument("--image",type=Path,required=True)
    p.add_argument("--distance-mm",type=float,required=True)
    p.add_argument("--sizes",type=int,nargs="+",required=True)
    p.add_argument("--thresholds",type=float,nargs="+",required=True)
    p.add_argument("--device",required=True)
    p.add_argument("--output-name",required=True)
    p.add_argument("--trusted-local-weights",action="store_true",required=True)
    a=p.parse_args()
    if not math.isfinite(a.distance_mm) or a.distance_mm<=0:
        raise ValueError("measured distance required")
    if digest(a.weights)!=KNOWN_SHA or a.weights.suffix.lower()!=".pt":
        raise ValueError("unexpected weights")
    if not a.output_name.isascii() or not a.output_name.replace("-","").replace("_","").isalnum():
        raise ValueError("simple new output directory name required")
    root=Path.cwd().resolve()/"my_test_images"
    if root.resolve()!=root or not root.is_dir():
        raise ValueError("local output root required")
    out=root/a.output_name
    frame=read_image(a.image)
    from ultralytics import YOLO
    import cv2
    model=YOLO(str(a.weights.resolve()),task="detect")
    out.mkdir(exist_ok=False)
    results=[]
    for n,(row,ds) in enumerate(compare(frame,model,sizes=a.sizes,thresholds=a.thresholds,device=a.device)):
        ok,encoded=cv2.imencode(".png",render_detections(frame,ds))
        if not ok: raise ValueError("encoding failed")
        name=f"trial_{n:03d}.png"
        with (out/name).open("xb") as f: f.write(encoded.tobytes())
        row["overlay"]=name
        results.append(row)
    report={"status":"diagnostic_only","image_sha256":frame.stamp.frame_id,"model_sha256":KNOWN_SHA,
            "resolution":frame.stamp.resolution,"distance_mm_user_measured":a.distance_mm,
            "device":a.device,"trials":results,"accuracy":"not_evaluated"}
    with (out/"report.json").open("x",encoding="utf-8") as f: json.dump(report,f,indent=2,allow_nan=False)
    print(json.dumps(report,indent=2,allow_nan=False))

if __name__=="__main__":
    main()
