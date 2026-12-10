"""Annotate independent originals, then evaluate the fixed 30-image holdout."""
import argparse
from dataclasses import asdict
import json
from pathlib import Path
import subprocess
import time
from .evaluation import read_image,digest
from .evaluate_saved import KNOWN_SHA
from .recognition_diagnostics import CLASSES,draw,run_method
from .baseline_metrics import validate_labels,score_image,aggregate

def images(folder):
    paths=sorted(folder.glob("raw_*.png"))
    if len(paths)!=30 or any(p.is_symlink() for p in paths):
        raise ValueError("exactly 30 regular raw_*.png originals required")
    hashes=[digest(p) for p in paths]
    if len(set(hashes))!=30:
        raise ValueError("duplicate image bytes")
    return paths

def write(path,data):
    with path.open("x",encoding="utf-8") as f:
        json.dump(data,f,indent=2,allow_nan=False)

def annotate(path,output):
    import cv2
    import numpy as np
    frame=read_image(path)
    w,h=frame.stamp.resolution
    # Native pixels, fixed-size pan/zoom viewport. No predictions are shown.
    vw,vh=min(w,960),min(h,540)
    ox=oy=0
    zoom=1
    objects=[]
    mode=0
    start=None
    pending=None
    cursor=None
    complete=False
    msg="Drag a box. For pistil, then click center."
    window="Independent baseline labels"
    def point(x,y):
        if not (0<=x<vw and 0<=y<vh):
            return None
        return min(w-1,ox+x//zoom),min(h-1,oy+y//zoom)
    def mouse(event,x,y,flags,param):
        nonlocal start,pending,cursor,complete,msg
        p=point(x,y)
        if event==cv2.EVENT_LBUTTONDOWN and p is not None:
            if pending is not None:
                a,b,c,d=pending
                if a<=p[0]<=c and b<=p[1]<=d:
                    objects.append({"name":"pistil","box":pending,"center":p})
                    pending=None
                    complete=False
                return
            start=cursor=p
            complete=False
        elif event==cv2.EVENT_MOUSEMOVE and start is not None and p is not None:
            cursor=p
        elif event==cv2.EVENT_LBUTTONUP and start is not None:
            a=start
            start=cursor=None
            if p is None: return
            box=(min(a[0],p[0]),min(a[1],p[1]),max(a[0],p[0]),max(a[1],p[1]))
            if box[0]==box[2] or box[1]==box[3]: return
            if CLASSES[mode]=="pistil": pending=box
            else: objects.append({"name":CLASSES[mode],"box":box})
    cv2.namedWindow(window,cv2.WINDOW_AUTOSIZE)
    try:
        cv2.setMouseCallback(window,mouse)
        while True:
            crop=frame.image()[oy:oy+vh//zoom,ox:ox+vw//zoom]
            view=cv2.resize(crop,(vw,vh),interpolation=cv2.INTER_NEAREST)
            panel=np.zeros((vh+120,max(vw,850),3),np.uint8)
            panel[:vh,:vw]=view
            def rect(box,color):
                a,b,c,d=box
                cv2.rectangle(panel[:vh,:vw],((a-ox)*zoom,(b-oy)*zoom),
                              ((c-ox)*zoom,(d-oy)*zoom),color,1)
            for obj in objects:
                rect(obj["box"],(0,220,0) if obj["name"]=="pistil" else (0,220,255) if obj["name"]==CLASSES[1] else (255,130,40))
                if "center" in obj:
                    x,y=obj["center"]
                    cv2.drawMarker(panel[:vh,:vw],((x-ox)*zoom,(y-oy)*zoom),(0,0,255),cv2.MARKER_CROSS,7,1)
            if pending: rect(pending,(255,255,255))
            if start and cursor:
                rect((min(start[0],cursor[0]),min(start[1],cursor[1]),max(start[0],cursor[0]),max(start[1],cursor[1])),(255,255,255))
            lines=[f"{path.name} | class: {CLASSES[mode]} | labels: {len(objects)} | zoom {zoom}x",
                   "1 back / 2 front / 3 pistil | W/A/X/D pan | Z zoom | U undo",
                   "C confirm all visible objects | S save & next | Q stop",
                   "Click pistil center" if pending else "COMPLETE" if complete else msg]
            for i,line in enumerate(lines):
                cv2.putText(panel,line,(8,vh+20+i*24),cv2.FONT_HERSHEY_SIMPLEX,.48,(230,230,230),1,cv2.LINE_AA)
            cv2.imshow(window,panel)
            key=cv2.waitKey(20)&255
            if key in (27,ord("q"),ord("Q")) or cv2.getWindowProperty(window,cv2.WND_PROP_VISIBLE)<1: return False
            k=chr(key).lower()
            if k=="u":
                if pending is not None or start is not None: pending=start=cursor=None
                elif objects: objects.pop()
                complete=False
            elif k in "123" and pending is None and start is None: mode=int(k)-1
            elif k in ("w","a","x","d","z") and pending is None and start is None:
                if k=="z": zoom=2 if zoom==1 else 1
                ox=max(0,min(w-vw//zoom,ox+({"a":-200,"d":200}.get(k,0))))
                oy=max(0,min(h-vh//zoom,oy+({"w":-200,"x":200}.get(k,0))))
            elif k=="c" and pending is None and start is None: complete=True
            elif k=="s":
                doc={"image_sha256":frame.stamp.frame_id,"resolution":[w,h],"complete":complete,"objects":objects}
                try:
                    validate_labels(doc,frame)
                    write(output,doc)
                    return True
                except (ValueError,OSError) as exc: msg=str(exc)
    finally: cv2.destroyAllWindows()

def main():
    import sys,os
    p=argparse.ArgumentParser()
    p.add_argument("mode",choices=("annotate","evaluate"))
    p.add_argument("--images",type=Path,required=True)
    p.add_argument("--labels",type=Path,required=True)
    p.add_argument("--output",type=Path)
    p.add_argument("--weights",type=Path)
    p.add_argument("--device",default="cuda:0")
    p.add_argument("--trusted-local-weights",action="store_true")
    a=p.parse_args()
    if (sys.version_info[:3]!=(3,14,10) or Path(sys.prefix).name.lower()!="plant-shuttle"
        or Path(os.environ.get("CONDA_PREFIX",".")).resolve()!=Path(sys.prefix).resolve()):
        raise ValueError("designated plant-shuttle environment required")
    root=Path.cwd().resolve()/"my_test_images"
    for path in (a.images,a.labels,a.output):
        if path is not None and (not path.resolve().is_relative_to(root) or path.resolve()==root):
            raise ValueError("use local my_test_images subfolders")
    paths=images(a.images)
    if a.mode=="annotate":
        a.labels.mkdir(exist_ok=True)
        for i,path in enumerate(paths,1):
            label=a.labels/(path.stem+".json")
            print(f"{i}/30 {path.name}",flush=True)
            if label.exists():
                validate_labels(json.loads(label.read_text(encoding="utf-8")),read_image(path))
            elif not annotate(path,label): break
        return
    if not a.trusted_local_weights or not a.weights or digest(a.weights)!=KNOWN_SHA or not a.output:
        raise ValueError("known trusted baseline weights and new output required")
    prepared=[]
    for path in paths:
        frame=read_image(path)
        label=a.labels/(path.stem+".json")
        doc=json.loads(label.read_text(encoding="utf-8"))
        prepared.append((path,frame,validate_labels(doc,frame),digest(label)))
    import torch
    if a.device!="cpu" and (not a.device.startswith("cuda:") or not a.device[5:].isdigit()
        or not torch.cuda.is_available() or int(a.device[5:])>=torch.cuda.device_count()):
        raise ValueError("requested GPU unavailable")
    from ultralytics import YOLO
    import cv2
    model=YOLO(str(a.weights.resolve()),task="detect")
    a.output.mkdir(exist_ok=False)
    rows=[]
    for i,(path,frame,truth,label_hash) in enumerate(prepared,1):
        start=time.perf_counter()
        hits=run_method(model,frame,method="full",size=1280,confidence=.25,device=a.device)
        elapsed=time.perf_counter()-start
        score=score_image(hits,truth,frame.stamp.resolution)
        overlay=path.stem+"_overlay.png"
        ok,data=cv2.imencode(".png",draw(frame,hits,title="Baseline full1280 conf0.25"))
        if not ok: raise ValueError("overlay encode failed")
        with (a.output/overlay).open("xb") as f: f.write(data.tobytes())
        rows.append({"image":path.name,"sha256":frame.stamp.frame_id,"label_sha256":label_hash,
                     "elapsed_s":elapsed,"scores":score,"hits":[asdict(h) for h in hits],"overlay":overlay})
        print(f"Evaluated {i}/30",flush=True)
    totals=aggregate([r["scores"] for r in rows])
    report={"status":"annotation_relative_only","model_sha256":KNOWN_SHA,"size":1280,"confidence":.25,
            "match_iou":.5,"device":a.device,"commit":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),
            "frames":30,"mean_inference_s":sum(r["elapsed_s"] for r in rows)/30,"totals":totals,"images":rows}
    write(a.output/"report.json",report)
    def pct(x): return "N/A" if x is None else f"{100*x:.1f}%"
    lines=["# 造花認識 基準評価","", "30枚・full1280・conf0.25・IoU0.5。正解注釈に対する評価。","",
           "|対象|TP|FP|FN|適合率|再現率|重複FP候補|","|---|---:|---:|---:|---:|---:|---:|"]
    for group,s in totals.items():
        lines.append(f"|{group}|{s['tp']}|{s['fp']}|{s['fn']}|{pct(s['precision'])}|{pct(s['recall'])}|{s['duplicate_fp_candidates']}|")
    lines+=["",f"中心誤差(px): {totals['pistil']['center_mean_px']} / RMSE {totals['pistil']['center_rmse_px']} / max {totals['pistil']['center_max_px']}",
            f"平均推論時間(s): {report['mean_inference_s']:.4f} (初回含む)","",
            "同一鉢の評価であり一般化・物理精度は未評価。重複FPはIoUによる候補。",""]
    for r in rows:
        lines.append(f"![{r['image']}]({r['overlay']})")
    with (a.output/"report.md").open("x",encoding="utf-8") as f: f.write("\n".join(lines))
if __name__=="__main__": main()
