"""Explicit command-line offline evaluation. Run from project root."""
import argparse
import json
from pathlib import Path
from .evaluation import digest, read_image, render_detections, inspect_intrinsics
from .detection import FlowerDetector

KNOWN_SHA="5113104a49785a922c1de0fda0158b5c5ad190363dde647ad2ca258490a35499"

def main():
    parser=argparse.ArgumentParser(description="Offline inspection only; no camera or actuator.")
    sub=parser.add_subparsers(dest="command",required=True)
    p=sub.add_parser("intrinsics")
    p.add_argument("--file",type=Path,required=True)
    p=sub.add_parser("detect")
    p.add_argument("--weights",type=Path,required=True)
    p.add_argument("--image",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--device",required=True)
    p.add_argument("--class-name",required=True)
    p.add_argument("--confidence",type=float,required=True)
    p.add_argument("--trusted-local-weights",action="store_true",required=True)
    args=parser.parse_args()
    if args.command=="intrinsics":
        print(json.dumps(inspect_intrinsics(args.file),indent=2))
        return
    # Restrict output to the already ignored local test-image tree.
    root=Path.cwd().resolve()
    allowed=root/"my_test_images"
    if allowed.resolve()!=allowed or not allowed.is_dir():
        raise ValueError("existing local my_test_images directory required")
    output=args.output.resolve()
    if not output.is_relative_to(allowed) or output.suffix.lower()!=".png":
        raise ValueError("output must be PNG inside my_test_images")
    if output.exists() or output==args.image.resolve():
        raise FileExistsError("choose a new output path")
    if args.weights.suffix.lower()!=".pt" or digest(args.weights)!=KNOWN_SHA:
        raise ValueError("checkpoint differs from previously reported SHA256")
    frame=read_image(args.image)
    detector=FlowerDetector.from_local_weights(args.weights,trusted=args.trusted_local_weights,
        class_name=args.class_name,device=args.device,confidence=args.confidence)
    detections=detector.detect(frame)
    canvas=render_detections(frame,detections)
    import cv2
    ok,encoded=cv2.imencode(".png",canvas)
    if not ok:
        raise ValueError("PNG encoding failed")
    with output.open("xb") as f:
        f.write(encoded.tobytes())
    print(json.dumps({"status":"offline_observation_only","image_sha256":frame.stamp.frame_id,
        "model_sha256":KNOWN_SHA,"class_name":args.class_name,"device":args.device,
        "confidence_threshold":args.confidence,"resolution":frame.stamp.resolution,
        "count":len(detections),"detections":[{"detection_id":d.detection_id,
        "bbox":d.bbox_xyxy_px,"center_px":d.center_uv_px,"confidence":d.confidence}
        for d in detections],"physical_acceptance":"not_evaluated"},indent=2))

if __name__=="__main__":
    main()
