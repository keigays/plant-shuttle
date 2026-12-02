# V-C 観測機能実装
2026-12-03、基準 main 6f673d2。P07–09、V01/02/03/04/16部分。新規3モジュールと22合成試験。既存コード不変。実機・実モデル未実行。候補出力は動作許可でない。
- camera.py: CapturedFrameはBGR uint8 bytesで不変所有、保存画像を明示パスから読み込み。CameraSourceは明示open/close、注入backend/時計、同一インスタンス再open禁止、連番、解像度検証、失敗/期限後結果拒否。OpenCV factoryは明示呼出時のみVideoCapture。実機接続は別承認。同期readはブロックし得るためハード期限を保証しない。ホスト時刻は真の撮影時刻でなくlive_unverified、保存画像も新鮮な実観測とは扱わない。後工程で隔離・取得鮮度証明・監視を設計する。
- detection.py: 信頼済みローカル.ptの明示読込のみ、モデル名・class_name・device・confidence設定必須。無断ダウンロードや学習を呼ばない。Ultralytics内部の動作/依存は指定環境で要確認。検出結果のshape/class/confidence/座標/重複を検査、float bbox中心。失敗は例外、空検出と区別。元画像不変。モデルnames・造花での性能未検証。API参考 https://docs.ultralytics.com/modes/predict と既存test_camera_yolo.py。
- markers.py: 既知の平面正方形マーカー、順序付き角点、辞書/役割/版、明示最低枚数・最大角点誤差・解間RMS差。登録外ID・重複IDを拒否（別ボード同時視野の扱いは後工程で設計）。OpenCV ArucoDetector、solvePnPGeneric IPPEの2解を評価、正深度・再投影・曖昧判定、P→CまたはM→Cの候補。API参考 https://docs.opencv.org/3.4.12/d2/d28/calib3d_8hpp.html と既存estimate_marker_pose.py。指定OpenCV版で実測待ち。近接/重複面積・物理ボード寸法・不確かさは実測/後工程。物理閾値やマーカー配置は未確定。
- テストは偽カメラ/偽YOLO/合成画像/独立投影、明示した合成閾値のみ。V-A/Bコード変更なし。統括・ID/照合・校正有効化・真の停止証拠・撮影鮮度・実機適用は未完。指定Windows Anaconda plant-shuttle Python3.14.10で tests/test_vision_observation.py のみ実行予定。未実測・独立レビューなし。実機前の必要独立レビュー維持。
