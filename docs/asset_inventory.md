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

## 2026-12-03 詳細静的調査（基準7acd772）
- calibrate_camera.py：既存チェスボードコーナー抽出・再投影・K/D/画像寸法保存を再利用候補。撮影コードは同名ファイル数から番号を決めるため欠番時の上書きリスクも確認。安全な明示CLIに分離する案。
- estimate_marker_pose.py：4マーカー16点要求、固定ID/寸法、../camera_params.npzの相対パス。calibrate_camera.pyの出力先と作業ディレクトリ依存が不整合。T_C_M計算を再利用し、複数解・品質・部分可視の検証を追加する案。
- register_robot_marker.py：SVD剛体変換・鏡映補正・残差の再利用候補。実験値ハードコード、非共線検証なし、POSE_TO_TIP_MM=Noneで保存拒否。環境固有値は設定化、独立検証を追加。calibration/config直下の.npy候補は現在一般除外されない。
- detect_pistil_center.py：class_name == "pistil"のみ採用。test_camera_yolo.pyは全クラスのbbox中心。過去のflower単一クラスモデル申告と不整合の可能性。実重みのnames未確認、雌しべ検出成功を断定しない。実装前に対象意味を定義しモデルのnames照合。bbox中心は近似。best.pt参照先もrootとruns/flower/train_300/weightsで異なる。
- test_camera_yolo.pyはGPU必須、カメラをトップレベルで起動。train_flower.pyもトップレベル学習（300epochs設定）。camera_test.pyはmain guardあり。create_chessboard.pyは10×7マス生成。test_environment.pyは環境表示。いずれも自動実行/importしない。
- calibration/detect_aruco.pyはトップレベルカメラ起動、dobot_pose.pyはCOM5でDobot生成・pose・close、実機副作用あり。calibration/test.pyはNPZ表示のみだがトップレベルI/O。auto_calibration.py/verify_calibration.pyは空。
- .gitignore確認によりモデル/NPZ/dataset等は意図的なGit除外。PC側の存在を否定できない。local_asset_review.mdの一覧取得待ち。
- 再利用方針：既存コードは保全し、アルゴリズムを副作用なしの部品に抽出する設計。既存ファイル移動・削除・書き換えは今回行わない。全ソースの実行結果、実モデルの品質は未検証。
