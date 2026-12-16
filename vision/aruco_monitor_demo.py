"""Synthetic demo only: no device, no production calibration, no motion."""
import argparse
from pathlib import Path
import numpy as np
from .models import CameraIntrinsics
from .calibration import IntrinsicCalibration
from .markers import PoseLimits
from .aruco_monitor import analyze, render
from .aruco_monitor_view import rebase, draw_topdown, write_csv
from .aruco_monitor_overlay import draw_overlay
from .aruco_monitor_live import save_snapshot


def scene():
    import cv2
    w,h=1280,720
    k=np.array([[900.,0,640.],[0,900.,360.],[0,0,1.]])
    d=np.zeros(5)
    cal=IntrinsicCalibration(CameraIntrinsics("synthetic","demo",(w,h),
        900.,900.,640.,360.),tuple(float(v) for v in d),0.,"0"*64)
    def square(x,y,z):
        return [(x,y+40,z),(x+40,y+40,z),(x+40,y,z),(x,y,z)]
    geometry={"agv_1":{220:square(-20,70,120),221:square(-90,-60,120),
                       222:square(50,-60,120)},
              "pallet_1":{0:square(0,160,0),1:square(160,160,0),
                          2:square(0,0,0),3:square(160,0,0)}}
    rv=np.array([2.6,0.2,-0.1])
    r,_=cv2.Rodrigues(rv)
    ta=np.array([-160.,0.,900.])
    delta=np.array([230.,-40.,150.])
    translations={"agv_1":ta,"pallet_1":ta+r@delta}
    image=np.full((h,w),255,np.uint8)
    dictionary=cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_250)
    for name,board in geometry.items():
        for i,corners in board.items():
            uv,_=cv2.projectPoints(np.array(corners,float),rv,translations[name],k,d)
            target=uv.reshape(4,2).astype(np.float32)
            marker=cv2.aruco.generateImageMarker(dictionary,i,240)
            src=np.array([[0,0],[239,0],[239,239],[0,239]],np.float32)
            transform=cv2.getPerspectiveTransform(src,target)
            warped=cv2.warpPerspective(marker,transform,(w,h),
                flags=cv2.INTER_NEAREST,borderValue=255)
            image=np.minimum(image,warped)
    return cv2.cvtColor(image,cv2.COLOR_GRAY2BGR),cal,geometry,delta


def evaluate():
    image,cal,geometry,delta=scene()
    report=analyze(image,calibration=cal,geometry=geometry,
                   limits=PoseLimits(2,3.,0.001),base="agv_1")
    rebase(report,"agv_1")
    report.update(source="synthetic_demo",metric_enabled=True,
                  expected_relative_xyz_mm=delta.tolist(),frame_number=1)
    return image,cal,report


def main():
    from PIL import Image, ImageDraw, ImageFont
    p=argparse.ArgumentParser(description="合成画像デモ・実機接続なし")
    p.add_argument("--font",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    args=p.parse_args()
    image,cal,report=evaluate()
    font=ImageFont.truetype(str(args.font),18)
    marked=draw_overlay(image,report,cal)
    preview=render(marked,report,args.font)
    top=draw_topdown(report,font)
    panel=Image.new("RGB",(preview.width+top.width,max(preview.height,top.height)+40),"#20262c")
    panel.paste(preview,(0,0))
    panel.paste(top,(preview.width,0))
    ImageDraw.Draw(panel).text((10,panel.height-30),"合成データ専用・実測結果ではありません",font=font,fill="white")
    save_snapshot(args.output,image,panel,report)
    write_csv(args.output/"measurements.csv",report)


if __name__=="__main__":
    main()
