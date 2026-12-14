# 開発進捗（最新要約）
2026-12-02。現在地・再開手順は [HANDOFF.md](HANDOFF.md)。旧進捗の原文は [archive/progress_20261202.md](archive/progress_20261202.md) に保全（旧相対リンクは元のdocs/基準）。実測はtest_results.md、判断はdecisions.md。
| 領域 | 現状 |
|---|---|
| T01–T08 | 無接続範囲main反映済み。安全・統合残存課題あり |
| T09無接続 | PR #16マージ済み、333件成功、限定再レビュー可 |
| T09実機 | 未完、実機動作未承認、停止手段未確認 |
| 画像処理 | 実験コードあり、詳細設計・XYZ・外部校正・精度検証未完。asset_inventory.md |
| T10 | 統括/画像/AGV統合の詳細設計・実装未着手 |
| T11 | 長期管理未着手 |
| AGV内部 | 別担当、最新実装状況未確認 |
管理整備のみ今回承認。次工程は別承認。実機・物理安全の認定なし。

## 2026-12-03 設計文書（作業ブランチ）
PR #17はmain反映済み。画像クラス図・詳細設計/テスト仕様、環境校正設計、実機通信詳細設計/テスト仕様、AGV契約案を専用文書PRにまとめる。最新PR状態はGitHub照合。実装・試験・実機なし。画像詳細設計はレビュー/承認待ち、AGV契約はチーム未合意、実機方式・安全条件未確定。ローカル資産の一覧取得待ち。HANDOFF.mdを参照。

## 2026-12-03 V-A 座標計算基盤
PR #18マージ済み（1bc90c7）。専用ブランチfeature/vision-geometryに純粋共通型・座標変換・2光線推定・合成試験を実装。新規試験未実測、マージ未承認。詳細vision_geometry_implementation.md / HANDOFF.md。カメラ・YOLO・ArUco・実機安全・AGV内部は未変更。ユーザー報告でbest.pt/NPZのローカル存在確認、内容未確認。

2026-12-03 ユーザー実測: HEAD 2b598b486670610e65b731dcd55298ae1f083a02、Windows Anaconda plant-shuttle Python 3.14.10、-m unittest discover -s tests -p test_vision_geometry.py -v、21/21成功、0.048秒、ExitCode 0、1回、追加反復なし。実機精度・安全は未確認。best.ptとruns/flower/train_300/weights/best.ptのSHA256一致、両方保全。ユーザーは記録後のPR19マージとV-B実装・試験・PR作成を承認、新規PRマージは対象外。

## 2026-12-03 V-B
PR #19 main反映（8a9ca74）、V-A実測21件成功。V-B候補校正機能・仮想試験23メソッド作成、未実測。詳細vision_calibration_implementation.md。指定環境で -m unittest discover -s tests -p test_vision_calibration.py -v を1回予定。実機・安全閾値・有効化・AGV内部・新規PRマージ対象外。既存試験結果保持。

## V-B実測確認（2026-12-03）
ユーザー提供ログ：HEAD f740348422edc5e00268ecaba9be640d94baeeb5、Windows Anaconda plant-shuttle Python 3.14.10、-m unittest discover -s tests -p test_vision_calibration.py -v、23/23成功、0.339秒、ExitCode 0、1回、追加反復なし。PR #21を採用。別案PR #20 (471fb38) は未試験・未採用、変更/閉鎖せず保全。候補校正のみで実機精度・有効化・安全は未確認。ユーザーは結果記録、条件付きPR21マージ、V-C実装・仮想試験・文書・commit/push/PRまで承認。新PRマージ・実機・安全値確定は対象外。

## 2026-12-03 V-C
PR #21 main反映（6f673d2）、V-B 23/23成功。PR #20未採用・保全。V-C画像取得/YOLO/ArUco候補実装、合成試験22メソッド、未実測。詳細vision_observation_implementation.md。指定環境で -m unittest discover -s tests -p test_vision_observation.py -v を1回予定。既存コード・安全条件不変。実機・実モデル・有効化・新PRマージ対象外。

## V-C実測確認（2026-12-03）
ユーザー提供ログ：HEAD 14d2b15e74097dc3c4307551b1247035c8daedb5、Windows Anaconda plant-shuttle Python 3.14.10、-m unittest discover -s tests -p test_vision_observation.py -v、22/22成功、0.121秒、ExitCode 0、1回、追加反復なし。模擬カメラ/モデル・合成画像のみ。実モデル・撮影鮮度・実機精度・安全は未確認。ユーザーは結果記録、条件付きPR22マージ、V-D照合/ID/統括・仮想統合試験・文書・commit/push/PRを承認。新PRマージ・実機・安全値確定・ローカル削除移動・AGV内部は対象外。

## 2026-12-03 V-D
PR22 main反映（ce021e4）、V-C22件成功。V-D保存/合成画像の照合・巡回内ID・数値候補統合を実装、14試験未実測。指定環境で -m unittest discover -s tests -p test_vision_integration.py -v を1回予定。詳細vision_integration_implementation.md。既存コード不変、実機・安全条件・新PRマージ対象外。

## V-D実測確認（2026-12-03）
ユーザー提供ログ：HEAD 51cce013b13d308739dbe1ffe89d2ae0fefbf046、Windows Anaconda plant-shuttle Python 3.14.10、-m unittest discover -s tests -p test_vision_integration.py -v、14/14成功、0.084秒、ExitCode 0、1回、追加反復なし。仮想統合のみ、実モデル・撮影鮮度・実機精度・安全・新規花登録は未確認/未完。ユーザーは結果記録、条件付きPR23マージ、V-E保存画像検証/表示/NPZ確認/計画・自己レビュー・文書・commit/push/PRを承認。実機接続操作・ローカル削除移動・再学習・安全条件と実機精度基準確定・AGV内部・新PRマージは禁止。

## 2026-12-03 V-E準備
PR23 main反映（109f08b）、V-D14件成功。保存画像検出/描画、NPZ構造検査と実測計画を作成。4合成試験、実モデル・実NPZ未実測。指定環境で -m unittest discover -s tests -p test_vision_evaluation.py -v を予定。詳細vision_evaluation_plan.md。実機・再学習・安全/精度基準確定・新PRマージ対象外。

## V-E1/E2 実測記録（2026-12-03）
ユーザー提供ログ：HEAD 5ddb21ec43f424ac33e45066efc182d64ee86d7e、Windows Anaconda plant-shuttle Python 3.14.10、-m unittest discover -s tests -p test_vision_evaluation.py -v、4/4成功、0.085秒、ExitCode 0、1回。累計417件は別工程合計。保存画像の初回flower指定はクラス不一致でExitCode1、画像未生成。model.names実測 {0: Back_of_SBflower, 1: Front_of_SBflower, 2: pistil}。pistil指定に変更し再実行、CPU、confidence 0.5、flower1.jpg 1254x1254、画像SHA256 d3c47352a0ca8359c23b244aebe978d5a197f9dbe78f3649f6da845901122fcf、モデルSHA256 5113104a49785a922c1de0fda0158b5c5ad190363dde647ad2ca258490a35499、12検出、ExitCode0、PNG生成確認。平均信頼度 0.86707032、最小0.7792937755584717、最大0.9222726225852966。正解ラベルなし、精度・再現率・中心誤差未評価。検出番号は永続花IDではない。pistilのbbox中心を受粉位置候補として採用する方針をユーザー承認（物理精度・真の接触点未確認）。裏表クラスによる回転判断は未確定。
NPZ構造確認成功、SHA256 c45d695ac6e203911574b2e2634a22b811a949210f969851302d305d37a65012、1280x720、K=[[1035.3662183663998,0,609.4179067148345],[0,1034.5721746174386,363.84144074193483],[0,0,1]]、D=[0.03873438847385905,-0.039081672465755384,0.003480896805457501,-0.00019793036833674042,-0.009448378842988915]、RMS 0.5961254312519811 px。device_identity unverified、physical_acceptance not_evaluated。保存画像の解像度は校正と異なるため歪み補正/XYZ推定していない。
承認：結果/方針記録、条件付きPR24マージ、リアルタイム検証ツール・GPU指定・枠/中心/信頼度/FPS/歪み補正表示・文字改善、自己レビュー・文書・commit/push/PR。実カメラ起動、アーム/AGV、再学習、ローカル削除移動、安全/実機精度基準確定、新PRマージ対象外。

## 2026-12-03 V-E3準備
PR24 main反映（69ebc67）、V-E1/E2保存画像推論/NPZ構造確認成功、精度未評価。カメラ単体プレビュー・GPU指定・補正座標・FPS・表示改善を実装。8合成試験未実測、指定環境で -m unittest discover -s tests -p test_vision_live_evaluation.py -v を予定。詳細vision_live_evaluation.md。実カメラ起動・安全/精度基準確定・新PRマージ対象外。

## V-E3 無接続試験・GPU認識確認（2026-12-03）
ユーザー提供ログ：HEAD 722b7d132f705a106072d9037a688373ebf0e134、Windows Anaconda plant-shuttle Python 3.14.10、-m unittest discover -s tests -p test_vision_live_evaluation.py -v、8/8成功、0.088秒、ExitCode 0、1回、追加反復なし。累計425件は各工程の合計。PyTorch 2.14.1+cu126、CUDA available True、NVIDIA GeForce RTX 4050 Laptop GPU、cuda:0候補。GPU認識のみ、実推論速度未測定。ユーザーは結果記録、試験済みコード不変かつ重大問題なしを条件とするPR25マージ、USBカメラ単体接続/起動・GPU YOLO・処理FPS・表示確認を承認。カメラは学校で使用可能、現時点で実測未実施。アーム/AGV操作、再学習、ローカル削除移動、安全条件/実機精度基準確定は対象外。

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

## PR28 分布実測報告（2026-12-05）
ユーザー提供ログ：指定Windows Anaconda plant-shuttle Python3.14.10、test_dataset_audit.py 6/6成功、0.105秒、ExitCode0。実データ監査成功。対象ローカルHEADの表示は未提供のため試験済みコミット同一性は未確定。pistilの640換算短辺10px刻み件数（0以上10未満から順）：train [0,24,59,94,193,231,144,94,60,39,39,25,16,10,4,4,4,2,6,5,2,2,1,1] 計1059、val [0,0,9,18,4,10,6,8,5,2,4,0,2,2,1,1] 計72、test [0,0,0,1,3,2,1] 計7。train20px未満24件2.3%、30px未満83件7.8%、40px未満177件16.7%、40以上70未満568件53.6%。issues空・分割間完全一致なし。実際の認識原因未確定。ライブCLI起動は出力先recognition_live_01既存でFileExistsError、カメラopen前に中断。既存ファイル保全、新規出力名で再試行。認識比較・GUI・実撮影未実測。PR28マージ未承認。次はローカルHEAD確認、カメラ再試行、撮影距離記録・保存画像比較。再学習・校正変更・アーム/AGV操作禁止。

## 最新 2026-12-05
PR28試験HEAD一致、6/6成功、カメラ6/6、保存画像27試行完了。詳細test_results.md（PR28同一性確認・カメラ/保存画像比較）。通常1280/conf0.25暫定検証設定承認。PR28条件付きマージ、重複対策/正解評価・テスト・記録・commit/push/PR承認。新PRマージ、再学習、校正変更、アーム/AGV、削除移動禁止。

## 2026-12-05 認識品質評価（P07/Q08）
PR28 main反映3656be9。通常1280/conf0.25暫定検証設定を定数化し保存reportの該当1試行のみを対象。新規vision/recognition_quality.pyとevaluate_quality.py、既存運用/診断CLI不変。雌しべのみ信頼度降順（同点入力順）、IoU>=0.5かつ中心距離<=小さい短辺の0.25倍を暫定重複候補として抑制、元index・抑制根拠保持、他クラス不変。連鎖結合なし。近接する別花の誤抑制/重複残存あり得るので運用使用禁止。正解は原画像SHA・解像度・全可視pistil注釈完了フラグ・各bboxと独立手入力中心。信頼度順で未対応正解最大IoU>=0.5に1対1対応、TP/FP/FN、precision/recall、中心平均/RMSE/最大px。未定義はnull。未注釈は精度未評価、空の完全注釈とは区別。IoU/中心閾値はAI選択の試験案、物理合格基準ではない。CLIは原画像/report/任意labelsを読み取り標準出力のみ。7合成試験未実測、実際の抑制・正解評価未実測。独立レビュー未実施。新PRマージ、再学習、校正変更、アーム/AGV禁止。

## PR29 無接続試験・保存画像の重複抑制実測（2026-12-05）
ユーザー実測HEAD d333e95a1ebeb0d409e9affa0b7dd8124690826f、plant-shuttle、test_recognition_quality.py 7/7、0.001秒、ExitCode0。段階別449件（一括回帰ではない）。evaluate_quality実測、原画像SHA256 3d72ffe9b4ac79b9f619a35e301f7af334849448302db12d2540955c7534d991、1280x720、full1280/conf0.25、IoU0.5/中心比0.25/照合IoU0.5。pistil9→7、元index13を8に対し抑制（IoU0.6729686029048789、距離3.1798542036706445px）、16を11に対し抑制（IoU0.6576058709468656、距離2.6842297740105687px）。残存元index 0,1,2,3,4,5,6,7,8,9,10,11,12,14,15,17,18。他クラス維持。正解注釈なし、accuracy:not_evaluated、before/after:null。重複候補の真偽・検出率・誤検出・中心誤差・物理精度未評価。PR29未マージ、マージ別承認。次は原画像に独立した全可視pistilのbbox/中心注釈を作成して比較、注釈支援GUIは追加承認。再学習・校正変更・アーム/AGV操作禁止。

## 2026-12-05 独立正解注釈（P07/Q08）
PR29 main反映3dd4d43。ユーザー承認：条件付きPR29マージ、マウス正解ラベル作成、重複前後評価、試験・自己レビュー・記録・commit/push/PR。vision/annotation.pyの純粋状態とvision/annotate_pistils.pyの保存画像GUIを分離。原画像だけ表示、予測は表示しない。1:1ピクセル表示、W/A/X/Dで上下左右パン（Sは保存）、ドラッグbbox、独立中心クリック、Uで未完了取消/直前削除、Cで全可視pistil完了の明示確認、Sで新規JSONのみ保存、Q/Esc終了。編集で確認失効。原画像SHA/解像度/完了フラグ/全pistil bbox・中心が既存evaluate_quality契約と一致。既存画像・ラベル上書き禁止、my_test_images配下、カメラ/モデル起動なし。全可視の範囲、中心判定の一貫性は人の責任、機械的に完全性を保証しない。正解なしの現時点では実精度未評価。7無接続試験作成、指定環境未実測。GUIマウス操作・DPI・パンは現物PCで検証必要、独立レビュー未実施。再学習・校正変更・アーム/AGV・新PRマージは禁止。

## PR30 試験・注釈保存実測（2026-12-05）
ユーザー提供HEAD 32be929eab94929a27b1ca7ad646283d5e4c9cf5、plant-shuttle Python3.14.10、test_pistil_annotation.py 7/7成功、0.006秒、ExitCode0。段階別累計456件（一括回帰ではない）。保存画像raw_11871.pngのGUI注釈保存成功ログ（pistil_truth_01.json）。注釈内容、全操作、DPI座標精度、正解評価結果は未確認。印刷写真での二次元認識・重複対策・画像座標誤差の比較に限定し、造花実物の認識性能・立体XYZ・受粉性能の合格根拠にはしない。次は既存evaluate_qualityで注釈付き比較。PR30未マージ、別承認必要。

## PR30 印刷写真・独立正解注釈による評価（2026-12-05）
ユーザー提供evaluate_qualityログ、原画像SHA256 3d72ffe9b4ac79b9f619a35e301f7af334849448302db12d2540955c7534d991、1280x720、full1280/conf0.25、抑制IoU0.5/中心比0.25、正解照合IoU0.5、accuracy:annotation_relative_only。正解数15。抑制前TP5 FP4 FN10、precision0.5555555555555556、recall0.3333333333333333、F1=0.4166666667。後TP5 FP2 FN10、precision0.7142857142857143、recall同値、F1=0.4545454545。両方中心平均1.5451599504305853px、RMSE1.6154359571787px、最大2.2900257272881097px。対応正解index 7,8,13,10,6、未対応0,1,2,3,4,5,9,11,12,14。元index13→8、16→11抑制、今回2件とも評価上FP。afterのprediction_indexは残存配列内indexで元indexとは異なる。正解注釈そのものは未取得・目視未確認、未対応理由未確定。単一印刷写真に限る結果、実物造花・物理中心mm・受粉性能・一般化未評価。400mmは仮値。画像・注釈は公開しない。印刷写真の比較は一区切りの候補、通常1280/conf0.25暫定設定と重複対策は診断用途に維持。実物で独立注釈付き評価が必要。PR30マージ未承認、ArUco/XYZ実測は別途許可・現物情報確認、安全ゲート維持。


## 2026-12-10 動画内部校正候補ツール
ユーザー承認：動画/ライブ自動選別、既存カメラ再利用、校正候補・評価・レポート、無接続試験、文書、専用ブランチ・commit/push/PR、USBカメラ単体検証。feature/video-calibration に vision/video_calibration.py、tests/test_video_calibration.py、docs/video_calibration.md を追加。5試験は指定環境未実行。実カメラ未実測。暫定選別閾値、角度距離の独立判定・外れ値除去・ライブ元動画保存なし。既存校正上書き/有効化、アーム/AGV操作、再学習、mainマージなし。次：指定環境で対象5試験、成功後USB単体で撮影しreport.jsonを確認。詳細・実行手順は docs/video_calibration.md。独立レビュー未実施。


## 2026-12-11 PR34 最新
実測・品質改善の詳細は docs/video_calibration.md と docs/test_results.md。初版5/5、修正版10/10実測済み。calib_04/05/06 RMS 0.9223695/0.6911181/0.6693863。品質選別・入替・時間分離評価・K安定性・AF読値監視を追加。最新16試験未実行、保存AVIでcalib_07実測待ち。物理固定/XYZ未確認、既存校正変更・アーム/AGV・再学習・マージ禁止。
