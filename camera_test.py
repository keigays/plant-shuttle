import cv2

def main():
    # USBカメラを起動
    cap = cv2.VideoCapture(1, cv2.CAP_DSHOW)

    if not cap.isOpened():
        print("エラー：カメラに接続できません")
        return

    # 解像度を設定
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)

    width = cap.get(cv2.CAP_PROP_FRAME_WIDTH)
    height = cap.get(cv2.CAP_PROP_FRAME_HEIGHT)

    print(f"カメラ解像度：{int(width)} × {int(height)}")
    print("Sキー：画像保存")
    print("Qキー：終了")

    image_count = 0

    while True:
        ret, frame = cap.read()

        if not ret:
            print("画像を取得できません")
            break

        # カメラ映像を表示
        cv2.imshow("Plant Shuttle Camera", frame)

        key = cv2.waitKey(1) & 0xFF

        if key == ord("s"):
            filename = f"capture_{image_count:03d}.jpg"

            cv2.imwrite(filename, frame)

            print(f"画像を保存しました：{filename}")

            image_count += 1

        elif key == ord("q"):
            break

    cap.release()
    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()