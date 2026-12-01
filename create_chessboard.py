import cv2
import numpy as np

# 仕様の設定
cols, rows = 10, 7       # マスの数
square_size_px = 200     # 1マスの解像度(ピクセル)

# 画像の作成（白背景）
img = np.ones((rows * square_size_px, cols * square_size_px), dtype=np.uint8) * 255

# 市松模様を描画
for r in range(rows):
    for c in range(cols):
        if (r + c) % 2 == 1:
            y1, y2 = r * square_size_px, (r + 1) * square_size_px
            x1, x2 = c * square_size_px, (c + 1) * square_size_px
            img[y1:y2, x1:x2] = 0

# 保存
cv2.imwrite("chessboard_10x7.png", img)
print("chessboard_10x7.png を保存しました")