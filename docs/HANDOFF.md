# 開発再開ガイド（最新要約）
2026-12-03。main基準8a9ca74c8b29c3d841f37b9b55ca0916b6c14f99、PR #19マージ済み。作業ブランチ feature/vision-calibration。最新HEAD/PRはGitHub照合。
AGENTS.md → 本書 → 対象仕様。過去記録はGit履歴と試験/判断台帳。人向け日本語説明・末尾に承認事項。
## 現在地
T01–09無接続アーム333件成功（3015660、指定Windows Anaconda plant-shuttle Python 3.14.10）、PR #16 main。M1/M2実機保留、N1統合検討、実機通信・物理停止・周期監視・新環境ARM証拠・帰還経路未解決。PR #17管理整備、#18設計、#19 V-A main。V-A 21/21成功、2b598b486670610e65b731dcd55298ae1f083a02、0.048秒、ExitCode0、追加反復0、記録追記後コード差分なし。実機精度未確認。
今回V-B: NPZ読込/検証・歪み補正・既知点剛体変換・独立点検証・外部変換合成・環境別候補JSON保存/読込と仮想試験を追加。詳細vision_calibration_implementation.md。未実測、実装PRマージ未承認。マーカー姿勢推定、実機校正、有効化/監視、対応付け、ID、統括は未実装。候補は運転許可ではない。
ローカルbest.ptとruns/flower/train_300/weights/best.ptのユーザー提供SHA256一致（5113104A49785A922C1DE0FDA0158B5C5AD190363DDE647AD2CA258490A35499）、両方保全。root camera_params.npz、dataset内data.yamlあり。calibration内NPZ/NPY検索結果なし。内容/品質未確認、ローカル削除移動なし。
## 次
指定環境で新規校正試験を1回。結果記録・マージの承認後、V-C保存画像/YOLO/ArUco、V-D照合・ID・統括へ。T09実機安全ゲート維持、AGV内部は別担当。実機前の必要独立レビューを省略しない。
## 承認
PR #19結果記録・条件付きマージ、V-B内部読込/検証・外部計算・環境別保存/読込/検証・仮想試験・自己レビュー・文書・commit/push/PR。実機接続操作、ローカル削除移動、安全条件確定、AGV内部、新規実装PRマージは禁止。

## V-B実測確認（2026-12-03）
ユーザー提供ログ：HEAD f740348422edc5e00268ecaba9be640d94baeeb5、Windows Anaconda plant-shuttle Python 3.14.10、-m unittest discover -s tests -p test_vision_calibration.py -v、23/23成功、0.339秒、ExitCode 0、1回、追加反復なし。PR #21を採用。別案PR #20 (471fb38) は未試験・未採用、変更/閉鎖せず保全。候補校正のみで実機精度・有効化・安全は未確認。ユーザーは結果記録、条件付きPR21マージ、V-C実装・仮想試験・文書・commit/push/PRまで承認。新PRマージ・実機・安全値確定は対象外。
