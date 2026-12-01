
from pathlib import Path
import cv2

# ==================================
# チェスボード設定
# ==================================

BOARD_SIZE = (9, 6)

# 1マスの実寸（28mm = 2.8cm）
SQUARE_SIZE = 28.0

# ==================================
# カメラ設定
# ==================================

CAMERA_ID = 1
WIDTH = 1280
HEIGHT = 720

# ==================================
# 保存先設定
# ==================================

BASE_DIR = Path(__file__).resolve().parent
SAVE_DIR = BASE_DIR / "images"
SAVE_DIR.mkdir(parents=True, exist_ok=True)

print("保存先:", SAVE_DIR)

# ==================================
# カメラ起動
# ==================================

cap = cv2.VideoCapture(CAMERA_ID, cv2.CAP_DSHOW)

if not cap.isOpened():
    raise RuntimeError("カメラを起動できません")

cap.set(cv2.CAP_PROP_FRAME_WIDTH, WIDTH)
cap.set(cv2.CAP_PROP_FRAME_HEIGHT, HEIGHT)

print(
    "実際のカメラ解像度:",
    int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)),
    int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
)

print("チェスボード交点数:", BOARD_SIZE)
print("1マスの実寸:", SQUARE_SIZE, "mm")
print("Sキー: 撮影")
print("Qキー: 終了")

count = len(list(SAVE_DIR.glob("chess_*.png")))

# ==================================
# 撮影ループ
# ==================================

try:
    while True:

        ret, frame = cap.read()

        if not ret:
            print("画像取得失敗")
            break

        gray = cv2.cvtColor(
            frame,
            cv2.COLOR_BGR2GRAY
        )

        found, corners = cv2.findChessboardCorners(
            gray,
            BOARD_SIZE,
            cv2.CALIB_CB_ADAPTIVE_THRESH
            + cv2.CALIB_CB_NORMALIZE_IMAGE
        )

        display = frame.copy()

        if found:

            criteria = (
                cv2.TERM_CRITERIA_EPS
                + cv2.TERM_CRITERIA_MAX_ITER,
                30,
                0.001
            )

            corners = cv2.cornerSubPix(
                gray,
                corners,
                (11, 11),
                (-1, -1),
                criteria
            )

            cv2.drawChessboardCorners(
                display,
                BOARD_SIZE,
                corners,
                found
            )

            status = "DETECTED - Press S"
            color = (0, 255, 0)

        else:
            status = "NOT DETECTED"
            color = (0, 0, 255)

        cv2.putText(
            display,
            status,
            (20, 40),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.8,
            color,
            2
        )

        cv2.putText(
            display,
            f"Saved: {count}",
            (20, 80),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.7,
            (255, 255, 255),
            2
        )

        cv2.imshow(
            "Camera Calibration",
            display
        )

        key = cv2.waitKey(1) & 0xFF

        if key == ord("s") and found:

            filename = SAVE_DIR / f"chess_{count + 1:03d}.png"

            # Windowsの日本語パスに対応した保存方法
            success, encoded = cv2.imencode(".png", frame)

            if success:
                try:
                    filename.write_bytes(encoded.tobytes())
                    count += 1
                    print("保存成功:", filename.name)
                except OSError as e:
                    print("保存失敗:", e)
            else:
                print("画像のエンコードに失敗しました")

        elif key == ord("q"):
            break

finally:
    cap.release()
    cv2.destroyAllWindows()

print("撮影終了:", count, "枚")
