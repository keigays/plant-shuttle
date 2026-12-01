
from pathlib import Path
import numpy as np

# ==========================================
# 1. 設定
# ==========================================

BASE_DIR = Path(__file__).resolve().parent
CONFIG_DIR = BASE_DIR / "config"
CONFIG_DIR.mkdir(parents=True, exist_ok=True)

# マーカーの実測寸法（mm）
MARKER_SIZE = 38.0
MARKER_GAP = 9.5
OUTER_SIZE = 114.0

# pose()の報告座標から実際のペン先への補正量
#
# None：未確認（正式保存しない）
# [0, 0, 0]：pose()がすでにペン先を表す
# [0, 0, -90]：pose()がペン先より90mm上を表す
#
# ペンが常にDOBOTのZマイナス方向を向く場合の例。
# 実機の設定を確認してから変更すること。
POSE_TO_TIP_MM = None

# ==========================================
# 2. ボードの座標を設定
# ==========================================

# ID0の左上角を原点とする
# X：PDF右方向
# Y：PDF下方向
# Z：ボード面に垂直

margin = (
    OUTER_SIZE
    - (2 * MARKER_SIZE + MARKER_GAP)
) / 2

lo = -margin
hi = OUTER_SIZE - margin

# 順番：PDF左上、右上、左下、右下
marker_points = np.array([
    [lo, lo, 0.0],
    [hi, lo, 0.0],
    [lo, hi, 0.0],
    [hi, hi, 0.0]
], dtype=np.float64)

# ==========================================
# 3. DOBOTで測定した座標
# ==========================================

# PDF上の角との対応は確認済み
# 左側：DOBOT Yプラス
# 右側：DOBOT Yマイナス
# 上側：DOBOT Xプラス

robot_pose_points = np.array([
    [283.07,  55.63, -51.68],  # 左上
    [283.23, -59.75, -52.20],  # 右上
    [168.89,  57.39, -49.21],  # 左下
    [169.46, -57.14, -49.99]   # 右下
], dtype=np.float64)

# ==========================================
# 4. 剛体変換行列の計算（SVD）
# ==========================================

def estimate_rigid_transform(source, target):

    if source.shape != target.shape:
        raise ValueError("対応点の数が一致しません")

    if source.shape[0] < 3:
        raise ValueError("3点以上必要です")

    center_src = np.mean(source, axis=0)
    center_dst = np.mean(target, axis=0)

    src = source - center_src
    dst = target - center_dst

    H = src.T @ dst

    U, S, Vt = np.linalg.svd(H)

    R = Vt.T @ U.T

    # 鏡映変換を防ぐ
    if np.linalg.det(R) < 0:
        Vt[-1, :] *= -1
        R = Vt.T @ U.T

    t = center_dst - R @ center_src

    T = np.eye(4)
    T[:3, :3] = R
    T[:3, 3] = t

    return T

# ==========================================
# 5. ペン先補正
# ==========================================

print("=== ペン先オフセット設定 ===")

if POSE_TO_TIP_MM is None:
    print("未確認：pose()の座標基準が未確定")
    print("計算のみ実行し、正式保存は行いません")

    # 計算確認用：取得した座標をそのまま使う
    robot_points = robot_pose_points.copy()
    can_save = False

else:
    offset = np.asarray(
        POSE_TO_TIP_MM, dtype=np.float64
    )

    if offset.shape != (3,):
        raise ValueError("補正量は[X,Y,Z]で指定")

    if not np.all(np.isfinite(offset)):
        raise ValueError("補正量が不正です")

    robot_points = robot_pose_points + offset
    can_save = True

    print("適用したオフセット(mm):", offset)

# ==========================================
# 6. 変換行列を求める
# ==========================================

T_BM = estimate_rigid_transform(
    marker_points,
    robot_points
)

R = T_BM[:3, :3]
t = T_BM[:3, 3]

predicted = (R @ marker_points.T).T + t

differences = predicted - robot_points

errors = np.linalg.norm(
    differences, axis=1
)

rmse = np.sqrt(np.mean(errors ** 2))

# ==========================================
# 7. 結果表示
# ==========================================

np.set_printoptions(
    precision=5,
    suppress=True
)

print("\n=== マーカー座標 ===")
print(marker_points)

print("\n=== DOBOT座標 ===")
print(robot_points)

print("\n=== 変換行列 T_BM ===")
print(T_BM)

print("\n=== 各点の誤差 ===")

names = ["左上", "右上", "左下", "右下"]

for name, err in zip(names, errors):
    print(f"{name}: {err:.3f} mm")

print(f"\nRMSE: {rmse:.3f} mm")
print(f"最大残差: {errors.max():.3f} mm")
print(f"det(R): {np.linalg.det(R):.6f}")

# ==========================================
# 8. 保存
# ==========================================

output_path = (
    CONFIG_DIR / "robot_marker_transform.npy"
)

if can_save:
    # まず候補ファイルとして保存
    candidate_path = (
        CONFIG_DIR
        / "robot_marker_transform_candidate.npy"
    )

    np.save(candidate_path, T_BM)

    print("\n候補行列を保存しました:")
    print(candidate_path)
    print("検証完了後、正式ファイルへ採用してください")

else:
    print("\nペン先基準が未確認のため保存しません")

print("\nSTEP 4 計算終了")
