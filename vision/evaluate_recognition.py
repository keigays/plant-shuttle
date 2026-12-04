"""Explicit diagnostic CLI: saved image comparison or separately approved camera."""
import argparse
from dataclasses import asdict
import json
from pathlib import Path
import time
import uuid
from .camera import CameraSource,opencv_backend
from .evaluation import digest,read_image
from .evaluate_saved import KNOWN_SHA
from .recognition_diagnostics import SIZES,draw,run_method,overlapping,save_raw

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--weights",type=Path,required=True)
    p.add_argument("--device",required=True)
    p.add_argument("--trusted-local-weights",action="store_true",required=True)
    sub=p.add_subparsers(dest="mode",required=True)
    s=sub.add_parser("compare")
    s.add_argument("--image",type=Path,required=True)
    s.add_argument("--distance-mm",type=float,required=True)
    s.add_argument("--sizes",nargs="+",type=int,choices=SIZES,default=list(SIZES))
    s.add_argument("--thresholds",nargs="+",type=float,default=[.5,.25,.1])
    s.add_argument("--methods",nargs="+",choices=["full","tiles","two-stage"],default=["full","tiles","two-stage"])
    s.add_argument("--output-name",required=True)
    l=sub.add_parser("live")
    l.add_argument("--camera-index",type=int,required=True)
    l.add_argument("--confidence",type=float,required=True)
    l.add_argument("--output-name",required=True)
    l.add_argument("--camera-preview-authorized",action="store_true",required=True)
    a=p.parse_args()
    if not a.output_name.isascii() or not a.output_name.replace("-","").replace("_","").isalnum():
        raise ValueError("simple new directory name required")
    root=Path.cwd().resolve()/"my_test_images"
    if root.resolve()!=root or not root.is_dir():
        raise ValueError("local output root required")
    if a.weights.suffix.lower()!=".pt" or digest(a.weights)!=KNOWN_SHA:
        raise ValueError("unexpected checkpoint")
    if a.device!="cpu":
        import torch
        if not a.device.startswith("cuda:") or not a.device[5:].isdigit() or not torch.cuda.is_available() or int(a.device[5:])>=torch.cuda.device_count():
            raise ValueError("requested GPU unavailable")
    from ultralytics import YOLO
    import cv2
    import math
    model=YOLO(str(a.weights.resolve()),task="detect")
    out=root/a.output_name
    if a.mode=="compare":
        if not math.isfinite(a.distance_mm) or a.distance_mm<=0:
            raise ValueError("measured distance required")
        if any(not 0<c<=1 for c in a.thresholds):
            raise ValueError("invalid threshold")
        frame=read_image(a.image)
        out.mkdir(exist_ok=False)
        rows=[]
        for method in a.methods:
            for size in a.sizes:
                for conf in a.thresholds:
                    start=time.perf_counter()
                    hits=run_method(model,frame,method=method,size=size,confidence=conf,device=a.device)
                    elapsed=time.perf_counter()-start
                    canvas=draw(frame,hits,title=f"{method} {size} conf {conf}")
                    ok,data=cv2.imencode(".png",canvas)
                    if not ok: raise ValueError("overlay encoding failed")
                    name=f"trial_{len(rows):03d}.png"
                    with (out/name).open("xb") as f: f.write(data.tobytes())
                    rows.append({"method":method,"size":size,"confidence":conf,"elapsed_s":elapsed,
                                 "hits":[asdict(h) for h in hits],"overlaps":overlapping(hits),"overlay":name})
        report={"status":"diagnostic_only","image_sha256":frame.stamp.frame_id,"model_sha256":KNOWN_SHA,
                "distance_mm":a.distance_mm,"device":a.device,"accuracy":"not_evaluated","trials":rows}
        with (out/"report.json").open("x",encoding="utf-8") as f: json.dump(report,f,indent=2,allow_nan=False)
        print("Completed trials:",len(rows))
        return
    if not 0<a.confidence<=1 or a.camera_index<0:
        raise ValueError("invalid live configuration")
    out.mkdir(exist_ok=False)
    source=CameraSource(camera_id="diagnostic-camera",resolution=(1280,720),source_epoch=uuid.uuid4().hex)
    window="Recognition diagnostic only"
    size=640
    try:
        source.open(lambda:opencv_backend(a.camera_index,cv2.CAP_DSHOW,(1280,720)),approved=a.camera_preview_authorized)
        cv2.namedWindow(window,cv2.WINDOW_NORMAL)
        while True:
            start=time.monotonic()
            frame=source.capture(environment_revision="diagnostic-unverified",deadline=start+30)
            hits=run_method(model,frame,method="full",size=size,confidence=a.confidence,device=a.device)
            elapsed=time.monotonic()-start
            if elapsed>=30: raise TimeoutError("late diagnostic result")
            cv2.imshow(window,draw(frame,hits,title=f"imgsz {size} conf {a.confidence} FPS {1/elapsed:.1f}"))
            key=cv2.waitKey(1)&255
            if key in (27,ord("q"),ord("Q")) or cv2.getWindowProperty(window,cv2.WND_PROP_VISIBLE)<1: break
            if key in (ord("1"),ord("2"),ord("3")): size=SIZES[key-ord("1")]
            if key in (ord("s"),ord("S")):
                name=out/f"raw_{frame.stamp.frame_id}.png"
                if not name.exists():
                    save_raw(name,frame)
                    print("Saved",name.name,flush=True)
    finally:
        try: source.close()
        finally: cv2.destroyAllWindows()

if __name__=="__main__":
    main()
