"""Explicit camera-only preview CLI. Do not run without separate authorization."""
import argparse
from pathlib import Path
import time
import uuid
from .camera import CameraSource, opencv_backend
from .calibration import load_legacy_intrinsics
from .detection import FlowerDetector
from .evaluation import digest, inspect_intrinsics
from .evaluate_saved import KNOWN_SHA
from .live_evaluation import observe_loop
from .models import positive


def main():
    parser=argparse.ArgumentParser(description="Camera-only diagnostic preview; no actuator access.")
    parser.add_argument("--weights",type=Path,required=True)
    parser.add_argument("--intrinsics",type=Path,required=True)
    parser.add_argument("--camera-index",type=int,required=True)
    parser.add_argument("--camera-id",required=True)
    parser.add_argument("--backend",choices=("dshow","msmf"),required=True)
    parser.add_argument("--width",type=int,required=True)
    parser.add_argument("--height",type=int,required=True)
    parser.add_argument("--device",required=True)
    parser.add_argument("--confidence",type=float,required=True)
    parser.add_argument("--timeout-s",type=float,required=True)
    parser.add_argument("--roundtrip-limit-px",type=float,required=True)
    parser.add_argument("--trusted-local-weights",action="store_true",required=True)
    parser.add_argument("--camera-preview-authorized",action="store_true",required=True)
    args=parser.parse_args()
    if args.camera_index<0 or min(args.width,args.height)<=0:
        raise ValueError("invalid camera configuration")
    positive(args.timeout_s)
    positive(args.roundtrip_limit_px)
    if args.weights.suffix.lower()!=".pt" or digest(args.weights)!=KNOWN_SHA:
        raise ValueError("checkpoint differs from reported SHA256")
    resolution=(args.width,args.height)
    report=inspect_intrinsics(args.intrinsics)
    if tuple(report["resolution"])!=resolution:
        raise ValueError("requested resolution differs from calibration")
    calibration=load_legacy_intrinsics(args.intrinsics,camera_id=args.camera_id,
        calibration_id=report["sha256"],expected_resolution=resolution,
        max_rms_px=max(report["rms_px"],1e-12))
    if calibration.source_digest!=report["sha256"]:
        raise ValueError("calibration changed during inspection")
    if args.device!="cpu":
        import torch
        if not (args.device.startswith("cuda:") and args.device[5:].isdigit()):
            raise ValueError("explicit cpu or cuda:N required")
        index=int(args.device[5:])
        if not torch.cuda.is_available() or index>=torch.cuda.device_count():
            raise RuntimeError("requested GPU unavailable; no automatic fallback")
    detector=FlowerDetector.from_local_weights(args.weights,trusted=args.trusted_local_weights,
        class_name="pistil",device=args.device,confidence=args.confidence)
    import cv2
    backend={"dshow":cv2.CAP_DSHOW,"msmf":cv2.CAP_MSMF}[args.backend]
    source=CameraSource(camera_id=args.camera_id,resolution=resolution,source_epoch=uuid.uuid4().hex)
    window="Plant Shuttle - diagnostic only"
    print("Calibration device identity unverified; no motion authorization.",flush=True)
    try:
        source.open(lambda:opencv_backend(args.camera_index,backend,resolution),
                    approved=args.camera_preview_authorized)
        cv2.namedWindow(window,cv2.WINDOW_NORMAL)
        count=observe_loop(source,detector,calibration,clock=time.monotonic,
            show=lambda image:cv2.imshow(window,image),
            wait_key=lambda:cv2.waitKey(1)&255,
            is_visible=lambda:cv2.getWindowProperty(window,cv2.WND_PROP_VISIBLE)>=1,
            timeout_s=args.timeout_s,roundtrip_limit_px=args.roundtrip_limit_px,
            environment_revision="diagnostic-unverified")
        print(f"Preview ended; displayed frames: {count}",flush=True)
    finally:
        try:
            source.close()
        finally:
            cv2.destroyAllWindows()


if __name__=="__main__":
    main()
