"""ArUco配置検討ツール（tkinter GUI）。

カメラ位置・マーカーの大きさ・貼り付け位置を、実際に置きながら比べるための
診断ツール。AGV・アームへの指令は一切出さない。カメラは --live-approved を
付けて起動した場合だけ使える。実寸値は校正条件がそろったときだけ表示し、
すべて参考値（正式なC1・C2の結果ではない）。

起動例（合成データ・画像・動画はカメラ承認なしで使える）:
  python -m vision.layout_app --font C:/Windows/Fonts/meiryo.ttc
"""
import argparse
import math
from pathlib import Path
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from .aruco_monitor_core import REFINEMENTS
from .layout_capture import (BACKENDS, RESOLUTIONS, CaptureWorker, ImageSource, LiveSource,
    SyntheticSource, VideoSource)
from .layout_config import (LayoutConfig, Placement, grid_placements, load_config, parse_id_list,
    save_config, with_default_size, with_placement, with_set, with_sizes, without_placement,
    without_set, without_sizes)
from .layout_draw import hit_test, render_topdown, render_view
from .layout_measure import PoseSettings
from .layout_session import LayoutSession, load_calibration, save_snapshot, synthetic_setup

SOURCES = (("camera", "カメラ"), ("video", "動画ファイル"), ("image", "画像ファイル"),
           ("synthetic", "合成データ"))
FOCUS_STEPS = ("1", "5", "10", "20", "50")
TOPDOWN_SIZE = (440, 300)


def _num(text, name, *, allow_blank=False):
    text = str(text).strip()
    if allow_blank and not text:
        return None
    try:
        v = float(text)
    except ValueError:
        raise ValueError(f"{name} に数値を入力してください") from None
    if not math.isfinite(v):
        raise ValueError(f"{name} が不正です")
    return v


def _deg(rad, digits=1):
    return "—" if rad is None else f"{math.degrees(rad):.{digits}f}°"


def _fmt(v, unit="", digits=1):
    return "未確認" if v is None else f"{v:.{digits}f}{unit}"


def measurement_text(result):
    """Japanese summary of the selected base/target for the 計測 tab."""
    ents = result["entities"]
    base, target = result.get("base"), result.get("target")
    lines = []
    for role, key in (("基準", base), ("対象", target)):
        e = ents.get(key)
        if key is None:
            lines.append(f"{role}：未選択")
        elif e is None:
            lines.append(f"{role}：{key.split(':', 1)[1]}（この画面に写っていません）")
        else:
            extra = f"・{e['reason']}" if e.get("reason") else ""
            rms = f"・再投影 {e['rms_px']:.2f}px" if "rms_px" in e and "T_cam" in e else ""
            lines.append(f"{role}：{e['label']}（{e['status']}{rms}{extra}）")
    rel = result.get("relative")
    if rel is not None:
        x, y, z = rel["xyz_mm"]
        r, p, yw = rel["rpy_rad"]
        lines += ["", "【実寸（参考値）・基準の座標で見た対象】",
                  f"X {x:8.1f} mm   Y {y:8.1f} mm   Z {z:8.1f} mm",
                  f"距離 {rel['distance_mm']:.1f} mm（水平 {rel['xy_distance_mm']:.1f} mm）",
                  f"方向角 {_deg(rel['direction_rad'])}（+Xから反時計回り）  仰角 {_deg(rel['elevation_rad'])}",
                  f"相対回転：yaw {_deg(rel['yaw_rad'])}  回転角 {_deg(rel['rotation_angle_rad'])}",
                  f"　（roll {_deg(r)} / pitch {_deg(p)} / yaw {_deg(yw)}）"]
    elif result.get("pixel_relative"):
        pr = result["pixel_relative"]
        lines += ["", "【画素診断】（実寸ではありません）",
                  f"画像上の距離 {pr['distance_px']:.1f} px  画像上の向き {_deg(pr['angle_rad'])}"]
    cam = result.get("camera")
    if cam:
        lines += ["", "【カメラ（基準の座標）】",
                  f"高さ {cam['height_mm']:.0f} mm  水平距離 {cam['horizontal_distance_mm']:.0f} mm",
                  f"俯角 {_deg(cam['depression_rad'])}（基準のXY面が水平の場合のみ床に対する角度）"]
    rs = (result.get("stability") or {}).get("relative") or {}
    if rs.get("metric_frames", 0) >= 2:
        d = rs["distance_mm"]
        sx, sy, sz = rs["xyz_std_mm"]
        lines += ["", f"【ばらつき】直近 {rs['metric_frames']}/{rs['frames']} フレーム",
                  f"距離 平均 {d['mean']:.1f} / 標準偏差 {d['std']:.2f} / 幅 {d['max'] - d['min']:.2f} mm",
                  f"XYZ 標準偏差 {sx:.2f} / {sy:.2f} / {sz:.2f} mm",
                  f"方向角 {rs.get('direction_std_deg', float('nan')):.2f}°  yaw {rs.get('yaw_std_deg', float('nan')):.2f}°"
                  f"  回転角 {rs['rotation_deg']['std']:.2f}°（標準偏差）"]
    return "\n".join(lines)


class LayoutApp:
    def __init__(self, root, *, font_path, output, live_approved=False, config_path=None):
        from PIL import ImageFont
        self.root = root
        self.font = ImageFont.truetype(str(font_path), 16)
        self.output = Path(output)
        self.live_approved = live_approved
        self.session = LayoutSession()
        self.worker = None
        self.last = None            # (frame, result) shown on screen
        self.regions = []
        self.view_scale = 1.
        self.saved_state = None     # config/calibration kept while the synthetic demo runs
        self.config_path = None
        self.message = tk.StringVar(value="")
        root.title("ArUco配置検討ツール（診断専用・AGV/アーム操作なし）")
        self._build()
        if config_path:
            self._load_config(Path(config_path))
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.bind("<KeyPress-s>", lambda e: self.save())
        root.after(30, self.tick)

    # ------------------------------------------------------------------ UI
    def _build(self):
        r = self.root
        r.columnconfigure(0, weight=1)
        r.rowconfigure(0, weight=1)
        left = ttk.Frame(r)
        left.grid(row=0, column=0, sticky="nsew")
        left.rowconfigure(0, weight=1)
        left.columnconfigure(0, weight=1)
        self.canvas = tk.Canvas(left, background="#101418", highlightthickness=0)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        self.canvas.bind("<Button-1>", lambda e: self._click(e, "target"))
        self.canvas.bind("<Button-3>", lambda e: self._click(e, "base"))
        self.canvas.bind("<Shift-Button-1>", lambda e: self._click(e, "target", whole_set=True))
        self.canvas.bind("<Shift-Button-3>", lambda e: self._click(e, "base", whole_set=True))
        self.status1 = tk.StringVar(value="入力を選んで「開始」を押してください")
        self.status2 = tk.StringVar(value="")
        self.gate_var = tk.StringVar(value="")
        bar = ttk.Frame(left)
        bar.grid(row=1, column=0, sticky="ew")
        ttk.Label(bar, textvariable=self.gate_var, foreground="#b35c00").pack(anchor="w")
        ttk.Label(bar, textvariable=self.status1).pack(anchor="w")
        ttk.Label(bar, textvariable=self.status2).pack(anchor="w")
        save = ttk.Frame(left)
        save.grid(row=2, column=0, sticky="ew")
        ttk.Button(save, text="保存（S）", command=self.save).pack(side="left", padx=4, pady=2)
        ttk.Label(save, text="保存先").pack(side="left")
        self.output_var = tk.StringVar(value=str(self.output))
        ttk.Entry(save, textvariable=self.output_var, width=40).pack(side="left", padx=4)
        ttk.Label(save, textvariable=self.message, foreground="#00599c").pack(side="left", padx=8)
        ttk.Label(save, text="左クリック：対象　右クリック：基準　Shift+クリック：そのマーカーのセット",
                  foreground="#555").pack(side="right", padx=6)

        nb = ttk.Notebook(r, width=470)
        nb.grid(row=0, column=1, sticky="nsew")
        self.tabs = {}
        for key, title in (("source", "映像・カメラ"), ("markers", "マーカー設定"),
                           ("calib", "校正"), ("measure", "計測"), ("list", "一覧")):
            f = ttk.Frame(nb, padding=8)
            nb.add(f, text=title)
            self.tabs[key] = f
        self._build_source(self.tabs["source"])
        self._build_markers(self.tabs["markers"])
        self._build_calib(self.tabs["calib"])
        self._build_measure(self.tabs["measure"])
        self._build_list(self.tabs["list"])

    def _row(self, parent, label, widget, row):
        ttk.Label(parent, text=label).grid(row=row, column=0, sticky="w", pady=2)
        widget.grid(row=row, column=1, sticky="ew", pady=2)
        return widget

    def _build_source(self, f):
        f.columnconfigure(1, weight=1)
        self.source_var = tk.StringVar(value="synthetic")
        box = ttk.LabelFrame(f, text="入力", padding=6)
        box.grid(row=0, column=0, columnspan=2, sticky="ew")
        for n, (key, label) in enumerate(SOURCES):
            b = ttk.Radiobutton(box, text=label, value=key, variable=self.source_var)
            b.grid(row=0, column=n, padx=4)
            if key == "camera" and not self.live_approved:
                b.state(["disabled"])
        if not self.live_approved:
            ttk.Label(box, text="カメラは --live-approved を付けて起動した場合だけ使えます",
                      foreground="#a00").grid(row=1, column=0, columnspan=4, sticky="w")
        cam = ttk.LabelFrame(f, text="カメラの条件", padding=6)
        cam.grid(row=1, column=0, columnspan=2, sticky="ew", pady=4)
        cam.columnconfigure(1, weight=1)
        self.camera_index = tk.StringVar(value="1")
        self.backend_var = tk.StringVar(value="msmf")
        self.resolution_var = tk.StringVar(value="3840×2160")
        self.fourcc_var = tk.StringVar(value="MJPG")
        self.initial_focus = tk.StringVar(value="")
        self._row(cam, "カメラ番号", ttk.Spinbox(cam, from_=0, to=9, textvariable=self.camera_index, width=6), 0)
        self._row(cam, "取得方式", ttk.Combobox(cam, values=BACKENDS, textvariable=self.backend_var,
                                            state="readonly", width=8), 1)
        self._row(cam, "解像度（要求）", ttk.Combobox(cam, values=[f"{w}×{h}" for w, h in RESOLUTIONS],
                                               textvariable=self.resolution_var, state="readonly"), 2)
        self._row(cam, "映像形式（要求）", ttk.Combobox(cam, values=("指定なし", "MJPG"),
                                               textvariable=self.fourcc_var, state="readonly"), 3)
        self._row(cam, "開始時の焦点（空欄＝送らない）", ttk.Entry(cam, textvariable=self.initial_focus), 4)
        file_box = ttk.LabelFrame(f, text="動画・画像ファイル", padding=6)
        file_box.grid(row=2, column=0, columnspan=2, sticky="ew")
        file_box.columnconfigure(0, weight=1)
        self.file_var = tk.StringVar(value="")
        ttk.Entry(file_box, textvariable=self.file_var).grid(row=0, column=0, sticky="ew")
        ttk.Button(file_box, text="参照", command=self._browse_media).grid(row=0, column=1, padx=4)
        buttons = ttk.Frame(f)
        buttons.grid(row=3, column=0, columnspan=2, sticky="w", pady=6)
        ttk.Button(buttons, text="開始", command=self.start).pack(side="left")
        ttk.Button(buttons, text="停止", command=self.stop).pack(side="left", padx=6)

        foc = ttk.LabelFrame(f, text="焦点（ライブカメラのみ）", padding=6)
        foc.grid(row=4, column=0, columnspan=2, sticky="ew", pady=4)
        self.focus_value = tk.StringVar(value="515")
        self.focus_step = tk.StringVar(value="10")
        ttk.Label(foc, text="要求値").grid(row=0, column=0)
        ttk.Entry(foc, textvariable=self.focus_value, width=8).grid(row=0, column=1)
        ttk.Button(foc, text="−", width=3, command=lambda: self._step_focus(-1)).grid(row=0, column=2)
        ttk.Button(foc, text="＋", width=3, command=lambda: self._step_focus(1)).grid(row=0, column=3)
        ttk.Label(foc, text="段差").grid(row=0, column=4, padx=(8, 0))
        ttk.Combobox(foc, values=FOCUS_STEPS, textvariable=self.focus_step, width=4,
                     state="readonly").grid(row=0, column=5)
        ttk.Button(foc, text="手動焦点を設定", command=self._set_focus).grid(row=1, column=0, columnspan=3, pady=4, sticky="w")
        ttk.Button(foc, text="自動焦点にする", command=self._auto_focus).grid(row=1, column=3, columnspan=3, sticky="w")
        self.focus_info = tk.StringVar(value="")
        ttk.Label(foc, textvariable=self.focus_info, justify="left").grid(row=2, column=0, columnspan=6, sticky="w")
        self.camera_info = tk.StringVar(value="")
        ttk.Label(f, textvariable=self.camera_info, justify="left").grid(row=5, column=0, columnspan=2, sticky="w")

    def _build_markers(self, f):
        f.columnconfigure(0, weight=1)
        top = ttk.Frame(f)
        top.grid(row=0, column=0, sticky="ew")
        ttk.Button(top, text="設定を読込", command=self._load_config_dialog).pack(side="left")
        ttk.Button(top, text="設定を保存", command=self._save_config_dialog).pack(side="left", padx=4)
        ttk.Button(top, text="全て消去", command=self._clear_config).pack(side="left")
        size = ttk.LabelFrame(f, text="マーカーの実寸（黒い外枠の一辺 mm）", padding=6)
        size.grid(row=1, column=0, sticky="ew", pady=4)
        self.default_size = tk.StringVar(value="")
        ttk.Label(size, text="既定サイズ（空欄＝なし）").grid(row=0, column=0, sticky="w")
        ttk.Entry(size, textvariable=self.default_size, width=8).grid(row=0, column=1)
        ttk.Button(size, text="反映", command=self._apply_default).grid(row=0, column=2, padx=4)
        self.size_ids = tk.StringVar(value="")
        self.size_mm = tk.StringVar(value="")
        ttk.Label(size, text="ID（例 0-3,8）").grid(row=1, column=0, sticky="w")
        ttk.Entry(size, textvariable=self.size_ids, width=14).grid(row=1, column=1)
        ttk.Label(size, text="mm").grid(row=1, column=2)
        ttk.Entry(size, textvariable=self.size_mm, width=7).grid(row=1, column=3)
        ttk.Button(size, text="追加・変更", command=self._apply_sizes).grid(row=1, column=4, padx=4)
        ttk.Button(size, text="選択を削除", command=self._remove_sizes).grid(row=1, column=5)
        self.size_tree = ttk.Treeview(size, columns=("id", "mm"), show="headings", height=4)
        for c, t, w in (("id", "ID", 80), ("mm", "サイズ mm", 100)):
            self.size_tree.heading(c, text=t)
            self.size_tree.column(c, width=w, anchor="e")
        self.size_tree.grid(row=2, column=0, columnspan=6, sticky="ew", pady=4)

        st = ttk.LabelFrame(f, text="セットと貼り付け位置（セットの座標：mm・度）", padding=6)
        st.grid(row=2, column=0, sticky="nsew")
        f.rowconfigure(2, weight=1)
        self.p_vars = {k: tk.StringVar(value="0") for k in ("x", "y", "z", "roll", "pitch", "yaw")}
        self.p_set = tk.StringVar(value="")
        self.p_id = tk.StringVar(value="")
        ttk.Label(st, text="セット名").grid(row=0, column=0, sticky="w")
        ttk.Entry(st, textvariable=self.p_set, width=14).grid(row=0, column=1, columnspan=2, sticky="w")
        ttk.Label(st, text="ID").grid(row=0, column=3)
        ttk.Entry(st, textvariable=self.p_id, width=6).grid(row=0, column=4, sticky="w")
        for n, k in enumerate(("x", "y", "z")):
            ttk.Label(st, text=k.upper()).grid(row=1, column=2 * n, sticky="e")
            ttk.Entry(st, textvariable=self.p_vars[k], width=8).grid(row=1, column=2 * n + 1, sticky="w")
        for n, k in enumerate(("roll", "pitch", "yaw")):
            ttk.Label(st, text=k).grid(row=2, column=2 * n, sticky="e")
            ttk.Entry(st, textvariable=self.p_vars[k], width=8).grid(row=2, column=2 * n + 1, sticky="w")
        b = ttk.Frame(st)
        b.grid(row=3, column=0, columnspan=6, sticky="w", pady=4)
        ttk.Button(b, text="配置を追加・変更", command=self._apply_placement).pack(side="left")
        ttk.Button(b, text="選択した配置を削除", command=self._remove_placement).pack(side="left", padx=4)
        ttk.Button(b, text="セットを削除", command=self._remove_set).pack(side="left")
        quick = ttk.Frame(st)
        quick.grid(row=4, column=0, columnspan=6, sticky="w")
        self.q_ids = tk.StringVar(value="")
        self.q_cols = tk.StringVar(value="2")
        self.q_space = tk.StringVar(value="100")
        ttk.Label(quick, text="まとめて作成 ID").pack(side="left")
        ttk.Entry(quick, textvariable=self.q_ids, width=10).pack(side="left")
        ttk.Label(quick, text="列").pack(side="left")
        ttk.Entry(quick, textvariable=self.q_cols, width=3).pack(side="left")
        ttk.Label(quick, text="間隔mm").pack(side="left")
        ttk.Entry(quick, textvariable=self.q_space, width=5).pack(side="left")
        ttk.Button(quick, text="格子状に作成", command=self._grid_set).pack(side="left", padx=4)
        cols = ("set", "id", "x", "y", "z", "roll", "pitch", "yaw")
        self.set_tree = ttk.Treeview(st, columns=cols, show="headings", height=8)
        for c, w in zip(cols, (80, 40, 55, 55, 55, 45, 45, 45)):
            self.set_tree.heading(c, text={"set": "セット", "id": "ID"}.get(c, c.upper() if len(c) == 1 else c))
            self.set_tree.column(c, width=w, anchor="e")
        self.set_tree.grid(row=5, column=0, columnspan=6, sticky="nsew")
        self.set_tree.bind("<<TreeviewSelect>>", self._placement_selected)
        st.rowconfigure(5, weight=1)
        ttk.Label(st, justify="left", foreground="#555", wraplength=440, text=(
            "マーカーの中心をセットの座標で入力します。向きは R=Rz(yaw)·Ry(pitch)·Rx(roll)。"
            "マーカー自身の座標は 印刷面の右が+X・上が+Y・手前（面の外向き）が+Z。"
            "床に上向きで置き、印刷の上辺をセットの+Y方向に向けた場合は全て0です。"
            "値は入力した宣言値で、測ったものではありません。")).grid(row=6, column=0, columnspan=6, sticky="w")

    def _build_calib(self, f):
        f.columnconfigure(1, weight=1)
        self.npz_var = tk.StringVar(value="")
        self.record_var = tk.StringVar(value="")
        self.max_rms = tk.StringVar(value="1.0")
        for n, (label, var, types) in enumerate((("校正NPZ", self.npz_var, [("NPZ", "*.npz")]),
                                                ("条件記録JSON（ライブで必須）", self.record_var, [("JSON", "*.json")]))):
            ttk.Label(f, text=label).grid(row=n, column=0, sticky="w")
            ttk.Entry(f, textvariable=var).grid(row=n, column=1, sticky="ew")
            ttk.Button(f, text="参照", command=lambda v=var, t=types: self._browse(v, t)).grid(row=n, column=2)
        self._row(f, "許容RMS px", ttk.Entry(f, textvariable=self.max_rms, width=8), 2)
        b = ttk.Frame(f)
        b.grid(row=3, column=0, columnspan=3, sticky="w", pady=4)
        ttk.Button(b, text="読込", command=self._load_calibration).pack(side="left")
        ttk.Button(b, text="解除（画素診断に戻す）", command=self._clear_calibration).pack(side="left", padx=4)
        self.calib_info = tk.StringVar(value="校正：未読込（画素診断のみ）")
        ttk.Label(f, textvariable=self.calib_info, justify="left").grid(row=4, column=0, columnspan=3, sticky="w")
        ps = ttk.LabelFrame(f, text="推定の採否（明示値・記録されます）", padding=6)
        ps.grid(row=5, column=0, columnspan=3, sticky="ew", pady=6)
        d = PoseSettings()
        self.ps_vars = {"max_reprojection_px": tk.StringVar(value=str(d.max_reprojection_px)),
                        "ambiguity_gap_px": tk.StringVar(value=str(d.ambiguity_gap_px)),
                        "ambiguity_angle_deg": tk.StringVar(value=str(d.ambiguity_angle_deg))}
        for n, (k, label) in enumerate((("max_reprojection_px", "再投影誤差の上限 px"),
                                        ("ambiguity_gap_px", "1枚推定：2解の誤差差がこれ未満で"),
                                        ("ambiguity_angle_deg", "　かつ2解の向きの差がこれ超なら不採用（度）"))):
            ttk.Label(ps, text=label).grid(row=n, column=0, sticky="w")
            ttk.Entry(ps, textvariable=self.ps_vars[k], width=8).grid(row=n, column=1)
        self.refine_var = tk.StringVar(value="none")
        ttk.Label(ps, text="角の補正方式").grid(row=3, column=0, sticky="w")
        ttk.Combobox(ps, values=sorted(REFINEMENTS), textvariable=self.refine_var, width=10,
                     state="readonly").grid(row=3, column=1)
        ttk.Button(ps, text="反映", command=self._apply_pose_settings).grid(row=4, column=0, sticky="w", pady=4)
        self.gate_detail = tk.StringVar(value="")
        ttk.Label(f, textvariable=self.gate_detail, justify="left", wraplength=440).grid(
            row=6, column=0, columnspan=3, sticky="w")
        ttk.Label(f, justify="left", foreground="#555", wraplength=440, text=(
            "案A：校正条件（解像度・取得方式・映像形式・焦点の要求値と設定成功・読取値の差）が"
            "一つでも合わない場合は実寸値を出さず画素診断にします。焦点・ズームの読取値が0同士でも"
            "一致の根拠にはしません。表示する実寸値はすべて参考値で、先生のC1・C2の試験結果ではありません。\n"
            "仮校正の作り方：同じ焦点でChArUcoボードを約20枚「保存」し、"
            "python -m vision.aruco_calibration_record --purpose provisional … で作成します。")).grid(
            row=7, column=0, columnspan=3, sticky="w", pady=6)

    def _build_measure(self, f):
        f.columnconfigure(1, weight=1)
        self.base_var = tk.StringVar(value="")
        self.target_var = tk.StringVar(value="")
        self.base_box = self._row(f, "基準", ttk.Combobox(f, textvariable=self.base_var, state="readonly"), 0)
        self.target_box = self._row(f, "対象", ttk.Combobox(f, textvariable=self.target_var, state="readonly"), 1)
        for box in (self.base_box, self.target_box):
            box.bind("<<ComboboxSelected>>", lambda e: self._apply_selection())
        b = ttk.Frame(f)
        b.grid(row=2, column=0, columnspan=2, sticky="w")
        ttk.Button(b, text="入れ替え", command=self._swap).pack(side="left")
        ttk.Button(b, text="選択解除", command=self._clear_selection).pack(side="left", padx=4)
        self.flags = {k: tk.BooleanVar(value=v) for k, v in (
            ("outline", True), ("labels", True), ("pixels", False), ("axes", True), ("guide", True),
            ("topdown", True))}
        fl = ttk.Frame(f)
        fl.grid(row=3, column=0, columnspan=2, sticky="w", pady=4)
        for k, label in (("outline", "枠"), ("labels", "ID"), ("pixels", "画素数"), ("axes", "座標軸"),
                         ("guide", "補助線"), ("topdown", "俯瞰図")):
            ttk.Checkbutton(fl, text=label, variable=self.flags[k]).pack(side="left")
        st = ttk.Frame(f)
        st.grid(row=4, column=0, columnspan=2, sticky="w")
        self.window_var = tk.StringVar(value="30")
        ttk.Label(st, text="集計フレーム数").pack(side="left")
        ttk.Spinbox(st, from_=2, to=1000, textvariable=self.window_var, width=6).pack(side="left")
        ttk.Button(st, text="反映", command=self._apply_window).pack(side="left", padx=4)
        ttk.Button(st, text="集計をリセット", command=self.session.reset_statistics).pack(side="left")
        self.measure_text = tk.StringVar(value="")
        ttk.Label(f, textvariable=self.measure_text, justify="left", font=("Meiryo UI", 10)).grid(
            row=5, column=0, columnspan=2, sticky="nw", pady=4)
        self.topdown_label = ttk.Label(f)
        self.topdown_label.grid(row=6, column=0, columnspan=2, sticky="w")

    def _build_list(self, f):
        f.columnconfigure(0, weight=1)
        f.rowconfigure(0, weight=1)
        cols = ("no", "id", "dup", "set", "teacher", "mm", "px", "pxmm", "rate", "jitter",
                "status", "camd", "view", "posstd")
        heads = ("#", "ID", "重複", "セット", "先生の割当て", "サイズmm", "1辺px", "px/mm", "検出率",
                 "揺れpx", "状態", "カメラ距離mm", "視線角", "位置ばらつきmm")
        self.list_tree = ttk.Treeview(f, columns=cols, show="headings")
        for c, h in zip(cols, heads):
            self.list_tree.heading(c, text=h)
            self.list_tree.column(c, width=70 if c not in ("status", "teacher") else 110, anchor="e")
        self.list_tree.grid(row=0, column=0, sticky="nsew")
        sx = ttk.Scrollbar(f, orient="horizontal", command=self.list_tree.xview)
        sx.grid(row=1, column=0, sticky="ew")
        self.list_tree.configure(xscrollcommand=sx.set)
        ttk.Label(f, justify="left", foreground="#555", wraplength=440, text=(
            "同じIDが複数写っていても、検出ごとに1行ずつ表示します（重複したIDは位置推定に使いません）。"
            "検出率・揺れは直近の集計フレームでの値です。")).grid(row=2, column=0, sticky="w")

    # ----------------------------------------------------------- sources
    def _browse(self, var, types):
        path = filedialog.askopenfilename(filetypes=types + [("すべて", "*.*")])
        if path:
            var.set(path)

    def _browse_media(self):
        self._browse(self.file_var, [("画像・動画", "*.png *.jpg *.jpeg *.bmp *.mp4 *.avi *.mov")])

    def _open_factory(self):
        kind = self.source_var.get()
        if kind == "camera":
            if not self.live_approved:
                raise PermissionError("カメラは --live-approved を付けて起動した場合だけ使えます")
            w, h = (int(v) for v in self.resolution_var.get().split("×"))
            index = int(self.camera_index.get())
            backend = self.backend_var.get()
            fourcc = None if self.fourcc_var.get() == "指定なし" else self.fourcc_var.get()
            return lambda: LiveSource(index, approved=True, backend=backend, width=w, height=h,
                                      fourcc=fourcc)
        if kind in ("video", "image"):
            path = Path(self.file_var.get())
            if not path.is_file():
                raise ValueError("ファイルを選んでください")
            return (lambda: VideoSource(path)) if kind == "video" else (lambda: ImageSource(path))
        frame, cal, config = synthetic_setup(1)
        self.saved_state = (self.session.config, self.session.calibration, self.session.record,
                            self.session.calibration_files)
        self.session.set_config(config)
        self.session.set_calibration(cal, None, {"note": "合成データ用の仮想校正"})
        self._refresh_config_views()
        self.calib_info.set("校正：合成データ用の仮想校正（実測ではありません）")
        return lambda: SyntheticSource(frame)

    def start(self):
        self.stop()
        try:
            focus = _num(self.initial_focus.get(), "開始時の焦点", allow_blank=True) \
                if self.source_var.get() == "camera" else None
            if focus is not None and focus < 0:
                raise ValueError("焦点は0以上です")
            factory = self._open_factory()
        except (ValueError, PermissionError) as exc:
            messagebox.showerror("開始できません", str(exc))
            return
        self.session.reset_statistics()
        self.worker = CaptureWorker(factory, self.session, focus=focus).start()
        if focus is not None:
            self.focus_value.set(f"{focus:g}")
        self.message.set("")

    def stop(self):
        if self.worker is not None:
            self.worker.stop()
            self.worker = None
        if self.saved_state is not None:
            config, cal, record, files = self.saved_state
            self.saved_state = None
            self.session.set_config(config)
            self.session.set_calibration(cal, record, files)
            self._refresh_config_views()
            self._show_calibration()

    def close(self):
        self.stop()
        self.root.destroy()

    # ------------------------------------------------------------- focus
    def _live_worker(self):
        if self.worker is None or self.worker.mode != "live":
            messagebox.showinfo("焦点", "ライブカメラの動作中だけ使えます")
            return None
        return self.worker

    def _step_focus(self, sign):
        try:
            v = _num(self.focus_value.get(), "焦点") + sign * float(self.focus_step.get())
        except ValueError as exc:
            messagebox.showerror("焦点", str(exc))
            return
        self.focus_value.set(f"{max(0., v):g}")
        self._set_focus()

    def _set_focus(self):
        w = self._live_worker()
        if w is None:
            return
        try:
            v = _num(self.focus_value.get(), "焦点")
            if v < 0:
                raise ValueError("焦点は0以上です")
        except ValueError as exc:
            messagebox.showerror("焦点", str(exc))
            return
        w.request_focus(auto=False, value=v)

    def _auto_focus(self):
        w = self._live_worker()
        if w is not None:
            w.request_focus(auto=True)

    # ------------------------------------------------------------ config
    def _set_config(self, config):
        self.session.set_config(config)
        self._refresh_config_views()

    def _edit(self, fn):
        try:
            self._set_config(fn(self.session.config))
        except ValueError as exc:
            messagebox.showerror("設定エラー", str(exc))

    def _apply_default(self):
        self._edit(lambda c: with_default_size(c, _num(self.default_size.get(), "既定サイズ",
                                                       allow_blank=True)))

    def _apply_sizes(self):
        self._edit(lambda c: with_sizes(c, parse_id_list(self.size_ids.get()),
                                        _num(self.size_mm.get(), "サイズ")))

    def _remove_sizes(self):
        ids = [int(self.size_tree.item(i, "values")[0]) for i in self.size_tree.selection()]
        if ids:
            self._edit(lambda c: without_sizes(c, ids))

    def _placement(self):
        v = {k: _num(var.get(), k) for k, var in self.p_vars.items()}
        return Placement(parse_id_list(self.p_id.get())[0], (v["x"], v["y"], v["z"]),
                         (v["roll"], v["pitch"], v["yaw"]))

    def _apply_placement(self):
        self._edit(lambda c: with_placement(c, self.p_set.get(), self._placement()))

    def _selected_placement(self):
        sel = self.set_tree.selection()
        if not sel:
            return None
        vals = self.set_tree.item(sel[0], "values")
        return vals[0], int(vals[1])

    def _remove_placement(self):
        sel = self._selected_placement()
        if sel:
            self._edit(lambda c: without_placement(c, *sel))

    def _remove_set(self):
        name = self.p_set.get().strip()
        if name:
            self._edit(lambda c: without_set(c, name))

    def _grid_set(self):
        def make(c):
            ids = parse_id_list(self.q_ids.get())
            cols = int(_num(self.q_cols.get(), "列"))
            return with_set(c, self.p_set.get(), grid_placements(
                ids, columns=cols, spacing_mm=_num(self.q_space.get(), "間隔")))
        self._edit(make)

    def _placement_selected(self, _event=None):
        sel = self.set_tree.selection()
        if not sel:
            return
        vals = self.set_tree.item(sel[0], "values")
        self.p_set.set(vals[0])
        self.p_id.set(vals[1])
        for k, v in zip(("x", "y", "z", "roll", "pitch", "yaw"), vals[2:]):
            self.p_vars[k].set(v)

    def _clear_config(self):
        if messagebox.askyesno("確認", "マーカー設定をすべて消去しますか（保存済みのファイルは消えません）"):
            self._set_config(LayoutConfig())

    def _load_config(self, path):
        try:
            self._set_config(load_config(path))
            self.config_path = path
            self.message.set(f"設定を読み込みました: {path.name}")
        except (OSError, ValueError) as exc:
            messagebox.showerror("読込エラー", str(exc))

    def _load_config_dialog(self):
        path = filedialog.askopenfilename(filetypes=[("配置設定", "*.json")])
        if path:
            self._load_config(Path(path))

    def _save_config_dialog(self):
        path = filedialog.asksaveasfilename(defaultextension=".json", filetypes=[("配置設定", "*.json")])
        if path:
            try:
                save_config(path, self.session.config)
                self.message.set(f"設定を保存しました: {Path(path).name}")
            except (OSError, ValueError) as exc:
                messagebox.showerror("保存エラー", str(exc))

    def _refresh_config_views(self):
        c = self.session.config
        self.default_size.set("" if c.default_size_mm is None else f"{c.default_size_mm:g}")
        self.size_tree.delete(*self.size_tree.get_children())
        for i, mm in c.sizes:
            self.size_tree.insert("", "end", values=(i, f"{mm:g}"))
        self.set_tree.delete(*self.set_tree.get_children())
        for s in c.sets:
            for p in s.placements:
                self.set_tree.insert("", "end", values=(s.name, p.marker_id,
                    *(f"{v:g}" for v in p.center_mm), *(f"{v:g}" for v in p.rpy_deg)))

    # ------------------------------------------------------- calibration
    def _load_calibration(self):
        try:
            rms = _num(self.max_rms.get(), "許容RMS")
            npz = Path(self.npz_var.get())
            rec = Path(self.record_var.get()) if self.record_var.get().strip() else None
            cal, record = load_calibration(npz, rec, max_rms_px=rms)
        except (OSError, ValueError, KeyError) as exc:
            messagebox.showerror("校正を読めません", str(exc))
            return
        files = {"npz": npz.name, "record": rec.name if rec else None}
        self.session.set_calibration(cal, record, files)
        self._show_calibration()

    def _show_calibration(self):
        cal, record = self.session.calibration, self.session.record
        if cal is None:
            self.calib_info.set("校正：未読込（画素診断のみ）")
            return
        from .layout_gate import calibration_kind
        i = cal.intrinsics
        cap = (record or {}).get("capture") or {}
        self.calib_info.set(
            f"校正：{calibration_kind(record)}（参考値）\n"
            f"解像度 {i.resolution[0]}×{i.resolution[1]}  RMS {cal.rms_px:.3f}px  fx {i.fx:.1f}\n"
            f"校正時の焦点要求値 {cap.get('focus_requested', '記録なし')}  取得方式 {cap.get('backend', '記録なし')}\n"
            f"ファイル {self.session.calibration_files}")

    def _clear_calibration(self):
        self.session.set_calibration(None)
        self._show_calibration()

    def _apply_pose_settings(self):
        try:
            self.session.set_pose_settings(PoseSettings(**{k: _num(v.get(), k) for k, v in self.ps_vars.items()}))
            self.session.set_refinement(self.refine_var.get())
        except ValueError as exc:
            messagebox.showerror("設定エラー", str(exc))

    # ---------------------------------------------------------- selection
    def _labels(self, result):
        return {e["key"]: f"{'セット' if e['kind'] == 'set' else 'マーカー'} {e['label']}"
                for e in result["entities"].values()} if result else {}

    def _apply_selection(self):
        labels = self._labels(self.last[1] if self.last else None)
        rev = {v: k for k, v in labels.items()}
        self.session.select(rev.get(self.base_var.get(), self.session.base),
                            rev.get(self.target_var.get(), self.session.target))

    def _swap(self):
        self.session.select(self.session.target, self.session.base)

    def _clear_selection(self):
        self.session.select(None, None)

    def _click(self, event, role, whole_set=False):
        key = hit_test(self.regions, event.x, event.y)
        if key is None or self.last is None:
            return
        if whole_set:
            ent = self.last[1]["entities"].get(key)
            if not ent or not ent.get("set"):
                self.message.set("このマーカーはセットに入っていません")
                return
            key = f"set:{ent['set']}"
        base, target = self.session.base, self.session.target
        if role == "base":
            base = key
            target = None if target == key else target
        else:
            target = None if key == base else key
        self.session.select(base, target)

    # ---------------------------------------------------------------- loop
    def tick(self):
        try:
            if self.worker is not None:
                item = self.worker.take()
                if item is not None:
                    self.last = item
                    self._render()
                self._update_status()
        finally:
            self.root.after(30, self.tick)

    def _update_status(self):
        w = self.worker
        if w.error:
            self.status1.set(f"{w.status}：{w.error}")
        if self.last is None:
            if not w.error:
                self.status1.set(f"{w.description} {w.status}")
            return
        r = self.last[1]
        meta = r["meta"]
        res = meta.get("actual_resolution")
        fps = r.get("observed_loop_fps")
        if not w.error:
            self.status1.set(
                f"{w.description}  {w.status}  実際の解像度 {res[0]}×{res[1]}  "
                f"処理FPS {_fmt(fps)}  検出 {r['detection_ms']:.1f} ms  処理 {r['processing_ms']:.1f} ms"
                f"  検出数 {len(r['detections'])}")
        fr = r.get("focus_request_result") or {}
        req = "—" if not fr else ("自動" if fr.get("auto_requested") else _fmt(fr.get("focus_requested"), digits=0))
        ok = "—" if not fr else ("成功" if (fr.get("focus_set_ok") or (fr.get("auto_requested") and fr.get("auto_set_ok"))) else "失敗")
        self.status2.set(
            f"焦点 要求値 {req}（設定 {ok}）｜読取値 AF {_fmt(meta.get('autofocus_raw'), digits=0)}"
            f" 焦点 {_fmt(meta.get('focus_raw'), digits=0)} ズーム {_fmt(meta.get('zoom_raw'), digits=0)}"
            "（読取値。0は読めていない可能性）")
        self.focus_info.set(self.status2.get().replace("｜", "\n"))
        self.camera_info.set(
            f"要求解像度 {meta.get('requested_resolution') or '—'}  実際 {res}\n"
            f"ドライバ報告FPS {_fmt(meta.get('reported_fps'))}  映像形式 {meta.get('fourcc') or '未確認'}"
            f"  取得方式 {meta.get('backend') or '—'}")
        g = r["gate"]
        self.gate_var.set(g["status"] + ("：" + " / ".join(g["reasons"][:2]) if g["reasons"] else ""))
        self.gate_detail.set("【現在の判定】" + g["status"] + "\n" + "\n".join(
            ["理由：" + s for s in g["reasons"]] + ["注意：" + s for s in g["notes"]]))

    def _render(self):
        from PIL import ImageTk
        frame, result = self.last
        cw, ch = max(64, self.canvas.winfo_width()), max(64, self.canvas.winfo_height())
        flags = {k: v.get() for k, v in self.flags.items()}
        cal = result["used"]["calibration"] if result["gate"]["allowed"] else None
        image, self.view_scale, self.regions = render_view(frame, result, (cw, ch), self.font,
                                                           calibration=cal, flags=flags)
        self._photo = ImageTk.PhotoImage(image)
        self.canvas.delete("all")
        self.canvas.create_image(0, 0, anchor="nw", image=self._photo)
        if flags["topdown"]:
            self._top = ImageTk.PhotoImage(render_topdown(result, TOPDOWN_SIZE, self.font))
            self.topdown_label.configure(image=self._top)
        else:
            self.topdown_label.configure(image="")
        labels = self._labels(result)
        values = sorted(labels.values())
        for box in (self.base_box, self.target_box):
            if tuple(box["values"]) != tuple(values):
                box["values"] = values
        self.base_var.set(labels.get(result["base"], result["base"] or ""))
        self.target_var.set(labels.get(result["target"], result["target"] or ""))
        self.measure_text.set(measurement_text(result))
        self._fill_list(result)

    def _fill_list(self, result):
        stab = (result.get("stability") or {}).get("entities", {})
        t = self.list_tree
        t.delete(*t.get_children())
        for row in result["detections"]:
            key = f"marker:{row['id']}"
            e = result["entities"].get(key, {})
            s = stab.get(key) or {}
            view = e.get("view") or {}
            t.insert("", "end", values=(
                row["index"], row["id"], f"{row['occurrence']}/{row['count']}" if row["duplicate"] else "",
                row["set"] or "", row["teacher_group"],
                "" if row["size_mm"] is None else f"{row['size_mm']:g}",
                f"{row['mean_edge_px']:.1f}", "" if row["px_per_mm"] is None else f"{row['px_per_mm']:.2f}",
                "" if "rate" not in s else f"{100 * s['rate']:.0f}%",
                "" if "center_jitter_px" not in s else f"{s['center_jitter_px']:.2f}",
                e.get("status", ""),
                "" if not view else f"{view['camera_distance_mm']:.0f}",
                _deg(view.get("view_angle_rad")) if view else "",
                "" if "position_std_mm" not in s else f"{s['position_std_mm']:.2f}"))
        for key, e in sorted(result["entities"].items()):
            if e["kind"] != "set":
                continue
            s = stab.get(key) or {}
            view = e.get("view") or {}
            t.insert("", "end", values=(
                "セット", e["label"], "", e["label"], "", "", "", "",
                "" if "rate" not in s else f"{100 * s['rate']:.0f}%",
                "" if "center_jitter_px" not in s else f"{s['center_jitter_px']:.2f}",
                e.get("status", ""), "" if not view else f"{view['camera_distance_mm']:.0f}",
                _deg(view.get("view_angle_rad")) if view else "",
                "" if "position_std_mm" not in s else f"{s['position_std_mm']:.2f}"))

    def _apply_window(self):
        try:
            self.session.set_window(int(self.window_var.get()))
        except ValueError as exc:
            messagebox.showerror("設定エラー", str(exc))

    # ---------------------------------------------------------------- save
    def save(self):
        if self.last is None:
            self.message.set("保存できる画像がありません")
            return
        frame, result = self.last
        try:
            flags = {k: v.get() for k, v in self.flags.items()}
            cal = result["used"]["calibration"] if result["gate"]["allowed"] else None
            preview, _, _ = render_view(frame, result, (1920, 1080), self.font,
                                        calibration=cal, flags=flags)
            if flags["topdown"]:
                top = render_topdown(result, TOPDOWN_SIZE, self.font)
                preview.paste(top, (preview.width - top.width, preview.height - top.height))
            report = self.session.report(result)
            report["display_flags"] = flags
            folder = Path(self.output_var.get()) / str(time.time_ns())
            save_snapshot(folder, frame, preview, report)
            self.message.set(f"保存しました: {folder.name}")
        except Exception as exc:  # report and keep running; partial folders are removed
            self.message.set(f"保存失敗（何も保存していません）: {type(exc).__name__}: {exc}")


def main(argv=None):
    p = argparse.ArgumentParser(description="ArUco配置検討ツール（診断専用・AGV/アーム操作なし）")
    p.add_argument("--font", type=Path, default=Path("C:/Windows/Fonts/meiryo.ttc"),
                   help="画像に日本語を書くフォント")
    p.add_argument("--output", type=Path, default=Path("my_test_images/layout_tool"))
    p.add_argument("--config", type=Path, help="起動時に読み込む配置設定JSON")
    p.add_argument("--live-approved", action="store_true",
                   help="USBカメラの起動が別途承認されている場合のみ指定")
    args = p.parse_args(argv)
    if not args.font.is_file():
        p.error(f"フォントがありません: {args.font}")
    root = tk.Tk()
    try:
        root.state("zoomed")
    except tk.TclError:
        pass
    LayoutApp(root, font_path=args.font, output=args.output, live_approved=args.live_approved,
              config_path=args.config)
    root.mainloop()


if __name__ == "__main__":
    main()
