"""Offline tests for the ArUco size-test sheet. No camera, arm, AGV or files written."""
import unittest
import numpy as np
import cv2
from vision.marker_print import (SIZE_TEST_MARKERS, WHITE_MARGIN_MM, build_size_test_pdf, marker_cells,
                                 page_size_mm, rasterize_fills, size_test_layout, verify_image,
                                 detect_markers, DICTIONARY_CODE)


class MarkerPrintTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pdf = build_size_test_pdf(opencv_version="test")

    def test_a4_page(self):
        w, h = page_size_mm(self.pdf)
        self.assertAlmostEqual(w, 210.0, places=2)
        self.assertAlmostEqual(h, 297.0, places=2)
        self.assertIn(b"/PrintScaling /None", self.pdf)

    def test_specification(self):
        self.assertEqual(SIZE_TEST_MARKERS, ((45, 20.0), (46, 30.0), (47, 40.0), (48, 50.0), (49, 60.0)))
        self.assertEqual(WHITE_MARGIN_MM, 10.0)
        self.assertEqual(DICTIONARY_CODE, cv2.aruco.DICT_4X4_50)
        for p in size_test_layout():
            x, y, w, h = p.cut_box
            self.assertAlmostEqual(w, p.size_mm + 20.0)
            self.assertAlmostEqual(p.x_mm - x, 10.0)

    def test_cells_from_opencv_generator(self):
        d = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50)
        for marker_id, _ in SIZE_TEST_MARKERS:
            ref = cv2.aruco.generateImageMarker(d, marker_id, 600, borderBits=1)
            self.assertEqual(set(detect_markers(np.pad(ref, 100, constant_values=255))), {marker_id})
            cells = marker_cells(marker_id)
            self.assertTrue(cells[0].all() and cells[-1].all() and cells[:, 0].all() and cells[:, -1].all())

    def test_pdf_content_detected_ids_sizes_orientation(self):
        for px_per_mm in (10.0, 6.0):
            report = verify_image(rasterize_fills(self.pdf, px_per_mm), px_per_mm, tolerance_mm=0.35)
            self.assertEqual([r[0] for r in report], [45, 46, 47, 48, 49])

    def test_rotated_print_still_detected(self):
        img = rasterize_fills(self.pdf, 6.0)
        rot = cv2.rotate(img, cv2.ROTATE_90_CLOCKWISE)
        self.assertEqual(set(detect_markers(rot)), {45, 46, 47, 48, 49})
        with self.assertRaises(AssertionError):      # orientation check must notice the rotation
            verify_image(rot, 6.0)

    def test_tampered_pdf_rejected(self):
        bad = self.pdf.replace(b"0 g\n", b"0.5 g\n", 1)
        with self.assertRaises(AssertionError):
            verify_image(rasterize_fills(bad, 10.0), 10.0)

    def test_invalid_id(self):
        with self.assertRaises(ValueError):
            marker_cells(50)

    def test_deterministic(self):
        self.assertEqual(self.pdf, build_size_test_pdf(opencv_version="test"))


if __name__ == "__main__":
    unittest.main()
