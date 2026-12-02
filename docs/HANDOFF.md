# 開発再開ガイド（最新要約）
2026-12-03。main基準109f08b3c0853372b7b4563b2f9bf65fefd4aec4、PR23マージ済み。作業ブランチ feature/vision-evaluation。最新HEAD/PRはGitHub照合。AGENTS.md→本書→対象仕様。
PR16アーム無接続333件、PR19 V-A21件、PR21 V-B23件、PR22 V-C22件、PR23 V-D14件成功（51cce013b13d308739dbe1ffe89d2ae0fefbf046、0.084秒、ExitCode0、記録後コード同一）。指定Windows Anaconda plant-shuttle Python3.14.10、合計413は別工程合計。PR20別案未採用保全。
V-E保存画像/NPZ確認ツールと計画を作成。docs/vision_evaluation_plan.md参照。4合成試験・実モデル・実NPZ未実測。新PRマージ未承認。best.pt二個同一SHA報告、双方保全。root camera_params.npzあり。実機精度、校正有効化、撮影鮮度、混在ボード、新規花登録、統括未完。T09 M1/M2、N1、停止手段、周期監視、新環境ARM証拠、帰還経路未解決。
次：指定環境で新規試験、既存NPZ構造確認、信頼済みbest.ptの保存画像評価（初回1枚は動作確認）。人が正解ラベルを用意して実精度評価。カメラ以降は別承認。AGV内部別担当。実機前の安全ゲート・必要独立レビュー維持。
承認：PR23結果記録・条件付きマージ、V-E計画・保存画像検出/描画/NPZ確認・自己レビュー・文書・commit/push/PR。実機接続操作、ローカル削除移動、再学習、安全条件/実機精度基準確定、AGV内部、新PRマージ対象外。
