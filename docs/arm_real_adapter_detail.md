# T09-R 実機通信アダプタ詳細設計案
2026-12-03 / 基準7acd772。既存 t09_communication_adapter_design.md の追補。公式資料は既存レビューの記録を参照したもので今回新規に適合性を確認したわけではない。実機・設定・採用方式は未確定。既存安全要件を変更しない。
## 1 再利用と方式候補
CommunicationBackendの6操作を維持。既存Frame.encode/decode_index等の純粋処理と単一worker、共有台帳、期限、停止優先、隔離、ArmController/ArmManagerを活用。pydobot 1.3.2の既存調査ではコンストラクタ副作用と無期限待機があり直接採用しない。pyserialによる公式プロトコルの独立アダプタを第一候補（暫定）。公式SDKは適合版・有限期限・停止能力を証明できる場合の代案。現物FWと公式命令/応答レイアウトの対応表がないため採用決定も実命令ID確定も不可。
OfflineAdapterの合成ID 200–205、MemoryTransportのsession/exchange/final/StaticSampleを実機APIと扱わない。ResponseParserは合成のfinalを必要とするので物理ストリームにそのまま使用しない。
## 2 クラス・変更範囲候補
| 候補 | 責務 |
|---|---|
| RealDobotAdapter implements CommunicationBackend | session, token/queue mapping, unresolved, poison, 6操作。構築I/Oなし |
| SerialTransport | 明示open、絶対期限付きread/write、実書込み数、close結果。単一workerのみ利用。偽byte transport差替 |
| PhysicalResponseReader | ヘッダ/長さ/ID/control/検査値/期待応答長。分割バイト処理。相関の証明は別責務 |
| DeviceCommandProfile | 個体/FW・根拠資料版、許可コマンド・単位・応答長・状態取得/設定/停止の意味。未検証/未知版は拒否 |
| CommandLedger | 同一sessionの論理token・装置番号、期限、受付/未解消、完了証拠 |
| PhysicalStopObserver | 承認された独立静止観測を受け取る境界。存在しない観測を作らない |
| HardwareConfigValidator | 個体/設定/配置/停止手段/承認を照合。未確定値は実機構築・操作拒否 |
| ArmCommunication | 現状OfflineAdapter/MockCommunicationだけを明示許可。実機登録を別経路で追加する設計/レビューが必要。単なるisinstance削除は禁止 |
既存ArmCommunication._offline_exchange_guard相当の検査は実機通常交換にも適用。実際の書込み境界の受付/予約を共有ロックで線形化し、I/O中ロックを保持しない。受付後の失効は物理送信有無不明を保持。現offline専用の完了整合/停止未解消確認（R1）も実機経路で同等以上を明示検査する。既存MockPermit経路は回帰用のみ、実機はMotionInterlock必須。実機選択は明示許可/構成、通常起動で実ポートを開かない。新規コードは別承認。
## 3 送受信・相関
実ストリームには合成メタデータがない。同一workerで一要求のみ、期限内に完全フレームの検査を行う。長さは期待応答とプロトコル上限の両方、誤ID/control/破損/余剰/予期しないバイトは拒否。破損から正常ヘッダを探して継続しない。部分readで期限延長しない。完全フレーム後のバッファ余剰や次要求前の予期しない残留は相関喪失。単に余剰がないことは遅延同型応答不存在の証明ではない。正常な一要求一応答の保証条件・旧応答隔離を適合資料/検証で確定できなければ実機方式不採用。タイムアウト・部分書込み・通信断・ID不一致後は相関をpoisonし、再送/再接続/flushによる正常復帰禁止。後から一致する応答も成功にしない。OS/driverのread/write期限の実効性と終了を試験し、期限後に実処理が残ればworker隔離、別workerから同ポートを操作しない。
## 4 六操作の契約
| 操作 | 前提 / 遷移 / 成功条件 |
|---|---|
| connect(session, deadline) | 安全・適合・許可済み。明示open→副作用を確認した識別/状態照会のみ→識別一致、既存命令未解消なしを根拠で確認、session確立。キュークリア/開始、原点復帰、設定、動作を暗黙実行しない。失敗時は動作禁止。M2：識別失敗時の安全な通信路閉鎖は機器を動かさない後処理の候補で、成功停止と区別。確認不能なら隔離 |
| observe(session, deadline) | 有効session、対応する観測要求、時刻、姿勢/動作/異常の検証。読めない状態はUNKNOWN/None。位置が変わらないだけで停止としない |
| submit(token,segment,deadline) | 既存券・区間承認・予約受付、前の未解消なし、実機設定有効。許可済みprofileからのみフレーム作成、write count・応答・キュー番号を対応。応答成功前も受理可能性記録。segment=Noneの旧モック設定は実機で拒否、設定契約を別設計。速度・単位・モード未確定なら送信禁止 |
| completion(token,deadline) | 同一session/tokenの有限1照会。番号連続性/意味、対応命令、姿勢・静止・異常なし、新鮮な上位再観測、期限と券の照合。M1：番号到達時MOVINGは現物の意味確認前に成功にしない。PENDING継続の採否はFW証拠後、現行厳格拒否を維持。番号巻戻り/不明/旧応答/失効→UNKNOWN。設定には固有反映証拠 |
| stop(session,deadline) | ラッチ・通常禁止を先行。相関が成立し単一workerが利用可能な場合のみ適合する停止要求を送る。通常キュー停止と強制停止の意味は資料適合後に判断、停止要求と実静止を分離。相関喪失/隔離時はNOT_ATTEMPTED/UNKNOWNで現場停止へ。StopEvidenceは独立静止・期限・session・未解消なしと上位台帳照合。停止サンプルで未解消を消去しない。自動復旧なし |
| disconnect(deadline) | 正常な終了は確認済み停止、未解消なし、双方禁止、隔離なし、workerと台帳の終端を確認、明示close結果。単なるポートcloseは停止を示さない。異常時の通信資源隔離は正常終了と別分類（M2、詳細安全レビュー前に実装しない） |
正常要求は1つずつ。上位の絶対期限/実時間上限の短い方を適用。停止は別優先枠だが実際の送信を保証しない。エラーはCommunicationError(reason, acceptance_unknown)で分類し、現在の契約より強い成功主張をしない。
## 5 統合残存
N1はAGV分も件数に含むため停止確認の過剰拒否。安全側なので今回の設計で緩和しない。T10でowner別台帳、ARM停止確認と全体のAGV許可/解除/切断判定の区別を検討し、双方の未解消を消さない。AGV中のARM独立監視と新環境証拠の発行/採用経路・周期監視も別設計必須。将来の接近検知センサーは独立入力候補。新規停止装置を今回作らないことと現場停止手段の確認は別。
## 6 実機前のゲート
(a) 機種/個体/FW/公式資料適合、接続副作用、対応命令/単位・停止/キュー番号・実観測源を確認。
(b) PC/USBに依存しない現場停止手段を学校設備管理者と確認、配置・工具・速度・物理干渉・停止距離/時間・復旧条件を承認。
(c) 無接続試験・既存回帰の実測、重要な安全境界の独立レビュー、残存重大重要なし。
(d) 人の実機接続/操作の個別明示許可と段階別t09_hardware_test_plan.md。すべて未達。条件不明のまま接続/操作しない。
試験仕様 arm_real_adapter_test_spec.md。未確認の実命令をこの文書から生成しない。
