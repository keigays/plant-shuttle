
import pydobot
from serial.tools import list_ports

# 利用できるCOMポートを確認
ports = [p.device for p in list_ports.comports()]
print("使用可能なポート:", ports)

# 前回使用したCOMポート
PORT = "COM5"

device = None

try:
    # DOBOTに接続
    device = pydobot.Dobot(port=PORT, verbose=False)

    # 現在の座標を取得（移動命令なし）
    x, y, z, r, j1, j2, j3, j4 = device.pose()

    print("\n===== T01 座標原点の確認 =====")
    print(f"X座標: {x:.2f} mm")
    print(f"Y座標: {y:.2f} mm")
    print(f"Z座標: {z:.2f} mm")
    print(f"R角度: {r:.2f} °")

    print("\n===== 関節角度 =====")
    print(f"J1: {j1:.2f} °")
    print(f"J2: {j2:.2f} °")
    print(f"J3: {j3:.2f} °")
    print(f"J4: {j4:.2f} °")

    # 現在位置の水平距離
    distance = (x**2 + y**2)**0.5
    print(f"\n座標上の水平距離: {distance:.2f} mm")

finally:
    if device is not None:
        device.close()
        print("\n接続を終了しました")
