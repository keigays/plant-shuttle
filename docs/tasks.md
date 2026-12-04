# 開発タスク（最新要約）
2026-12-02。旧タスク・ゲート原文は [archive/tasks_20261202.md](archive/tasks_20261202.md) に保全（旧相対リンクは元のdocs/基準）。既存要件・安全ゲート・試験条件は変更しない。詳細は各仕様・判断台帳。
| ID | 作業 | 現状 |
|---|---|---|
| T01 | 基本設計・共通型レビュー | main反映 |
| T02 | 共通型実装・試験 | main反映 |
| T03 | 通信詳細設計 | main反映（実機別ゲート） |
| T04 | モック通信 | main反映 |
| T05 | 可動範囲・安全管理 | main反映（物理保証なし） |
| T06 | アーム制御 | main反映（モック） |
| T07 | 受粉経路 | main反映（モック） |
| T08 | アーム統括 | main反映（モック） |
| T09 | 無接続/単体実機検証 | 無接続完了、実機未完 |
| T10 | 画像・AGV・統括統合 | 未着手 |
| T11 | 長期管理 | 未着手 |
次工程の分割案（未承認）：T09実機アダプタ設計・現物確認・段階試験、T10画像詳細設計/単体検証・AGV通信契約案・統括設計/無接続統合・実機統合。必要な承認、安全条件、チーム合意を維持。roadmap.mdとopen_questions.mdを参照。

## 2026-12-03 T10-V-A
画像設計PR #18マージ済み。V-A純粋幾何実装・試験作成、指定環境実測待ち。V-B校正、V-C画像入力/モデル/マーカー、V-D照合/ID/統括、V-E実測は未着手・別承認。T10統括本体未着手。T09実機残存、既存安全条件維持。

## 2026-12-03 V-B
PR #19 main反映（8a9ca74）、V-A実測21件成功。V-B候補校正機能・仮想試験23メソッド作成、未実測。詳細vision_calibration_implementation.md。指定環境で -m unittest discover -s tests -p test_vision_calibration.py -v を1回予定。実機・安全閾値・有効化・AGV内部・新規PRマージ対象外。既存試験結果保持。

## 2026-12-03 V-C
PR #21 main反映（6f673d2）、V-B 23/23成功。PR #20未採用・保全。V-C画像取得/YOLO/ArUco候補実装、合成試験22メソッド、未実測。詳細vision_observation_implementation.md。指定環境で -m unittest discover -s tests -p test_vision_observation.py -v を1回予定。既存コード・安全条件不変。実機・実モデル・有効化・新PRマージ対象外。

## 2026-12-03 V-D
PR22 main反映（ce021e4）、V-C22件成功。V-D保存/合成画像の照合・巡回内ID・数値候補統合を実装、14試験未実測。指定環境で -m unittest discover -s tests -p test_vision_integration.py -v を1回予定。詳細vision_integration_implementation.md。既存コード不変、実機・安全条件・新PRマージ対象外。

## 2026-12-03 V-E準備
PR23 main反映（109f08b）、V-D14件成功。保存画像検出/描画、NPZ構造検査と実測計画を作成。4合成試験、実モデル・実NPZ未実測。指定環境で -m unittest discover -s tests -p test_vision_evaluation.py -v を予定。詳細vision_evaluation_plan.md。実機・再学習・安全/精度基準確定・新PRマージ対象外。

## 2026-12-03 V-E3準備
PR24 main反映（69ebc67）、V-E1/E2保存画像推論/NPZ構造確認成功、精度未評価。カメラ単体プレビュー・GPU指定・補正座標・FPS・表示改善を実装。8合成試験未実測、指定環境で -m unittest discover -s tests -p test_vision_live_evaluation.py -v を予定。詳細vision_live_evaluation.md。実カメラ起動・安全/精度基準確定・新PRマージ対象外。

## 2026-12-04 V-E3実機報告とV-E4準備
main 3d98c3c、ユーザー報告6/6確認、画面5.8 FPS瞬間値、6件検出（印刷写真）、信頼度0.502–0.768。det8/12中心間約4.6px、重複疑い。遠距離で検出困難との報告、原因未確定。カメラ同一性・平均FPS・精度未評価。新規比較CLIは保存画像、距離手入力、imgsz/conf比較、重なり候補報告、原本保全。ArUco CLIは明示ボードJSON、ID/角点番号/XYZ/回転ベクトル/軸、A/B原画像と姿勢保存。新規実機起動・再学習・校正変更・アーム/AGV・新PRマージ禁止。5合成テスト未実行。実測比較未実施。詳細docs/vision_marker_comparison.md。

## 2026-12-04 PR26試験結果
ユーザー実測 HEAD 5140e599a3e83a7fe0f78e0d2c7b8197d325eeca、Windows Anaconda plant-shuttle Python3.14.10、-m unittest discover -s tests -p test_vision_marker_comparison.py -v、5/5成功、0.082秒、ExitCode0、1回。累計430は別工程合計。既存実カメラプレビューconf0.25で近い印刷写真3検出（0.508/0.489/0.472）、遠い写真1検出（0.267）、両画面6.0 FPS瞬間値。距離mm、原画像、正解ラベルなし。低い閾値でも検出漏れ、原因未確定。ユーザー承認：記録、条件付きPR26マージ、推論サイズ切替、全3クラス表示、Sキー原画像保存、設定比較、試験・自己レビュー・文書・commit/push/PR。再学習・校正変更・アーム/AGV操作・新PRマージ・新規プログラム実機起動禁止。

## 2026-12-05 最新追補
花認識性能改善を最優先（P07、Q08）。PR26反映、430件段階別成功。認識比較・データ監査を実装、8合成試験未実行。現状・承認はHANDOFF.md、詳細vision_recognition_diagnostics.md。旧記述は当時の履歴。実機・再学習・校正変更・新PRマージ対象外。

## PR27 初版実測と修正（2026-12-05）
対象59a2b3d8db15322edb86df2c0b65eac664e4986b、指定環境Python3.14.10。認識診断6/6成功0.100秒ExitCode0。データ監査初回2件ModuleNotFoundError yaml（0.028秒ExitCode1）、pip show PyYAML未検出、pip check問題報告なし。ユーザーによる依存追加後2/2成功0.165秒ExitCode0（PyYAML版未報告）。旧段階合計438件、同一一括試験ではない。実データ監査は絶対path拒否で失敗。設定はtrain/images、valid/images、test/images、3クラス、ローカル絶対pathは記録しない。修正：明示rootを正としYAML pathは無視、相対splitだけroot内へ解決、先頭../の既知形式のみroot内別名として扱う。外部split拒否、原設定不変。データ監査4件（既存2＋追加2）再実測待ち、認識6件コード不変のため反復不要。実データ集計未取得。PR27未マージ、実機・再学習・校正変更禁止。

## 2026-12-05 PR27 修正版実測・実データ集計
対象 b5e8fcf95e547cf7341554c8003c0f267001abb2。指定環境で test_dataset_audit.py 4/4成功、0.079秒、ExitCode0。認識診断6/6は59a2b3dで実測済み、コード同一。段階別累計440件（同時回帰ではない）。実データ監査成功、全661枚640x640。train621枚、裏468/表1050/pistil1059、val38枚、裏25/表72/pistil72、test2枚、裏0/表7/pistil7。総ラベル2760。pistil短辺min/median/max px: train13/56/230、val23/52.5/159.5、test32/47/64.5。train幅16.5/65/246、高さ13/62/252、面積比中央値0.00997802734375。issues空、分割間完全一致画像なし。明示root優先・yaml path無視を確認。ラベル意味、近似重複、実環境精度未評価。テスト2枚のみで十分な性能評価不可。ユーザー承認：結果記録、条件付きPR27マージ、USBカメラ単体新診断起動・3クラス/サイズ/原画像実測、保存画像比較、10px刻み分布追加・試験・文書・commit/push/PR。再学習、校正変更、アーム/AGV、既存ファイル削除移動、新PRマージは禁止。自己レビュー：既存運用コード変更なし、読み取り専用監査、診断のみ。実推論・GUI・GPU負荷・同期処理の停止性は未検証。独立レビューなし。

## 10px刻み分布（2026-12-05）
PR27 main反映2562bc7。pistilの推論640換算短辺を0以上10未満、10以上20未満…の半開区間で分割別に集計。空区間も表示、対象なしは空配列。既存統計を維持。追加試験2件、監査スイート計6件未実行。認識6件は変更なし。実データ分布未取得。新PRマージ禁止。ライブ/保存画像比較はPR27 mainの既存CLIで承認済み。実機起動は人のPCでのみ実施、アーム/AGV禁止。
