
import pydobot

PORT = "COM5"
TARGET_X = 330.0

device = None

try:
    device = pydobot.Dobot(port=PORT, verbose=False)

    x, y, z, r, *_ = device.pose()

    print("===== 移動前 =====")
    print(f"X={x:.2f}, Y={y:.2f}, Z={z:.2f}, R={r:.2f}")

    # 現在の姿勢が前回の測定位置付近かを確認
    if not (328 <= x <= 332
        and abs(y) <= 2
        and -23 <= z <= -15
        and abs(r) <= 2):
        print("前回と姿勢が異なるため、移動を中止しました。")

    else:
        print(f"\n目標: X={TARGET_X:.2f} mm")
        print(f"Y={y:.2f}, Z={z:.2f}, R={r:.2f} を維持")

        answer = input("安全確認が完了しましたか？ (yes): ")

        if answer == "yes":
            device.speed(20, 20)

            device.move_to(
                TARGET_X, y, z, r, wait=True
            )

            new_x, new_y, new_z, new_r, *_ = device.pose()

            print("\n===== 移動後 =====")
            print(f"X={new_x:.2f}, Y={new_y:.2f}, Z={new_z:.2f}")

            print("\n===== 座標差 =====")
            print(f"X差: {new_x - TARGET_X:.2f} mm")
            print(f"Z変化: {new_z - z:.2f} mm")

        else:
            print("移動をキャンセルしました。")

finally:
    if device is not None:
        device.close()
