"""Diagnostic visualization of same-frame poses; no hardware access."""
import csv
import math
import numpy as np
from .models import RigidTransform
from .aruco_monitor_core import relative

COLORS={"x":"#ff5555","y":"#55dd77","z":"#5599ff",
        "distance":"#ffdd55","direction":"#ffaa44","yaw":"#cc88ff"}


def select_base(report, current=None, advance=False):
    names=sorted(name for name,row in report["groups"].items()
                 if row.get("status")=="診断用推定" and "T_cam_board" in row)
    if not names:
        return None
    if current not in names:
        return names[0]
    return names[(names.index(current)+1)%len(names)] if advance else current


def rebase(report, base):
    """Do not reuse any previous frame's pose or relative measurements."""
    report["base"]=base
    report["relative"]={}
    poses={name:RigidTransform(name,"C",row["T_cam_board"],"same-frame","diagnostic")
           for name,row in report["groups"].items()
           if row.get("status")=="診断用推定" and "T_cam_board" in row}
    if base in poses:
        report["relative"]={name:relative(poses[base],tf)
                            for name,tf in poses.items() if name!=base}
    return report


def map_points(report):
    """XY coordinates in chosen base, not a perspective image warp."""
    base=report.get("base")
    row=report["groups"].get(base,{})
    if row.get("status")!="診断用推定" or "T_cam_board" not in row:
        return {}
    return {base:(0.,0.),**{name:tuple(m["xyz_mm"][:2])
                             for name,m in report["relative"].items()}}


def draw_topdown(report, font, size=(500,400)):
    from PIL import Image, ImageDraw
    w,h=size
    image=Image.new("RGB",size,"#20262c")
    d=ImageDraw.Draw(image)
    d.text((12,8),"俯瞰図（基準XY平面・診断用）",font=font,fill="white")
    points=map_points(report)
    if not points:
        d.text((12,45),"有効な基準姿勢なし",font=font,fill="white")
        return image
    span=max(1.,max(abs(v) for p in points.values() for v in p))
    scale=min(w-100,h-100)/(2*span)
    cx,cy=w/2,h/2+15
    def pos(p):
        return cx+p[0]*scale,cy-p[1]*scale
    d.line((cx-40,cy,cx+40,cy),fill=COLORS["x"],width=2)
    d.line((cx,cy-40,cx,cy+40),fill=COLORS["y"],width=2)
    d.text((cx+42,cy),"X",font=font,fill=COLORS["x"])
    d.text((cx,cy-60),"Y",font=font,fill=COLORS["y"])
    for name,p in points.items():
        x,y=pos(p)
        m=report["relative"].get(name)
        if m:
            d.line((cx,cy,x,y),fill=COLORS["distance"],width=2)
            yaw=m["yaw_rad"]
            if yaw is not None:
                d.line((x,y,x+25*math.cos(yaw),y-25*math.sin(yaw)),
                       fill=COLORS["yaw"],width=3)
        d.ellipse((x-4,y-4,x+4,y+4),fill="white")
        d.text((min(x+6,w-110),max(30,y-18)),name,font=font,fill="white")
    d.text((12,h-24),f"目盛り換算: {1/scale:.2f} mm/px",font=font,fill="white")
    return image


def write_csv(path,report):
    fields=["frame_number","base","target","status","x_mm","y_mm","z_mm",
            "xy_distance_mm","distance_mm","direction_deg","elevation_deg","yaw_deg"]
    with open(path,"x",encoding="utf-8-sig",newline="") as f:
        writer=csv.DictWriter(f,fieldnames=fields)
        writer.writeheader()
        for name,row in sorted(report["groups"].items()):
            m=report["relative"].get(name)
            data=dict(frame_number=report.get("frame_number"),base=report.get("base"),
                      target=name,status=row["status"])
            if m:
                data.update(zip(("x_mm","y_mm","z_mm"),m["xyz_mm"]))
                for k in ("xy_distance_mm","distance_mm"):
                    data[k]=m[k]
                for k in ("direction","elevation","yaw"):
                    v=m[k+"_rad"]
                    data[k+"_deg"]=None if v is None else math.degrees(v)
            writer.writerow(data)
