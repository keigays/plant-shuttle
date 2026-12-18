"""Offline 4K intrinsic calibration from monitor snapshots, with a conditions record.

Input is only folders written by the live monitor's S key (raw.png + report.json).
No camera access. The existing camera_params.npz and calibration scripts are
untouched; outputs are new files and existing files are never overwritten.
Matching readbacks show consistent driver values, not a physically locked focus.
"""
import argparse
import io
import json
import math
from pathlib import Path
import numpy as np
from .aruco_monitor_record import (CONDITIONS_FORMAT, CONDITIONS_VERSION, PURPOSES, utc_now,
    code_revision, validate_conditions)

# zoom_raw may be None (unreadable = unverified); it must still match across snapshots.
CONDITION_KEYS = ("actual_resolution", "backend", "fourcc", "focus_raw", "autofocus_raw",
                  "zoom_raw")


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


class Chessboard:
    """Existing checkerboard path (inner corner count and square size in mm)."""
    kind = "chessboard"

    def __init__(self, inner_corners, square_mm):
        self.inner_corners = tuple(int(v) for v in inner_corners)
        self.square_mm = float(square_mm)
        self.object_points = board_points(self.inner_corners, self.square_mm)

    def detect(self, image):
        """(object points (N,3) mm, image points (N,1,2) px) or None."""
        corners = find_chessboard(image, self.inner_corners)
        return None if corners is None else (self.object_points, corners)

    def describe(self):
        return {"type": self.kind, "inner_corners": list(self.inner_corners),
                "square_mm": self.square_mm}

    def npz_fields(self):
        return {"board_type": np.array(self.kind), "board_size": np.array(self.inner_corners),
                "square_size_mm": np.float64(self.square_mm)}


# The ArUco monitor uses DICT_4X4_250; a board from the same family would be
# read as pallet/station markers (IDs from 0), so those dictionaries are refused.
MONITOR_DICTIONARY_FAMILY = "DICT_4X4_"
CHARUCO_DEFAULT_DICTIONARY = "DICT_5X5_100"  # user decision 2026-12-17


class Charuco:
    """ChArUco board (OpenCV >= 4.7 layout, legacy pattern off).

    Board frame: origin at the top-left board corner as printed, x right,
    y down, z = 0 (OpenCV CharucoBoard). min_corners is an internal default
    (not a teacher criterion): fewer interpolated corners constrain a view
    poorly; it is recorded with the result.
    """
    kind = "charuco"

    def __init__(self, squares, square_mm, marker_mm, dictionary=CHARUCO_DEFAULT_DICTIONARY,
                 min_corners=12):
        import cv2
        sx, sy = (int(v) for v in squares)
        if sx < 3 or sy < 3:
            raise ValueError("ChArUco needs at least 3x3 squares")
        if not (math.isfinite(square_mm) and math.isfinite(marker_mm)
                and 0 < marker_mm < square_mm):
            raise ValueError("require 0 < marker_mm < square_mm")
        if (not isinstance(dictionary, str) or not dictionary.startswith("DICT_")
                or not hasattr(cv2.aruco, dictionary)):
            raise ValueError(f"unknown ArUco dictionary: {dictionary}")
        if dictionary.startswith(MONITOR_DICTIONARY_FAMILY):
            raise ValueError(f"{dictionary} overlaps the ArUco monitor IDs (DICT_4X4_250)")
        self.dictionary_obj = cv2.aruco.getPredefinedDictionary(getattr(cv2.aruco, dictionary))
        if sx * sy // 2 > self.dictionary_obj.bytesList.shape[0]:
            raise ValueError("board needs more markers than the dictionary has")
        corners = (sx - 1) * (sy - 1)
        if type(min_corners) is not int or not 6 <= min_corners <= corners:
            raise ValueError(f"min_corners must be 6..{corners}")
        self.squares = (sx, sy)
        self.square_mm = float(square_mm)
        self.marker_mm = float(marker_mm)
        self.dictionary = dictionary
        self.min_corners = min_corners
        self.board = cv2.aruco.CharucoBoard(self.squares, self.square_mm, self.marker_mm,
                                            self.dictionary_obj)
        self.legacy_pattern = bool(self.board.getLegacyPattern())
        self.detector = cv2.aruco.CharucoDetector(self.board)

    def detect(self, image):
        """Interpolated corners with known ids; None when too few or collinear."""
        corners, ids, _, _ = self.detector.detectBoard(image)
        if ids is None or len(ids) < self.min_corners:
            return None
        obj, img = self.board.matchImagePoints(corners, ids)
        obj = np.asarray(obj, np.float32).reshape(-1, 3)
        img = np.asarray(img, np.float32).reshape(-1, 1, 2)
        if np.linalg.matrix_rank(obj[:, :2] - obj[:, :2].mean(0), tol=1e-6) < 2:
            return None
        return obj, img

    def describe(self):
        import cv2
        return {"type": self.kind, "squares": list(self.squares), "square_mm": self.square_mm,
                "marker_mm": self.marker_mm, "dictionary": self.dictionary,
                "min_corners": self.min_corners, "legacy_pattern": self.legacy_pattern,
                "opencv_version": cv2.__version__}

    def npz_fields(self):
        return {"board_type": np.array(self.kind), "charuco_squares": np.array(self.squares),
                "square_size_mm": np.float64(self.square_mm),
                "marker_size_mm": np.float64(self.marker_mm),
                "dictionary": np.array(self.dictionary)}


def add_board_arguments(p):
    """Shared CLI options for the calibration board (chessboard is the default)."""
    g = p.add_argument_group("校正ボード")
    g.add_argument("--board", choices=("chessboard", "charuco"), default="chessboard")
    g.add_argument("--board-cols", type=int, help="chessboard: 内側コーナー数（横）")
    g.add_argument("--board-rows", type=int, help="chessboard: 内側コーナー数（縦）")
    g.add_argument("--charuco-squares", type=int, nargs=2, metavar=("X", "Y"),
                   help="charuco: マスの数（横 縦）")
    g.add_argument("--square-mm", type=float, help="実測したマスの一辺 mm")
    g.add_argument("--marker-mm", type=float, help="charuco: 実測したマーカーの一辺 mm")
    g.add_argument("--dictionary", default=CHARUCO_DEFAULT_DICTIONARY, help="charuco: ArUco辞書")
    g.add_argument("--min-corners", type=int, default=12, help="charuco: 1枚に必要なコーナー数")


def board_from_args(args):
    if args.square_mm is None:
        raise ValueError("--square-mm is required")
    if args.board == "chessboard":
        if args.board_cols is None or args.board_rows is None:
            raise ValueError("--board-cols and --board-rows are required for chessboard")
        return Chessboard((args.board_cols, args.board_rows), args.square_mm)
    if args.charuco_squares is None or args.marker_mm is None:
        raise ValueError("--charuco-squares and --marker-mm are required for charuco")
    return Charuco(args.charuco_squares, args.square_mm, args.marker_mm,
                   args.dictionary, args.min_corners)


def calibrate_snapshots(folders, *, min_images, board=None, inner_corners=None, square_mm=None):
    """Return (npz bytes, summary). Raises when conditions differ between images.

    board is a Chessboard or Charuco; inner_corners/square_mm keep the
    original chessboard call form.
    """
    import cv2
    if min_images < 3:
        raise ValueError("invalid board or image count")
    if board is None:
        board = Chessboard(inner_corners, square_mm)
    obj, img, used, rejected = [], [], [], []
    loaded = load_consistent(folders)
    if not loaded:
        raise ValueError("no snapshots")
    conditions = loaded[0][2]
    for folder, _, cond in loaded:
        image = read_gray(folder, cond["actual_resolution"])
        found = board.detect(image)
        if found is None:
            rejected.append(folder.name)
            continue
        obj.append(found[0])
        img.append(found[1])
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
             **board.npz_fields(), rms=np.float64(rms), mean_reprojection_error=np.float64(np.mean(errors)),
             used_images=np.array(used))
    summary = {"conditions": conditions, "rms_px": float(rms), "used": used,
               "rejected_no_board": rejected, "per_image_rms_px": dict(zip(used, errors)),
               "points_per_image": {u: int(len(o)) for u, o in zip(used, obj)},
               "board": board.describe(), "resolution": [w, h]}
    return buffer.getvalue(), summary


def build_record(npz_bytes, summary, *, camera_id, calibration_id, inner_corners=None,
                 square_mm=None, note="", purpose=None):
    import hashlib
    c = summary["conditions"]
    record = {"format": CONDITIONS_FORMAT, "version": CONDITIONS_VERSION,
              "camera_id": camera_id, "calibration_id": calibration_id,
              "calibration_sha256": hashlib.sha256(npz_bytes).hexdigest(),
              "resolution": summary["resolution"], "rms_px": summary["rms_px"],
              "capture": {"source": "live_unverified", "backend": c["backend"],
                          "fourcc": c["fourcc"], "focus_requested": c["focus_requested"],
                          "focus_raw": c["focus_raw"], "autofocus_raw": c["autofocus_raw"],
                          "zoom_raw": c.get("zoom_raw")},
              "board": summary.get("board") or Chessboard(inner_corners, square_mm).describe(),
              "points_per_image": summary.get("points_per_image"),
              "image_count": len(summary["used"]), "used_snapshots": summary["used"],
              "rejected_no_board": summary["rejected_no_board"],
              "per_image_rms_px": summary["per_image_rms_px"],
              "created_at_utc": utc_now(), "code_revision": code_revision(),
              "evidence": "monitor_snapshots",
              "limitations": ("focus/AF/zoom are driver readbacks; physical lock and camera identity "
                              "unverified; zoom_raw null means the zoom was not readable (unverified)"),
              "note": note}
    if purpose is not None:
        record["purpose"] = purpose
    return validate_conditions(record)


def main():
    p = argparse.ArgumentParser(description="4K校正の計算と条件記録（カメラ起動なし）")
    p.add_argument("--captures", type=Path, required=True, help="ライブ表示のS保存フォルダの親")
    add_board_arguments(p)
    p.add_argument("--camera-id", required=True)
    p.add_argument("--calibration-id", required=True)
    p.add_argument("--max-rms", type=float, required=True)
    p.add_argument("--min-images", type=int, default=15)
    p.add_argument("--npz", type=Path, required=True, help="新規NPZ（既存は上書きしない）")
    p.add_argument("--record", type=Path, required=True, help="新規の条件記録JSON")
    p.add_argument("--note", default="")
    p.add_argument("--purpose", choices=PURPOSES,
                   help="provisional=配置検討用の仮校正（参考値）、c1=先生のC1試験用。省略時は記録しない")
    args = p.parse_args()
    for path in (args.npz, args.record):
        if path.exists():
            p.error(f"output already exists: {path.name}")
    if args.npz.resolve() == args.record.resolve():
        p.error("output paths must differ")
    try:
        board = board_from_args(args)
        data, summary = calibrate_snapshots(collect_snapshots(args.captures),
            board=board, min_images=args.min_images)
        if not summary["rms_px"] <= args.max_rms:
            raise ValueError(f"RMS {summary['rms_px']:.4f}px exceeds --max-rms")
        record = build_record(data, summary, camera_id=args.camera_id,
            calibration_id=args.calibration_id, note=args.note, purpose=args.purpose)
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
