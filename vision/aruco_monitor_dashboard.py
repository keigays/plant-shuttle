"""Shared offline/live dashboard. No hardware access or pose estimation."""
import math
import numpy as np
from .aruco_monitor_view import COLORS, map_points


def display_name(name):
    if name is None:
        return "未選択"
    for prefix,label in (("agv_","AGV"),("pallet_","パレット"),("station_","ステーション")):
        if name.startswith(prefix):
            return label+name[len(prefix):]
    return name


def board_polygons(report, geometry):
    """Registered marker polygons projected into the current base XY plane."""
    base=report.get("base")
    valid={n:np.asarray(row["T_cam_board"],float) for n,row in report["groups"].items()
           if row.get("status")=="診断用推定" and "T_cam_board" in row}
    if base not in valid:
        return {}
    a=valid[base]
    result={}
    for name,t in valid.items():
        for i,corners in (geometry or {}).get(name,{}).items():
            p=np.asarray(corners,float)
            if p.shape!=(4,3) or not np.isfinite(p).all():
                continue
            cam=p@t[:3,:3].T+t[:3,3]
            xy=((cam-a[:3,3])@a[:3,:3])[:,:2]
            result[(name,i)]=xy.tolist()
    return result


def grid_step(mm_per_pixel):
    if not math.isfinite(mm_per_pixel) or mm_per_pixel<=0:
        raise ValueError("invalid scale")
    n=mm_per_pixel*45
    decade=10**math.floor(math.log10(n))
    return next(v*decade for v in (1,2,5,10) if v*decade>=n)


def camera_preview(image,report,font,detail=False,hit_regions=None):
    import cv2
    from PIL import Image,ImageDraw
    h,w=image.shape[:2]
    scale=min(1.,960/w,540/h)
    preview=cv2.resize(image,(max(1,round(w*scale)),max(1,round(h*scale))))
    canvas=Image.fromarray(cv2.cvtColor(preview,cv2.COLOR_BGR2RGB))
    d=ImageDraw.Draw(canvas)
    sx,sy=canvas.width/w,canvas.height/h
    occupied=[]
    for name,row in report["groups"].items():
        color=("#ff5555" if row["status"]=="ID重複" else "#5599ff" if name==report.get("base") else "#ffdd55" if name==report.get("selected_target") else "#55e5a0")
        for marker in row["markers"]:
            pts=[(x*sx,y*sy) for x,y in marker["corners_uv_px"]]
            d.line(pts+[pts[0]],fill=color,width=2)
            cx,cy=marker["center_uv_px"]
            cx,cy=cx*sx,cy*sy
            label=f"ID {marker['id']}"
            if detail:
                label+=f" / {marker['mean_edge_px']:.1f}px"
            bb=d.textbbox((0,0),label,font=font)
            tw,th=bb[2]-bb[0]+8,bb[3]-bb[1]+8
            if tw>canvas.width or th>canvas.height:
                continue
            candidates=[(cx+12,cy-th-10),(cx-tw-12,cy-th-10),
                        (cx+12,cy+10),(cx-tw-12,cy+10)]
            for x,y in candidates:
                x=max(0,min(x,canvas.width-tw));y=max(0,min(y,canvas.height-th))
                rect=(x,y,x+tw,y+th)
                if any(x<q[2] and x+tw>q[0] and y<q[3] and y+th>q[1] for q in occupied):
                    continue
                occupied.append(rect)
                if hit_regions is not None and row["status"]!="ID重複":
                    hit_regions.append((name,rect))
                d.line((cx,cy,x+tw/2,y+th/2),fill=color,width=1)
                d.rectangle(rect,fill="#20262c")
                d.text((x+4,y+2-bb[1]),label,font=font,fill=color)
                break
            if detail:
                for i,p in enumerate(pts):
                    d.text(p,str(i),font=font,fill="yellow",stroke_width=1,stroke_fill="black")
    return canvas


def topdown(report,geometry,font,size=(500,350)):
    from PIL import Image,ImageDraw
    w,h=size
    im=Image.new("RGB",size,"#252d38");d=ImageDraw.Draw(im)
    d.text((12,8),"俯瞰図 / 基準XY平面",font=font,fill="white")
    points=map_points(report)
    if not points:
        d.text((12,50),"有効な基準姿勢なし",font=font,fill="white")
        return im
    polygons=board_polygons(report,geometry)
    allp=list(points.values())+[p for poly in polygons.values() for p in poly]
    xmin,xmax=min(p[0] for p in allp),max(p[0] for p in allp)
    ymin,ymax=min(p[1] for p in allp),max(p[1] for p in allp)
    scale=min((w-130)/max(100,xmax-xmin),(h-125)/max(100,ymax-ymin))
    mx,my=(xmin+xmax)/2,(ymin+ymax)/2
    def pos(p):
        return w/2+15+(p[0]-mx)*scale,(h-25)/2-(p[1]-my)*scale
    step=grid_step(1/scale)
    for i in range(math.floor(xmin/step),math.ceil(xmax/step)+1):
        x=pos((i*step,0))[0]
        if 48<x<w-24:
            d.line((x,35,x,h-65),fill="#414b58")
            d.text((x,h-61),f"{i*step:g}",font=font,fill="#aab4c0",anchor="mt")
    for i in range(math.floor(ymin/step),math.ceil(ymax/step)+1):
        y=pos((0,i*step))[1]
        if 35<y<h-65:
            d.line((48,y,w-24,y),fill="#414b58")
            d.text((44,y),f"{i*step:g}",font=font,fill="#aab4c0",anchor="rm")
    ox,oy=pos((0,0))
    d.line((48,oy,w-24,oy),fill=COLORS["x"],width=1)
    d.line((ox,35,ox,h-65),fill=COLORS["y"],width=1)
    d.text((w-22,oy),"X",font=font,fill=COLORS["x"])
    d.text((ox+5,32),"Y",font=font,fill=COLORS["y"])
    for (name,i),poly in polygons.items():
        pts=[pos(p) for p in poly]
        d.polygon(pts,fill="#414d59",outline="#a9c9df")
        x,y=np.mean(pts,axis=0)
        d.text((x,y),str(i),font=font,fill="white",anchor="mm")
    for name,p in points.items():
        x,y=pos(p);m=report["relative"].get(name)
        if m:
            d.line((ox,oy,x,y),fill=COLORS["distance"],width=2)
            yaw=m["yaw_rad"]
            if yaw is not None:
                d.line((x,y,x+28*math.cos(yaw),y-28*math.sin(yaw)),fill=COLORS["yaw"],width=3)
        d.ellipse((x-4,y-4,x+4,y+4),fill="white")
        d.text((min(x+6,w-125),max(35,y-22)),display_name(name),font=font,fill="white")
    d.text((12,h-26),f"グリッド {step:g} mm / 登録マーカー配置",font=font,fill="white")
    return im


def compose(image,report,font_path,*,geometry=None,detail=False,hit_regions=None):
    """Return panel and exact camera preview size for click mapping."""
    from PIL import Image,ImageDraw,ImageFont
    font=ImageFont.truetype(str(font_path),18)
    camera=camera_preview(image,report,font,detail,hit_regions)
    top=topdown(report,geometry,font,(500,350))
    target=report.get("selected_target")
    if "selected_target" not in report and len(report["relative"])==1:
        target=next(iter(report["relative"]))
    m=report["relative"].get(target)
    rows=sorted(report["groups"].items())
    right_height=440  # up to 17 text lines (values, gate reasons, message)
    left_height=max(camera.height+100,camera.height+70+26*len(rows))
    panel=Image.new("RGB",(max(camera.width,620)+500,
        max(left_height,right_height+350)+80),"#171d26")
    left_width=panel.width-500
    panel.paste(camera,(0,0))
    panel.paste(top,(left_width,right_height))
    d=ImageDraw.Draw(panel);x=left_width+16;y=8
    def line(s,color="white"):
        nonlocal y
        d.text((x,y),s,font=font,fill=color);y+=25
    warn="#ff7777"
    line("相対位置計測 / 診断専用")
    base_state=report.get("base_state") or ""
    line("基準: "+display_name(report.get("base"))+(f"（{base_state}）" if base_state else ""),
         warn if base_state else "white")
    target_state=report.get("target_state") or ""
    if target is None:
        line("対象: 未選択（全セット表示）")
    else:
        line("対象: "+display_name(target)+(f"（{target_state}）" if target_state else ""),
             warn if target_state else "white")
    if m:
        for key,v in zip(("x","y","z"),m["xyz_mm"]):
            line(f"{key.upper()}  {v:+.2f} mm",COLORS[key])
        line(f"水平距離  {m['xy_distance_mm']:.2f} mm",COLORS["distance"])
        line(f"3次元距離  {m['distance_mm']:.2f} mm",COLORS["distance"])
        for key,label,color in (("direction_rad","方向角","direction"),("elevation_rad","仰俯角","direction"),("yaw_rad","相対回転角","yaw")):
            v=m[key];line(label+("  未定義" if v is None else f"  {math.degrees(v):+.2f}°"),COLORS[color])
    else:
        line("計測値なし")
    gate=report.get("metric_gate")
    if gate:
        line("計測: "+gate["status"],"white" if gate["allowed"] else warn)
        for reason in gate["reasons"][:3]:
            line("  "+reason,warn)
        for note in gate.get("unverified",())[:1]:
            line("  "+note,"#ffdd55")
    if report.get("ui_message"):
        line(report["ui_message"],"#ffdd55")
    x=12;y=camera.height+10;line("認識状況 / 再投影誤差")
    for name,row in rows:
        expected=row.get("expected_markers")
        n=len(row["markers"])
        status=f"{display_name(name)}  {n}"+(f"/{expected}" if expected else "")+f" 枚  {row['status']}"
        lift=((report.get("record") or {}).get("lift_states") or {}).get(name)
        if lift:
            status+=f" / 昇降:{lift}"
        if "rms_px" in row:
            status+=f" / RMS {row['rms_px']:.3f} px"
        line(status)
    line(f"検出時間 {report['detection_ms']:.2f} ms")
    d.text((12,panel.height-55),"合成データ・実測ではありません" if report.get("source")=="synthetic_demo" else "診断専用・実機制御不可",font=font,fill="white")
    return panel,camera.size
