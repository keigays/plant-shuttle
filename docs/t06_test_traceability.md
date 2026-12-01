# T06 仕様・試験対応表

最新実測対象：`888edfc2547d3baeff3f3bc2fd9a39c59bf4422d`。CT38＋CI12の全50仕様を照合。全回帰294件・追加反復552件が成功。表は対応試験と実測に基づく自己レビュー。独立レビュー未実施。

略号：I=tests/test_arm_controller_integration.py、M=tests/test_arm_controller.py、A=tests/test_t06_standby_evidence.py、B=tests/test_t06_close.py、AC=tests/test_arm_communication.py、MC=tests/test_mock_communication.py、WS=tests/test_workspace.py、IL=tests/test_motion_interlock.py、SM=tests/test_safety_manager.py、R05=tests/test_t05_review_regressions.py。IDはtest_以降のメソッド名の識別部分。番号範囲は該当suite内。

| 仕様 | 対応試験 | 確認条件 | 静的判定 |
|---|---|---|---|
| CT-01 |I:CT01_CT03; WS01; I:D13 |構築無I/O・grantなし。import単独はWSで補助、別プロセスimport時のworker生成・実機ライブラリ読込なし | 補完試験実測成功 |
| CT-02 | M:CT02; I:CT01_CT03 | 不正値・型・policy欠落・実機mode | 対応 |
| CT-03 |I:CT01_CT03; SM:T05_integrated_mode; WS27; R05-02; I:D14 |依存不一致・legacy・policy差異、同一revision別policy登録拒否 | 補完試験実測成功 |
| CT-04 | I:CT04; CI07; D02 | 無券・旧券・AGV券・目的違い、owner保持 | 対応 |
| CT-05 | I:CI04_CT05; B16; SM15 | 同時通常操作拒否、停止割込み | 対応 |
| CT-06 | I:CI01_CT06_CT10 | 設定同一tokenのpending/完了→待機 | 対応 |
| CT-07 | I:CT07 | 接続False/None/例外、再試行なし | 対応 |
| CT-08 |I:CT08; I:D15 |位置基準なし、接続・移動なし、経路証拠単独欠落 | 補完試験実測成功 |
| CT-09 | I:CT09; D05 | 設定失敗・不明・期限切れ | 対応 |
| CT-10 | I:CI01_CT06_CT10 | 再接続なし | 対応 |
| CT-11 | I:CT11; D03 | 正常・MOVING・fault・None・切断 | 対応 |
| CT-12 |I:CI03A_CT12_CT13_CT23; D07; WS09; I:D16 |後半障害物・範囲外・不明、check_path範囲外のUNREACHABLE | 補完試験実測成功 |
| CT-13 | I:CI03A_CT12_CT13_CT23 | 幾何拒否、未受理、ラッチなし | 対応 |
| CT-14 | I:CT14; D07; D11; CI03C | 不明・承認拒否・期限失効 | 対応 |
| CT-15 |I:CT15_CI04; WS27; IL25-28,34; R05-02; I:D17,D21 |世代・姿勢・policy・環境変化の拒否、承認後環境・policy・姿勢変更 | 補完試験実測成功 |
| CT-16 | I:CI02; CT21; D06; CI01 | 逐次送信、同一token、poll上限 | 対応 |
| CT-17 | I:CI02; CI01; CT29_CT30 | 完了・停止・受理True | 対応 |
| CT-18 |I:CI06_CT18; D10; AC; R05-02; I:D18 |完了後MOVING、姿勢不正・faultは下位試験で補助、完了応答後姿勢不一致・fault | 補完試験実測成功 |
| CT-19 | I:CT19_CI11; D01; CT15_CI04 | 明確拒否・受理不明・受付後flag競合 | 対応 |
| CT-20 | I:CT20; D12; CT21; CI12 | token後失敗・例外・不明、suffix禁止 | 対応 |
| CT-21 | I:CT21; D04; D05; D09; CI12 | 期限境界・停止時計・poll上限 | 対応 |
| CT-22 | I:CI12; D04; SM24; R05-08 | backend期限・Future・monitor | 対応 |
| CT-23 | I:CI03A_CT12_CT13_CT23 | 事前拒否・空results・送信なし | 対応 |
| CT-24 | I:CI03B_CT24; CI03C; D12 | 実姿勢による途中拒否・失効・完了保持 | 対応 |
| CT-25 | A03; I:D08; CI01 | 姿勢不一致・predicate例外/非bool | 対応 |
| CT-26 | A04,A05,A08,A10,A14,A15 | session/ticket/env/policy/時刻/期限/完了revision | 対応 |
| CT-27 | A06,A07,A12,A13; I:CI08 | 登録競合・移動無効化・再利用禁止 | 対応 |
| CT-28 | A01,A06,A08,A09,A12; I:CI07 | release・期限・AGV開始・切断・revoke | 対応 |
| CT-29 | I:CT29_CT30; CT20 | 帰還失敗・確定結果保持 | 対応 |
| CT-30 | I:CT29_CT30; B07,B17,B18; SM12-15 | 停止確認・隔離・台帳 | 対応 |
| CT-31 | B01-05,B15,B18,B19 | 所有者条件・未解消AGV・正常終了 | 対応 |
| CT-32 |B05,B06; B20 |AGV先とclose先、close先Event、AGV先行のEvent付き競合 | 補完試験実測成功 |
| CT-33 | B07-09,B12,B13,B15,B17,B19 | 停止不明・切断異常・期限・隔離 | 対応 |
| CT-34 | AC38件; MC6件; IL37件; SM44件 | 既存API回帰 | 対応 |
| CT-35 | M:CT35 | 型・frozen・終端組合せ | 対応 |
| CT-36 | M:CT36 | 型・frozen・prefix・件数・理由 | 対応 |
| CT-37 |B01,B02,B10-14,B17,B18; B21 |shutdown条件、join異常、待機期限、再利用、開始済み切断待機後のjoin残時間 | 補完試験実測成功 |
| CT-38 | B01,B02,B04,B07,B08,B14,B16 | 再close・純粋拒否・失敗後再利用 | 対応 |
| CI-01 | I:CI01_CT06_CT10; CI07; A02 | 接続設定待機release・AGV条件 | 対応 |
| CI-02 | I:CI02; D06 | 両目的2区間・逐次・待機帰還は実測成功。区間別のMOVING・停止姿勢・完了照会token順を追加検査 | 強化後も実測成功 |
| CI-03 | I:CI03A,CI03B,CI03C | 固定障害物・実姿勢変化・失効 | 対応 |
| CI-04 | I:CI04_CT05; CT15_CI04; D01; SM:T05_integrated_revoke | 受付前/後・通信中の競合、停止優先 | 対応 |
| CI-05 |I:D04; D09; CI12; CT21; I:D19 |pending期限・遅延submit・有限終了、遅延completion応答 | 補完試験実測成功 |
| CI-06 | I:CI06_CT18; D10 | 完了後停止不能・待機証拠なし | 対応 |
| CI-07 | I:CI07; A12; D02 | AGV開始後無効化・旧券拒否 | 対応 |
| CI-08 | I:CI08; A06 | 登録前とpredicate中の競合 | 対応 |
| CI-09 | B01-19 | 正常終了・両順序・異常・期限 | 対応 |
| CI-10 |I:CI10; CI08; SM15; I:D20 |公開競合・停止共有、終端公開競合と複数停止要求共有 | 補完試験実測成功 |
| CI-11 | I:CT19_CI11; D01; D10; CT15_CI04 | 接触phaseの受理可能性 | 対応 |
| CI-12 | I:CI12; D04; D09; SM:R05_06 | 上位期限・停止時計・遅延応答 | 対応 |

## レビュー指摘
- R06-D01 重要：accept_commandの台帳登録とworkerのaccepted flag設定の間の期限超過で受理可能性がFalseになる競合。共有台帳照会で修正。D01でEventにより検証済み。
- R06-D02 重要：旧要求の期限超過が新ownerを失効させる経路。所有者と受付台帳の照合を先行。D02は合成済み旧要求による境界単体試験で、実workerのrelease競合はR05-07等で補助する。修正後は6ba9a4fおよびfb5e879で実測成功。
- 独立AIレビュー未実施。
- T08のAGV終了証拠再取得、実機の物理停止・工具/リンク掃引・安全値は対象外。

## 初回実行計画（履歴）
指定Anaconda Python 3.14.10で11ファイルを明示実行。予定283件。追加反復はAC38/IL37/SM44/I35を各3回、計462件、合計745件予定。各実行のRan/OK/ExitCode、環境、HEADを確認。テスト失敗・不足条件が残る間はT06完了保留。実機・main直接変更・PRマージ禁止。

## D補完の試験準備（履歴、2026-12-02）
6ba9a4fの283件＋462回反復、745件すべて成功（指定環境、23実行OK）。D13〜21、B20〜21を追加し、上表の10部分項目を補完する試験を用意した。追加条件は未実測のため合格ではない。修正後の全回帰予定294件（I44/B21、他は不変）。AC38/IL37/SM44/I44/B21を各3回反復＝552件、合計846件予定。Bも今回新たに反復対象とする。CT-01は隔離import時のthreadと対象ライブラリの検査であり任意の全副作用の証明ではない。D17/D21は変更後に旧承認を送信しないことを確認する。B21はshutdown単体の期限でありclose全体の独立停止期限とは区別する。独立レビューなし、実機なし、T06完了判定保留。

## T06-D 補完後の実測と最終自己レビュー（2026-12-02）
`fb5e879a3d1b7868ccef775e3b14f0c5bda136e9` は指定環境で全回帰294件、追加反復552件、計846件成功（26実行すべてOK / ExitCode 0）。D13〜21・B20〜21の11試験が個別に成功。CT-01〜38・CI-01〜12の50行をテスト内容と照合した。CI-02は両目的の正常完了と送信順を既存テストで確認済みだが、区間ごとのMOVING観測、次区間送信前の停止姿勢観測、完了照会のtoken順を直接検査するため、既存CI-02にアサーションを追加した（`687d58f788ce77f2408e94fc05b193431b444d1a`、製品コード変更なし）。強化後の試験は未実行。独立レビューは未実施。T06-Dは指定環境の再回帰・再反復確認まで保留。T08のAGV終了証拠再取得と実機検証は後工程。

## T06-D 再実測・モック検証完了（2026-12-02）
実測対象 `888edfc2547d3baeff3f3bc2fd9a39c59bf4422d`。ユーザー提供のPowerShellログでWindowsの指定Anaconda環境 `plant-shuttle` の `sys.executable` とPython 3.14.10、対象HEADを確認。全回帰294件・追加反復552件、計846件成功。26実行すべてOK / ExitCode 0。強化後のCI-02は全回帰で個別にok、Controller統合44件の3回反復も成功。CT-01〜38・CI-01〜12の全50仕様について、対応試験の照合とモック実測によるT06-Dを完了と判定。独立レビュー未実施。実機検証とT08のAGV終了証拠再取得は後工程。
