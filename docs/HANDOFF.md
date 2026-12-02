# 開発再開ガイド（最新要約）
2026-12-03。main基準69ebc67081f8f28d5d4097ccca141b0c294bc203、PR24マージ済み。作業ブランチ feature/vision-live-evaluation。最新HEAD/PRはGitHub照合。AGENTS.md→本書→対象仕様。
PR16アーム無接続333件、PR19 V-A21件、PR21 V-B23件、PR22 V-C22件、PR23 V-D14件、PR24 V-E準備4件成功（5ddb21ec43f424ac33e45066efc182d64ee86d7e、0.085秒、ExitCode0）。指定Windows Anaconda plant-shuttle Python3.14.10、累計417は別工程合計。PR20別案未採用保全。
V-E1実モデルCPU保存画像1枚でpistil12検出（平均信頼度0.86707032、精度ではない）。初回flower不一致エラーも記録。クラス3種Back_of_SBflower/Front_of_SBflower/pistil、受粉位置候補はpistilのbbox中心と承認。V-E2 NPZ構造確認成功1280x720 RMS0.5961254312519811、機器同一性/物理精度未確認。詳細test_results.md。モデル/校正資産保全。
V-E3カメラ単体プレビュー実装、8合成試験未実測。vision_live_evaluation.md参照。実カメラ起動未承認、新PRマージ未承認。実機精度、校正有効化、真正撮影鮮度、硬期限、混在ボード、新規花登録、統括未完。T09 M1/M2、N1、停止手段、周期監視、新環境ARM証拠、帰還経路未解決。
次：指定環境で新規試験、結果記録とマージ承認、カメラ単体試験の別承認。実機前の安全ゲート/必要独立レビュー維持、AGV内部は別担当。
承認：PR24結果記録・条件付きマージ、pistil方針、カメラ単体検証ツール/GPU/表示/補正/FPS・自己レビュー・文書・commit/push/PR。実カメラ起動、アーム/AGV操作、再学習、ローカル削除移動、安全/実機精度基準確定、新PRマージは禁止。
