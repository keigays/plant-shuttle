# T06 ArmController テスト仕様

## モック実装の最終確認（2026-12-02）

CT-01〜38・CI-01〜12の全50仕様を対応試験と照合した。 実測対象 `888edfc2547d3baeff3f3bc2fd9a39c59bf4422d`。全回帰294件、追加反復552件が成功。自己レビュー済み、独立レビュー未実施。詳細は [仕様・試験対応表](t06_test_traceability.md) と [結果台帳](test_results.md) を参照。AGV終了後の新環境での証拠再取得はT08、実機検証はT09で扱う。

## 設計・試験計画の原記録

基準T05 main feff1d6。実機なし。指定Anaconda plant-shuttle Python 3.14.10、sys.executable確認。既存7スイート210件を個別実行し回帰。新規 tests/test_arm_controller.py と tests/test_arm_controller_integration.py を個別実行。既存技術検証スクリプトを収集しない。
## 単体・境界条件
| ID | 条件 | 期待 |
|---|---|---|
| CT-01 | import/構築 | I/O・grantなし |
| CT-02 | policy欠落、不正型、NaN/inf/bool、非正値、max_polls不正、実機モード | 拒否 |
| CT-03 | 別interlock/clock/lock、未登録・別policy、legacy MockPermit | 構築拒否、通信なし |
| CT-04 | 無券・旧券・AGV券・目的違い | 事前拒否、健全な別owner維持、backendログなし |
| CT-05 | 同時通常操作 | 一方拒否、指令重複なし、stopは割込み可能 |
| CT-06 | initialize接続成功、設定のPENDING→COMPLETED | 同一token、設定完了前MOVEなし |
| CT-07 | 接続False/例外/不明 | 理由保持、再接続・MOVEなし、双方禁止 |
| CT-08 | 位置基準/経路証拠なし | 初期化失敗、ホーム・MOVEなし |
| CT-09 | 設定FAILED/UNKNOWN/期限切れ | 中断、停止優先、MOVEなし |
| CT-10 | 既接続でinitialize | 再接続しない |
| CT-11 | get_pose新鮮停止観測、MOVING/fault/None/切断 | 正常のみPose、異常はCommunicationError |
| CT-12 | check_path全経路、後半に障害物 | UNREACHABLE/UNSAFE/UNKNOWNを区別、submitなし |
| CT-13 | move_to明確な幾何拒否 | FAILED、acceptance=False、健全ならラッチなし |
| CT-14 | UNKNOWN経路、発行拒否、現在証拠失効 | UNKNOWN、中断、停止。幾何拒否に誤分類しない |
| CT-15 | 承認後の姿勢/環境/設定/世代変化 | 受付拒否、再利用なし |
| CT-16 | send_move受付・PENDING複数回 | 一回submit、同一token、有限poll、途中PENDINGを終端返却しない |
| CT-17 | 完了証拠と目標一致、新鮮停止・正常status | COMPLETED、acceptance=True |
| CT-18 | 完了応答だがMOVING/異常/姿勢不一致 | 成功にしない、停止・次区間なし |
| CT-19 | 受理前明確拒否と受理不明例外 | acceptance=False/True区別、後からTrueをFalseにしない |
| CT-20 | token取得後FAILED/UNKNOWN/例外 | acceptance=True、原因保持、次区間なし |
| CT-21 | 期限直前/一致/超過、poll上限、停止時計 | 有限終了、期限後成功なし |
| CT-22 | 上位期限が下位期限より短い | 実backend引数・Future待機・monitor期限へ伝播、延長なし |
| CT-23 | 全経路事前拒否 | results空、preflight理由、submitなし |
| CT-24 | 全体事前ALLOWED後、第1区間完了、新しい実停止姿勢により第2区間幾何拒否、または証拠失効 | 先行完了保持、第2区間拒否記録、以後未着手、全経路成功なし。証拠失効は幾何拒否と区別し停止 |
| CT-25 | 待機位置一致/不一致、姿勢predicate例外/非bool | 有効な一致のみ待機証拠、誤判定で成功なし |
| CT-26 | 待機証拠のsession/ticket/environment/policy/観測時刻/期限/完了revision差異 | 登録拒否、AGV許可なし |
| CT-27 | 待機証拠登録前後の失効・移動開始 | 原子的拒否/無効化、古いTrue再利用なし |
| CT-28 | 正常release後の待機確認、期限到達、AGV開始、切断、revoke | 有効期間内のみTrue、I/Oなし |
| CT-29 | 待機帰還失敗 | 既存確定区間保持、待機False、自動帰還なし |
| CT-30 | stop確認成功/不明、未解消、隔離 | STOPPED/FAULT適切、双方禁止 |
| CT-31 | close正常NONE/現ARM券、副作用なし未接続、AGV owner、旧券/別券、未解消AGV | 許可時だけ停止確認・切断・shutdown。副作用なし未接続はbackend操作なし。拒否時owner/世代/ラッチ/キュー不変、backend停止・切断なし |
| CT-32 | begin_arm_closeとAGV grantの両先行順序（Event/Barrier） | close先なら双方grant拒否、AGV先ならclose拒否・AGV券維持・停止通知なし。ARM券の取り直しなし |
| CT-33 | close停止不明、未解消、隔離、切断例外、shutdown期限超過 | 停止不明では切断/shutdownなし、切断失敗ではshutdownなし。FAULT、有限終了、禁止維持、復旧自動化なし |
| CT-34 | 既存MockPermitと既存API省略deadline | 従来の回帰結果維持 |
| CT-35 | SegmentExecutionの厳密型/frozen、PENDING、COMPLETEDとdecision/acceptanceの不一致、幾何拒否と受理True、UNKNOWNとFAILEDの混同 | 不正組合せ拒否、ALLOWED後のFAILED/UNKNOWNは受理可能性を保持、理由必須 |
| CT-36 | PathExecutionの厳密型/frozen、requested_count非正/bool、tuple不正、件数超過、事前拒否時結果あり、非完了後に結果追加、completedと全件完了の不一致、理由不足 | 不正型/値拒否。正常全件、事前拒否、完了済みprefix、最後の失敗、未着手中断の妥当な組合せを許容 |
| CT-37 | shutdownの不正timeout、終了許可なし、接続あり、未解消/隔離あり、idle待機とjoinの期限、正常終了・重複終了 | 不適切な終了拒否、単一有限実時間上限、終了確認後のみ成功、終了後backendへの通常/管理I/Oなし、close_workerはfixture専用 |
| CT-38 | close成功後再close、close拒否後の正常動作、終了失敗後の再利用 | 再close成功はI/Oなし、純粋拒否では終了済みにしない、許可後失敗は再利用禁止 |
## 統合テスト（実際の各モッククラスとController）
| ID | 条件 | 期待 |
|---|---|---|
| CI-01 | INITIALIZE券→接続→設定PENDING/完了→待機区間→停止姿勢/状態観測→終了証拠→統括release | STANDBY、接続維持、AGV grantに必要なARM証拠成立、テストのARM終了bool直接注入禁止 |
| CI-02 | STANDBY/POLLINATIONの各2区間、MOVING監視→完了→停止姿勢→次承認→待機帰還 | 両目的正常、各1 submit、未解消中の新MOVEなし、待機証拠からrelease |
| CI-03 | (A) 固定障害物で初回全経路拒否、(B) 初回ALLOWED後、第1区間の実停止姿勢が計画と異なり第2区間再判定で幾何拒否、(C) 実行中の証拠失効 | Aはsubmitゼロ・results空。Bは第1区間完了と第2区間拒否だけを入力順に保持、後続なし。Bは固定policyのまま、試験用純粋姿勢許容判定と観測で条件成立を確認。Cは停止・異常分類。 |
| CI-04 | 受付前/受付後/通信中のstop・revoke（Event/Barrier） | 受付前送信なし、受付後受理不明、停止優先、次区間なし |
| CI-05 | PENDINGのまま期限到達、遅延応答 | UNKNOWN、双方禁止、遅延成功なし、有限時間 |
| CI-06 | 通信COMPLETEDだが停止観測不成立 | 待機証拠なし、AGV grant拒否 |
| CI-07 | 正常待機確認→release→AGV開始、旧券再使用 | 環境変更で待機無効、旧券は健全ownerに副作用なし |
| CI-08 | 終了証拠評価/登録と失効競合 | 旧証拠の発行なし、AGV禁止 |
| CI-09 | 実interlock/workerでcloseとAGV grant両順序、正常終了、停止不明、切断失敗、終了期限超過 | AGV先なら停止・切断・shutdownなし、close先ならAGV grant拒否。停止確認→切断→shutdown順、worker終了確認。停止不明/切断失敗で後続処理なし、有限終了。 |
| CI-10 | 正常処理と外部stopの終端公開競合 | ラッチ後のSTANDBY/COMPLETED公開なし、停止結果共有 |
| CI-11 | 接触予定phaseの送信前拒否/受理不明/完了後異常 | acceptance情報保持、T07分類の入力が正しい |
| CI-12 | 上位期限短縮、擬似時計停止、通信遅延 | backend期限、結果公開、有限待機を確認 |
## 実行・記録
各条件の実テストメソッド対応を記録。件数合わせではなく具体条件、backendログ、token、owner、証拠、ラッチ、未解消数を検査。競合はEvent/Barrierで成立を確認、sleepだけに依存しない。有限wait/join/subprocess上限。競合含むAC/IL/SMとCIの旧計画は各3回追加反復だったが、2026-12-02承認のAGENTS.mdに従い今後は原則各1回。追加反復は必要性と理由を記録した場合のみ。実測済みの過去記録は変更しない。可能な限り既存不具合の再現は修正前後で区別。CT38＋CI12=50新規仕様ID、テストメソッド数は未確定。既存210件の成功はT05過去実測。T06未実装・未実行。実機値、実AGV、物理停止、T07/T08全体の受入試験は後工程。

R06-01〜04対応：CT-31/32/33/37/38・CI-09でclose所有権/終了境界、CT-12/23/24・CI-03で事前拒否と途中拒否の分離、CT-35/36・CI-11で結果型を検証する。すべて設計段階・未実行。

限定再レビュー追補（CT-37、CI-09）：通常要求/通常受付済み/未解消命令/隔離は即時拒否し、既に開始済みの安全な終了処理の予約・実行・結果公開のみ有限待機可。idle到達後に切断・sessionなし・全台帳空・隔離なしを再確認する。停止不明/切断失敗/期限不足では終了成功にしない。新規ID追加なし。設計承認済み、実測未実施。
