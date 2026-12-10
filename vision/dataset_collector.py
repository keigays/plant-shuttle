"""USB camera collection only; no model, training, calibration or motion."""
import argparse
from datetime import datetime,timezone
import json
from pathlib import Path
import re
import time
import uuid
from .camera import CameraSource,opencv_backend
from .focus_control import FocusControl,autofocus_label,switch_label
from .evaluation import digest
from .recognition_diagnostics import save_raw
from .collector_core import Schedule,INTERVALS

def environment():
    import sys,os
    if (sys.version_info[:3]!=(3,14,10) or Path(sys.prefix).name.lower()!="plant-shuttle"
        or Path(os.environ.get("CONDA_PREFIX",".")).resolve()!=Path(sys.prefix).resolve()):
        raise ValueError("designated plant-shuttle environment required")

def root_path():
    root=Path.cwd().resolve()/"my_test_images"
    if not root.is_dir() or root.resolve()!=root:
        raise ValueError("existing local my_test_images required")
    dest=root/"training_capture"
    dest.mkdir(exist_ok=True)
    if dest.resolve()!=dest: raise ValueError("symlink rejected")
    return dest

def session_path(name):
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}",name):
        raise ValueError("simple session name required")
    path=root_path()/name
    if path.resolve()!=path: raise ValueError("symlink rejected")
    return path

def write(path,doc):
    with path.open("x",encoding="utf-8") as f: json.dump(doc,f,indent=2,allow_nan=False)

def existing(folder):
    raw={p.stem:p for p in folder.glob("raw_*.png")}
    meta={p.stem:p for p in folder.glob("raw_*.json")}
    if raw.keys()!=meta.keys(): raise ValueError("incomplete evidence; preserve session and use a new name")
    for stem,p in raw.items():
        d=json.loads(meta[stem].read_text(encoding="utf-8"))
        if p.is_symlink() or meta[stem].is_symlink() or d["sha256"]!=digest(p):
            raise ValueError("existing evidence mismatch")
    return len(raw)

def main():
    environment()
    p=argparse.ArgumentParser()
    p.add_argument("--camera-index",type=int,required=True)
    p.add_argument("--session",required=True)
    p.add_argument("--group",required=True,help="physical plant/capture group, shared across related sessions")
    p.add_argument("--condition",required=True,help="distance/lighting/background note")
    p.add_argument("--target",type=int,default=1000)
    p.add_argument("--interval",type=float,choices=INTERVALS,default=1)
    p.add_argument("--width",type=int,default=1280)
    p.add_argument("--height",type=int,default=720)
    p.add_argument("--resume",action="store_true")
    p.add_argument("--camera-preview-authorized",action="store_true",required=True)
    a=p.parse_args()
    if a.camera_index<0 or not a.group.strip() or not a.condition.strip() or not (1<=a.width<=4096 and 1<=a.height<=2160):
        raise ValueError("invalid capture settings")
    out=session_path(a.session)
    spec={"purpose":"training_candidate","group":a.group,"condition":a.condition,
          "camera_index":a.camera_index,"resolution":[a.width,a.height]}
    Schedule(a.target,a.interval)
    if a.resume:
        if json.loads((out/"session.json").read_text(encoding="utf-8"))!=spec:
            raise ValueError("resume requires identical session settings")
        count=existing(out)
    else:
        out.mkdir(exist_ok=False)
        write(out/"session.json",spec)
        count=0
    schedule=Schedule(a.target,a.interval,count)
    if count==a.target:
        print("Target already reached"); return
    import cv2
    import numpy as np
    source=CameraSource(camera_id="training-camera",resolution=(a.width,a.height),source_epoch=uuid.uuid4().hex)
    control=None
    window="Dataset collector"
    message="Paused. Space / click to start."
    click=None
    vw,vh=960,540
    buttons=[("auto",0,160),("save",165,325),("slower",330,490),("faster",495,655),("af",660,955)]
    def mouse(event,x,y,flags,param):
        nonlocal click
        if event==cv2.EVENT_LBUTTONUP and vh+50<=y<vh+92:
            for key,l,r in buttons:
                if l<=x<r: click=key
    def factory():
        nonlocal control
        backend=opencv_backend(a.camera_index,cv2.CAP_DSHOW,(a.width,a.height))
        control=FocusControl(backend,cv2.CAP_PROP_AUTOFOCUS,cv2.CAP_PROP_FOCUS)
        return backend
    try:
        source.open(factory,approved=a.camera_preview_authorized)
        cv2.namedWindow(window,cv2.WINDOW_AUTOSIZE)
        cv2.setMouseCallback(window,mouse)
        while True:
            before=control.snapshot()
            frame=source.capture(environment_revision="training-capture-unverified",deadline=time.monotonic()+30)
            after=control.snapshot()
            panel=np.zeros((vh+125,vw,3),np.uint8)
            scale=min(vw/a.width,vh/a.height)
            sw,sh=max(1,round(a.width*scale)),max(1,round(a.height*scale))
            panel[:sh,:sw]=cv2.resize(frame.image(),(sw,sh))
            status=f"{schedule.count}/{schedule.target} | {'AUTO' if schedule.active else 'PAUSED'} | {schedule.interval}s | AF {autofocus_label(after['autofocus_reported'])} | Focus {after['focus_reported']}"
            for y,line in [(vh+18,status),(vh+40,message),(vh+114,"Space auto | S manual | T AF | A/M force AF | -/= focus 10 | [/] focus 1 | Q quit")]:
                cv2.putText(panel,line,(8,y),cv2.FONT_HERSHEY_SIMPLEX,.52,(240,240,240),1,cv2.LINE_AA)
            labels={"auto":"PAUSE" if schedule.active else "START AUTO","save":"SAVE (S)","slower":"SLOWER","faster":"FASTER","af":"AF: "+autofocus_label(after["autofocus_reported"])}
            for key,l,r in buttons:
                cv2.rectangle(panel,(l,vh+50),(r-1,vh+91),(45,115,55) if key=="auto" and schedule.active else (65,65,65),-1)
                cv2.putText(panel,labels[key],(l+8,vh+76),cv2.FONT_HERSHEY_SIMPLEX,.55,(255,255,255),1,cv2.LINE_AA)
            cv2.imshow(window,panel)
            key=cv2.waitKey(15)&255
            action,click=click,None
            if key in (27,ord("q"),ord("Q")) or cv2.getWindowProperty(window,cv2.WND_PROP_VISIBLE)<1: break
            k=chr(key).lower()
            now=time.monotonic()
            if action=="auto" or k==" ": schedule.toggle(now)
            if action=="slower" or k=="2": schedule.change(1,now)
            if action=="faster" or k=="1": schedule.change(-1,now)
            if action=="af" or k in ("t","a","m") or k in "[]-+=":
                schedule.pause()
                if action=="af" or k=="t": result=control.toggle()
                elif k in ("a","m"): result=control.autofocus(k=="a")
                else: result=control.adjust({"[":-1,"]":1,"-":-10,"+":10,"=":10}[k])
                message="Focus change: "+switch_label(result)+" | auto paused"
                continue
            manual=action=="save" or k=="s"
            if schedule.count<schedule.target and (manual or schedule.due(now)):
                stem="raw_"+uuid.uuid4().hex
                raw=out/(stem+".png")
                save_raw(raw,frame)
                write(out/(stem+".json"),{"sha256":digest(raw),"session":a.session,"group":a.group,
                     "condition":a.condition,"resolution":list(frame.stamp.resolution),
                     "camera_index":a.camera_index,"focus_before":before,"focus_after":after,
                     "saved_utc":datetime.now(timezone.utc).isoformat(),"capture_mode":"manual" if manual else "auto",
                     "interval_s":schedule.interval})
                schedule.saved(time.monotonic())
                message=f"Saved {schedule.count}/{schedule.target}"
                print(message,flush=True)
                if schedule.count==schedule.target: message+=" | target reached; Q quit"
    finally:
        try: source.close()
        finally: cv2.destroyAllWindows()
    print("Saved folder:",out,"count:",schedule.count)
if __name__=="__main__": main()
