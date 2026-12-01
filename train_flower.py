from pathlib import Path
import torch
from ultralytics import YOLO

# プロジェクトの場所
BASE_DIR = Path(__file__).resolve().parent

# データセット
DATA_YAML = (
    BASE_DIR
    / "dataset"
    / "strawberry flower.v1i.yolov8"
    / "data.yaml"
)

# 学習結果の保存先
OUTPUT_DIR = BASE_DIR / "runs" / "flower"

# GPU確認
if not torch.cuda.is_available():
    raise RuntimeError("NVIDIA GPUが使用できません")

print("GPU:", torch.cuda.get_device_name(0))

# YOLOv8nの事前学習済みモデル
model = YOLO("yolov8n.pt")

# 本格学習
results = model.train(
    data=str(DATA_YAML),
    epochs=300,
    patience=50,
    imgsz=640,
    batch=4,
    device=0,
    workers=0,
    project=str(OUTPUT_DIR),
    name="train_300",
    plots=True,
)

print("学習完了！")