# 開発再開ガイド（最新要約）
2026-12-03。main基準ce021e4374f33bb065882ccc356b30f8e621dae1、PR22マージ済み。作業ブランチ feature/vision-integration。最新HEAD/PRはGitHub照合。AGENTS.md→本書→対象仕様。人向け日本語説明・承認末尾。
## 現在地
PR16 T01–09無接続333件成功、PR19 V-A21件、PR21 V-B23件、PR22 V-C22件成功（14d2b15e74097dc3c4307551b1247035c8daedb5、0.121秒、ExitCode0、記録後コード同一）。指定Windows Anaconda plant-shuttle Python3.14.10。累計399は別工程合計。PR20別案未採用保全。T09実機M1/M2、N1、停止手段、周期監視、新環境ARM証拠、帰還経路未解決。
V-Dは保存/合成観測の照合・巡回内ID・数値座標候補統合、14試験準備、未実測。vision_integration_implementation.md参照。新PRマージ未承認。実機・実モデル・実時間鮮度・校正有効化・安全許可・統括未完。ローカルbest.pt同一内容2個保全、root camera_params.npz、datasetあり。削除移動なし。
## 次
指定環境で新規試験1回→結果記録とマージ承認。V-E保存画像/信頼済みモデル評価、カメラ単体精度測定計画を優先。実機は別承認、安全ゲート維持。AGV内部は別担当。必要独立レビュー維持。
## 承認
PR22結果記録・条件付きマージ、V-D照合/ID/画像統括・仮想試験・自己レビュー・文書・commit/push/PR承認。新規PRマージ、実機接続操作、ローカル削除移動、安全値確定、AGV内部は対象外。

## V-D実測確認（2026-12-03）
ユーザー提供ログ：HEAD 51cce013b13d308739dbe1ffe89d2ae0fefbf046、Windows Anaconda plant-shuttle Python 3.14.10、-m unittest discover -s tests -p test_vision_integration.py -v、14/14成功、0.084秒、ExitCode 0、1回、追加反復なし。仮想統合のみ、実モデル・撮影鮮度・実機精度・安全・新規花登録は未確認/未完。ユーザーは結果記録、条件付きPR23マージ、V-E保存画像検証/表示/NPZ確認/計画・自己レビュー・文書・commit/push/PRを承認。実機接続操作・ローカル削除移動・再学習・安全条件と実機精度基準確定・AGV内部・新PRマージは禁止。
