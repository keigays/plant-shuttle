"""Whether the layout tool may show metric values for this frame (decision 案A).

Any mismatch with the calibration conditions switches the frame to pixel
diagnostics; no metric value is shown with a warning instead. Readbacks are
used only to detect a difference: equal readbacks (in particular 0 == 0, which
the DW50 Pro returns under MSMF for every value) are never treated as proof
that focus or zoom match. The evidence for focus is the requested value plus
a successful set call; the image itself must still be checked by a person.

Every metric value from this tool is a reference value: the tool never
decides whether a calibration passed the teacher's C1 test.
"""
from .aruco_monitor_record import zoom_status

PURPOSES = {"provisional": "仮校正", "c1": "C1用校正"}


def calibration_kind(record, *, synthetic=False):
    if synthetic:
        return "仮想校正（合成データ）"
    if record is None:
        return "校正の種類 記録なし"
    p = record.get("purpose")
    return PURPOSES.get(p, "校正の種類 記録なし")


def readback_check(name, now, then):
    """(mismatch reason or None, note or None) for one driver readback."""
    if now is None or then is None:
        return None, f"{name}読取値 未確認（読めない）"
    if now != then:
        return f"{name}読取値が校正時と不一致（{then:g}→{now:g}）", None
    if now == 0:
        return None, f"{name}読取値は0（読取不可の可能性）：一致を確認の根拠にしない"
    return None, f"{name}読取値は一致（物理的な固定は未証明）"


def provisional_gate(*, mode, calibration, record=None, meta=None, focus_result=None):
    """{'allowed', 'status', 'reasons', 'notes', 'kind'}; mode = live/saved/synthetic."""
    meta = meta or {}
    kind = calibration_kind(record, synthetic=mode == "synthetic")
    if calibration is None:
        return {"allowed": False, "status": "画素診断（校正未読込）",
                "reasons": ["校正が読み込まれていません"], "notes": [], "kind": None}
    reasons, notes = [], []
    actual = meta.get("actual_resolution")
    expected = list(calibration.intrinsics.resolution)
    if actual is not None and list(actual) != expected:
        reasons.append(f"解像度が校正と不一致（校正{expected} 実際{list(actual)}）")
    if mode == "synthetic":
        pass
    elif mode == "saved":
        notes.append("保存画像・動画：撮影時の焦点などは照合できません")
    elif mode == "live":
        if record is None:
            reasons.append("ライブでは校正条件記録（JSON）が必要です")
        else:
            cap = record["capture"]
            if meta.get("backend") != cap["backend"]:
                reasons.append(f"取得方式が校正時と不一致（{cap['backend']}）")
            if cap.get("fourcc") is not None and meta.get("fourcc") != cap["fourcc"]:
                reasons.append("映像形式が校正時と不一致")
            fr = focus_result or {}
            if fr.get("auto_requested") is not False or not fr.get("auto_set_ok") \
                    or not fr.get("focus_set_ok"):
                reasons.append("手動焦点の設定が成功していません")
            elif fr.get("focus_requested") != cap["focus_requested"]:
                reasons.append(f"焦点要求値が校正時と不一致（校正 {cap['focus_requested']:g}・"
                               f"現在 {fr.get('focus_requested'):g}）")
            for label, key in (("焦点", "focus_raw"), ("AF", "autofocus_raw")):
                bad, note = readback_check(label, meta.get(key), cap.get(key))
                if bad:
                    reasons.append(bad)
                if note:
                    notes.append(note)
            bad, note = zoom_status(meta, cap)
            if bad:
                reasons.append(bad)
            if note:
                notes.append(note)
            elif meta.get("zoom_raw") == 0 and cap.get("zoom_raw") == 0:
                notes.append("ズーム読取値は0（読取不可の可能性）：一致を確認の根拠にしない")
    else:
        raise ValueError("unknown source mode")
    if reasons:
        return {"allowed": False, "status": "画素診断（校正条件不一致）",
                "reasons": reasons, "notes": notes, "kind": kind}
    return {"allowed": True, "status": f"実寸計測：{kind}・参考値",
            "reasons": [], "notes": notes, "kind": kind}
