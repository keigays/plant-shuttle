"""Printable ArUco size-test sheet (A4, vector PDF); no camera or actuator access.

Marker cells come from cv2.aruco.generateImageMarker (OpenCV's own generator)
and are written as exact-size vector rectangles. The PDF writer has no
third-party dependency beyond OpenCV/numpy, so the project environment is
not changed. Text uses the PDF standard Helvetica font (ASCII only).
"""
from dataclasses import dataclass
import re
import cv2
import numpy as np

SHEET_REVISION = "size-test-2026-12-15"
DICTIONARY_NAME = "DICT_4X4_50"
DICTIONARY_CODE = cv2.aruco.DICT_4X4_50
PAGE_W_MM, PAGE_H_MM = 210.0, 297.0          # A4 portrait
WHITE_MARGIN_MM = 10.0
SIZE_TEST_MARKERS = ((45, 20.0), (46, 30.0), (47, 40.0), (48, 50.0), (49, 60.0))
PT_PER_MM = 72.0 / 25.4


@dataclass(frozen=True)
class PlacedMarker:
    marker_id: int
    size_mm: float          # black square side (outer edge of the black border)
    x_mm: float             # top-left of the black square, page coordinates (y down)
    y_mm: float

    @property
    def cut_box(self):
        m = WHITE_MARGIN_MM
        return (self.x_mm - m, self.y_mm - m, self.size_mm + 2 * m, self.size_mm + 2 * m)


def marker_cells(marker_id, dictionary_code=DICTIONARY_CODE):
    """Return the 6x6 cell matrix (True = black) from OpenCV's official generator."""
    dictionary = cv2.aruco.getPredefinedDictionary(dictionary_code)
    if type(marker_id) is not int or not 0 <= marker_id < len(dictionary.bytesList):
        raise ValueError("marker id outside dictionary")
    n = dictionary.markerSize + 2
    img = cv2.aruco.generateImageMarker(dictionary, marker_id, n, borderBits=1)
    if img.shape != (n, n) or not set(np.unique(img)).issubset({0, 255}):
        raise RuntimeError("unexpected marker image from OpenCV")
    return img == 0


def size_test_layout():
    """Fixed layout: row 1 = 20/30/40 mm, row 2 = 50/60 mm. Positions in mm."""
    m = WHITE_MARGIN_MM
    rows = (((45, 20.0), (46, 30.0), (47, 40.0)), ((48, 50.0), (49, 60.0)))
    tops = (50.0, 135.0)          # top of cut box for each row
    gap = 16.0
    placed = []
    for row, top in zip(rows, tops):
        x = 15.0
        for marker_id, size in row:
            placed.append(PlacedMarker(marker_id, size, x + m, top + m))
            x += size + 2 * m + gap
    _check_layout(placed)
    return tuple(placed)


def _check_layout(placed):
    ids = [p.marker_id for p in placed]
    if sorted(ids) != [i for i, _ in SIZE_TEST_MARKERS] or len(set(ids)) != len(ids):
        raise ValueError("marker ids must match the size-test specification")
    if {(p.marker_id, p.size_mm) for p in placed} != set(SIZE_TEST_MARKERS):
        raise ValueError("marker sizes must match the size-test specification")
    boxes = [p.cut_box for p in placed]
    for x, y, w, h in boxes:
        if x < 8 or y < 8 or x + w > PAGE_W_MM - 8 or y + h > PAGE_H_MM - 8:
            raise ValueError("cut box too close to the page edge")
    for i, a in enumerate(boxes):
        for b in boxes[i + 1:]:
            if a[0] < b[0] + b[2] + 10 and b[0] < a[0] + a[2] + 10 and a[1] < b[1] + b[3] + 10 and b[1] < a[1] + a[3] + 10:
                raise ValueError("cut boxes need at least 10 mm spacing for labels")


# ---------------------------------------------------------------- PDF output
class _Canvas:
    def __init__(self):
        self.ops = []

    @staticmethod
    def _n(v):
        s = f"{v:.4f}".rstrip("0").rstrip(".")
        return "0" if s in ("-0", "") else s

    def _pt(self, x_mm, y_mm):
        return x_mm * PT_PER_MM, (PAGE_H_MM - y_mm) * PT_PER_MM

    def rects_fill(self, rects, gray=0.0):
        """Fill rectangles (mm, y down) as one path so adjacent cells have no seams."""
        n = self._n
        self.ops.append(f"{n(gray)} g")
        for x, y, w, h in rects:
            px, py = self._pt(x, y + h)
            self.ops.append(f"{n(px)} {n(py)} {n(w * PT_PER_MM)} {n(h * PT_PER_MM)} re")
        self.ops.append("f")

    def line(self, x1, y1, x2, y2, width_mm=0.2, gray=0.0, dash_mm=None):
        n = self._n
        a, b = self._pt(x1, y1), self._pt(x2, y2)
        dash = f"[{n(dash_mm[0] * PT_PER_MM)} {n(dash_mm[1] * PT_PER_MM)}] 0 d" if dash_mm else "[] 0 d"
        self.ops.append(f"q {n(gray)} G {n(width_mm * PT_PER_MM)} w {dash} "
                        f"{n(a[0])} {n(a[1])} m {n(b[0])} {n(b[1])} l S Q")

    def text(self, x_mm, y_mm, s, size_pt=8.0, center=False):
        if not all(32 <= ord(c) < 127 for c in s):
            raise ValueError("ASCII text only (standard PDF font)")
        if center:
            x_mm -= 0.5 * _helvetica_width(s, size_pt) / PT_PER_MM
        n = self._n
        px, py = self._pt(x_mm, y_mm)
        esc = s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        self.ops.append(f"BT /F1 {n(size_pt)} Tf 0 g {n(px)} {n(py)} Td ({esc}) Tj ET")

    def polygon_fill(self, pts_mm, gray=0.0):
        n = self._n
        p = [self._pt(x, y) for x, y in pts_mm]
        path = f"{n(p[0][0])} {n(p[0][1])} m " + " ".join(f"{n(x)} {n(y)} l" for x, y in p[1:])
        self.ops.append(f"q {n(gray)} g {path} h f Q")


def _helvetica_width(s, size_pt):
    # Approximate average Helvetica advance (0.55 em); used only for centring labels.
    return len(s) * 0.55 * size_pt


def _draw_marker(c, p):
    cells = marker_cells(p.marker_id)
    k = cells.shape[0]
    cell = p.size_mm / k
    rects = []
    for r in range(k):                         # merge horizontal runs of black cells
        col = 0
        while col < k:
            if cells[r, col]:
                start = col
                while col < k and cells[r, col]:
                    col += 1
                rects.append((p.x_mm + start * cell, p.y_mm + r * cell, (col - start) * cell, cell))
            else:
                col += 1
    c.rects_fill(rects, 0.0)


def _draw_cut_box(c, p):
    x, y, w, h = p.cut_box
    for a, b in (((x, y), (x + w, y)), ((x + w, y), (x + w, y + h)),
                 ((x + w, y + h), (x, y + h)), ((x, y + h), (x, y))):
        c.line(*a, *b, width_mm=0.15, gray=0.45, dash_mm=(2.0, 1.5))
    # labels and the "up" arrow sit above the cut line, outside the white margin
    ax = x + w - 3.0               # "up" arrow at the right end of the top edge
    c.polygon_fill(((ax, y - 9.5), (ax - 2.2, y - 6.0), (ax + 2.2, y - 6.0)))
    c.rects_fill(((ax - 0.6, y - 6.0, 1.2, 4.5),))
    c.text(x, y - 5.5, f"ID {p.marker_id}  {p.size_mm:g} mm", 9)
    c.text(x, y - 1.8, f"{DICTIONARY_NAME}  UP = top edge", 5.5)


def _draw_ruler(c, x, y, length, vertical=False):
    """mm ruler. Horizontal: baseline at y, ticks upward. Vertical: baseline at x, ticks to the left."""
    def seg(a0, b0, a1, b1, w=0.15):
        if vertical:
            c.line(b0, a0, b1, a1, width_mm=w)
        else:
            c.line(a0, b0, a1, b1, width_mm=w)
    base0, base = (y, x) if vertical else (x, y)
    seg(base0, base, base0 + length, base, 0.25)
    for i in range(int(length) + 1):
        t = 5.0 if i % 10 == 0 else (3.5 if i % 5 == 0 else 2.0)
        seg(base0 + i, base, base0 + i, base - t)
        if i % 10 == 0:
            if vertical:
                c.text(base + 1.2, base0 + i + 1.0, str(i), 6)
            else:
                c.text(base0 + i, base - 6.5, str(i), 6, center=True)


def build_size_test_pdf(opencv_version=None):
    """Return the PDF bytes of the A4 size-test sheet (deterministic)."""
    placed = size_test_layout()
    c = _Canvas()
    c.text(15, 16, "ArUco marker size test sheet  (OpenCV " + DICTIONARY_NAME + ", IDs 45-49)", 12)
    c.text(15, 22, "Print on A4 at 100% / Actual size. Do NOT use 'Fit to page'. Matte (non-glossy) paper.", 8)
    c.text(15, 26.5, "Black square = marker side incl. black border. White margin 10 mm on each side. "
                     "Cut on the dashed line.", 8)
    c.text(15, 31, "Check scale: both rulers must measure exactly 100 mm. Measure each black square "
                   "and record it before testing.", 8)
    c.text(15, 35.5, "Labels and arrows are outside the white margin; the arrow points to the marker's "
                     "original top edge.", 8)
    for p in placed:
        _draw_marker(c, p)
        _draw_cut_box(c, p)
    # 100 mm scale bars: horizontal (bottom) and vertical (right side)
    c.text(15, 240, "Horizontal scale 100 mm:", 8)
    _draw_ruler(c, 15.0, 255.0, 100.0)
    c.text(150, 232, "Vertical scale 100 mm:", 7)
    c.text(150, 235.5, "ruler at the right edge", 7)
    _draw_ruler(c, 194.0, 125.0, 100.0, vertical=True)
    c.text(15, 268, "Measured (mm):  scale H ______  V ______   ID45 ______  ID46 ______  "
                    "ID47 ______  ID48 ______  ID49 ______", 8)
    c.text(15, 275, "Printer / paper / print setting: ______________________________________", 8)
    ver = opencv_version or cv2.__version__
    c.text(15, 285, f"Sheet {SHEET_REVISION} | generated with cv2.aruco.generateImageMarker | OpenCV {ver} "
                    "| for size comparison only, not production markers", 6)
    return _write_pdf("\n".join(c.ops).encode("ascii"))


def _write_pdf(content):
    w, h = PAGE_W_MM * PT_PER_MM, PAGE_H_MM * PT_PER_MM
    objs = [
        # PrintScaling None asks viewers to default to 100% (Actual size)
        b"<< /Type /Catalog /Pages 2 0 R /ViewerPreferences << /PrintScaling /None >> >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        (f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {w:.4f} {h:.4f}] /CropBox [0 0 {w:.4f} {h:.4f}] "
         f"/Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>").encode("ascii"),
        b"<< /Length " + str(len(content)).encode() + b" >>\nstream\n" + content + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
    ]
    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for i, body in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    for o in offsets:
        out += f"{o:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


# ------------------------------------------------- verification (no camera)
def page_size_mm(pdf):
    m = re.search(rb"/MediaBox \[0 0 ([\d.]+) ([\d.]+)\]", pdf)
    if not m:
        raise ValueError("MediaBox missing")
    return float(m.group(1)) / PT_PER_MM, float(m.group(2)) / PT_PER_MM


def rasterize_fills(pdf, px_per_mm=10.0):
    """Rasterize only the black/gray rectangle fills written in the PDF stream.

    Reads the actual PDF content (not the layout objects) so the file itself is
    verified. Text, strokes and arrows are ignored; they lie outside the margins.
    """
    m = re.search(rb"stream\n(.*?)\nendstream", pdf, re.S)
    if not m:
        raise ValueError("content stream missing")
    w_mm, h_mm = page_size_mm(pdf)
    img = np.full((int(round(h_mm * px_per_mm)), int(round(w_mm * px_per_mm))), 255, np.uint8)
    gray, rects = 0.0, []
    for line in m.group(1).decode("ascii").splitlines():
        t = line.split()
        if len(t) == 2 and t[1] == "g":
            gray = float(t[0])
        elif len(t) == 5 and t[4] == "re":
            rects.append(tuple(float(v) / PT_PER_MM for v in t[:4]))
        elif t == ["f"]:
            for x, y, w, h in rects:
                top = h_mm - (y + h)
                r0, r1 = int(round(top * px_per_mm)), int(round((top + h) * px_per_mm))
                c0, c1 = int(round(x * px_per_mm)), int(round((x + w) * px_per_mm))
                img[r0:r1, c0:c1] = int(round(gray * 255))
            rects = []
    return img


def detect_markers(gray_image):
    """Detect DICT_4X4_50 markers. Returns {id: corners(4x2)}; duplicate ids raise."""
    dictionary = cv2.aruco.getPredefinedDictionary(DICTIONARY_CODE)
    detector = cv2.aruco.ArucoDetector(dictionary, cv2.aruco.DetectorParameters())
    corners, ids, _ = detector.detectMarkers(gray_image)
    found = {}
    if ids is not None:
        for i, c in zip(ids.flatten().tolist(), corners):
            if i in found:
                raise ValueError(f"duplicate marker id {i}")
            found[int(i)] = c.reshape(4, 2).astype(float)
    return found


def sample_cells(gray_image, corners, n=6):
    """Read the n x n cell grid of a detected marker (True = black) via perspective warp."""
    side = n * 20
    dst = np.array([[0, 0], [side, 0], [side, side], [0, side]], np.float32)
    h = cv2.getPerspectiveTransform(corners.astype(np.float32), dst)
    warped = cv2.warpPerspective(gray_image, h, (side, side))
    cells = np.zeros((n, n), bool)
    for r in range(n):
        for col in range(n):
            patch = warped[r * 20 + 6:r * 20 + 14, col * 20 + 6:col * 20 + 14]
            cells[r, col] = patch.mean() < 128
    return cells


def verify_image(gray_image, px_per_mm, tolerance_mm=0.3):
    """Check ids, exact cell pattern, upright orientation, size and clean margins."""
    found = detect_markers(gray_image)
    expected = dict(SIZE_TEST_MARKERS)
    report = []
    if set(found) != set(expected):
        raise AssertionError(f"detected ids {sorted(found)} != expected {sorted(expected)}")
    layout = {p.marker_id: p for p in size_test_layout()}
    for marker_id, size in SIZE_TEST_MARKERS:
        c = found[marker_id]
        if not np.array_equal(sample_cells(gray_image, c), marker_cells(marker_id)):
            raise AssertionError(f"ID {marker_id}: cell pattern differs from OpenCV generator")
        if int(np.argmin(c.sum(axis=1))) != 0:
            raise AssertionError(f"ID {marker_id}: not upright (corner 0 must be top-left)")
        sides = [float(np.linalg.norm(c[(k + 1) % 4] - c[k])) / px_per_mm for k in range(4)]
        if max(abs(s - size) for s in sides) > tolerance_mm:
            raise AssertionError(f"ID {marker_id}: measured sides {sides} mm vs {size} mm")
        p = layout[marker_id]
        x, y, w, hh = p.cut_box
        inset = 0.6  # stay clear of the dashed cut line itself
        r0, r1 = int((y + inset) * px_per_mm), int((y + hh - inset) * px_per_mm)
        c0, c1 = int((x + inset) * px_per_mm), int((x + w - inset) * px_per_mm)
        box = gray_image[r0:r1, c0:c1].copy()
        mr0, mr1 = int((p.y_mm - 0.5) * px_per_mm) - r0, int((p.y_mm + size + 0.5) * px_per_mm) - r0
        mc0, mc1 = int((p.x_mm - 0.5) * px_per_mm) - c0, int((p.x_mm + size + 0.5) * px_per_mm) - c0
        box[mr0:mr1, mc0:mc1] = 255
        if box.min() < 200:
            raise AssertionError(f"ID {marker_id}: white margin is not clean")
        report.append((marker_id, size, tuple(round(s, 3) for s in sides)))
    return report
