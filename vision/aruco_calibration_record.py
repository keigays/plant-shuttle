"""Offline 4K intrinsic calibration from monitor snapshots, with a conditions record.

Input is only folders written by the live monitor's S key (raw.png + report.json).
No camera access. The existing camera_params.npz and calibration scripts are
untouched; outputs are new files and existing files are never overwritten.
Matching readbacks show consistent driver values, not a physically locked focus.
"""
import argparse
import io
import json
from pathlib import Path
import numpy as np
from .aruco_monitor_record import (CONDITIONS_FORMAT, CONDITIONS_VERSION, utc_now,
    code_revision, validate_conditions)

CONDITION_KEYS = ("actual_resolution", "backend", "fourcc", "focus_raw", "autofocus_raw")


def snapshot_conditions(report):
    """Capture conditions of one snapshot; rejects anything not fixed-focus live."""
    if report.get("source") != "live_unverified":
        raise ValueError("snapshot is not from a live camera")
    fr = report.get("focus_request_result") or {}
    if fr.get("auto_requested") is not False or fr.get("auto_set_ok") is not True \
            or fr.get("focus_set_ok") is not True or fr.get("focus_requested") is None:
        raise ValueError("snapshot was not taken with a successful manual focus request")
    cond = {k: report.get(k) for k in CONDITION_KEYS}
    cond["focus_requested"] = fr["focus_requested"]
    if cond["backend"] not in ("dshow", "msmf"):
        raise ValueError("snapshot backend not recorded")
    for k in ("focus_raw", "autofocus_raw"):
        if cond[k] is None:
            raise ValueError(f"snapshot {k} not readable")
    return cond


def collect_snapshots(root):
    """Sorted complete snapshot folders; '.partial' leftovers are ignored."""
    root = Path(root)
    folders = sorted(p for p in root.iterdir() if p.is_dir() and not p.name.endswith(".partial")
                     and (p / "raw.png").is_file() and (p / "report.json").is_file())
    if not folders:
        raise ValueError("no snapshot folders")
    return folders


def load_consistent(folders):
    """[(folder, report, conditions)] with identical fixed-focus live conditions."""
    conditions = None
    out = []
    for folder in folders:
        report = json.loads((folder / "report.json").read_text(encoding="utf-8"))
        cond = snapshot_conditions(report)
        if conditions is None:
            conditions = cond
        elif cond != conditions:
            diff = sorted(k for k in cond if cond[k] != conditions[k])
            raise ValueError(f"capture conditions differ in {folder.name}: {diff}")
        out.append((folder, report, cond))
    return out


def board_points(inner_corners, square_mm):
    cols, rows = inner_corners
    if cols < 2 or rows < 2 or not square_mm > 0:
        raise ValueError("invalid board")
    objp = np.zeros((cols * rows, 3), np.float32)
    objp[:, :2] = np.mgrid[0:cols, 0:rows].T.reshape(-1, 2) * square_mm
    return objp


def read_gray(folder, resolution):
    import cv2
    image = cv2.imdecode(np.frombuffer((folder / "raw.png").read_bytes(), np.uint8),
                         cv2.IMREAD_GRAYSCALE)
    if image is None or [image.shape[1], image.shape[0]] != list(resolution):
        raise ValueError(f"raw image does not match report: {folder.name}")
    return image


def find_chessboard(image, inner_corners):
    """Sub-pixel inner corners, or None when the board is not found."""
    import cv2
    found, corners = cv2.findChessboardCorners(image, tuple(inner_corners))
    if not found:
        return None
    criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 30, 0.001)
    return cv2.cornerSubPix(image, corners, (11, 11), (-1, -1), criteria)


def calibrate_snapshots(folders, *, inner_corners, square_mm, min_images):
    """Return (npz bytes, summary). Raises when conditions differ between images."""
    import cv2
    if min_images < 3:
        raise ValueError("invalid board or image count")
    objp = board_points(inner_corners, square_mm)
    cols, rows = inner_corners
    obj, img, used, rejected = [], [], [], []
    loaded = load_consistent(folders)
    if not loaded:
        raise ValueError("no snapshots")
    conditions = loaded[0][2]
    for folder, _, cond in loaded:
        image = read_gray(folder, cond["actual_resolution"])
        corners = find_chessboard(image, (cols, rows))
        if corners is None:
            rejected.append(folder.name)
            continue
        obj.append(objp)
        img.append(corners)
        used.append(folder.name)
    if len(used) < min_images:
        raise ValueError(f"only {len(used)} usable images; {min_images} required")
    w, h = conditions["actual_resolution"]
    rms, k, d, rvecs, tvecs = cv2.calibrateCamera(obj, img, (w, h), None, None)
    errors = []
    for o, i, rv, tv in zip(obj, img, rvecs, tvecs, strict=True):
        proj, _ = cv2.projectPoints(o, rv, tv, k, d)
        errors.append(float(np.sqrt(np.mean(np.sum((proj - i) ** 2, axis=2)))))
    buffer = io.BytesIO()
    # Same keys as the legacy script so load_legacy_intrinsics reads it unchanged.
    np.savez(buffer, camera_matrix=k, dist_coeffs=d.reshape(1, -1)[:, :5],
             image_width=np.int64(w), image_height=np.int64(h),
             board_size=np.array([cols, rows]), square_size_mm=np.float64(square_mm),
             rms=np.float64(rms), mean_reprojection_error=np.float64(np.mean(errors)),
             used_images=np.array(used))
    summary = {"conditions": conditions, "rms_px": float(rms), "used": used,
               "rejected_no_board": rejected, "per_image_rms_px": dict(zip(used, errors)),
               "resolution": [w, h]}
    return buffer.getvalue(), summary


def build_record(npz_bytes, summary, *, camera_id, calibration_id, inner_corners,
                 square_mm, note=""):
    import hashlib
    c = summary["conditions"]
    record = {"format": CONDITIONS_FORMAT, "version": CONDITIONS_VERSION,
              "camera_id": camera_id, "calibration_id": calibration_id,
              "calibration_sha256": hashlib.sha256(npz_bytes).hexdigest(),
              "resolution": summary["resolution"], "rms_px": summary["rms_px"],
              "capture": {"source": "live_unverified", "backend": c["backend"],
                          "fourcc": c["fourcc"], "focus_requested": c["focus_requested"],
                          "focus_raw": c["focus_raw"], "autofocus_raw": c["autofocus_raw"]},
              "board": {"inner_corners": list(inner_corners), "square_mm": square_mm},
              "image_count": len(summary["used"]), "used_snapshots": summary["used"],
              "rejected_no_board": summary["rejected_no_board"],
              "per_image_rms_px": summary["per_image_rms_px"],
              "created_at_utc": utc_now(), "code_revision": code_revision(),
              "evidence": "monitor_snapshots",
              "limitations": "focus/AF are driver readbacks; physical lock and camera identity unverified",
              "note": note}
    return validate_conditions(record)


def main():
    p = argparse.ArgumentParser(description="4K校正の計算と条件記録（カメラ起動なし）")
    p.add_argument("--captures", type=Path, required=True, help="ライブ表示のS保存フォルダの親")
    p.add_argument("--board-cols", type=int, required=True, help="内側コーナー数（横）")
    p.add_argument("--board-rows", type=int, required=True, help="内側コーナー数（縦）")
    p.add_argument("--square-mm", type=float, required=True, help="実測したマス寸法")
    p.add_argument("--camera-id", required=True)
    p.add_argument("--calibration-id", required=True)
    p.add_argument("--max-rms", type=float, required=True)
    p.add_argument("--min-images", type=int, default=15)
    p.add_argument("--npz", type=Path, required=True, help="新規NPZ（既存は上書きしない）")
    p.add_argument("--record", type=Path, required=True, help="新規の条件記録JSON")
    p.add_argument("--note", default="")
    args = p.parse_args()
    for path in (args.npz, args.record):
        if path.exists():
            p.error(f"output already exists: {path.name}")
    if args.npz.resolve() == args.record.resolve():
        p.error("output paths must differ")
    board = (args.board_cols, args.board_rows)
    try:
        data, summary = calibrate_snapshots(collect_snapshots(args.captures),
            inner_corners=board, square_mm=args.square_mm, min_images=args.min_images)
        if not summary["rms_px"] <= args.max_rms:
            raise ValueError(f"RMS {summary['rms_px']:.4f}px exceeds --max-rms")
        record = build_record(data, summary, camera_id=args.camera_id,
            calibration_id=args.calibration_id, inner_corners=board,
            square_mm=args.square_mm, note=args.note)
        text = json.dumps(record, ensure_ascii=False, indent=2, allow_nan=False)
    except ValueError as exc:
        p.error(str(exc))
    with args.npz.open("xb") as f:
        f.write(data)
    with args.record.open("x", encoding="utf-8") as f:
        f.write(text)
    print(f"images {record['image_count']} / RMS {record['rms_px']:.4f}px / "
          f"resolution {record['resolution']} / sha256 {record['calibration_sha256'][:12]}")


if __name__ == "__main__":
    main()
