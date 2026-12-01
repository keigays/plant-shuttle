import cv2
import torch
from ultralytics import YOLO
from pathlib import Path

# ==============================
# 設定
# ==============================
CAMERA_ID = 1
CAMERA_WIDTH = 1280
CAMERA_HEIGHT = 720
CONFIDENCE = 0.5

# ==============================
# GPU確認
# ==============================
if not torch.cuda.is_available():
    raise RuntimeError("CUDAが利用できません。PyTorchの環境を確認してください。")

print("使用GPU:", torch.cuda.get_device_name(0))

# ==============================
# YOLOv8モデル読み込み
# ==============================
# このPythonファイルが保存されているフォルダ
BASE_DIR = Path(__file__).resolve().parent

# 学習済みモデルのパス
MODEL_PATH = BASE_DIR / "best.pt"

# ファイルの存在確認
if not MODEL_PATH.is_file():
    raise FileNotFoundError(f"モデルが見つかりません: {MODEL_PATH}")

# YOLOv8モデルを読み込み
model = YOLO(str(MODEL_PATH))

# ==============================
# USBカメラ起動
# ==============================
cap = cv2.VideoCapture(CAMERA_ID, cv2.CAP_DSHOW)

if not cap.isOpened():
    raise RuntimeError("カメラを起動できません。CAMERA_IDを確認してください。")

cap.set(cv2.CAP_PROP_FRAME_WIDTH, CAMERA_WIDTH)
cap.set(cv2.CAP_PROP_FRAME_HEIGHT, CAMERA_HEIGHT)

print("カメラ起動成功")
print("Qキーで終了します")

# ==============================
# リアルタイム画像認識
# ==============================
try:
    while True:
        ret, frame = cap.read()

        if not ret:
            print("カメラ映像を取得できませんでした")
            break

        # YOLOv8で物体検出
        results = model.predict(
            source=frame,
            device=0,
            conf=CONFIDENCE,
            verbose=False
        )

        # 検出結果を描画
        annotated_frame = results[0].plot()

        # 検出された物体の中心座標
        for box in results[0].boxes:
            x, y, w, h = box.xywh[0].tolist()

            center_x = int(x)
            center_y = int(y)

            class_id = int(box.cls[0])
            name = results[0].names[class_id]

            # 中心点を描画
            cv2.circle(
                annotated_frame,
                (center_x, center_y),
                5,
                (0, 0, 255),
                -1
            )

            # 中心座標を表示
            text = f"({center_x}, {center_y})"

            cv2.putText(
                annotated_frame,
                text,
                (center_x + 10, center_y),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.6,
                (0, 0, 255),
                2
            )

        # カメラ映像を表示
        cv2.imshow("YOLOv8 Real-time Detection", annotated_frame)

        # Qキーで終了
        if cv2.waitKey(1) & 0xFF == ord("q"):
            break

finally:
    cap.release()
    cv2.destroyAllWindows()

print("プログラム終了")