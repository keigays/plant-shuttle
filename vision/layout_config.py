"""Marker settings for the ArUco layout tool (no device access).

A layout config holds the printed size of each marker ID (outer black square,
mm) and any number of user-defined sets. A set gives each member marker a
placement in the set's own frame: centre (x, y, z) in mm and orientation
(roll, pitch, yaw) in degrees, applied as R = Rz(yaw) Ry(pitch) Rx(roll).
The marker's own frame follows OpenCV: +X right, +Y up on the printed face,
+Z out of the face. Corners are TL, TR, BR, BL as ArUco reports them.

Values are the operator's declarations (not measured here). Sets are free
groupings for layout studies and are independent of the teacher's ID
allocation, which is shown separately.
"""
from dataclasses import dataclass
import json
import math
import os
from pathlib import Path
import numpy as np

FORMAT = "plant-shuttle.aruco-layout-config"
VERSION = 1
MAX_ID = 249          # DICT_4X4_250
MAX_SIZE_MM = 2000.
MAX_COORD_MM = 100000.


def _finite(value, name):
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError(f"{name} は有限の数値が必要です")
    return float(value)


def _size(value, name):
    v = _finite(value, name)
    if not 0 < v <= MAX_SIZE_MM:
        raise ValueError(f"{name} は 0 より大きく {MAX_SIZE_MM:g}mm 以下にしてください")
    return v


def _marker_id(value):
    if type(value) is str:
        if not value.isdecimal() or str(int(value)) != value:
            raise ValueError(f"ID {value!r} は整数で指定してください")
        value = int(value)
    if type(value) is not int or not 0 <= value <= MAX_ID:
        raise ValueError(f"ID {value!r} は 0〜{MAX_ID} の整数にしてください")
    return value


def rotation_rpy(roll_deg, pitch_deg, yaw_deg):
    """R = Rz(yaw) Ry(pitch) Rx(roll), angles in degrees."""
    r, p, y = (math.radians(v) for v in (roll_deg, pitch_deg, yaw_deg))
    cr, sr, cp, sp, cy, sy = math.cos(r), math.sin(r), math.cos(p), math.sin(p), math.cos(y), math.sin(y)
    rx = np.array([[1, 0, 0], [0, cr, -sr], [0, sr, cr]])
    ry = np.array([[cp, 0, sp], [0, 1, 0], [-sp, 0, cp]])
    rz = np.array([[cy, -sy, 0], [sy, cy, 0], [0, 0, 1]])
    return rz @ ry @ rx


def marker_corners_local(size_mm):
    """TL, TR, BR, BL in the marker frame (OpenCV IPPE_SQUARE order)."""
    h = size_mm / 2.
    return np.array([[-h, h, 0.], [h, h, 0.], [h, -h, 0.], [-h, -h, 0.]])


@dataclass(frozen=True)
class Placement:
    marker_id: int
    center_mm: tuple
    rpy_deg: tuple

    def __post_init__(self):
        object.__setattr__(self, "marker_id", _marker_id(self.marker_id))
        for name in ("center_mm", "rpy_deg"):
            v = getattr(self, name)
            if type(v) not in (tuple, list) or len(v) != 3:
                raise ValueError(f"{name} は3つの数値が必要です")
            vals = tuple(_finite(x, name) for x in v)
            if name == "center_mm" and any(abs(x) > MAX_COORD_MM for x in vals):
                raise ValueError("位置が大きすぎます")
            object.__setattr__(self, name, vals)

    def transform(self):
        """4x4 T_set_marker."""
        m = np.eye(4)
        m[:3, :3] = rotation_rpy(*self.rpy_deg)
        m[:3, 3] = self.center_mm
        return m

    def corners_in_set(self, size_mm):
        t = self.transform()
        return (t[:3, :3] @ marker_corners_local(size_mm).T).T + t[:3, 3]


@dataclass(frozen=True)
class MarkerSet:
    name: str
    placements: tuple

    def __post_init__(self):
        if type(self.name) is not str or not self.name.strip() or len(self.name) > 40:
            raise ValueError("セット名は1〜40文字で指定してください")
        object.__setattr__(self, "name", self.name.strip())
        items = tuple(self.placements)
        if not items or any(type(p) is not Placement for p in items):
            raise ValueError(f"セット {self.name} にマーカーがありません")
        ids = [p.marker_id for p in items]
        if len(set(ids)) != len(ids):
            raise ValueError(f"セット {self.name} に同じIDが2回あります")
        object.__setattr__(self, "placements", tuple(sorted(items, key=lambda p: p.marker_id)))

    @property
    def ids(self):
        return tuple(p.marker_id for p in self.placements)

    def placement(self, marker_id):
        for p in self.placements:
            if p.marker_id == marker_id:
                return p
        return None


@dataclass(frozen=True)
class LayoutConfig:
    default_size_mm: object = None   # float or None
    sizes: tuple = ()                # ((id, mm), ...) sorted
    sets: tuple = ()                 # (MarkerSet, ...) sorted by name

    def __post_init__(self):
        if self.default_size_mm is not None:
            object.__setattr__(self, "default_size_mm", _size(self.default_size_mm, "既定サイズ"))
        sizes = {}
        for i, mm in dict(self.sizes).items():
            sizes[_marker_id(i)] = _size(mm, f"ID {i} のサイズ")
        object.__setattr__(self, "sizes", tuple(sorted(sizes.items())))
        sets = tuple(self.sets)
        if any(type(s) is not MarkerSet for s in sets):
            raise ValueError("invalid set")
        names = [s.name for s in sets]
        if len(set(names)) != len(names):
            raise ValueError("セット名が重複しています")
        owner = {}
        for s in sets:
            for i in s.ids:
                if i in owner:
                    raise ValueError(f"ID {i} が複数のセット（{owner[i]}・{s.name}）に入っています")
                owner[i] = s.name
                if self._size_of(sizes, i) is None:
                    raise ValueError(f"セット {s.name} の ID {i} にサイズがありません")
        object.__setattr__(self, "sets", tuple(sorted(sets, key=lambda s: s.name)))

    def _size_of(self, sizes, marker_id):
        return sizes.get(marker_id, self.default_size_mm)

    def size_of(self, marker_id):
        """Printed outer size in mm, or None when not declared."""
        return dict(self.sizes).get(marker_id, self.default_size_mm)

    def size_source(self, marker_id):
        if marker_id in dict(self.sizes):
            return "ID別"
        return "既定" if self.default_size_mm is not None else None

    def set_of(self, marker_id):
        for s in self.sets:
            if marker_id in s.ids:
                return s
        return None

    def get_set(self, name):
        for s in self.sets:
            if s.name == name:
                return s
        return None

    # ---- serialisation -------------------------------------------------
    def to_dict(self):
        return {"format": FORMAT, "version": VERSION,
                "units": {"length": "mm", "angle": "deg"},
                "rotation_order": "R = Rz(yaw) Ry(pitch) Rx(roll)",
                "default_size_mm": self.default_size_mm,
                "sizes_mm": {str(i): mm for i, mm in self.sizes},
                "sets": [{"name": s.name,
                          "markers": [{"id": p.marker_id, "center_mm": list(p.center_mm),
                                       "rpy_deg": list(p.rpy_deg)} for p in s.placements]}
                         for s in self.sets]}

    @classmethod
    def from_dict(cls, data):
        if type(data) is not dict:
            raise ValueError("設定ファイルの形式が違います")
        if data.get("format") != FORMAT or data.get("version") != VERSION:
            raise ValueError("このツールの設定ファイルではありません（format/version 不一致）")
        sizes = data.get("sizes_mm") or {}
        if type(sizes) is not dict:
            raise ValueError("sizes_mm は辞書が必要です")
        raw_sets = data.get("sets") or []
        if type(raw_sets) is not list:
            raise ValueError("sets はリストが必要です")
        sets = []
        for s in raw_sets:
            if type(s) is not dict or type(s.get("markers")) is not list:
                raise ValueError("セットの形式が違います")
            sets.append(MarkerSet(s.get("name"), tuple(
                Placement(m.get("id"), m.get("center_mm"), m.get("rpy_deg", [0, 0, 0]))
                if type(m) is dict else _bad() for m in s["markers"])))
        return cls(data.get("default_size_mm"), tuple(sizes.items()), tuple(sets))

    def to_json(self):
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=2, allow_nan=False)


def _bad():
    raise ValueError("マーカー配置の形式が違います")


def load_config(path):
    return LayoutConfig.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))


def save_config(path, config):
    """Write via a temporary file so a failure never leaves a half-written config."""
    path = Path(path)
    text = config.to_json()
    temp = path.with_name(path.name + ".tmp")
    with open(temp, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(temp, path)
    return path


def parse_id_list(text):
    """'0-3, 8, 12' -> [0, 1, 2, 3, 8, 12] (sorted, unique)."""
    ids = set()
    for part in str(text).replace("、", ",").split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            a, _, b = part.partition("-")
            lo, hi = _marker_id(a.strip()), _marker_id(b.strip())
            if lo > hi:
                raise ValueError(f"範囲 {part} の順序が逆です")
            ids.update(range(lo, hi + 1))
        else:
            ids.add(_marker_id(part))
    if not ids:
        raise ValueError("IDを1つ以上指定してください")
    return sorted(ids)


# ---- editing helpers used by the GUI (each returns a new validated config) ----
def with_default_size(config, size_mm):
    return LayoutConfig(size_mm, config.sizes, config.sets)


def with_sizes(config, ids, size_mm):
    sizes = dict(config.sizes)
    for i in ids:
        sizes[_marker_id(i)] = size_mm
    return LayoutConfig(config.default_size_mm, tuple(sizes.items()), config.sets)


def without_sizes(config, ids):
    sizes = dict(config.sizes)
    for i in ids:
        sizes.pop(_marker_id(i), None)
    return LayoutConfig(config.default_size_mm, tuple(sizes.items()), config.sets)


def with_placement(config, set_name, placement):
    """Add or replace one marker's placement; creates the set when it is new.

    The ID is first removed from any other set, so moving a marker between
    sets is a single step.
    """
    if type(placement) is not Placement:
        raise ValueError("invalid placement")
    sets = []
    found = False
    for s in config.sets:
        items = [p for p in s.placements if p.marker_id != placement.marker_id]
        if s.name == str(set_name).strip():
            items.append(placement)
            found = True
        if items:
            sets.append(MarkerSet(s.name, tuple(items)))
    if not found:
        sets.append(MarkerSet(set_name, (placement,)))
    return LayoutConfig(config.default_size_mm, config.sizes, tuple(sets))


def without_placement(config, set_name, marker_id):
    sets = []
    for s in config.sets:
        items = [p for p in s.placements
                 if not (s.name == set_name and p.marker_id == _marker_id(marker_id))]
        if items:
            sets.append(MarkerSet(s.name, tuple(items)))
    return LayoutConfig(config.default_size_mm, config.sizes, tuple(sets))


def without_set(config, set_name):
    return LayoutConfig(config.default_size_mm, config.sizes,
                        tuple(s for s in config.sets if s.name != set_name))


def grid_placements(ids, *, columns, spacing_mm):
    """Flat placements on a grid (x right, y back), first ID at the origin.

    A starting point for a set; replace with measured positions afterwards.
    """
    if type(columns) is not int or columns < 1:
        raise ValueError("列数は1以上です")
    spacing = _size(spacing_mm, "間隔")
    return tuple(Placement(i, ((n % columns) * spacing, (n // columns) * spacing, 0.), (0., 0., 0.))
                 for n, i in enumerate(ids))


def with_set(config, set_name, placements):
    """Replace a whole set (IDs leave any other set they were in)."""
    ids = {p.marker_id for p in placements}
    sets = []
    for s in config.sets:
        if s.name == str(set_name).strip():
            continue
        items = [p for p in s.placements if p.marker_id not in ids]
        if items:
            sets.append(MarkerSet(s.name, tuple(items)))
    sets.append(MarkerSet(set_name, tuple(placements)))
    return LayoutConfig(config.default_size_mm, config.sizes, tuple(sets))
