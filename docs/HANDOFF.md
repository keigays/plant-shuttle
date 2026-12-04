# 開発再開ガイド（最新要約）
2026-12-03。PR #25の試験済みコード722b7d132f705a106072d9037a688373ebf0e134。結果記録後に条件付きマージする段階。再開時はGitHubの実際のmain HEADとPR25の状態を必ず照合し、本書の記述だけでマージ済みと判断しない。AGENTS.md→本書→対象仕様、progress/tasks/decisions関連箇所。新チャットでもGitHubを正本とする。
## 目的と分担
プラントシャトル：育成ステーションと受粉ステーションをAGVが植物台を持ち上げて往復、固定カメラとDOBOT Magician V2で造花への模擬受粉。2027年2月上旬完成目標、2月下旬発表。AGV内部はチームメンバー、本人＋AIは画像/アーム/システム統括。PC各ステーション。詳細project_overview.md、roadmap.md、open_questions.md、vision_design.md、agv_interface_proposal.md。安全・要求変更・TBDは人の承認。
## 現在地と証拠
PR16 アーム無接続333件（3015660）、PR19 V-A21件、PR21 V-B23件、PR22 V-C22件、PR23 V-D14件、PR24 V-E準備4件、PR25 V-E3準備8件成功。累計425は別工程の合計で一括実行ではない。指定Windows Anaconda plant-shuttle Python3.14.10。最新8件0.088秒 ExitCode0。PyTorch2.14.1+cu126、CUDA True、RTX4050 Laptop GPU認識済み、GPU実推論未測定。PR20校正別案は未採用・保全。過去試験の証拠はtest_results.md、判断はdecisions.md。
V-E1 保存画像flower1.jpg 1254x1254でCPU、confidence0.5、pistil12検出、平均信頼度0.86707032（精度でない）、画像出力成功。モデルクラスはBack_of_SBflower/Front_of_SBflower/pistil。pistil bbox中心を受粉候補に使用する方針承認済み。正解ラベルとの比較未実施。V-E2 root camera_params.npz構造確認成功1280x720 RMS0.5961254312519811、機器同一性・実精度未確認。best.ptとruns/flower/train_300/weights/best.ptは同じSHA256、両方保全。資産はローカル/Git除外、画像原本・モデル・校正データを無断アップロード/削除しない。
## 次の人の作業（学校）
USBカメラ単体試験はユーザー承認済み、学校で使用可能。まだ起動/実測していない。アーム/AGVは非動作・接続不要。同じ校正時カメラ、レンズ設定、1280x720を確認。カメラ番号は現物で確認（旧実験の1は候補のみ）。vision/evaluate_live.pyのCLIを使用、cuda:0、pistil、試行用confidence0.5。数値逆投影許容差と診断期限は実験設定であり安全/物理合否基準ではない。下記手順はvision_live_evaluation.mdにも追記。映像、検出、raw/corrected、FPS近似表示、終了とカメラ解放を確認し、画面/ログ、カメラ同一性、照明/対象/解像度、エラーを報告。Q/Escで終了、ハング時は診断を中断し旧画像を根拠にしない。同期read/推論の硬期限と真の撮影鮮度は保証されない。アーム座標・動作許可なし。
## 残り
V-E4 ArUco実測、E5 2視点XYZ独立測定、E6 外部校正、校正有効化、混在ボード、新規花ID登録/日跨ぎ、真正鮮度、統括連携。T09 M1/M2、N1、現場停止手段、周期監視、新環境ARM証拠、帰還経路未解決。実機アーム前に必要独立レビュー・安全ゲート。AGV内部は別担当。カメラ待ちの間の新規アーム/統括開発は別承認。
## 承認範囲
今回：8件/GPU結果記録、条件付きPR25マージ、カメラ単体接続起動・GPU推論/FPS/表示確認。対象外：アーム/AGV操作、再学習、ローカル削除移動、安全条件・実機精度基準確定。新規実装は承認されていない。報告は人向け日本語、AI詳細はGitHub、承認は末尾。Claude Codeは必要な独立レビューに限定。同一試験反復は不要、必要な安全試験は省かない。

## 2026-12-04 V-E3実機報告とV-E4準備
main 3d98c3c、ユーザー報告6/6確認、画面5.8 FPS瞬間値、6件検出（印刷写真）、信頼度0.502–0.768。det8/12中心間約4.6px、重複疑い。遠距離で検出困難との報告、原因未確定。カメラ同一性・平均FPS・精度未評価。新規比較CLIは保存画像、距離手入力、imgsz/conf比較、重なり候補報告、原本保全。ArUco CLIは明示ボードJSON、ID/角点番号/XYZ/回転ベクトル/軸、A/B原画像と姿勢保存。新規実機起動・再学習・校正変更・アーム/AGV・新PRマージ禁止。5合成テスト未実行。実測比較未実施。詳細docs/vision_marker_comparison.md。

## 2026-12-04 PR26試験結果
ユーザー実測 HEAD 5140e599a3e83a7fe0f78e0d2c7b8197d325eeca、Windows Anaconda plant-shuttle Python3.14.10、-m unittest discover -s tests -p test_vision_marker_comparison.py -v、5/5成功、0.082秒、ExitCode0、1回。累計430は別工程合計。既存実カメラプレビューconf0.25で近い印刷写真3検出（0.508/0.489/0.472）、遠い写真1検出（0.267）、両画面6.0 FPS瞬間値。距離mm、原画像、正解ラベルなし。低い閾値でも検出漏れ、原因未確定。ユーザー承認：記録、条件付きPR26マージ、推論サイズ切替、全3クラス表示、Sキー原画像保存、設定比較、試験・自己レビュー・文書・commit/push/PR。再学習・校正変更・アーム/AGV操作・新PRマージ・新規プログラム実機起動禁止。
