
from pathlib import Path

import cv2
import numpy as np

# ==============================
# 設定
# ==============================

BOARD_SIZE = (9, 6)
SQUARE_SIZE = 28.0  # mm

BASE_DIR = Path(__file__).resolve().parent
IMAGE_DIR = BASE_DIR / "images"
OUTPUT_PATH = BASE_DIR / "camera_params.npz"

# ==============================
# チェスボードの3次元座標
# ==============================

objp = np.zeros(
    (BOARD_SIZE[0] * BOARD_SIZE[1], 3),
    np.float32
)

objp[:, :2] = np.mgrid[
    0:BOARD_SIZE[0],
    0:BOARD_SIZE[1]
].T.reshape(-1, 2)

objp *= SQUARE_SIZE

object_points = []
image_points = []

criteria = (
    cv2.TERM_CRITERIA_EPS
    + cv2.TERM_CRITERIA_MAX_ITER,
    30,
    0.001
)

image_size = None
used_files = []

# ==============================
# 保存画像を読み込む
# ==============================

image_files = sorted(IMAGE_DIR.glob("chess_*.png"))

for image_file in image_files:

    # 日本語パス対応
    image_data = np.fromfile(
        str(image_file),
        dtype=np.uint8
    )

    image = cv2.imdecode(
        image_data,
        cv2.IMREAD_COLOR
    )

    if image is None:
        print("読み込み失敗:", image_file.name)
        continue

    gray = cv2.cvtColor(
        image,
        cv2.COLOR_BGR2GRAY
    )

    size = (gray.shape[1], gray.shape[0])

    if image_size is None:
        image_size = size
    elif size != image_size:
        print("解像度不一致:", image_file.name)
        continue

    found, corners = cv2.findChessboardCorners(
        gray, BOARD_SIZE,
        cv2.CALIB_CB_ADAPTIVE_THRESH
        + cv2.CALIB_CB_NORMALIZE_IMAGE
    )

    if not found:
        print("交点検出失敗:", image_file.name)
        continue

    corners = cv2.cornerSubPix(
        gray, corners, (11, 11), (-1, -1), criteria
    )

    object_points.append(objp.copy())
    image_points.append(corners)
    used_files.append(image_file.name)

    print("検出成功:", image_file.name)

# ==============================
# 内部キャリブレーション
# ==============================

if len(object_points) < 10:
    raise RuntimeError(
        f"有効な画像が{len(object_points)}枚です。"
        "角度を変えて追加撮影してください。"
    )

rms, camera_matrix, dist_coeffs, rvecs, tvecs = (
    cv2.calibrateCamera(
        object_points,
        image_points,
        image_size,
        None,
        None
    )
)

# ==============================
# 再投影誤差
# ==============================

errors = []

for i in range(len(object_points)):
    projected, _ = cv2.projectPoints(
        object_points[i],
        rvecs[i],
        tvecs[i],
        camera_matrix,
        dist_coeffs
    )

    diff = image_points[i].reshape(-1, 2) - projected.reshape(-1, 2)
    error = np.sqrt(np.mean(np.sum(diff ** 2, axis=1)))
    errors.append(float(error))

mean_error = float(np.mean(errors))

# ==============================
# 保存
# ==============================

np.savez(
    OUTPUT_PATH,
    camera_matrix=camera_matrix,
    dist_coeffs=dist_coeffs,
    image_width=image_size[0],
    image_height=image_size[1],
    board_size=BOARD_SIZE,
    square_size_mm=SQUARE_SIZE,
    rms=rms,
    mean_reprojection_error=mean_error,
    used_images=np.array(used_files)
)

print("\n===== キャリブレーション結果 =====")
print("使用画像数:", len(object_points))
print("画像解像度:", image_size)
print("カメラ行列:\n", camera_matrix)
print("歪み係数:\n", dist_coeffs)
print("RMS:", rms)
print("平均再投影誤差:", mean_error, "px")
print("保存先:", OUTPUT_PATH)
