import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
import numpy as np
import cv2
from vision.audit_dataset import audit

class DatasetAuditTests(unittest.TestCase):
    def test_counts_and_duplicate(self):
        with TemporaryDirectory() as d:
            root=Path(d)
            (root/"data.yaml").write_text("train: train/images\nval: val/images\nnc: 1\nnames: [pistil]\n",encoding="utf-8")
            ok,raw=cv2.imencode(".png",np.zeros((100,200,3),np.uint8))
            self.assertTrue(ok)
            for split in ("train","val"):
                (root/split/"images").mkdir(parents=True)
                (root/split/"labels").mkdir()
                (root/split/"images/a.png").write_bytes(raw.tobytes())
                (root/split/"labels/a.txt").write_text("0 0.5 0.5 0.1 0.2\n",encoding="utf-8")
            result=audit(root)
            self.assertEqual(result["splits"]["train"]["labels"],{0:1})
            self.assertEqual(result["splits"]["train"]["box_sizes"]["0"]["width_px"]["median"],20)
            self.assertEqual(len(result["cross_split_exact_duplicates"]),1)
            self.assertEqual(result["issues"],[])

    def test_invalid_label_and_missing(self):
        with TemporaryDirectory() as d:
            root=Path(d)
            (root/"data.yaml").write_text("train: ../train/images\nnames: [pistil]\n",encoding="utf-8")
            (root/"train/images").mkdir(parents=True)
            (root/"train/labels").mkdir()
            _,raw=cv2.imencode(".png",np.zeros((100,100,3),np.uint8))
            for name in ("a","b"): (root/f"train/images/{name}.png").write_bytes(raw.tobytes())
            (root/"train/labels/a.txt").write_text("0 0.5 0.5 nan 0.2\n",encoding="utf-8")
            result=audit(root)
            self.assertEqual(len(result["issues"]),2)
            self.assertEqual(result["splits"]["train"]["images"],2)

    def test_explicit_root_ignores_stale_yaml_path(self):
        with TemporaryDirectory() as d:
            root=Path(d)
            (root/"data.yaml").write_text("path: C:/obsolete/dataset\ntrain: train/images\nval: valid/images\ntest: test/images\nnc: 3\nnames:\n  0: Back_of_SBflower\n  1: Front_of_SBflower\n  2: pistil\n",encoding="utf-8")
            for split in ("train","valid","test"):
                (root/split/"images").mkdir(parents=True)
                (root/split/"labels").mkdir()
            before=(root/"data.yaml").read_bytes()
            result=audit(root)
            self.assertTrue(result["yaml_path_ignored"])
            self.assertEqual(set(result["splits"]),{"train","val","test"})
            self.assertEqual(result["names"][2],"pistil")
            self.assertEqual((root/"data.yaml").read_bytes(),before)

    def test_reject_external_split(self):
        with TemporaryDirectory() as d:
            root=Path(d)
            for value in ("../../outside/images","C:/outside/images","/outside/images"):
                (root/"data.yaml").write_text(f"train: {value}\nnames: [pistil]\n",encoding="utf-8")
                with self.subTest(value=value), self.assertRaises(ValueError):
                    audit(root)
