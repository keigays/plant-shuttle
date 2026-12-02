# 既存資産の静的調査
基準 main a5573d4512288d1d17af08552dfca9dac76a4291。GitHubの再帰ツリーはtruncated=false。ファイル一覧と一部ソースを静的確認。実行・import・ローカルPC調査なし。動作保証ではない。
| 資産 | 状態・再利用候補 |
|---|---|
| arm/ | models、通信、mock、offline adapter、controller、manager、pollination、workspace、safety manager。既存設計・試験を再利用 |
| system/motion_interlock.py | 共有排他台帳。統括本体は未確認（ツリーに見当たらない） |
| calibration/calibrate_camera.py | チェスボード9×6、28mm、camera_params.npz出力の実験コード |
| calibration/capture_chessboard.py、detect_aruco.py、estimate_marker_pose.py | 校正・マーカー関連の既存ファイル。詳細は設計時静的確認 |
| calibration/register_robot_marker.py | 剛体変換推定、38mmマーカー等の実験設定。POSE_TO_TIP_MM=None。環境固有値を本番既定値にしない |
| calibration/auto_calibration.py、verify_calibration.py | 0バイト（未実装） |
| calibration/dobot_pose.py、test.py | 存在するが実機接続可能性あり。自動実行・import禁止 |
| test_camera_yolo.py | YOLO＋USBカメラの実験コード、best.pt参照 |
| detect_pistil_center.py | 画像上の花中心の検出実験コード |
| train_flower.py | YOLOv8n学習コード |
| camera_test.py、create_chessboard.py、test_environment.py | 技術検証資産、詳細未確認 |
| tests/ | 承認済み無接続試験群、run_t09_offline.ps1 |
| vision/、agv/、config/ | 基準ツリーに追跡ファイルなし。空フォルダのローカル存在は不明 |
| 学習重み .pt、校正 .npz、dataset | 基準mainに追跡ファイルなし。ローカル存在不明。再取得/再生成要否を調査 |
| XYZ推定・統合vision | 基準ツリーと確認範囲で専用実装未確認 |
技術検証スクリプトの一括収集・import禁止。必要な処理だけを静的確認し、再利用設計を行う。
