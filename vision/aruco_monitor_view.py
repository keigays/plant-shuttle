"""Diagnostic visualization of same-frame poses; no hardware access."""
import csv
import io
import math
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
    # Keep each pose's calibration revision so relative() rejects mixing.
    poses={name:RigidTransform(name,"C",row["T_cam_board"],
                               row.get("pose_revision","unrecorded"),"diagnostic")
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


CSV_FIELDS=["captured_at_utc","frame_number","source","metric_enabled","conditions_status",
    "base","target","is_base","status","reason","marker_count","expected_markers",
    "rms_px","max_error_px","x_mm","y_mm","z_mm","xy_distance_mm","distance_mm",
    "direction_deg","elevation_deg","yaw_deg","lift_state","corner_refinement",
    "camera_id","calibration_id","calibration_sha256","geometry_sha256","code_commit"]


def csv_rows(report):
    rec=report.get("record") or {}
    cal=rec.get("calibration") or {}
    geo=rec.get("geometry") or {}
    lift=rec.get("lift_states") or {}
    common=dict(captured_at_utc=rec.get("captured_at_utc"),
        frame_number=report.get("frame_number"),source=report.get("source"),
        metric_enabled=report.get("metric_enabled"),
        conditions_status=(report.get("metric_gate") or {}).get("status"),
        base=report.get("base"),
        corner_refinement=(rec.get("detector") or {}).get("corner_refinement"),
        camera_id=cal.get("camera_id"),calibration_id=cal.get("calibration_id"),
        calibration_sha256=cal.get("sha256"),geometry_sha256=geo.get("sha256"),
        code_commit=(rec.get("code_revision") or {}).get("commit"))
    rows=[]
    for name,row in sorted(report["groups"].items()):
        data=dict(common,target=name,is_base=name==report.get("base"),
                  status=row["status"],reason=row.get("reason"),
                  marker_count=len(row.get("markers",())),
                  expected_markers=row.get("expected_markers"),
                  rms_px=row.get("rms_px"),max_error_px=row.get("max_error_px"),
                  lift_state=lift.get(name))
        m=report["relative"].get(name)
        if m:
            data.update(zip(("x_mm","y_mm","z_mm"),m["xyz_mm"]))
            for k in ("xy_distance_mm","distance_mm"):
                data[k]=m[k]
            for k in ("direction","elevation","yaw"):
                v=m[k+"_rad"]
                data[k+"_deg"]=None if v is None else math.degrees(v)
        rows.append(data)
    return rows


def csv_text(report):
    buffer=io.StringIO(newline="")
    writer=csv.DictWriter(buffer,fieldnames=CSV_FIELDS)
    writer.writeheader()
    writer.writerows(csv_rows(report))
    return buffer.getvalue()


def write_csv(path,report):
    text=csv_text(report)
    with open(path,"x",encoding="utf-8-sig",newline="") as f:
        f.write(text)


def estimable(report,name):
    row=report["groups"].get(name) or {}
    return row.get("status")=="診断用推定" and "T_cam_board" in row


def group_state(report,name):
    """Empty when usable in this frame, else a short reason for display."""
    if name is None or estimable(report,name):
        return ""
    row=report["groups"].get(name)
    if row is None:
        return "今フレーム未検出"
    return row["status"]+(f": {row['reason']}" if row.get("reason") else "")


class Selection:
    """Base/target choice. Clicks are judged on the report that was displayed."""
    def __init__(self,base=None):
        self.base=base
        self.target=None
        self.auto_target=True
        self.message=None

    def click(self,button,name,shown_report):
        if button=="base":
            if not estimable(shown_report,name):
                self.message=f"基準にできません（{group_state(shown_report,name)}）"
                return
            self.base=name
            self.message=f"基準を{name}に変更"
            if self.target==name:
                self.target=None
                self.auto_target=True
        elif button=="target":
            if name==self.base:
                self.message="基準と同じセットは対象にできません"
                return
            self.target=name
            self.auto_target=False
            self.message=f"対象を{name}に変更"
        else:
            raise ValueError("unknown button")

    def clear_target(self):
        self.target=None
        self.auto_target=False
        self.message="対象解除（全セット表示）"

    def restore_auto(self):
        self.auto_target=True
        self.message="対象を自動選択に戻しました"

    def apply(self,report,*,advance=False):
        """Choose base, compute this frame's relatives, then the auto target."""
        if advance:
            self.base=select_base(report,self.base,advance=True)
        elif self.base is None:
            self.base=select_base(report)
        rebase(report,self.base)
        if self.auto_target:
            self.target=next(iter(report["relative"])) if len(report["relative"])==1 else None
        report["selected_target"]=self.target
        report["selected_measurement"]=report["relative"].get(self.target)
        report["base_state"]=group_state(report,self.base) if self.base else "基準なし"
        report["target_state"]=group_state(report,self.target)
        report["ui_message"]=self.message
        return report
