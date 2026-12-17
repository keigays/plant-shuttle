"""Offline evaluation of the teacher's staged steps C1 and C2 from saved files.

Reads only existing files (NPZ, monitor snapshot folders). No camera, arm or
AGV access; outputs are new files and nothing existing is overwritten.

Judgements are computed comparisons against the teacher's numbers
(段階的構築手順書 2026-12-16版). Where the procedure does not define the
quantity (e.g. what "ばらつき" means), every candidate definition is reported
with interpretation status "未確定"/"要確認"; formal_result is always None and
is filled in by a person. No pass/fail rule is decided here.
"""
import argparse
import csv
import io
import json
import math
from pathlib import Path
import numpy as np
from .aruco_calibration_record import (Chessboard, add_board_arguments, board_from_args,
    collect_snapshots, load_consistent, read_gray)
from .aruco_monitor_core import measurements, relative
from .aruco_monitor_record import code_revision, file_sha256, utc_now, write_new_files
from .calibration import read_legacy_npz
from .frames import average_T, check_T, inv_T, make_T, rotation_angle, wrap
from .models import RigidTransform

REFERENCE = {"title": "植物育成・受粉システム：段階的構築手順書", "version": "2026年12月16日版"}
REPEAT_COUNT = 10  # procedure C2: measure 10 times without moving

# Teacher's numbers. "interpretation" records what the procedure leaves open.
CRITERIA = {
    "c1_reprojection": dict(text="再投影誤差 0.5 px以下", max=0.5, unit="px",
        interpretation="要確認", open_point="全体RMSか画像ごとの平均かは手順書に記載なし"),
    "c1_fx_fy": dict(text="fxとfyの差 0.5%以内", max=0.5, unit="%",
        interpretation="要確認", open_point="分母（平均）は記録用紙の仮定"),
    "c1_move": dict(text="ボードを100mm遠ざけ 100±2 mm", expected=100., tolerance=2., unit="mm",
        interpretation="要確認", open_point="3次元移動量か奥行き方向の差か"),
    "c2_repeat_position": dict(text="繰り返し10回 位置のばらつき0.5 mm以内", max=0.5, unit="mm",
        interpretation="未確定", open_point="ばらつきの定義（標準偏差・最大偏差・範囲）"),
    "c2_repeat_orientation": dict(text="繰り返し10回 向きのばらつき0.2°以内", max=0.2, unit="deg",
        interpretation="未確定", open_point="ばらつきの定義、yawか3次元の角度か"),
    "c2_translation": dict(text="100mm平行移動 100±2 mm", expected=100., tolerance=2., unit="mm",
        interpretation="要確認", open_point="3次元距離か水平面内の距離か"),
    "c2_rotation": dict(text="90°回転 90±0.5°", expected=90., tolerance=.5, unit="deg",
        interpretation="要確認", open_point="yaw（向きの符号を含む）か3次元の回転角か"),
    "c2_occlusion": dict(text="2枚以上見えていれば同じ精度", unit=None,
        interpretation="未確定", open_point="「同じ精度」の比較方法と許容差"),
}


PROVISIONAL_NOTE = "暫定採用（2026-12-16ユーザー決定、先生の承認前）"


def judge(key, definition, value, *, provisional=False):
    """One computed comparison; never a formal result.

    provisional marks the definition the user adopted provisionally
    (decisions.md 2026-12-16); the other candidates stay in the output.
    """
    c = CRITERIA[key]
    row = {"criterion": key, "text": c["text"], "definition": definition,
           "value": value, "unit": c["unit"], "interpretation": c["interpretation"],
           "open_point": c["open_point"], "provisional_adopted": provisional,
           "provisional_note": PROVISIONAL_NOTE if provisional else None,
           "formal_result": None}
    if "max" in c:
        row["limit"] = f"<= {c['max']}"
        within = None if value is None else value <= c["max"]
    elif "expected" in c:
        row["limit"] = f"{c['expected']} ± {c['tolerance']}"
        within = None if value is None else abs(value - c["expected"]) <= c["tolerance"]
    else:
        row["limit"] = None
        within = None
    row["within_computed"] = within
    return row


def _deg(rad):
    return None if rad is None else math.degrees(rad)


# ---------------------------------------------------------------- C1

def c1_quality(npz_path):
    """Calibration quality from an NPZ (read-only)."""
    data = Path(npz_path).read_bytes()
    k, _, dims, rms, extras = read_legacy_npz(data)
    fx, fy = float(k[0, 0]), float(k[1, 1])
    if not (fx > 0 and fy > 0):
        raise ValueError("focal lengths must be positive")
    diff = abs(fx - fy) / ((fx + fy) / 2) * 100
    mean_err = extras.get("mean_reprojection_error")
    checks = [judge("c1_reprojection", "全体RMS（calibrateCameraの戻り値）", rms, provisional=True)]
    if mean_err is not None:
        checks.append(judge("c1_reprojection", "画像ごとRMSの平均", mean_err))
    checks.append(judge("c1_fx_fy", "|fx-fy| / ((fx+fy)/2) × 100", diff, provisional=True))
    return {"calibration": {"file_name": Path(npz_path).name,
                            "sha256": file_sha256(npz_path), "resolution": list(dims)},
            "fx": fx, "fy": fy, "cx": float(k[0, 2]), "cy": float(k[1, 2]),
            "rms_px": rms, "mean_reprojection_error_px": mean_err,
            "fx_fy_diff_percent": diff, "checks": checks}


def board_pose(image, k, d, board):
    """T_cam_board (mm), reprojection RMS and point count of one board image.

    board is a Chessboard or Charuco (aruco_calibration_record).
    """
    import cv2
    found = board.detect(image)
    if found is None:
        raise ValueError("calibration board not found")
    objp, corners = found
    ok, rv, tv = cv2.solvePnP(objp, corners, k, d)
    if not ok:
        raise ValueError("solvePnP failed")
    proj, _ = cv2.projectPoints(objp, rv, tv, k, d)
    rms = float(np.sqrt(np.mean(np.sum((proj - corners) ** 2, axis=2))))
    r, _ = cv2.Rodrigues(rv)
    return make_T(r, tv.reshape(3)), rms, int(len(objp))


def c1_move(near, far, npz_path, *, board=None, inner_corners=None, square_mm=None):
    """Board moved ~100 mm away between two live snapshots (near -> far).

    board: Chessboard or Charuco; inner_corners/square_mm keep the chessboard form.
    """
    if board is None:
        board = Chessboard(inner_corners, square_mm)
    near, far = Path(near), Path(far)
    data = Path(npz_path).read_bytes()
    k, d, dims, _, _ = read_legacy_npz(data)
    loaded = load_consistent([near, far])
    res = loaded[0][2]["actual_resolution"]
    if list(res) != list(dims):
        raise ValueError(f"snapshot resolution {res} differs from calibration {list(dims)}")
    poses = []
    for folder, _, cond in loaded:
        T, rms, n = board_pose(read_gray(folder, cond["actual_resolution"]), k, d, board)
        poses.append({"folder": folder.name, "T_cam_board": T.tolist(), "pnp_rms_px": rms,
                      "points": n})
    a, b = (np.array(p["T_cam_board"]) for p in poses)
    delta = b[:3, 3] - a[:3, 3]
    d3 = float(np.linalg.norm(delta))
    depth = float(delta[2])
    normal = float(abs(delta @ a[:3, 2]))
    turn = _deg(rotation_angle(a[:3, :3].T @ b[:3, :3]))
    return {"poses": poses, "delta_cam_mm": delta.tolist(), "displacement_3d_mm": d3,
            "depth_difference_mm": depth, "along_board_normal_mm": normal,
            "board_rotation_change_deg": turn, "board": board.describe(),
            "conditions": loaded[0][2],
            "checks": [judge("c1_move", "ボード原点の3次元移動量", d3, provisional=True),
                       judge("c1_move", "カメラ奥行き(z)の差", depth),
                       judge("c1_move", "移動前のボード法線方向の移動量", normal)]}


# ---------------------------------------------------------------- C2

def _provenance(report, names):
    rec = report.get("record") or {}
    lift = rec.get("lift_states") or {}
    return {"resolution": report.get("resolution"),
            "calibration_sha256": (rec.get("calibration") or {}).get("sha256"),
            "geometry_sha256": (rec.get("geometry") or {}).get("sha256"),
            "corner_refinement": (rec.get("detector") or {}).get("corner_refinement"),
            "lift_states": {n: lift.get(n) for n in names}}


def _pose(report, name):
    row = (report.get("groups") or {}).get(name)
    if row is None:
        raise ValueError(f"{name}: 未検出")
    if row.get("status") != "診断用推定":
        raise ValueError(f"{name}: {row.get('status')} {row.get('reason') or ''}".strip())
    return RigidTransform(name, "C", row["T_cam_board"], row["pose_revision"],
                          "diagnostic-only"), row


def snapshot_sample(report, target, base=None):
    """Pose of target in base frame (or camera frame). Raises with a reason."""
    if report.get("metric_enabled") is not True:
        raise ValueError("計測ゲート不許可（metric_enabled が true でない）")
    t, row = _pose(report, target)
    if base is None:
        T = np.array(t.matrix, float)
        m = measurements(T[:3, 3], T[:3, :3])
    else:
        b, _ = _pose(report, base)
        m = relative(b, t)
        T = make_T(m["rotation_matrix"], m["xyz_mm"])
    return {"T": check_T(T), "xyz_mm": m["xyz_mm"], "yaw_rad": m["yaw_rad"],
            "marker_ids": sorted(mk["id"] for mk in row.get("markers", ())),
            "rms_px": row.get("rms_px"), "max_error_px": row.get("max_error_px")}


def load_series(folders, target, base=None):
    """Included samples and excluded snapshots. Mixed provenance raises."""
    names = [target] + ([base] if base else [])
    samples, excluded, reference = [], [], None
    for folder, report, _ in load_consistent([Path(f) for f in folders]):
        info = {"folder": folder.name,
                "captured_at_utc": (report.get("record") or {}).get("captured_at_utc"),
                "frame_number": report.get("frame_number")}
        try:
            s = snapshot_sample(report, target, base)
        except (KeyError, TypeError, ValueError) as exc:
            excluded.append(dict(info, reason=str(exc)))
            continue
        prov = _provenance(report, names)
        if reference is None:
            reference = prov
        elif prov != reference:
            diff = sorted(k for k in prov if prov[k] != reference[k])
            raise ValueError(f"provenance differs in {folder.name}: {diff}")
        samples.append(dict(info, **s))
    return {"samples": samples, "excluded": excluded, "provenance": reference}


def _axis_stats(v):
    v = np.asarray(v, float)
    mean = v.mean(0)
    out = {"mean": mean.tolist(), "min": v.min(0).tolist(), "max": v.max(0).tolist(),
           "range": (v.max(0) - v.min(0)).tolist(),
           "max_abs_deviation": np.abs(v - mean).max(0).tolist(),
           "std_ddof1": v.std(0, ddof=1).tolist() if len(v) > 1 else None}
    return out


def series_stats(samples):
    """Mean, std (ddof=1), min, max, max deviation; angles in degrees."""
    n = len(samples)
    if n == 0:
        raise ValueError("no usable samples")
    P = np.array([s["xyz_mm"] for s in samples], float)
    pos = _axis_stats(P)
    dev3 = np.linalg.norm(P - P.mean(0), axis=1)
    mean_T = average_T([s["T"] for s in samples])
    geo = np.array([rotation_angle(mean_T[:3, :3].T @ s["T"][:3, :3]) for s in samples])
    out = {"n": n, "position_mm": pos,
           "deviation_3d_mm": {"max": float(dev3.max()),
                               "rms_ddof1": float(math.sqrt((dev3 ** 2).sum() / (n - 1))) if n > 1 else None},
           "mean_T": mean_T.tolist(),
           "orientation_deviation_deg": {"max": math.degrees(float(geo.max())),
               "rms_ddof1": math.degrees(math.sqrt((geo ** 2).sum() / (n - 1))) if n > 1 else None},
           "yaw_deg": None}
    yaws = [s["yaw_rad"] for s in samples]
    if None not in yaws:
        c = math.atan2(sum(map(math.sin, yaws)), sum(map(math.cos, yaws)))
        dv = np.degrees([wrap(y - c) for y in yaws])
        out["yaw_deg"] = {"circular_mean": math.degrees(c),
                          "min": math.degrees(c) + float(dv.min()),
                          "max": math.degrees(c) + float(dv.max()),
                          "max_abs_deviation": float(np.abs(dv).max()),
                          "std_ddof1": float(dv.std(ddof=1)) if n > 1 else None}
    marker_counts = [len(s["marker_ids"]) for s in samples]
    out["marker_count"] = {"min": min(marker_counts), "max": max(marker_counts)}
    return out


def repeat_checks(stats):
    """Every candidate definition of "ばらつき"; interpretation stays 未確定."""
    p, o, y = stats["position_mm"], stats["orientation_deviation_deg"], stats["yaw_deg"]
    def mx(v):
        return None if v is None else max(v)
    return [
        judge("c2_repeat_position", "各軸の標準偏差の最大", mx(p["std_ddof1"])),
        judge("c2_repeat_position", "3次元偏差（平均からの距離）の最大", stats["deviation_3d_mm"]["max"],
              provisional=True),
        judge("c2_repeat_position", "3次元偏差のRMS（ddof=1）", stats["deviation_3d_mm"]["rms_ddof1"]),
        judge("c2_repeat_position", "各軸の範囲（最大−最小）の最大", mx(p["range"])),
        judge("c2_repeat_orientation", "平均姿勢からの3次元角度偏差の最大", o["max"], provisional=True),
        judge("c2_repeat_orientation", "3次元角度偏差のRMS（ddof=1）", o["rms_ddof1"]),
        judge("c2_repeat_orientation", "yawの標準偏差", None if y is None else y["std_ddof1"]),
        judge("c2_repeat_orientation", "yawの最大偏差", None if y is None else y["max_abs_deviation"]),
    ]


def compare_series(before, after, kind):
    """Before/after difference of series means; kind = translation/rotation/occlusion."""
    if kind not in ("translation", "rotation", "occlusion"):
        raise ValueError("kind must be translation, rotation or occlusion")
    a, b = np.array(before["mean_T"]), np.array(after["mean_T"])
    delta = b[:3, 3] - a[:3, 3]
    geo = math.degrees(rotation_angle(a[:3, :3].T @ b[:3, :3]))
    ya, yb = before["yaw_deg"], after["yaw_deg"]
    yaw = None if ya is None or yb is None else \
        math.degrees(wrap(math.radians(yb["circular_mean"] - ya["circular_mean"])))
    out = {"kind": kind, "delta_mm": delta.tolist(),
           "distance_3d_mm": float(np.linalg.norm(delta)),
           "distance_xy_mm": float(np.linalg.norm(delta[:2])), "delta_z_mm": float(delta[2]),
           "rotation_3d_deg": geo, "yaw_difference_deg": yaw,
           "note": "差は基準フレーム（基準セットまたはカメラ）で表した平均同士の差。yawは反時計回りが正。"}
    if kind == "translation":
        out["checks"] = [judge("c2_translation", "平均位置の3次元距離", out["distance_3d_mm"]),
                         judge("c2_translation", "平均位置の水平面(xy)内距離", out["distance_xy_mm"],
                               provisional=True)]
    elif kind == "rotation":
        out["checks"] = [judge("c2_rotation", "yaw差の大きさ（符号は別記録）",
                               None if yaw is None else abs(yaw), provisional=True),
                         judge("c2_rotation", "平均姿勢間の3次元回転角", geo)]
    else:
        out["spread_comparison"] = {
            "before_deviation_3d_max_mm": before["deviation_3d_mm"]["max"],
            "after_deviation_3d_max_mm": after["deviation_3d_mm"]["max"],
            "before_orientation_max_deg": before["orientation_deviation_deg"]["max"],
            "after_orientation_max_deg": after["orientation_deviation_deg"]["max"],
            "before_marker_count": before["marker_count"],
            "after_marker_count": after["marker_count"]}
        # Provisional (user, 2026-12-16): the occluded (after) series must meet
        # the same criteria as normal; translation/rotation under occlusion are
        # separate --compare runs between occluded series.
        out["checks"] = [
            judge("c2_repeat_position", "隠した系列に通常時と同じ基準：平均からの3次元偏差の最大",
                  after["deviation_3d_mm"]["max"], provisional=True),
            judge("c2_repeat_orientation", "隠した系列に通常時と同じ基準：平均姿勢からの3次元角度偏差の最大",
                  after["orientation_deviation_deg"]["max"], provisional=True),
            judge("c2_occlusion", "移動・回転は隠した系列どうしの translation/rotation 比較で同じ基準を適用",
                  None, provisional=True)]
    return out


def evaluate_c2(series, target, base=None, comparisons=()):
    """series: {name: [snapshot folders]}; comparisons: [(kind, before, after)]."""
    if not series:
        raise ValueError("at least one series required")
    if base == target:
        raise ValueError("base and target must differ")
    result = {"target": target, "base": base,
              "reference_frame": base or "cam", "series": {}, "comparisons": []}
    reference = None
    for name, folders in series.items():
        loaded = load_series(folders, target, base)
        if reference is None:
            reference = loaded["provenance"]
        elif loaded["provenance"] is not None and loaded["provenance"] != reference:
            raise ValueError(f"series {name} was measured under different provenance")
        entry = {"excluded": loaded["excluded"], "samples": loaded["samples"],
                 "stats": None, "checks": []}
        if loaded["samples"]:
            entry["stats"] = series_stats(loaded["samples"])
            entry["checks"] = repeat_checks(entry["stats"])
            entry["procedure_repeat_count"] = REPEAT_COUNT
        result["series"][name] = entry
    result["provenance"] = reference
    for kind, before, after in comparisons:
        sa, sb = (result["series"].get(n) for n in (before, after))
        if sa is None or sb is None:
            raise ValueError(f"unknown series in comparison: {before}, {after}")
        if sa["stats"] is None or sb["stats"] is None:
            raise ValueError(f"series without usable samples: {before}, {after}")
        result["comparisons"].append(dict(compare_series(sa["stats"], sb["stats"], kind),
                                          before=before, after=after))
    return result


# ---------------------------------------------------------------- output

CHECK_FIELDS = ["scope", "criterion", "text", "definition", "value", "unit", "limit",
                "within_computed", "provisional_adopted", "provisional_note",
                "interpretation", "open_point", "formal_result"]
SAMPLE_FIELDS = ["series", "folder", "included", "reason", "captured_at_utc", "frame_number",
                 "x_mm", "y_mm", "z_mm", "yaw_deg", "marker_count", "marker_ids",
                 "rms_px", "max_error_px"]


def _all_checks(result):
    rows = []
    for c in result.get("checks", ()):
        rows.append(dict(c, scope=result["step"]))
    for name, s in (result.get("series") or {}).items():
        rows += [dict(c, scope=f"series:{name}") for c in s["checks"]]
    for c in result.get("comparisons", ()):
        rows += [dict(x, scope=f"{c['kind']}:{c['before']}->{c['after']}") for x in c["checks"]]
    return rows


def _sample_rows(result):
    rows = []
    for name, s in (result.get("series") or {}).items():
        for x in s["samples"]:
            rows.append({"series": name, "folder": x["folder"], "included": True,
                         "captured_at_utc": x["captured_at_utc"], "frame_number": x["frame_number"],
                         "x_mm": x["xyz_mm"][0], "y_mm": x["xyz_mm"][1], "z_mm": x["xyz_mm"][2],
                         "yaw_deg": _deg(x["yaw_rad"]), "marker_count": len(x["marker_ids"]),
                         "marker_ids": " ".join(map(str, x["marker_ids"])),
                         "rms_px": x["rms_px"], "max_error_px": x["max_error_px"]})
        for x in s["excluded"]:
            rows.append({"series": name, "folder": x["folder"], "included": False,
                         "reason": x["reason"], "captured_at_utc": x["captured_at_utc"],
                         "frame_number": x["frame_number"]})
    return rows


def _csv(fields, rows):
    buffer = io.StringIO(newline="")
    w = csv.DictWriter(buffer, fieldnames=fields, extrasaction="ignore")
    w.writeheader()
    w.writerows(rows)
    return buffer.getvalue().encode("utf-8-sig")


def _fmt(v):
    if v is None:
        return "—"
    if isinstance(v, bool):
        return "基準内（計算上）" if v else "基準外（計算上）"
    return f"{v:.4g}" if isinstance(v, float) else str(v)


def markdown_record(result):
    """Appendix-2 style draft; 合否 is left for a person."""
    lines = [f"# {result['step']} 記録（自動作成の下書き）", "",
             f"基準資料：{REFERENCE['title']}（{REFERENCE['version']}）",
             f"作成：{result['generated_at_utc']}　ソフト：{(result['code_revision'] or {}).get('commit')}"
             f"（未コミット変更：{(result['code_revision'] or {}).get('tracked_changes')}）", ""]
    if result["step"] == "C1":
        cal = result["quality"]["calibration"]
        lines.append(f"校正ファイル：{cal['file_name']}　SHA256：{cal['sha256']}　解像度：{cal['resolution']}")
    else:
        p = result.get("provenance") or {}
        lines.append(f"対象：{result['target']}　基準：{result['reference_frame']}　"
                     f"角の補正：{p.get('corner_refinement')}　昇降状態：{p.get('lift_states')}")
        lines.append(f"校正SHA256：{p.get('calibration_sha256')}　配置SHA256：{p.get('geometry_sha256')}")
        for name, s in result["series"].items():
            n = s["stats"]["n"] if s["stats"] else 0
            lines.append(f"系列 {name}：採用 {n} 件、除外 {len(s['excluded'])} 件")
    lines += ["", "| 範囲 | 試験（手順書） | 判定に使った値の定義 | 測定値 | 合格基準 | 計算上の比較 | 暫定採用 | 解釈 | 合否 |",
              "|---|---|---|---|---|---|---|---|---|"]
    for c in _all_checks(result):
        unit = c["unit"] or ""
        lines.append(f"| {c['scope']} | {c['text']} | {c['definition']} | {_fmt(c['value'])} {unit} | "
                     f"{c['limit'] or '—'} | {_fmt(c['within_computed'])} | {'暫定' if c['provisional_adopted'] else '参考'} | "
                     f"{c['interpretation']}：{c['open_point']} | （人が記入） |")
    lines += ["", f"「暫定」は{PROVISIONAL_NOTE}の定義。「参考」は他の候補の値。",
              "合否は人が判定する。定義は先生の承認後に確定する。",
              "うまくいかなかったこと・気づいたこと：", "次のステップに進むか： はい ／ いいえ（戻り先：        ）", ""]
    return "\n".join(lines)


def _jsonable(value):
    if isinstance(value, dict):
        return {k: _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    if isinstance(value, np.ndarray):
        return _jsonable(value.tolist())
    if isinstance(value, np.generic):
        return value.item()
    return value


def write_outputs(prefix, result):
    """JSON, checks CSV, samples CSV (C2) and record draft; all new files or none."""
    prefix = Path(prefix)
    body = json.dumps(_jsonable(result), ensure_ascii=False, indent=2, allow_nan=False)
    files = {prefix.with_name(prefix.name + ".json"): body.encode("utf-8"),
             prefix.with_name(prefix.name + "_checks.csv"): _csv(CHECK_FIELDS, _all_checks(result)),
             prefix.with_name(prefix.name + "_record.md"): markdown_record(result).encode("utf-8")}
    if result["step"] == "C2":
        files[prefix.with_name(prefix.name + "_samples.csv")] = _csv(SAMPLE_FIELDS, _sample_rows(result))
    return write_new_files(files)


def _header(step):
    return {"step": step, "reference": REFERENCE, "generated_at_utc": utc_now(),
            "code_revision": code_revision(), "diagnostic_only": True,
            "formal_result": None, "formal_result_note": "合否は人が判定する"}


def run_c1(npz, near=None, far=None, board=None):
    result = dict(_header("C1"), quality=c1_quality(npz), move=None)
    result["checks"] = list(result["quality"]["checks"])
    if near or far:
        if not (near and far and board is not None):
            raise ValueError("near, far and the board are all required")
        result["move"] = c1_move(near, far, npz, board=board)
        result["checks"] += result["move"]["checks"]
    return result


def run_c2(series, target, base=None, comparisons=()):
    return dict(_header("C2"), **evaluate_c2(series, target, base, comparisons))


def main():
    p = argparse.ArgumentParser(description="C1/C2 offline evaluation (saved files only)")
    sub = p.add_subparsers(dest="step", required=True)
    c1 = sub.add_parser("c1")
    c1.add_argument("--calibration", required=True, help="NPZ (read only)")
    c1.add_argument("--near", type=Path, help="snapshot folder before moving the board")
    c1.add_argument("--far", type=Path, help="snapshot folder after moving 100 mm away")
    add_board_arguments(c1)
    c2 = sub.add_parser("c2")
    c2.add_argument("--target", required=True, help="e.g. pallet_1, agv_1")
    c2.add_argument("--base", help="reference set; omitted = camera frame")
    c2.add_argument("--series", nargs=2, action="append", required=True, metavar=("NAME", "DIR"),
                    help="DIR holds snapshot folders written by the S key")
    c2.add_argument("--compare", nargs=3, action="append", default=[],
                    metavar=("KIND", "BEFORE", "AFTER"), help="translation | rotation | occlusion")
    for s in (c1, c2):
        s.add_argument("--output-prefix", required=True, type=Path,
                       help="new files only; existing files are never overwritten")
    a = p.parse_args()
    try:
        if a.step == "c1":
            board = board_from_args(a) if (a.near or a.far) else None
            result = run_c1(a.calibration, a.near, a.far, board)
        else:
            names = [n for n, _ in a.series]
            if len(set(names)) != len(names):
                raise ValueError("series names must be unique")
            result = run_c2({n: collect_snapshots(d) for n, d in a.series}, a.target, a.base,
                            [tuple(c) for c in a.compare])
        paths = write_outputs(a.output_prefix, result)
    except (OSError, ValueError, KeyError) as exc:
        p.exit(1, f"error: {exc}\n")
    for path in paths:
        print(path.name)


if __name__ == "__main__":
    main()
