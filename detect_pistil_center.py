from pathlib import Path

import cv2
import torch
from ultralytics import YOLO


# ==============================
# 1. パスの設定
# ==============================

BASE_DIR = Path(__file__).resolve().parent

MODEL_PATH = (
    BASE_DIR
    / "runs"
    / "flower"
    / "train_300"
    / "weights"
    / "best.pt"
)

IMAGE_DIR = BASE_DIR / "my_test_images"

OUTPUT_DIR = BASE_DIR / "runs" / "pistil_center"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


# ==============================
# 2. YOLOモデルの読み込み
# ==============================

device = 0 if torch.cuda.is_available() else "cpu"

print("使用デバイス:", device)

model = YOLO(str(MODEL_PATH))


# ==============================
# 3. 画像認識
# ==============================

results = model.predict(
    source=str(IMAGE_DIR),
    device=device,
    conf=0.10,
    verbose=False
)


# ==============================
# 4. 雌しべの中心座標を取得
# ==============================

for result in results:

    image = result.orig_img.copy()

    print(f"\n画像: {Path(result.path).name}")

    pistil_count = 0

    for box in result.boxes:

        class_id = int(box.cls[0])
        class_name = result.names[class_id]

        # 雌しべ以外は無視
        if class_name != "pistil":
            continue

        pistil_count += 1

        confidence = float(box.conf[0])

        # 検出枠の座標
        x1, y1, x2, y2 = map(int, box.xyxy[0].tolist())

        # 中心座標
        center_x = (x1 + x2) // 2
        center_y = (y1 + y2) // 2

        # 検出枠を表示（緑）
        cv2.rectangle(
            image,
            (x1, y1),
            (x2, y2),
            (0, 255, 0),
            2
        )

        # 中心点を表示（赤）
        cv2.circle(
            image,
            (center_x, center_y),
            5,
            (0, 0, 255),
            -1
        )

        # 座標を表示
        label = f"({center_x}, {center_y})"

        cv2.putText(
            image,
            label,
            (x1, max(20, y1 - 10)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.5,
            (0, 0, 255),
            2
        )

        print(
            f"雌しべ{pistil_count}: "
            f"X={center_x}, Y={center_y}, "
            f"信頼度={confidence:.2f}"
        )

    print(f"検出した雌しべ: {pistil_count}個")

    # 検出結果を保存
    output_path = OUTPUT_DIR / Path(result.path).name

    if not cv2.imwrite(str(output_path), image):
        raise RuntimeError(f"画像を保存できませんでした: {output_path}")

    print(f"保存先: {output_path}")


print("\nすべての画像の処理が完了しました！")