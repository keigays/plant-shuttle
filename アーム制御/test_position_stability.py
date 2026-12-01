
import time
import pydobot

PORT = "COM5"
device = None
records = []

try:
    device = pydobot.Dobot(port=PORT, verbose=False)

    print("===== 座標安定性テスト =====")
    print("アームには触れないでください。")

    for i in range(10):
        x, y, z, r, j1, j2, j3, j4 = device.pose()
        records.append((x, y, z))

        print(
            f"{i + 1:02d}回目: "
            f"X={x:.2f}, Y={y:.2f}, Z={z:.2f} "
            f"| J2={j2:.2f}, J3={j3:.2f}"
        )

        time.sleep(1)

    print("\n===== 座標の変化量 =====")
    for index, name in enumerate(["X", "Y", "Z"]):
        values = [p[index] for p in records]
        change = max(values) - min(values)
        print(f"{name}座標の最大変化幅: {change:.3f} mm")

finally:
    if device is not None:
        device.close()
