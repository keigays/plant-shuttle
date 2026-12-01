# T06 ArmController テスト仕様（レビュー案）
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
| CT-24 | 第2区間で新姿勢・障害・証拠変化 | 先行完了保持、後続未着手、再判定、全経路成功なし |
| CT-25 | 待機位置一致/不一致、姿勢predicate例外/非bool | 有効な一致のみ待機証拠、誤判定で成功なし |
| CT-26 | 待機証拠のsession/ticket/environment/policy/観測時刻/期限/完了revision差異 | 登録拒否、AGV許可なし |
| CT-27 | 待機証拠登録前後の失効・移動開始 | 原子的拒否/無効化、古いTrue再利用なし |
| CT-28 | 正常release後の待機確認、期限到達、AGV開始、切断、revoke | 有効期間内のみTrue、I/Oなし |
| CT-29 | 待機帰還失敗 | 既存確定区間保持、待機False、自動帰還なし |
| CT-30 | stop確認成功/不明、未解消、隔離 | STOPPED/FAULT適切、双方禁止 |
| CT-31 | close正常NONE/ARM、未接続、AGV owner | 安全停止確認後のみ切断、AGVには干渉しない |
| CT-32 | closeとAGV grant競合 | 同一ロックで所有者確認・停止ラッチ、勝者のみ |
| CT-33 | close停止不明、切断例外、worker未終了 | 成功にしない、有限終了、復旧自動化なし |
| CT-34 | 既存MockPermitと既存API省略deadline | 従来の回帰結果維持 |
## 統合テスト（実際の各モッククラスとController）
| ID | 条件 | 期待 |
|---|---|---|
| CI-01 | INITIALIZE券→接続→設定PENDING/完了→待機区間→停止姿勢/状態観測→終了証拠→統括release | STANDBY、接続維持、AGV grantに必要なARM証拠成立、テストのARM終了bool直接注入禁止 |
| CI-02 | STANDBY/POLLINATIONの各2区間、MOVING監視→完了→停止姿勢→次承認→待機帰還 | 両目的正常、各1 submit、未解消中の新MOVEなし、待機証拠からrelease |
| CI-03 | 2区間目の幾何拒否/観測変化 | 1区間目の結果保持、後続なし、安全な拒否と異常を区別 |
| CI-04 | 受付前/受付後/通信中のstop・revoke（Event/Barrier） | 受付前送信なし、受付後受理不明、停止優先、次区間なし |
| CI-05 | PENDINGのまま期限到達、遅延応答 | UNKNOWN、双方禁止、遅延成功なし、有限時間 |
| CI-06 | 通信COMPLETEDだが停止観測不成立 | 待機証拠なし、AGV grant拒否 |
| CI-07 | 正常待機確認→release→AGV開始、旧券再使用 | 環境変更で待機無効、旧券は健全ownerに副作用なし |
| CI-08 | 終了証拠評価/登録と失効競合 | 旧証拠の発行なし、AGV禁止 |
| CI-09 | closeとAGV grant競合、stop不明 | AGVを誤停止しない、停止不明では切断しない |
| CI-10 | 正常処理と外部stopの終端公開競合 | ラッチ後のSTANDBY/COMPLETED公開なし、停止結果共有 |
| CI-11 | 接触予定phaseの送信前拒否/受理不明/完了後異常 | acceptance情報保持、T07分類の入力が正しい |
| CI-12 | 上位期限短縮、擬似時計停止、通信遅延 | backend期限、結果公開、有限待機を確認 |
## 実行・記録
各条件の実テストメソッド対応を記録。件数合わせではなく具体条件、backendログ、token、owner、証拠、ラッチ、未解消数を検査。競合はEvent/Barrierで成立を確認、sleepだけに依存しない。有限wait/join/subprocess上限。競合含むAC/IL/SMとCIは各3回追加反復。可能な限り既存不具合の再現は修正前後で区別。CT34＋CI12=46新規仕様ID、テストメソッド数は未確定。既存210件の成功はT05過去実測。T06未実装・未実行。実機値、実AGV、物理停止、T07/T08全体の受入試験は後工程。