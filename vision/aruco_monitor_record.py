"""Records for the ArUco diagnostic tools: provenance, conditions, snapshots.

No device access. Identities and lift states are operator declarations; a
matching readback does not prove physical focus lock or camera identity.
"""
from datetime import datetime, timezone
import hashlib
import io
import json
import math
import os
from pathlib import Path
import shutil

CONDITIONS_FORMAT = "plant-shuttle.aruco-calibration-conditions"
CONDITIONS_VERSION = 1
# provisional: layout studies only (reference values); c1: made for the teacher's C1 test.
PURPOSES = ("provisional", "c1")


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def file_sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def finite_or_none(value):
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def code_revision():
    """Git commit of this checkout; None when unavailable. No path is stored."""
    import subprocess
    root = Path(__file__).resolve().parent.parent
    def git(*args):
        return subprocess.run(["git", *args], cwd=root, capture_output=True,
                              text=True, timeout=5, check=True).stdout.strip()
    try:
        commit = git("rev-parse", "HEAD")
        dirty = bool(git("status", "--porcelain", "--untracked-files=no"))
    except (OSError, ValueError, subprocess.SubprocessError):
        return {"commit": None, "tracked_changes": None}
    return {"commit": commit, "tracked_changes": dirty}


def calibration_summary(calibration):
    if calibration is None:
        return None
    i = calibration.intrinsics
    return {"camera_id": i.camera_id, "calibration_id": i.calibration_id,
            "sha256": calibration.source_digest, "resolution": list(i.resolution),
            "rms_px": calibration.rms_px, "identity": "declared_unverified"}


def geometry_summary(path):
    """File name and hash only; the full local path is never recorded."""
    if path is None:
        return None
    return {"file_name": Path(path).name, "sha256": file_sha256(path)}


def limits_summary(limits):
    if limits is None:
        return None
    return {"min_markers": limits.min_markers,
            "max_corner_error_px": limits.max_corner_error_px,
            "min_solution_gap_px": limits.min_solution_gap_px}


def _text(value, name):
    if type(value) is not str or not value.strip():
        raise ValueError(f"record field {name} must be text")
    return value


def _number(value, name):
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError(f"record field {name} must be finite")
    return float(value)


def validate_conditions(record):
    """Schema check shared by the writer and the loader."""
    if type(record) is not dict:
        raise ValueError("record must be an object")
    if record.get("format") != CONDITIONS_FORMAT or record.get("version") != CONDITIONS_VERSION:
        raise ValueError("unsupported conditions record")
    for key in ("camera_id", "calibration_id", "calibration_sha256", "created_at_utc"):
        _text(record.get(key), key)
    digest = record["calibration_sha256"]
    if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
        raise ValueError("invalid calibration SHA256")
    res = record.get("resolution")
    if (type(res) is not list or len(res) != 2 or
            any(type(v) is not int or v <= 0 for v in res)):
        raise ValueError("invalid resolution")
    _number(record.get("rms_px"), "rms_px")
    cap = record.get("capture")
    if type(cap) is not dict:
        raise ValueError("capture conditions required")
    if cap.get("source") != "live_unverified" or cap.get("backend") not in ("dshow", "msmf"):
        raise ValueError("invalid capture source/backend")
    if cap.get("fourcc") is not None:
        _text(cap["fourcc"], "fourcc")
    for key in ("focus_requested", "focus_raw", "autofocus_raw"):
        _number(cap.get(key), key)
    # Optional: records made before zoom was read lack the key; None = unreadable.
    if cap.get("zoom_raw") is not None:
        _number(cap["zoom_raw"], "zoom_raw")
    # Optional: who the calibration is for. Absent in older records.
    if "purpose" in record and record["purpose"] not in PURPOSES:
        raise ValueError("purpose must be provisional or c1")
    return record


def zoom_status(meta, cap):
    """(mismatch_reason or None, unverified_note or None) for the zoom readback.

    Equal numeric readbacks are a consistent driver value, not a proven fixed zoom;
    a missing/unreadable value is reported as unverified and never as fixed.
    """
    now, then = meta.get("zoom_raw"), cap.get("zoom_raw")
    if now is not None and then is not None:
        return ("ズーム読取値が校正時と不一致" if now != then else None), None
    if "zoom_raw" not in cap:
        return None, "ズーム未確認（校正記録にズーム値なし）"
    return None, "ズーム未確認（読取不可）"


def load_conditions_record(path, calibration):
    """Bind a conditions record to the exact NPZ that was loaded."""
    data = Path(path).read_bytes()
    record = validate_conditions(json.loads(data.decode("utf-8")))
    i = calibration.intrinsics
    if record["calibration_sha256"] != calibration.source_digest:
        raise ValueError("conditions record belongs to another calibration file")
    if (record["camera_id"], record["calibration_id"]) != (i.camera_id, i.calibration_id):
        raise ValueError("declared camera/calibration identity mismatch")
    if tuple(record["resolution"]) != tuple(i.resolution):
        raise ValueError("conditions record resolution mismatch")
    return dict(record, record_sha256=hashlib.sha256(data).hexdigest())


def metric_gate(*, mode, metric, expected_resolution, meta, focus_result=None,
                record=None, requested_focus=None):
    """Decide whether this frame may show metric values; reasons are displayed."""
    if mode == "synthetic":
        return {"allowed": True, "status": "合成データ（仮想校正）", "reasons": [], "unverified": []}
    reasons = []
    unverified = []
    actual = meta.get("actual_resolution")
    if expected_resolution is not None and actual != list(expected_resolution):
        reasons.append(f"解像度不一致 要求{list(expected_resolution)} 実際{actual}")
    if not metric:
        return {"allowed": False, "status": "画素診断のみ",
                "reasons": reasons + ["校正・配置未指定"], "unverified": []}
    if mode == "video":
        return {"allowed": not reasons, "status": "撮影条件未確認（保存動画）",
                "reasons": reasons, "unverified": []}
    if mode != "live":
        raise ValueError("unknown source mode")
    if record is None:
        reasons.append("校正条件記録なし")
    else:
        cap = record["capture"]
        if meta.get("backend") != cap["backend"]:
            reasons.append("取得方式が校正時と不一致")
        if cap["fourcc"] is not None and meta.get("fourcc") != cap["fourcc"]:
            reasons.append("映像形式が校正時と不一致")
        fr = focus_result
        if not fr or fr.get("auto_requested") or not fr.get("auto_set_ok") or not fr.get("focus_set_ok"):
            reasons.append("手動焦点の要求が未成功")
        if requested_focus != cap["focus_requested"]:
            reasons.append("焦点要求値が校正時と不一致")
        if meta.get("focus_raw") != cap["focus_raw"]:
            reasons.append("焦点読取値が校正時と不一致")
        if meta.get("autofocus_raw") != cap["autofocus_raw"]:
            reasons.append("AF読取値が校正時と不一致")
        mismatch, note = zoom_status(meta, cap)
        if mismatch:
            reasons.append(mismatch)
        if note:
            unverified.append(note)
        # 0 is what an unsupported property returns: 0 == 0 confirms nothing.
        zero = [n for n, k in (("焦点", "focus_raw"), ("AF", "autofocus_raw"), ("ズーム", "zoom_raw"))
                if meta.get(k) == 0 and cap.get(k) == 0]
        if zero:
            unverified.append("・".join(zero) + "の読取値は0同士（読取不可の可能性・一致の根拠にしない）")
        if record.get("purpose") == "provisional":
            unverified.append("仮校正の記録（参考値）")
    allowed = not reasons
    status = ("校正条件と読取値一致（物理的固定は未証明）" if allowed else "校正条件不一致")
    return {"allowed": allowed, "status": status, "reasons": reasons,
            "unverified": unverified}


def write_new_files(files):
    """Write {path: bytes} only if none exist; remove this call's files on failure."""
    paths = {Path(p): data for p, data in files.items()}
    for p in paths:
        if p.exists():
            raise FileExistsError(p.name)
    created = []
    try:
        for p, data in paths.items():
            with open(p, "xb") as f:
                created.append(p)
                f.write(data)
    except BaseException:
        for p in created:
            p.unlink(missing_ok=True)
        raise
    return list(paths)


def save_snapshot(folder, frame, preview, report):
    """Write raw/preview/JSON/CSV into a temporary folder, then rename.

    Every payload is serialized before any file is created, so a NaN or an
    encoding failure leaves nothing behind. Existing evidence is never replaced.
    """
    import cv2
    from .aruco_monitor_view import csv_text
    folder = Path(folder)
    if folder.exists():
        raise FileExistsError(str(folder.name))
    report_text = json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False)
    csv_data = csv_text(report) if "groups" in report else None
    ok, raw = cv2.imencode(".png", frame)
    if not ok:
        raise RuntimeError("image encoding failed")
    buffer = io.BytesIO()
    preview.save(buffer, format="PNG")
    folder.parent.mkdir(parents=True, exist_ok=True)
    temp = folder.with_name(folder.name + ".partial")
    temp.mkdir(exist_ok=False)
    try:
        files = {"raw.png": raw.tobytes(), "preview.png": buffer.getvalue(),
                 "report.json": report_text.encode("utf-8")}
        if csv_data is not None:
            files["measurements.csv"] = csv_data.encode("utf-8-sig")
        for name, data in files.items():
            with open(temp / name, "xb") as f:
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
        os.rename(temp, folder)
    except BaseException:
        shutil.rmtree(temp, ignore_errors=True)
        raise
    return folder
