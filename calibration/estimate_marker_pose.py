import cv2
import numpy as np
from pathlib import Path

CAMERA_ID = 1
MARKER_SIZE = 38.0
MARKER_GAP = 9.5

# マーカー左上角同士の距離
PITCH = MARKER_SIZE + MARKER_GAP  # 47.5mm

# マーカーの配置
POSITIONS = {
    0: (0.0, 0.0),
    1: (PITCH, 0.0),
    2: (0.0, PITCH),
    3: (PITCH, PITCH)
}

# カメラ内部パラメータ
data = np.load("../camera_params.npz")

# キー名はSTEP 3-②の結果に合わせる
K = data["camera_matrix"]
D = data["dist_coeffs"]

dictionary = cv2.aruco.getPredefinedDictionary(
    cv2.aruco.DICT_4X4_50
)
detector = cv2.aruco.ArucoDetector(dictionary)

cap = cv2.VideoCapture(CAMERA_ID, cv2.CAP_DSHOW)
cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)

if not cap.isOpened():
    raise RuntimeError("カメラを起動できません")

while True:
    ret, frame = cap.read()
    if not ret:
        break

    corners, ids, _ = detector.detectMarkers(frame)

    if ids is not None:
        object_points = []
        image_points = []

        for marker_corners, marker_id in zip(
            corners, ids.flatten()
        ):
            marker_id = int(marker_id)

            if marker_id not in POSITIONS:
                continue

            x, y = POSITIONS[marker_id]
            s = MARKER_SIZE

            # 左上→右上→右下→左下
            pts3d = [
                [x, y, 0],
                [x + s, y, 0],
                [x + s, y + s, 0],
                [x, y + s, 0]
            ]

            object_points.extend(pts3d)
            image_points.extend(
                marker_corners.reshape(4, 2)
            )

        if len(object_points) >= 16:
            obj = np.array(
                object_points, dtype=np.float64
            )
            img = np.array(
                image_points, dtype=np.float64
            )

            success, rvec, tvec = cv2.solvePnP(
                obj,
                img,
                K,
                D,
                flags=cv2.SOLVEPNP_ITERATIVE
            )

            if success and tvec[2, 0] > 0:
                R, _ = cv2.Rodrigues(rvec)

                print(
                    "\rPosition (mm): "
                    f"X={tvec[0,0]:.1f} "
                    f"Y={tvec[1,0]:.1f} "
                    f"Z={tvec[2,0]:.1f}     ",
                    end=""
                )

                # マーカー座標→カメラ座標
                T_CM = np.eye(4)
                T_CM[:3, :3] = R
                T_CM[:3, 3] = tvec.flatten()

                cv2.drawFrameAxes(
                    frame, K, D, rvec, tvec, 40
                )

        cv2.aruco.drawDetectedMarkers(
            frame, corners, ids
        )

    cv2.imshow("Marker Pose", frame)

    if cv2.waitKey(1) & 0xFF == ord("q"):
        break

cap.release()
cv2.destroyAllWindows()