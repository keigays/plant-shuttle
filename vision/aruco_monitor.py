"""Saved-image diagnostic viewer; live device access deliberately not enabled."""
import argparse
import json
import math
from pathlib import Path
import time
import numpy as np
from .aruco_monitor_core import detect, partition, pixel_info, estimate_group, relative
from .camera import CapturedFrame
from .models import FrameStamp
from .calibration import load_legacy_intrinsics
from .markers import PoseLimits


def analyze(image, *, calibration=None, geometry=None, limits=None, base=None):
    start = time.perf_counter()
    observations = detect(image)
    detection_ms = (time.perf_counter()-start)*1000
    groups, conflicts = partition(observations)
    h,w = image.shape[:2]
    stamp = FrameStamp(calibration.intrinsics.camera_id if calibration else "saved",
                       "saved", "1", 0., (w,h), "diagnostic")
    frame = CapturedFrame.from_array(stamp,image,"saved",0.,0.)
    report = {"resolution":[w,h], "dictionary":"DICT_4X4_250",
              "detection_ms":detection_ms, "groups":{}, "relative":{},
              "base":base, "diagnostic_only":True}
    poses = {}
    for name, obs in sorted(groups.items()):
        row = {"markers":[dict(id=i,corners_uv_px=c,**pixel_info(c)) for i,c in obs],
               "status":"配置未登録"}
        report["groups"][name] = row
        if name in conflicts:
            row["status"] = "ID重複"
        elif calibration is None:
            row["status"] = "未校正"
        elif geometry and name in geometry and limits is not None:
            try:
                tf,rms,maximum = estimate_group(frame,calibration,name,
                                                geometry[name],obs,limits)
                poses[name] = tf
                row.update(status="診断用推定", rms_px=rms, max_error_px=maximum,
                           T_cam_board=tf.matrix)
            except ValueError as exc:
                row.update(status="推定不可",reason=str(exc))
    if base in poses:
        report["relative"] = {name:relative(poses[base],pose)
                              for name,pose in poses.items() if name != base}
    report["processing_ms"] = (time.perf_counter()-start)*1000
    return report


def render(image, report, font_path):
    """Pillow Japanese text; explicit font, no implicit download."""
    import cv2
    from PIL import Image, ImageDraw, ImageFont
    scale = min(1., 1400/image.shape[1])
    preview = cv2.resize(image,None,fx=scale,fy=scale)
    canvas = Image.fromarray(cv2.cvtColor(preview,cv2.COLOR_BGR2RGB))
    font = ImageFont.truetype(str(font_path), 18)
    draw = ImageDraw.Draw(canvas)
    for name,row in report["groups"].items():
        color = "#ff5555" if row["status"]=="ID重複" else "#55e5a0"
        for marker in row["markers"]:
            pts = [tuple(float(v)*scale for v in p) for p in marker["corners_uv_px"]]
            draw.line(pts+[pts[0]],fill=color,width=2)
            for i,p in enumerate(pts):
                draw.text(p,str(i),font=font,fill="#ffff55",stroke_width=1,stroke_fill="black")
            cx,cy = [v*scale for v in marker["center_uv_px"]]
            top = ((pts[0][0]+pts[1][0])/2,(pts[0][1]+pts[1][1])/2)
            draw.line([(cx,cy),top],fill="#ff9933",width=3)
            draw.text((cx,cy),f"ID {marker['id']} {name} {marker['mean_edge_px']:.1f}px",
                      font=font,fill=color,stroke_width=2,stroke_fill="black")
    lines = ["診断専用・実機制御不可",f"基準: {report['base']}"]
    for name,row in report["groups"].items():
        lines.append(f"{name}: {len(row['markers'])}枚 / {row['status']}")
    for name,m in report["relative"].items():
        x,y,z=m["xyz_mm"]
        angle=m["direction_rad"]
        direction="未定義" if angle is None else f"{math.degrees(angle):.1f}°"
        lines.append(f"{name}: XYZ ({x:.1f}, {y:.1f}, {z:.1f}) mm")
        lines.append(f"XY距離 {m['xy_distance_mm']:.1f}mm / 方向 {direction}")
    panel=Image.new("RGB",(max(canvas.width,900),canvas.height+30+26*len(lines)), "#20262c")
    panel.paste(canvas,(0,0))
    d=ImageDraw.Draw(panel)
    for i,line in enumerate(lines):
        d.text((12,canvas.height+10+i*26),line,font=font,fill="white")
    return panel


def main():
    import cv2
    p=argparse.ArgumentParser(description="保存画像ArUco診断（カメラ起動なし）")
    p.add_argument("image",type=Path)
    p.add_argument("--report",type=Path,required=True)
    p.add_argument("--preview",type=Path)
    p.add_argument("--font",type=Path)
    p.add_argument("--geometry",type=Path)
    p.add_argument("--calibration",type=Path)
    p.add_argument("--camera-id")
    p.add_argument("--calibration-id")
    p.add_argument("--max-rms",type=float)
    p.add_argument("--max-corner-error",type=float)
    p.add_argument("--min-solution-gap",type=float)
    p.add_argument("--base")
    args=p.parse_args()
    if args.preview and not args.font:
        p.error("--preview requires --font")
    if args.preview and args.preview.suffix.lower()!=".png":
        p.error("--preview must be PNG")
    if args.preview and args.preview.resolve()==args.report.resolve():
        p.error("output paths must differ")
    for path in (args.report,args.preview):
        if path and path.exists():
            p.error("output already exists")
    image=cv2.imdecode(np.frombuffer(args.image.read_bytes(),np.uint8),cv2.IMREAD_COLOR)
    if image is None:
        p.error("image decode failed")
    calibration=geometry=limits=None
    if args.calibration or args.geometry:
        if not all(v is not None for v in (args.calibration,args.geometry,args.camera_id,
                    args.calibration_id,args.max_rms,args.max_corner_error,args.min_solution_gap)):
            p.error("metric diagnosis requires geometry, calibration, identity and explicit limits")
        calibration=load_legacy_intrinsics(args.calibration,camera_id=args.camera_id,
            calibration_id=args.calibration_id,expected_resolution=(image.shape[1],image.shape[0]),
            max_rms_px=args.max_rms)
        raw=json.loads(args.geometry.read_text(encoding="utf-8"))
        geometry={name:{int(i):c for i,c in board.items()} for name,board in raw.items()}
        limits=PoseLimits(2,args.max_corner_error,args.min_solution_gap)
    report=analyze(image,calibration=calibration,geometry=geometry,limits=limits,base=args.base)
    if args.preview:
        preview=render(image,report,args.font)
        with args.preview.open("xb") as f:
            preview.save(f,format="PNG")
    with args.report.open("x",encoding="utf-8") as f:
        json.dump(report,f,ensure_ascii=False,indent=2,allow_nan=False)


if __name__=="__main__":
    main()
