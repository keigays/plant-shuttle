# 開発再開ガイド（最新要約）
2026-12-03。main基準109f08b3c0853372b7b4563b2f9bf65fefd4aec4、PR23マージ済み。作業ブランチ feature/vision-evaluation。最新HEAD/PRはGitHub照合。AGENTS.md→本書→対象仕様。
PR16アーム無接続333件、PR19 V-A21件、PR21 V-B23件、PR22 V-C22件、PR23 V-D14件成功（51cce013b13d308739dbe1ffe89d2ae0fefbf046、0.084秒、ExitCode0、記録後コード同一）。指定Windows Anaconda plant-shuttle Python3.14.10、合計413は別工程合計。PR20別案未採用保全。
V-E保存画像/NPZ確認ツールと計画を作成。docs/vision_evaluation_plan.md参照。4合成試験・実モデル・実NPZ未実測。新PRマージ未承認。best.pt二個同一SHA報告、双方保全。root camera_params.npzあり。実機精度、校正有効化、撮影鮮度、混在ボード、新規花登録、統括未完。T09 M1/M2、N1、停止手段、周期監視、新環境ARM証拠、帰還経路未解決。
次：指定環境で新規試験、既存NPZ構造確認、信頼済みbest.ptの保存画像評価（初回1枚は動作確認）。人が正解ラベルを用意して実精度評価。カメラ以降は別承認。AGV内部別担当。実機前の安全ゲート・必要独立レビュー維持。
承認：PR23結果記録・条件付きマージ、V-E計画・保存画像検出/描画/NPZ確認・自己レビュー・文書・commit/push/PR。実機接続操作、ローカル削除移動、再学習、安全条件/実機精度基準確定、AGV内部、新PRマージ対象外。

## V-E1/E2 実測記録（2026-12-03）
ユーザー提供ログ：HEAD 5ddb21ec43f424ac33e45066efc182d64ee86d7e、Windows Anaconda plant-shuttle Python 3.14.10、-m unittest discover -s tests -p test_vision_evaluation.py -v、4/4成功、0.085秒、ExitCode 0、1回。累計417件は別工程合計。保存画像の初回flower指定はクラス不一致でExitCode1、画像未生成。model.names実測 {0: Back_of_SBflower, 1: Front_of_SBflower, 2: pistil}。pistil指定に変更し再実行、CPU、confidence 0.5、flower1.jpg 1254x1254、画像SHA256 d3c47352a0ca8359c23b244aebe978d5a197f9dbe78f3649f6da845901122fcf、モデルSHA256 5113104a49785a922c1de0fda0158b5c5ad190363dde647ad2ca258490a35499、12検出、ExitCode0、PNG生成確認。平均信頼度 0.86707032、最小0.7792937755584717、最大0.9222726225852966。正解ラベルなし、精度・再現率・中心誤差未評価。検出番号は永続花IDではない。pistilのbbox中心を受粉位置候補として採用する方針をユーザー承認（物理精度・真の接触点未確認）。裏表クラスによる回転判断は未確定。
NPZ構造確認成功、SHA256 c45d695ac6e203911574b2e2634a22b811a949210f969851302d305d37a65012、1280x720、K=[[1035.3662183663998,0,609.4179067148345],[0,1034.5721746174386,363.84144074193483],[0,0,1]]、D=[0.03873438847385905,-0.039081672465755384,0.003480896805457501,-0.00019793036833674042,-0.009448378842988915]、RMS 0.5961254312519811 px。device_identity unverified、physical_acceptance not_evaluated。保存画像の解像度は校正と異なるため歪み補正/XYZ推定していない。
承認：結果/方針記録、条件付きPR24マージ、リアルタイム検証ツール・GPU指定・枠/中心/信頼度/FPS/歪み補正表示・文字改善、自己レビュー・文書・commit/push/PR。実カメラ起動、アーム/AGV、再学習、ローカル削除移動、安全/実機精度基準確定、新PRマージ対象外。
