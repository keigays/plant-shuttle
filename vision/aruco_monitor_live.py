"""Observation-only viewer. Opening a camera requires separate human approval."""
import argparse
import math
from pathlib import Path
import time
import numpy as np
from .aruco_monitor import analyze, add_metric_arguments, load_metric_inputs
from .aruco_monitor_view import Selection
from .aruco_monitor_overlay import draw_overlay, pick_display_group
from .aruco_monitor_dashboard import compose
from .markers import PoseLimits
from .aruco_monitor_record import (save_snapshot, finite_or_none, metric_gate,
    load_conditions_record, code_revision)

__all__ = ["DiagnosticCapture", "fourcc_text", "save_snapshot", "main",
           "work_area", "fit_display", "status_lines"]

# Window border + title bar allowance, in the same (logical) pixels as work_area().
WINDOW_MARGIN = (16, 48)
FALLBACK_AREA = (0, 0, 1280, 720)


def work_area():
    """Usable desktop rectangle (left, top, width, height) excluding the taskbar.

    In a DPI-unaware process Windows reports logical pixels and scales the
    window by the same factor, so the window fits at any display scaling.
    Returns FALLBACK_AREA when the value cannot be read (non-Windows, error).
    """
    try:
        import ctypes
        from ctypes import wintypes
        rect = wintypes.RECT()
        if ctypes.windll.user32.SystemParametersInfoW(48, 0, ctypes.byref(rect), 0):  # SPI_GETWORKAREA
            w, h = rect.right-rect.left, rect.bottom-rect.top
            if w > 0 and h > 0:
                return rect.left, rect.top, w, h
    except (AttributeError, OSError):
        pass
    return FALLBACK_AREA


def fit_display(size, area, margin=WINDOW_MARGIN):
    """Scale (<=1) so a window showing an image of `size` fits inside `area`.

    Display only: the camera frame, detection and saved files keep full size.
    """
    w, h = size
    aw, ah = area[2]-margin[0], area[3]-margin[1]
    if w <= 0 or h <= 0 or aw <= 0 or ah <= 0:
        raise ValueError("invalid display size")
    return min(1., aw/w, ah/h)


def _raw(v):
    return "未確認" if v is None else f"{v:g}"


def status_lines(report):
    """Bottom status text; unreadable driver values are shown as 未確認."""
    fps = report.get("observed_loop_fps")
    res = report.get("actual_resolution")
    fmt = report.get("fourcc") or "未確認"
    first = f"解像度 {res[0]}×{res[1]}" if res else "解像度 未確認"
    first += f" / FPS {fps:.1f}" if fps else " / FPS 測定中"
    first += f" / {report.get('backend') or '-'} {fmt}"
    second = (f"AF {_raw(report.get('autofocus_raw'))} / 焦点 {_raw(report.get('focus_raw'))}"
              f" / ズーム {_raw(report.get('zoom_raw'))}（読取値・固定は未証明）")
    return first, second


def fourcc_text(value):
    if not math.isfinite(value) or not 0 < value <= 0xffffffff:
        return None
    chars = ''.join(chr((int(value) >> (8*i)) & 255) for i in range(4))
    return chars if all(32 <= ord(c) < 127 for c in chars) else None


class DiagnosticCapture:
    """Injected backend for offline tests; never opens a device on import."""
    def __init__(self, factory, *, live, approved=False, width=3840,
                 height=2160, fourcc=None, backend=None):
        import cv2
        if live and approved is not True:
            raise PermissionError("Separate live-camera approval required")
        if any(type(v) is not int or v <= 0 for v in (width,height)):
            raise ValueError("invalid resolution")
        if fourcc is not None and (len(fourcc)!=4 or not fourcc.isascii()):
            raise ValueError("invalid FOURCC")
        self.live=live
        self.backend=backend if live else None
        self.fourcc_requested=fourcc if live else None
        self.requested=[width,height] if live else None
        self.cap=factory()
        try:
            if not self.cap.isOpened():
                raise RuntimeError("capture open failed")
            self.requests={}
            if live:
                # FOURCC before resolution: DirectShow often needs MJPG for 4K.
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
                "focus_requested":None if auto else float(value),
                "focus_set_ok":focus_ok,
                "auto_raw":finite_or_none(self.cap.get(cv2.CAP_PROP_AUTOFOCUS)),
                "focus_raw":finite_or_none(self.cap.get(cv2.CAP_PROP_FOCUS))}

    def metadata(self,frame):
        import cv2
        def number(prop):
            return finite_or_none(self.cap.get(prop))
        v=number(cv2.CAP_PROP_FOURCC)
        return {"requested_resolution":self.requested,
                "actual_resolution":[frame.shape[1],frame.shape[0]],
                "property_set_results":self.requests,
                "backend":self.backend,
                "fourcc_requested":self.fourcc_requested,
                "reported_fps":number(cv2.CAP_PROP_FPS),
                "fourcc":fourcc_text(v) if v is not None else None,
                "autofocus_raw":number(cv2.CAP_PROP_AUTOFOCUS) if self.live else None,
                "focus_raw":number(cv2.CAP_PROP_FOCUS) if self.live else None,
                # Read only (never set). A driver may return 0 for an unsupported
                # property, so a value is a readback, not proof of a fixed zoom.
                "zoom_raw":number(cv2.CAP_PROP_ZOOM) if self.live else None,
                "source":"live_unverified" if self.live else "saved_video"}

    def close(self):
        cap,self.cap=self.cap,None
        if cap is not None:
            cap.release()


def handle_key(key, state):
    """Keyboard actions that do not touch the device; returns a device action."""
    sel=state["selection"]
    if key in (27,ord("q")):
        return "quit"
    if key==ord("s"):
        return "save"
    if key==ord("b"):
        state["advance"]=True
    if key==ord("x"):
        state["axes"]=not state["axes"]
    if key==ord("d"):
        state["distances"]=not state["distances"]
    if key==ord("g"):
        state["angles"]=not state["angles"]
    if key==ord("c"):
        sel.clear_target()
    if key==ord("r"):
        sel.restore_auto()
    if key==ord("t"):
        state["detail"]=not state["detail"]
    if key==ord("a"):
        return "autofocus"
    if key in (ord("m"),ord("["),ord("]")):
        return {ord("m"):"manual",ord("["):"focus_down",ord("]"):"focus_up"}[key]
    return None


def main():
    import cv2
    from PIL import ImageDraw, ImageFont
    p=argparse.ArgumentParser(description="ArUco映像診断・機器制御なし")
    src=p.add_mutually_exclusive_group(required=True)
    src.add_argument("--video",type=Path)
    src.add_argument("--synthetic",action="store_true",help="合成画像でGUI操作を確認（カメラなし）")
    src.add_argument("--camera",type=int)
    p.add_argument("--live-approved",action="store_true",
        help="別途許可済みの場合のみ使用")
    p.add_argument("--backend",choices=["dshow","msmf"],default="dshow")
    p.add_argument("--width",type=int,default=3840)
    p.add_argument("--height",type=int,default=2160)
    p.add_argument("--fourcc",help="例: MJPG（DirectShowの4Kでは多くの機種で必要）")
    p.add_argument("--font",type=Path,required=True)
    p.add_argument("--output",type=Path,default=Path("my_test_images/aruco_monitor"))
    add_metric_arguments(p)
    p.add_argument("--conditions-record",type=Path,
        help="校正条件記録JSON（ライブ実寸計測で必須）")
    p.add_argument("--base")
    p.add_argument("--focus",type=float)
    p.add_argument("--focus-step",type=float,default=5)
    p.add_argument("--axis-mm",type=float,default=80.)
    args=p.parse_args()
    live=args.camera is not None
    mode="live" if live else "synthetic" if args.synthetic else "video"
    if live and (not args.live_approved or args.camera<0):
        p.error("camera requires separate approval and --live-approved")
    if args.focus is not None and (not math.isfinite(args.focus) or args.focus<0):
        p.error("invalid focus")
    if not math.isfinite(args.axis_mm) or args.axis_mm<=0:
        p.error("invalid axis length")
    if not math.isfinite(args.focus_step) or args.focus_step<=0:
        p.error("invalid focus step")
    metric=any(v is not None for v in (args.geometry,args.calibration))
    if args.synthetic and (metric or args.conditions_record or args.lift_state):
        p.error("synthetic mode uses only its own virtual calibration")
    geometry=calibration=limits=record=None
    context={"lift_states":{},"code_revision":code_revision()}
    if metric:
        calibration,geometry,limits,context=load_metric_inputs(p,args,(args.width,args.height))
        if args.conditions_record is not None:
            try:
                record=load_conditions_record(args.conditions_record,calibration)
            except (ValueError,KeyError) as exc:
                p.error(f"conditions record: {exc}")
            context["conditions_record"]={"file_name":args.conditions_record.name,
                                          "sha256":record["record_sha256"]}
        if live and (record is None or args.focus is None or
                     args.focus!=record["capture"]["focus_requested"]):
            p.error("live metric mode requires --conditions-record and the recorded manual focus")
    elif args.conditions_record is not None:
        p.error("--conditions-record requires calibration and geometry")
    synthetic_frame=None
    if args.synthetic:
        from .aruco_monitor_demo import scene
        synthetic_frame,calibration,geometry,_=scene()
        limits=PoseLimits(2,3.,0.001)
        context["calibration_note"]="virtual synthetic calibration"
    state={"selection":Selection(args.base),"advance":False,"axes":True,
           "distances":True,"angles":True,"detail":False}
    mouse={"hit":None,"context":None}
    def on_mouse(event,x,y,flags,param):
        if event not in (cv2.EVENT_LBUTTONDOWN,cv2.EVENT_RBUTTONDOWN):
            return
        ctx=mouse["context"]
        if ctx is None:
            return
        old_report,display_size,panel_size,preview_size,image_size,regions=ctx
        hit=pick_display_group(old_report,x,y,display_size,panel_size,preview_size,image_size,regions)
        if hit is not None:
            button="base" if event==cv2.EVENT_RBUTTONDOWN else "target"
            mouse["hit"]=(button,hit,old_report)
    font=ImageFont.truetype(str(args.font),18)
    backend=cv2.CAP_DSHOW if args.backend=="dshow" else cv2.CAP_MSMF
    factory=(lambda:cv2.VideoCapture(args.camera,backend)) if live else (
        lambda:cv2.VideoCapture(str(args.video)))
    source=None if args.synthetic else DiagnosticCapture(factory,live=live,approved=args.live_approved,
        width=args.width,height=args.height,fourcc=args.fourcc,backend=args.backend)
    focus=args.focus
    focus_result=None
    seq=0
    last=None
    try:
        if live and focus is not None:
            focus_result=source.focus(auto=False,value=focus)
        area=work_area()
        placed=False
        cv2.namedWindow("ArUco monitor",cv2.WINDOW_AUTOSIZE)
        cv2.setMouseCallback("ArUco monitor",on_mouse)
        while True:
            frame=synthetic_frame.copy() if args.synthetic else source.read()
            if frame is None:
                break
            now=time.perf_counter()
            meta=({"source":"synthetic_demo","actual_resolution":[frame.shape[1],frame.shape[0]],
                   "autofocus_raw":None,"focus_raw":None,"zoom_raw":None} if args.synthetic else source.metadata(frame))
            gate=metric_gate(mode=mode,metric=metric,
                expected_resolution=(args.width,args.height) if live or metric else None,
                meta=meta,focus_result=focus_result,record=record,
                requested_focus=focus_result.get("focus_requested") if focus_result else None)
            allowed=gate["allowed"]
            report=analyze(frame,calibration=calibration if allowed else None,
                           geometry=geometry,limits=limits,refinement=args.refinement,
                           context=dict(context,conditions_status=gate["status"]))
            if mouse["hit"] is not None:
                button,hit,shown=mouse["hit"]
                mouse["hit"]=None
                state["selection"].click(button,hit,shown)
            state["selection"].apply(report,advance=state["advance"])
            state["advance"]=False
            sel=state["selection"]
            report["overlay_flags"]={k:state[k] for k in ("axes","distances","angles")}
            report["metric_enabled"]=bool(allowed)
            report["metric_gate"]=gate
            seq+=1
            report.update(meta)
            report["frame_number"]=seq
            report["observed_loop_fps"]=None if last is None or now<=last else 1/(now-last)
            report["focus_request_result"]=focus_result
            last=now
            marked=draw_overlay(frame,report,calibration if allowed else None,
                target=sel.target,axes=state["axes"],distances=state["distances"],
                angles=state["angles"],axis_mm=args.axis_mm,labels=False)
            regions=[]
            panel,preview_size=compose(marked,report,args.font,geometry=geometry,
                detail=state["detail"],hit_regions=regions)
            d=ImageDraw.Draw(panel)
            first,second=status_lines(report)
            # compose() writes the safety notice at (12, height-55); keep it and
            # start the status to its right (width of the longer notice text).
            d.text((36+int(font.getlength("合成データ・実測ではありません")),panel.height-55),
                   first,font=font,fill="white")
            d.text((12,panel.height-30),second,font=font,fill="white")
            d.text((panel.width-520,panel.height-55),"左:対象 右:基準 B:切替 C:解除 R:自動 T:詳細",font=font,fill="white")
            d.text((panel.width-520,panel.height-30),"X/D/G:表示 S:保存 A/M:AF [ ]:焦点 Q:終了",font=font,fill="white")
            display=cv2.cvtColor(np.asarray(panel),cv2.COLOR_RGB2BGR)
            # Only the on-screen copy is reduced; detection used `frame` and S saves
            # the full-size frame and panel.
            scale=fit_display((display.shape[1],display.shape[0]),area)
            shown=display if scale>=1. else cv2.resize(display,None,fx=scale,fy=scale,
                                                       interpolation=cv2.INTER_AREA)
            h,w=frame.shape[:2]
            mouse["context"]=(report,(shown.shape[1],shown.shape[0]),panel.size,
                preview_size,(w,h),regions)
            cv2.imshow("ArUco monitor",shown)
            if not placed:
                cv2.moveWindow("ArUco monitor",area[0],area[1])
                placed=True
            action=handle_key(cv2.waitKey(30 if args.synthetic else 1)&255,state)
            if action=="quit":
                break
            if action=="save":
                folder=args.output/str(time.time_ns())
                try:
                    save_snapshot(folder,frame,panel,report)
                    sel.message=f"保存しました: {folder.name}"
                except Exception as exc:
                    # Partial folders are removed by save_snapshot; keep running.
                    sel.message=f"保存失敗（何も保存していません）: {type(exc).__name__}: {exc}"
            if live and action=="autofocus":
                focus_result=source.focus(auto=True)
            if live and action in ("manual","focus_down","focus_up") and focus is not None:
                if action=="focus_down":
                    focus=max(0.,focus-args.focus_step)
                if action=="focus_up":
                    focus+=args.focus_step
                focus_result=source.focus(auto=False,value=focus)
    finally:
        if source is not None:
            source.close()
        cv2.destroyAllWindows()


if __name__=="__main__":
    main()
