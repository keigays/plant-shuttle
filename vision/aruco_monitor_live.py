"""Observation-only viewer. Opening a camera requires separate human approval."""
import argparse
import json
import math
from pathlib import Path
import time
import numpy as np
from .aruco_monitor import analyze, render
from .aruco_monitor_view import select_base, rebase, draw_topdown, write_csv
from .aruco_monitor_overlay import draw_overlay, pick_group, display_to_image
from .calibration import load_legacy_intrinsics
from .markers import PoseLimits


def fourcc_text(value):
    if not math.isfinite(value) or not 0 < value <= 0xffffffff:
        return None
    chars = ''.join(chr((int(value) >> (8*i)) & 255) for i in range(4))
    return chars if all(32 <= ord(c) < 127 for c in chars) else None


class DiagnosticCapture:
    """Injected backend for offline tests; never opens a device on import."""
    def __init__(self, factory, *, live, approved=False, width=3840,
                 height=2160, fourcc=None):
        import cv2
        if live and approved is not True:
            raise PermissionError("Separate live-camera approval required")
        if any(type(v) is not int or v <= 0 for v in (width,height)):
            raise ValueError("invalid resolution")
        if fourcc is not None and (len(fourcc)!=4 or not fourcc.isascii()):
            raise ValueError("invalid FOURCC")
        self.live=live
        self.requested=[width,height] if live else None
        self.cap=factory()
        try:
            if not self.cap.isOpened():
                raise RuntimeError("capture open failed")
            self.requests={}
            if live:
                if fourcc is not None:
                    self.requests["fourcc"]=bool(self.cap.set(cv2.CAP_PROP_FOURCC,
                        cv2.VideoWriter_fourcc(*fourcc)))
                self.requests["width"]=bool(self.cap.set(cv2.CAP_PROP_FRAME_WIDTH,width))
                self.requests["height"]=bool(self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT,height))
        except Exception:
            self.close()
            raise

    def read(self):
        try:
            ok, frame=self.cap.read()
            if not ok:
                if self.live:
                    raise RuntimeError("camera read failed")
                return None
            if (not isinstance(frame,np.ndarray) or frame.dtype!=np.uint8 or
                    frame.ndim!=3 or frame.shape[2]!=3 or min(frame.shape[:2])==0):
                raise ValueError("invalid BGR frame")
            return frame
        except Exception:
            self.close()
            raise

    def focus(self, *, auto, value=None):
        import cv2
        if not self.live:
            raise ValueError("focus is live-only")
        if type(auto) is not bool or (not auto and
            (value is None or not math.isfinite(value) or value<0)):
            raise ValueError("explicit manual focus required")
        # DirectShow values differ by backend. Expose raw readback, never infer
        # actual optical focus or claim that autofocus is disabled.
        af_ok=bool(self.cap.set(cv2.CAP_PROP_AUTOFOCUS,1 if auto else 0))
        focus_ok=None
        if not auto and af_ok:
            focus_ok=bool(self.cap.set(cv2.CAP_PROP_FOCUS,float(value)))
        return {"auto_requested":auto,"auto_set_ok":af_ok,
                "focus_set_ok":focus_ok,"auto_raw":self.cap.get(cv2.CAP_PROP_AUTOFOCUS),
                "focus_raw":self.cap.get(cv2.CAP_PROP_FOCUS)}

    def metadata(self,frame):
        import cv2
        def number(prop):
            v=float(self.cap.get(prop))
            return v if math.isfinite(v) else None
        v=number(cv2.CAP_PROP_FOURCC)
        return {"requested_resolution":self.requested,
                "actual_resolution":[frame.shape[1],frame.shape[0]],
                "property_set_results":self.requests,
                "reported_fps":number(cv2.CAP_PROP_FPS),
                "fourcc":fourcc_text(v) if v is not None else None,
                "autofocus_raw":number(cv2.CAP_PROP_AUTOFOCUS) if self.live else None,
                "focus_raw":number(cv2.CAP_PROP_FOCUS) if self.live else None,
                "source":"live_unverified" if self.live else "saved_video"}

    def close(self):
        cap,self.cap=self.cap,None
        if cap is not None:
            cap.release()


def save_snapshot(folder,frame,preview,report):
    """Create a new directory; never overwrite existing measurement evidence."""
    import cv2
    folder=Path(folder)
    folder.mkdir(parents=True,exist_ok=False)
    ok,data=cv2.imencode(".png",frame)
    if not ok:
        raise RuntimeError("image encoding failed")
    (folder/"raw.png").write_bytes(data.tobytes())
    preview.save(folder/"preview.png")
    (folder/"report.json").write_text(json.dumps(report,ensure_ascii=False,
        indent=2,allow_nan=False),encoding="utf-8")


def main():
    import cv2
    from PIL import ImageDraw, ImageFont
    p=argparse.ArgumentParser(description="ArUco映像診断・機器制御なし")
    src=p.add_mutually_exclusive_group(required=True)
    src.add_argument("--video",type=Path)
    src.add_argument("--camera",type=int)
    p.add_argument("--live-approved",action="store_true",
        help="別途許可済みの場合のみ使用")
    p.add_argument("--backend",choices=["dshow","msmf"],default="dshow")
    p.add_argument("--width",type=int,default=3840)
    p.add_argument("--height",type=int,default=2160)
    p.add_argument("--fourcc")
    p.add_argument("--font",type=Path,required=True)
    p.add_argument("--output",type=Path,default=Path("my_test_images/aruco_monitor"))
    p.add_argument("--geometry",type=Path)
    p.add_argument("--calibration",type=Path)
    p.add_argument("--camera-id")
    p.add_argument("--calibration-id")
    p.add_argument("--max-rms",type=float)
    p.add_argument("--max-corner-error",type=float)
    p.add_argument("--min-solution-gap",type=float)
    p.add_argument("--calibration-focus",type=float)
    p.add_argument("--calibration-af-raw",type=float)
    p.add_argument("--base")
    p.add_argument("--focus",type=float)
    p.add_argument("--focus-step",type=float,default=5)
    args=p.parse_args()
    live=args.camera is not None
    if live and (not args.live_approved or args.camera<0):
        p.error("camera requires separate approval and --live-approved")
    if args.focus is not None and (not math.isfinite(args.focus) or args.focus<0):
        p.error("invalid focus")
    if not math.isfinite(args.focus_step) or args.focus_step<=0:
        p.error("invalid focus step")
    metric=any(v is not None for v in (args.geometry,args.calibration))
    geometry=calibration=limits=None
    if metric:
        if not all(v is not None for v in (args.geometry,args.calibration,args.camera_id,
                args.calibration_id,args.max_rms,args.max_corner_error,args.min_solution_gap)):
            p.error("metric mode requires geometry, calibration, identity and explicit limits")
        if live and (args.focus is None or args.calibration_focus is None or
                args.calibration_af_raw is None or args.focus!=args.calibration_focus):
            p.error("live metric mode requires declared matching fixed focus and AF raw value")
        raw=json.loads(args.geometry.read_text(encoding="utf-8"))
        geometry={name:{int(i):c for i,c in board.items()} for name,board in raw.items()}
        calibration=load_legacy_intrinsics(args.calibration,camera_id=args.camera_id,
            calibration_id=args.calibration_id,expected_resolution=(args.width,args.height),
            max_rms_px=args.max_rms)
        limits=PoseLimits(2,args.max_corner_error,args.min_solution_gap)
    base=args.base
    advance=False
    target=None
    axes=distances=angles=True
    mouse={"hit":None,"context":None}
    def on_mouse(event,x,y,flags,param):
        if event not in (cv2.EVENT_LBUTTONDOWN,cv2.EVENT_RBUTTONDOWN):
            return
        ctx=mouse["context"]
        if ctx is None:
            return
        old_report,display_size,panel_size,preview_size,image_size=ctx
        uv=display_to_image(x,y,display_size,panel_size,preview_size,image_size)
        hit=pick_group(old_report,uv) if uv is not None else None
        if hit is not None:
            mouse["hit"]=(event,hit)
    font=ImageFont.truetype(str(args.font),18)
    backend=cv2.CAP_DSHOW if args.backend=="dshow" else cv2.CAP_MSMF
    factory=(lambda:cv2.VideoCapture(args.camera,backend)) if live else (
        lambda:cv2.VideoCapture(str(args.video)))
    source=DiagnosticCapture(factory,live=live,approved=args.live_approved,
        width=args.width,height=args.height,fourcc=args.fourcc)
    focus=args.focus
    focus_result=None
    seq=0
    last=None
    try:
        if live and focus is not None:
            focus_result=source.focus(auto=False,value=focus)
        cv2.namedWindow("ArUco monitor",cv2.WINDOW_AUTOSIZE)
        cv2.setMouseCallback("ArUco monitor",on_mouse)
        while True:
            frame=source.read()
            if frame is None:
                break
            now=time.perf_counter()
            meta=source.metadata(frame)
            allowed=metric and meta["actual_resolution"]==[args.width,args.height]
            if live and metric:
                allowed=allowed and bool(focus_result and focus_result["auto_set_ok"] and
                    focus_result["focus_set_ok"] and meta["focus_raw"]==args.calibration_focus and
                    meta["autofocus_raw"]==args.calibration_af_raw)
            report=analyze(frame,calibration=calibration if allowed else None,
                           geometry=geometry,limits=limits)
            if advance:
                base=select_base(report,base,advance=True)
                advance=False
            elif base is None:
                base=select_base(report)
            if mouse["hit"] is not None:
                event,hit=mouse["hit"]
                mouse["hit"]=None
                if event==cv2.EVENT_RBUTTONDOWN:
                    base=hit
                else:
                    target=hit
            rebase(report,base)
            report["selected_target"]=target
            report["selected_measurement"]=report["relative"].get(target)
            report["overlay_flags"]={"axes":axes,"distances":distances,"angles":angles}
            report["metric_enabled"]=bool(allowed)
            seq+=1
            report.update(meta)
            report["frame_number"]=seq
            report["observed_loop_fps"]=None if last is None or now<=last else 1/(now-last)
            report["focus_request_result"]=focus_result
            last=now
            marked=draw_overlay(frame,report,calibration if allowed else None,
                target=target,axes=axes,distances=distances,angles=angles)
            preview=render(marked,report,args.font)
            from PIL import Image
            top=draw_topdown(report,font)
            panel=Image.new("RGB",(preview.width+top.width,max(preview.height,top.height)+130),"#20262c")
            panel.paste(preview,(0,0))
            panel.paste(top,(preview.width,0))
            d=ImageDraw.Draw(panel)
            fps=report["observed_loop_fps"]
            d.text((10,panel.height-126),f"実解像度 {report['actual_resolution']} / "
                   f"形式 {report['fourcc']} / 処理FPS {fps or 0:.1f}",font=font,fill="white")
            d.text((10,panel.height-102),f"AF読取値 {report['autofocus_raw']} / "
                   f"焦点読取値 {report['focus_raw']}",font=font,fill="white")
            d.text((10,panel.height-78),"B:基準切替  S:保存  Q:終了  A:AF要求  M:手動要求  [ ]:焦点調整",
                   font=font,fill="white")
            d.text((10,panel.height-52),
                "左クリック:対象  右クリック:基準  X:軸  D:距離  G:角度  C:対象解除",
                font=font,fill="white")
            selected=report["selected_measurement"]
            label=f"対象: {target or '全セット'}"
            if target is not None:
                label+=(" / 計測不可" if selected is None else
                        f" / 3D距離 {selected['distance_mm']:.1f} mm")
            d.text((10,panel.height-26),label,font=font,fill="white")
            display=cv2.cvtColor(np.asarray(panel),cv2.COLOR_RGB2BGR)
            scale=min(1.,1400/display.shape[1],900/display.shape[0])
            shown=cv2.resize(display,None,fx=scale,fy=scale)
            h,w=frame.shape[:2]
            preview_scale=min(1.,1400/w)
            mouse["context"]=(report,(shown.shape[1],shown.shape[0]),panel.size,
                (round(w*preview_scale),round(h*preview_scale)),(w,h))
            cv2.imshow("ArUco monitor",shown)
            key=cv2.waitKey(1)&255
            if key in (27,ord("q")):
                break
            if key==ord("s"):
                folder=args.output/str(time.time_ns())
                save_snapshot(folder,frame,panel,report)
                write_csv(folder/"measurements.csv",report)
            if key==ord("b"):
                advance=True
            if key==ord("x"):
                axes=not axes
            if key==ord("d"):
                distances=not distances
            if key==ord("g"):
                angles=not angles
            if key==ord("c"):
                target=None
            if live and key==ord("a"):
                focus_result=source.focus(auto=True)
            if live and key in (ord("m"),ord("["),ord("]")) and focus is not None:
                if key==ord("["):
                    focus=max(0,focus-args.focus_step)
                if key==ord("]"):
                    focus+=args.focus_step
                focus_result=source.focus(auto=False,value=focus)
    finally:
        source.close()
        cv2.destroyAllWindows()


if __name__=="__main__":
    main()
