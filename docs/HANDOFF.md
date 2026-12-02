# 開発再開ガイド（最新要約）
2026-12-03。main基準6f673d21ec4de66f684abd838547a6a1238eba4e（PR #21マージ済み）。作業ブランチ feature/vision-observation。最新HEAD/PRはGitHub照合。AGENTS.md→本書→対象仕様。人向け日本語説明・承認末尾。
## 現在地
PR #16 T01–09無接続アーム333件成功（3015660、指定Windows Anaconda plant-shuttle Python3.14.10）。M1/M2実機保留、N1統合検討、物理停止・周期監視・新環境ARM証拠・帰還経路未解決。PR #17管理、#18設計、#19 V-A 21件成功、#21 V-B 23件成功（f740348422edc5e00268ecaba9be640d94baeeb5、0.339秒、ExitCode0、記録追記後コード差分なし）main。別案PR #20 471fb38は未試験・未採用、開いたまま保全。二重実装を避けるため使用しない。
今回V-C画像取得・YOLO境界・ArUco平面姿勢候補を実装、22合成試験準備。詳細vision_observation_implementation.md。指定環境未実測、新規PRマージ未承認。実機/実モデル未使用、カメラ同期readの硬期限と撮影時刻の真正性は未保証。校正有効化・花照合・ID・統括・精度測定未完。数値候補は運転許可ではない。
ローカルbest.pt同一内容のユーザー報告、双方保全。root camera_params.npz、dataset/data.yamlあり（正確なパスは以前の記録）。モデルnames・品質未確認。削除移動なし。
## 次
指定環境で新規試験1回、結果記録とマージ承認。V-D照合/ID/統括境界、保存画像によるモデル実測は別承認。T09実機安全ゲート維持、AGV内部は別担当。必要独立レビューは実機前。
## 承認
PR21記録・条件付きマージ、重複確認、V-C画像取得/保存画像/YOLO/ArUco、合成試験・自己レビュー・文書更新・commit/push/PRを承認。新規PRマージ、実機接続操作、ローカル削除移動、安全条件確定、AGV内部は対象外。

## V-C実測確認（2026-12-03）
ユーザー提供ログ：HEAD 14d2b15e74097dc3c4307551b1247035c8daedb5、Windows Anaconda plant-shuttle Python 3.14.10、-m unittest discover -s tests -p test_vision_observation.py -v、22/22成功、0.121秒、ExitCode 0、1回、追加反復なし。模擬カメラ/モデル・合成画像のみ。実モデル・撮影鮮度・実機精度・安全は未確認。ユーザーは結果記録、条件付きPR22マージ、V-D照合/ID/統括・仮想統合試験・文書・commit/push/PRを承認。新PRマージ・実機・安全値確定・ローカル削除移動・AGV内部は対象外。
