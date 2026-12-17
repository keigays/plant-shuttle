"""Printable ChArUco board page (A4) from the same definition the calibration uses.

No camera access. Writes one new PNG with DPI metadata; an existing file is never
overwritten. Print at 100 % (no "fit to page") and measure the 100 mm bar and
the squares/markers afterwards: the measured values, not these nominal ones,
go to --square-mm / --marker-mm.
"""
import argparse
from pathlib import Path
import numpy as np
from .aruco_calibration_record import CHARUCO_DEFAULT_DICTIONARY, Charuco

PAPERS_MM = {"A4": (210., 297.)}
MM_PER_INCH = 25.4


def page_image(board, *, paper="A4", dpi=600):
    """(uint8 grayscale page, layout dict). Board centred; 100 mm bar below it."""
    import cv2
    if paper not in PAPERS_MM:
        raise ValueError(f"unsupported paper: {paper}")
    if type(dpi) is not int or not 150 <= dpi <= 1200:
        raise ValueError("dpi must be an integer in 150..1200")
    pw_mm, ph_mm = PAPERS_MM[paper]
    bw_mm = board.squares[0] * board.square_mm
    bh_mm = board.squares[1] * board.square_mm
    margin_mm = 10.  # space for the scale bar and caption below the board
    if bw_mm > pw_mm - 10 or bh_mm > ph_mm - 2 * margin_mm - 10:
        raise ValueError(f"board {bw_mm:g}x{bh_mm:g} mm does not fit on {paper} with margins")
    px = dpi / MM_PER_INCH
    page = np.full((round(ph_mm * px), round(pw_mm * px)), 255, np.uint8)
    bw, bh = round(bw_mm * px), round(bh_mm * px)
    x0 = (page.shape[1] - bw) // 2
    y0 = round((ph_mm - bh_mm) / 2 * px) - round(margin_mm / 2 * px)
    page[y0:y0 + bh, x0:x0 + bw] = board.board.generateImage((bw, bh), marginSize=0, borderBits=1)
    bar_y = y0 + bh + round(6 * px)
    bar_len = round(100 * px)
    cv2.rectangle(page, (x0, bar_y), (x0 + bar_len, bar_y + round(1.5 * px)), 0, -1)
    for mm in range(0, 101, 10):
        x = x0 + round(mm * px)
        cv2.line(page, (x, bar_y - round(2 * px)), (x, bar_y), 0, max(1, round(0.3 * px)))
    text = (f"ChArUco {board.squares[0]}x{board.squares[1]}  square {board.square_mm:g} mm  "
            f"marker {board.marker_mm:g} mm  {board.dictionary}  bar = 100 mm  print at 100%")
    scale = 0.9 * dpi / 600
    cv2.putText(page, text, (x0, bar_y + round(7 * px)), cv2.FONT_HERSHEY_SIMPLEX, scale, 0,
                max(1, round(2 * dpi / 600)), cv2.LINE_AA)
    layout = {"paper": paper, "dpi": dpi, "page_px": [page.shape[1], page.shape[0]],
              "board_mm": [bw_mm, bh_mm], "board_px": [bw, bh],
              "board_origin_px": [x0, y0], "scale_bar_mm": 100.,
              "board": board.describe()}
    return page, layout


def main():
    p = argparse.ArgumentParser(description="ChArUco印刷用画像の作成（カメラ不要）")
    p.add_argument("--squares", type=int, nargs=2, default=[7, 10], metavar=("X", "Y"))
    p.add_argument("--square-mm", type=float, default=25.)
    p.add_argument("--marker-mm", type=float, default=18.)
    p.add_argument("--dictionary", default=CHARUCO_DEFAULT_DICTIONARY)
    p.add_argument("--paper", default="A4", choices=sorted(PAPERS_MM))
    p.add_argument("--dpi", type=int, default=600)
    p.add_argument("--output", type=Path, required=True, help="新規PNG（既存は上書きしない）")
    a = p.parse_args()
    if a.output.suffix.lower() != ".png":
        p.error("output must be .png")
    try:
        board = Charuco(a.squares, a.square_mm, a.marker_mm, a.dictionary)
        page, layout = page_image(board, paper=a.paper, dpi=a.dpi)
    except ValueError as exc:
        p.error(str(exc))
    from PIL import Image
    with open(a.output, "xb") as f:
        Image.fromarray(page).save(f, format="PNG", dpi=(a.dpi, a.dpi))
    print(f"{a.output.name}: {layout['page_px'][0]}x{layout['page_px'][1]} px, {a.dpi} dpi, "
          f"board {layout['board_mm'][0]:g}x{layout['board_mm'][1]:g} mm")


if __name__ == "__main__":
    main()
