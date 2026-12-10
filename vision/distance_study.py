"""Diagnostic-only distance experiment: capture with explicit approval, save evidence.
No motion, training, calibration edits, or automatic device discovery.
"""
import argparse
from dataclasses import asdict
import json
from pathlib import Path
import subprocess
import time
import uuid

from .camera import CameraSource, opencv_backend
from .evaluation import digest, read_image
from .evaluate_saved import KNOWN_SHA
from .recognition_diagnostics import draw, run_method, save_raw, CLASSES

DISTANCES = (200, 300, 400, 500, 600)
REPEATS = 3


def capture_plan():
    return tuple((d, i) for d in DISTANCES for i in range(1, REPEATS+1))


def measured_distance(value, nominal):
    d = float(value)
    import math
    if not math.isfinite(d) or d <= 0 or abs(d - nominal) > 20:
        raise ValueError("Measure the reference flower; distance must be within 20 mm of nominal")
    return d


def write_json(path, data):
    with path.open("x", encoding="utf-8") as f:
        json.dump(data, f, indent=2, allow_nan=False)


def capture_session(source, out, measure, ready, *, clock=time.monotonic, preview=None):
    """Only called after explicit camera opening; measure and ready are injectable."""
    for d in DISTANCES:
        actual = measured_distance(measure(d), d)
        for i in range(1, REPEATS+1):
            if ready(d, i) is not True:
                return False
            if preview is None:
                frame = source.capture(environment_revision="distance-study-unverified",
                                       deadline=clock()+30)
            else:
                frame = preview(source, d, i)
                if frame is None:
                    return False
            raw = out / f"d{d}_{i}.png"
            save_raw(raw, frame)
            write_json(out / f"d{d}_{i}.json",
                       {"nominal_mm": d, "measured_mm": actual, "repeat": i,
                        "raw": raw.name, "sha256": digest(raw),
                        "resolution": frame.stamp.resolution,
                        "frame_id": frame.stamp.frame_id})
    return True


def preview_action(key):
    if key in (27, ord("q"), ord("Q")):
        return "quit"
    if key in (ord("s"), ord("S")):
        return "save"
    return "continue"


def preview_frame(source, distance, repeat):
    """Save only the exact displayed raw frame, after explicit confirmation."""
    import cv2
    window = "Distance study - camera only"
    cv2.namedWindow(window, cv2.WINDOW_NORMAL)
    try:
        candidate = None
        while True:
            if candidate is None:
                frame = source.capture(environment_revision="distance-study-unverified",
                                       deadline=time.monotonic()+30)
            else:
                frame = candidate
            canvas = frame.image().copy()
            message = (f"{distance} mm | {repeat}/3 | S: confirm  R: retake  Q: quit"
                       if candidate is not None else
                       f"{distance} mm | {repeat}/3 | S: freeze  Q: quit")
            cv2.rectangle(canvas, (0,0), (min(canvas.shape[1]-1, 850),35), (0,0,0), -1)
            cv2.putText(canvas, message, (8,24), cv2.FONT_HERSHEY_SIMPLEX,
                        .65, (255,255,255), 2, cv2.LINE_AA)
            cv2.imshow(window, canvas)
            key = cv2.waitKey(15) & 255
            action = preview_action(key)
            if action == "quit" or cv2.getWindowProperty(window, cv2.WND_PROP_VISIBLE) < 1:
                return None
            if action == "save":
                if candidate is not None:
                    return candidate
                candidate = frame
            elif key in (ord("r"), ord("R")):
                candidate = None
    finally:
        cv2.destroyAllWindows()


def evaluate_session(out, model, device):
    rows = []
    for d, i in capture_plan():
        meta_path = out / f"d{d}_{i}.json"
        if not meta_path.is_file():
            continue
        row = json.loads(meta_path.read_text(encoding="utf-8"))
        raw = out / f"d{d}_{i}.png"
        if row["raw"] != raw.name or row["sha256"] != digest(raw):
            raise ValueError("raw evidence mismatch")
        frame = read_image(raw)
        if tuple(row["resolution"]) != frame.stamp.resolution:
            raise ValueError("resolution mismatch")
        start = time.perf_counter()
        hits = run_method(model, frame, method="full", size=1280,
                          confidence=.25, device=device)
        elapsed = time.perf_counter()-start
        import cv2
        ok, png = cv2.imencode(".png", draw(frame, hits, title=f"{d}mm / repeat {i}"))
        if not ok:
            raise ValueError("overlay encoding failed")
        overlay = out / f"d{d}_{i}_overlay.png"
        with overlay.open("xb") as f:
            f.write(png.tobytes())
        report = out / f"d{d}_{i}_report.json"
        write_json(report, {"status": "diagnostic_only", "accuracy": "not_evaluated",
                            "image_sha256": frame.stamp.frame_id, "model_sha256": KNOWN_SHA,
                            "distance_mm": row["measured_mm"], "device": device,
                            "trials": [{"method": "full", "size": 1280, "confidence": .25,
                                        "elapsed_s": elapsed, "hits": [asdict(h) for h in hits]}]})
        row.update(overlay=overlay.name, overlay_sha256=digest(overlay),
                   report=report.name, report_sha256=digest(report),
                   counts={c: sum(h.name == c for h in hits) for c in CLASSES},
                   elapsed_s=elapsed)
        rows.append(row)
    return rows


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--camera-index", type=int, required=True)
    p.add_argument("--weights", type=Path, required=True)
    p.add_argument("--device", required=True)
    p.add_argument("--output-name", required=True)
    p.add_argument("--trusted-local-weights", action="store_true", required=True)
    p.add_argument("--camera-preview-authorized", action="store_true", required=True)
    a = p.parse_args()
    import sys
    import os
    if (sys.version_info[:3] != (3,14,10)
            or Path(sys.prefix).name.lower() != "plant-shuttle"
            or Path(os.environ.get("CONDA_PREFIX", ".")).resolve() != Path(sys.prefix).resolve()):
        raise ValueError("activate designated plant-shuttle environment")
    if a.camera_index < 0 or not a.output_name.isascii() or not a.output_name.replace("-", "").replace("_", "").isalnum():
        raise ValueError("invalid index or output name")
    if a.weights.suffix.lower() != ".pt" or digest(a.weights) != KNOWN_SHA:
        raise ValueError("unexpected checkpoint")
    root = Path.cwd().resolve() / "my_test_images"
    if root.resolve() != root or not root.is_dir():
        raise ValueError("existing local output root required")
    head = subprocess.check_output(["git","rev-parse","HEAD"], text=True).strip()
    if subprocess.check_output(["git","status","--porcelain"], text=True).strip():
        raise ValueError("clean committed worktree required")
    import cv2
    import torch
    if a.device != "cpu" and (not a.device.startswith("cuda:") or not a.device[5:].isdigit()
            or not torch.cuda.is_available() or int(a.device[5:]) >= torch.cuda.device_count()):
        raise ValueError("requested device unavailable")
    from ultralytics import YOLO
    model = YOLO(str(a.weights.resolve()), task="detect")
    out = root / a.output_name
    out.mkdir(exist_ok=False)
    source = CameraSource(camera_id="distance-study-camera", resolution=(1280,720),
                          source_epoch=uuid.uuid4().hex)
    def measure(d):
        return input(f"Set reference flower to {d} mm along view direction; enter measured mm: ")
    def ready(d,i):
        return input(f"{d} mm frame {i}/3: Enter=open preview, q=quit: ").strip() == ""
    try:
        source.open(lambda: opencv_backend(a.camera_index, cv2.CAP_DSHOW, (1280,720)),
                    approved=a.camera_preview_authorized)
        complete = capture_session(source, out, measure, ready, preview=preview_frame)
    finally:
        source.close()
    rows = evaluate_session(out, model, a.device)
    write_json(out / "summary.json", {"schema_version":1, "kind":"distance_study",
        "status":"captured" if complete and len(rows)==15 else "partial",
        "commit":head, "environment":{"python":sys.version.split()[0],"device":a.device,
        "opencv":cv2.__version__, "torch":torch.__version__},
        "conditions":{"model_sha256":KNOWN_SHA,"camera_index":a.camera_index,
        "resolution":[1280,720],"size":1280,"confidence":.25,
        "center_diameter_mm":6,"flower_diameter_mm":22,"angle":"oblique above; not measured"},
        "metrics":{"frames":len(rows),"accuracy":"not_evaluated"},
        "evidence":rows,"limitations":["counts are not accuracy","reference flower distance only",
        "camera identity and angle not independently verified","no physical acceptance"]})
    print("Saved:",out.name,"frames:",len(rows),"accuracy:not_evaluated")


if __name__ == "__main__":
    main()
