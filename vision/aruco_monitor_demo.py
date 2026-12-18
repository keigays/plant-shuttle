"""Synthetic demo only: no device, no production calibration, no motion."""
import argparse
import math
from pathlib import Path
import numpy as np
from .models import CameraIntrinsics
from .calibration import IntrinsicCalibration
from .markers import PoseLimits
from .aruco_monitor import analyze
from .aruco_monitor_view import rebase
from .aruco_monitor_overlay import draw_overlay
from .aruco_monitor_record import save_snapshot
from .aruco_monitor_dashboard import compose


def rot_z(deg):
    c,s=math.cos(math.radians(deg)),math.sin(math.radians(deg))
    return np.array([[c,-s,0.],[s,c,0.],[0.,0.,1.]])


def scene(scale=1, target_yaw_deg=0.):
    """Virtual 40 mm markers. scale=3 gives 3840x2160 with the same view.

    The pallet is rotated by target_yaw_deg about the AGV +Z axis, so the
    expected relative yaw is that angle (counter-clockwise positive).
    """
    import cv2
    w,h=1280*scale,720*scale
    k=np.array([[900.*scale,0,640.*scale],[0,900.*scale,360.*scale],[0,0,1.]])
    d=np.zeros(5)
    cal=IntrinsicCalibration(CameraIntrinsics("synthetic","demo",(w,h),
        *(float(k[a,b]) for a,b in ((0,0),(1,1),(0,2),(1,2)))),
        tuple(float(v) for v in d),0.,"0"*64)
    def square(x,y,z):
        return [(x,y+40,z),(x+40,y+40,z),(x+40,y,z),(x,y,z)]
    geometry={"agv_1":{220:square(-20,70,120),221:square(-90,-60,120),
                       222:square(50,-60,120)},
              "pallet_1":{0:square(0,160,0),1:square(160,160,0),
                          2:square(0,0,0),3:square(160,0,0)}}
    r,_=cv2.Rodrigues(np.array([2.6,0.2,-0.1]))
    ta=np.array([-160.,0.,900.])
    delta=np.array([230.,-40.,150.])
    poses={"agv_1":(r,ta),"pallet_1":(r@rot_z(target_yaw_deg),ta+r@delta)}
    image=np.full((h,w),255,np.uint8)
    dictionary=cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_250)
    for name,board in geometry.items():
        rm,t=poses[name]
        rv,_=cv2.Rodrigues(rm)
        for i,corners in board.items():
            uv,_=cv2.projectPoints(np.array(corners,float),rv,t,k,d)
            target=uv.reshape(4,2).astype(np.float32)
            marker=cv2.aruco.generateImageMarker(dictionary,i,240)
            src=np.array([[0,0],[239,0],[239,239],[0,239]],np.float32)
            transform=cv2.getPerspectiveTransform(src,target)
            warped=cv2.warpPerspective(marker,transform,(w,h),
                flags=cv2.INTER_NEAREST,borderValue=255)
            image=np.minimum(image,warped)
    return cv2.cvtColor(image,cv2.COLOR_GRAY2BGR),cal,geometry,delta


def evaluate(scale=1, target_yaw_deg=0., refinement="none"):
    image,cal,geometry,delta=scene(scale,target_yaw_deg)
    report=analyze(image,calibration=cal,geometry=geometry,
                   limits=PoseLimits(2,3.,0.001),base="agv_1",refinement=refinement,
                   context={"calibration_note":"virtual synthetic calibration",
                            "lift_states":{},"conditions_status":"合成データ"})
    rebase(report,"agv_1")
    report.update(source="synthetic_demo",metric_enabled=True,
                  expected_relative_xyz_mm=delta.tolist(),
                  expected_relative_yaw_deg=float(target_yaw_deg),frame_number=1)
    return image,cal,report


def main():
    p=argparse.ArgumentParser(description="合成画像デモ・実機接続なし")
    p.add_argument("--font",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--yaw",type=float,default=0.,help="パレットの相対回転角（度、反時計回り正）")
    args=p.parse_args()
    image,cal,report=evaluate(target_yaw_deg=args.yaw)
    _,_,geometry,_=scene(target_yaw_deg=args.yaw)
    marked=draw_overlay(image,report,cal,axis_mm=80.,labels=False)
    panel,_=compose(marked,report,args.font,geometry=geometry)
    save_snapshot(args.output,image,panel,report)


if __name__=="__main__":
    main()
