# 開発再開ガイド（最新要約）
2026-12-03。main基準 1bc90c75b6a16d1d63528b5967617036109d5e34（PR #18設計文書マージ済み）。作業ブランチ feature/vision-geometry。最新HEADとPR番号/状態はGitHubで照合。実装PRマージ未承認。
## 再開手順
AGENTS.md → 本書 → 対象設計・試験仕様。必要に応じ project_overview.md、roadmap.md、open_questions.md、tasks.md、decisions.md。過去のHANDOFFはGit履歴に保全。
## 現在地
PR #16 T01–09無接続アームmain反映、試験コード3015660で333件成功（14スイート各1回、追加反復0、失敗0、スキップ報告0、指定Windows Anaconda plant-shuttle Python 3.14.10）。後続7ef9900は文書のみ。詳細test_results.md。Claude限定再レビューR1/R2/M3/M4解消、新規重大重要なし、M1/M2実機残存、N1過剰拒否、N2文書重複。Claude自身は実測・後続文書確認なし。実機通信・独立停止手段・周期監視・AGV後の新環境ARM証拠・実帰還経路未解決。安全条件不変。
PR #17 管理整備マージ済み。PR #18 画像設計・環境校正・実機通信設計・AGV通信案マージ済み（方式や閾値、チーム契約は未確定）。
今回 V-A純粋幾何実装・合成試験作成：vision/models.py, transforms.py, triangulation.py, tests/test_vision_geometry.py。詳細vision_geometry_implementation.md。新規試験未実測、独立レビュー未実施。実機操作なし。光線対応/歪み補正は入力前提、数値候補のみ、実運用ターゲット/安全証拠ではない。
ローカル一覧のユーザー報告：feature/t09-offline-adapter、3015660、変更/未登録なし。root best.pt約6.54MB、camera_params.npz、yolov8n.ptあり。dataset/runs/calibration/images/config等存在、詳細内容・重みクラス・品質未確認。削除/移動/登録なし。追加一覧待ち。PC固有パスは記録しない。
## 次
1. 指定環境で新規合成試験1回、HEAD・sys.executable・件数・ExitCodeを受領→失敗なら修正案/必要承認、結果記録・PRマージ承認を得る。
2. V-B校正管理、V-C保存画像/カメラ・YOLO/ArUco、V-D照合/ID/統括境界は別承認。実機アダプタ候補と安全確認、チームとのAGV接続契約も別工程。AGV内部は別担当。
3. 物理停止・FW/工具/配置など未確認の間は実機禁止。実機前の独立安全レビュー必須。Claude通常利用なし。
## 承認
ユーザー承認：PR #18マージ、画像共通型・座標変換・2視点計算・仮想試験、自己レビュー・引き継ぎ更新・commit/push/PR、報告形式変更。実機操作・ローカル削除移動・安全条件確定・AGV内部・新実装PRマージは対象外。過去の承認はdecisions.mdとGit履歴。次の作業は末尾で承認依頼。

2026-12-03 ユーザー実測: HEAD 2b598b486670610e65b731dcd55298ae1f083a02、Windows Anaconda plant-shuttle Python 3.14.10、-m unittest discover -s tests -p test_vision_geometry.py -v、21/21成功、0.048秒、ExitCode 0、1回、追加反復なし。実機精度・安全は未確認。best.ptとruns/flower/train_300/weights/best.ptのサイズ一致（6,543,857 B）、SHA256未確認、両方保全。ユーザーは記録後のPR19マージとV-B実装・試験・PR作成を承認、新規PRマージは対象外。

## V-B 最新チェックポイント
PR #19マージ済み、main基準 8a9ca74c8b29c3d841f37b9b55ca0916b6c14f99。V-A 21/21実測済み。V-B作業ブランチ feature/vision-calibration-vb。最新HEAD/PRをGitHub照合。今回承認：内部校正読込検証、外部校正数値計算、環境別候補保存/読込検証、仮想試験、自己レビュー・記録・commit/push/PR。新規PRマージ、実機、ローカル削除移動、安全条件確定、AGV内部は禁止。
新規vision/calibration.py, calibration_store.py, tests/test_vision_calibration.py。既存NPZの5係数読込、点対応剛体推定、独立点残差、環境別JSON候補。実機校正有効化・ArUco姿勢取得・歪み補正・撮影・安全承認は未実装。V-B実測待ち。詳細vision_calibration_implementation.md。次は指定環境で新規試験、結果記録/マージ承認、V-Cへ。モデルのSHA256一致という先行記述は根拠なしのため訂正、サイズのみ一致。
