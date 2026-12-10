"""Explicit diagnostic CLI: saved image comparison or separately approved camera."""
import argparse
from dataclasses import asdict
import json
from pathlib import Path
import time
import uuid
from .camera import CameraSource,opencv_backend
from .focus_control import FocusControl,autofocus_label,switch_label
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
    size=1280
    control=None
    events=[]
    last_switch="Not switched yet"
    click_pending=False
    button=(1290,171,1659,221)
    def on_mouse(event,x,y,flags,param):
        nonlocal click_pending
        if event==cv2.EVENT_LBUTTONUP and button[0]<=x<=button[2] and button[1]<=y<=button[3]:
            click_pending=True
    def backend_factory():
        nonlocal control
        backend=opencv_backend(a.camera_index,cv2.CAP_DSHOW,(1280,720))
        control=FocusControl(backend,cv2.CAP_PROP_AUTOFOCUS,cv2.CAP_PROP_FOCUS)
        return backend
    def record(action,result):
        event={"action":action,"result":result,"state":control.snapshot()}
        events.append(event)
        with (out/"focus_events.jsonl").open("a",encoding="utf-8") as f:
            f.write(json.dumps(event,allow_nan=False)+"\n")
        print(json.dumps(event,allow_nan=False),flush=True)
    try:
        source.open(backend_factory,approved=a.camera_preview_authorized)
        record("initial",control.snapshot())
        cv2.namedWindow(window,cv2.WINDOW_NORMAL)
        cv2.setMouseCallback(window,on_mouse)
        while True:
            start=time.monotonic()
            focus_before=control.snapshot()
            frame=source.capture(environment_revision="diagnostic-unverified",deadline=start+30)
            focus_after=control.snapshot()
            hits=run_method(model,frame,method="full",size=size,confidence=a.confidence,device=a.device)
            elapsed=time.monotonic()-start
            if elapsed>=30: raise TimeoutError("late diagnostic result")
            canvas=draw(frame,hits,title=f"imgsz {size} conf {a.confidence} FPS {1/elapsed:.1f}")
            w=frame.stamp.resolution[0]
            af=autofocus_label(focus_after["autofocus_reported"])
            color=(45,110,35) if af=="ON" else (65,65,65) if af=="OFF" else (25,95,150)
            cv2.rectangle(canvas,button[:2],button[2:],color,-1)
            cv2.putText(canvas,f"Autofocus: {af}  [click / T]",(w+20,202),
                        cv2.FONT_HERSHEY_SIMPLEX,.65,(255,255,255),2,cv2.LINE_AA)
            lines=[f"Last: {last_switch}",f"Focus: {focus_after['focus_reported']}",
                   "A: AF on  M: AF off", "[ / ]: focus -1 / +1", "- / +: focus -10 / +10",
                   "F: save focus settings", "Readback is not optical verification"]
            for i,line in enumerate(lines):
                cv2.putText(canvas,line,(w+10,249+i*23),cv2.FONT_HERSHEY_SIMPLEX,.48,(230,230,230),1,cv2.LINE_AA)
            cv2.imshow(window,canvas)
            key=cv2.waitKey(1)&255
            if key in (27,ord("q"),ord("Q")) or cv2.getWindowProperty(window,cv2.WND_PROP_VISIBLE)<1: break
            if key in (ord("1"),ord("2"),ord("3")): size=SIZES[key-ord("1")]
            if click_pending or key in (ord("t"),ord("T")):
                click_pending=False
                result=control.toggle()
                last_switch=switch_label(result)
                record("autofocus_toggle",result)
            elif key in (ord("a"),ord("A"),ord("m"),ord("M")):
                enabled=key in (ord("a"),ord("A"))
                result=control.autofocus(enabled)
                last_switch=switch_label(result)
                record("autofocus",result)
            steps={ord("["):-1,ord("]"):1,ord("-"):-10,ord("+"):10,ord("="):10}
            if key in steps:
                record("focus",control.adjust(steps[key]))
            if key in (ord("f"),ord("F")):
                record("user_save",control.snapshot())
            if key in (ord("s"),ord("S")):
                name=out/f"raw_{frame.stamp.frame_id}.png"
                if not name.exists():
                    save_raw(name,frame)
                    overlay=out/f"overlay_{frame.stamp.frame_id}.png"
                    ok,data=cv2.imencode(".png",canvas)
                    if not ok: raise ValueError("overlay encoding failed")
                    with overlay.open("xb") as f: f.write(data.tobytes())
                    with (out/f"frame_{frame.stamp.frame_id}.json").open("x",encoding="utf-8") as f:
                        json.dump({"raw":name.name,"raw_sha256":digest(name),"overlay":overlay.name,
                                   "overlay_sha256":digest(overlay),"model_sha256":KNOWN_SHA,
                                   "camera_index":a.camera_index,"size":size,"confidence":a.confidence,
                                   "focus_before":focus_before,"focus_after":focus_after,
                                   "hits":[asdict(h) for h in hits],"accuracy":"not_evaluated",
                                   "calibration_validity":"not_verified"},f,indent=2,allow_nan=False)
                    print("Saved",name.name,flush=True)
    finally:
        try: source.close()
        finally: cv2.destroyAllWindows()

if __name__=="__main__":
    main()
