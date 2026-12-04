"""Camera-only ArUco diagnostic CLI. Separate execution approval required."""
import argparse
from pathlib import Path
import time
import uuid
from .camera import CameraSource,opencv_backend
from .calibration import load_legacy_intrinsics
from .evaluation import inspect_intrinsics
from .markers import MarkerPoseEstimator,PoseLimits
from .marker_evaluation import load_board,observe,save_observation

def main():
    p=argparse.ArgumentParser()
    for key in ("board","intrinsics"):
        p.add_argument("--"+key,type=Path,required=True)
    for key in ("camera-index","min-markers"):
        p.add_argument("--"+key,type=int,required=True)
    for key in ("max-corner-error-px","min-solution-gap-px","axis-mm"):
        p.add_argument("--"+key,type=float,required=True)
    p.add_argument("--output-name",required=True)
    p.add_argument("--camera-preview-authorized",action="store_true",required=True)
    a=p.parse_args()
    board=load_board(a.board)
    estimator=MarkerPoseEstimator(board,PoseLimits(a.min_markers,a.max_corner_error_px,a.min_solution_gap_px))
    report=inspect_intrinsics(a.intrinsics)
    resolution=tuple(report["resolution"])
    calibration=load_legacy_intrinsics(a.intrinsics,camera_id="diagnostic-camera",
        calibration_id=report["sha256"],expected_resolution=resolution,max_rms_px=max(report["rms_px"],1e-12))
    if calibration.source_digest!=report["sha256"]: raise ValueError("calibration changed")
    if not a.output_name.isascii() or not a.output_name.replace("-","").replace("_","").isalnum():
        raise ValueError("simple output name required")
    root=Path.cwd().resolve()/"my_test_images"
    if root.resolve()!=root or not root.is_dir(): raise ValueError("local output root required")
    out=root/a.output_name
    out.mkdir(exist_ok=False)
    import cv2
    source=CameraSource(camera_id="diagnostic-camera",resolution=resolution,source_epoch=uuid.uuid4().hex)
    window="ArUco diagnostic - A/B save, Q quit"
    saved=set()
    try:
        source.open(lambda:opencv_backend(a.camera_index,cv2.CAP_DSHOW,resolution),approved=a.camera_preview_authorized)
        cv2.namedWindow(window,cv2.WINDOW_NORMAL)
        while True:
            frame=source.capture(environment_revision="diagnostic-unverified",deadline=time.monotonic()+30)
            canvas,obs,pose,status=observe(frame,calibration,estimator,a.axis_mm)
            cv2.imshow(window,canvas)
            key=cv2.waitKey(1)&255
            if key in (27,ord("q"),ord("Q")) or cv2.getWindowProperty(window,cv2.WND_PROP_VISIBLE)<1: break
            if key in (ord("a"),ord("A"),ord("b"),ord("B")):
                label=chr(key).upper()
                if pose is None or label in saved or (label=="B" and "A" not in saved):
                    print("Not saved: invalid pose, duplicate, or A required",flush=True)
                else:
                    save_observation(out,label,frame,calibration,estimator,obs,pose)
                    saved.add(label)
                    print("Saved "+label,flush=True)
    finally:
        try: source.close()
        finally: cv2.destroyAllWindows()

if __name__=="__main__":
    main()
