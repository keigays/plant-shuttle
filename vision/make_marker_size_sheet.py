"""Write the A4 ArUco size-test PDF (IDs 45-49, 20-60 mm) and verify it offline.

Usage (project root):  python -m vision.make_marker_size_sheet --output markers/aruco_size_test_A4.pdf
No camera, arm, AGV, calibration data or model is accessed. Existing files are
never overwritten.
"""
import argparse
from pathlib import Path
import sys
from .marker_print import build_size_test_pdf, rasterize_fills, verify_image, page_size_mm


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--output", default="markers/aruco_size_test_A4.pdf")
    args = ap.parse_args(argv)
    out = Path(args.output)
    if out.exists():
        print(f"refused: {out} already exists (not overwritten)", file=sys.stderr)
        return 2
    pdf = build_size_test_pdf()
    w, h = page_size_mm(pdf)
    px_per_mm = 10.0
    report = verify_image(rasterize_fills(pdf, px_per_mm), px_per_mm)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "xb") as f:
        f.write(pdf)
    print(f"page {w:.2f} x {h:.2f} mm")
    for marker_id, size, sides in report:
        print(f"ID {marker_id}: {size:g} mm, measured sides {sides} mm, pattern OK")
    print(f"written {out} ({len(pdf)} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
