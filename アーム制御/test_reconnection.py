
import time
import pydobot

PORT = "COM5"

def get_pose():
    device = pydobot.Dobot(port=PORT, verbose=False)
    try:
        return device.pose()
    finally:
        device.close()

print("===== 再接続テスト =====")
print("アームには触れないでください。")

# 1回目の接続
before = get_pose()
print("\n1回目の座標")
print(f"X={before[0]:.3f}, Z={before[2]:.3f}")

# 接続を切った状態で5秒待つ
time.sleep(5)

# 2回目の接続
after = get_pose()
print("\n2回目の座標")
print(f"X={after[0]:.3f}, Z={after[2]:.3f}")

print("\n===== 差分 =====")
print(f"X変化: {after[0] - before[0]:.3f} mm")
print(f"Y変化: {after[1] - before[1]:.3f} mm")
print(f"Z変化: {after[2] - before[2]:.3f} mm")
