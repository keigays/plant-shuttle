
import serial

PORT = "COM5"

try:
    with serial.Serial(
        port=PORT,
        baudrate=115200,
        timeout=1
    ) as ser:
        print(f"ポート: {ser.port}")
        print(f"接続状態: {ser.is_open}")
        print("シリアルポートを開けました。")

except serial.SerialException as e:
    print("ポート接続エラー:")
    print(e)
