
from pydobot import Dobot

device = Dobot(port="COM5")

try:
    pose = device.pose()
    x, y, z = pose[:3]

    print(f"X={x:.2f} mm")
    print(f"Y={y:.2f} mm")
    print(f"Z={z:.2f} mm")
finally:
    device.close()
