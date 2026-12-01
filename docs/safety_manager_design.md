# T05 SafetyManager・統括排他境界 詳細設計（レビュー案）
2026-12-01 / IF-007,016,025,027,036〜038,042,043,046,051,054,055,057,059 / OP-010,015 / AT-04,08,11
## 責務・範囲
SafetyManagerは条件確認・監視・停止要求・異常ラッチ。WorkspaceCheckerは幾何判定。統括のみがARM/AGV許可を発行する。T05は仮想の統括排他境界を実装し、実際のAGV通信・ArmManager・実機停止は対象外。
arm/safety_manager.py、system/motion_interlock.py、必要ならsystem/__init__.py、tests/test_safety_manager.py、tests/test_motion_interlock.py。T04通信境界の許可注入を抽象化する最小修正を候補とする。実装承認前は変更しない。MockPermitを旧テスト用に残し、実機拒否・単一worker・隔離・停止優先を維持。
## 状態と証拠
MotionOwner=NONE/ARM/AGV、初期NONE（正常な双方禁止、異常ラッチとは別）。OperationKind=INITIALIZE/STANDBY/POLLINATION。単調増加generation、環境revision、operation kind、fault latch、受付済み/未解消通信・移動の記録を単一RLockで管理。
TimedEvidence(value:bool|None, observed_at:float, valid_until:float, environment_revision:str, source_epoch:str) は不変。bool厳密、時刻有限、observed_at<=now<valid_until、同一環境・期待する発行元epoch、発行元の更新順序を検証。古い観測・未来時刻・期限切れ・不明はTrueでない。期限値はモック設定として注入、実機値TBD。状態更新は発行元からの通知で共有ロック下に反映。外部通信・長時間処理をロック中にしない。
ARM許可の共通条件：AGV停止確認、AGV許可なし、AGVの未解消命令なし、環境確認・設定・人の起動承認。INITIALIZEは位置基準確立前でも承認済み初期化手順の範囲に限る。待機移動には位置基準・経路許可、受粉にはさらに校正有効・花座標鮮度・位置基準。初期化許可を受粉へ流用しない。実機動作不可。
AGV許可条件：ARM許可解除、新規ARM指令禁止、通信/移動/予約の未解消なし、最新の同一環境・セッションの待機確認（位置・停止・異常なし）、AGV側の安全条件と異常なし。STOPPED単独、古いSTANDBY bool、送信成功だけでは不足。待機確認の有効性をT06で生成、T05では注入。AGV指令にも世代付き受付と完了/停止証拠が必要（T05モック、実装はT08/T10）。AGV移動開始時に花座標と待機証拠を無効化し環境世代更新。AGV走行中は待機証拠の再利用を禁止し、アームの動作禁止・安全状態を維持する。走行開始前と走行中の条件を区別する。
## MotionInterlock（統括所有）
grant_arm(kind)->PermitTicket|None、grant_agv()->PermitTicket|None、release(ticket)->bool、snapshot()->InterlockSnapshot、revoke(reason)->None。PermitTicketはowner/generation/kind/environment_revisionを含む不変値。snapshotは観測用で許可券ではない。両方のgrantは同一ロックで検証・発行。既にownerがいるとき拒否し世代を更新しない。正常releaseは対象券一致・未受付予約取消・受付済み/未解消なし・停止/待機等の終了条件確認後にNONEへ移行し世代更新。終了条件不明なら拒否、動作継続の危険があればrevoke。ARMからAGVへ直接上書きしない。
revokeは双方禁止・世代更新・未受付予約取消・異常原因保持を原子的に行う。停止要求はロック中にはラッチ/通知予約のみ、待機はロック外。重複失効で最初の理由を上書きしない。解除・再grantによる復旧は禁止。T05は新規モックインスタンスと明示承認のみ。異常時AGV停止も統括に要求（モック通知、実機通信は後工程）。
## T04との接続と予約
現行ArmCommunicationはMockPermitを具体型検査し、request生成時に現在世代を取り込む。これでは上位経路判定と送信の間に世代が切替わると古い指示を新世代で受付し得る。T05実装時に最小変更としてpermit protocol（共有lock・世代検証・失効通知・禁止）を定義し、モック限定を維持。既存MockPermit互換経路は既存テスト限定。統括連携経路では明示的PermitTicketと経路承認を通常動作受付へ渡し、最新世代を取り直さない。既存ArmManager公開APIは維持。T06が呼出側を接続するまで新方式での移動は拒否。
通信予約の作成、workerの論理受付、未解消命令の記録・解除、許可release/grantは同じロックで直列化する。受付直前にticketのowner/kind/generation/環境、必要証拠の期限・ラッチを再検証。移動は対象segment/開始姿勢/経路revisionに紐付く一回限りの承認（T06発行）が必要。初期化接続・設定にも適切な券が必要。読み取りはARM券で実行、停止は券なしで可能。AGV許可中に通常ARM通信を行わない。完了発行直前にも再検証。失効が受付より先なら送信なし、受付後なら受理不明として停止優先。通信待ちにロック保持禁止。期限超過の隔離と遅延結果拒否はT04を維持。正常releaseと異常revokeを区別し、正常解除で故障ラッチを立てない。
実装者は通信境界の公開された同期スナップショット/予約APIを使用し、private属性直接参照や別ロックの二重管理を避ける。API変更の具体シグネチャ・互換テストは実装前レビューで確定。
## SafetyManager
SafetyManager(interlock,communication,clock,policy)。
motion_allowed()->bool は現在のARM券・証拠・通信異常/停止ラッチを同一共有ロックで評価する観測API。Trueでも指令受付を代替しない。初期化と受粉の条件を分離する。monitor()->bool は一回の監視（周期実行はT06/T08）。ARM動作中は新鮮な通信状態、AGV停止・校正等の必要証拠、期限、通信ラッチを検証。正常な未接続初期状態を異常扱いしない。接続中の状態不明・通信例外・fault True/None・motion UNKNOWN、必要証拠消失、監視期限超過は動作中ならrevokeし停止要求。初期化中は手順に応じて接続前の観測不要とするが許可条件を緩めない。既存read_status()は通信層で新鮮性を検証するが時刻を返さないため、T05では照会開始からの期限と公開同期状態を検証し、観測のキャッシュ利用を禁止。監視の同時実行は一回に集約、期限を更新し続けない。
request_stop(reason:str)->StopOutcome：理由非空、即座に統括revoke、停止要求を通信の優先枠へ伝える。通信処理をロック外で行う。重複要求は通信層の同一結果を共有。失敗/例外/無効戻り値/期限超過は確認不能のStopOutcomeを返し双方禁止を維持。停止確認成功でも異常解除なし。ArmManagerがIF-059の表でSTOPPED/FAULTへ変換する（T08）。SafetyManagerはArmStateを独自所有しない。
## 監視期限と後工程
モックの有限正期限を注入し単調時計で管理。期限切れを受付時に拒否し、監視実行時にも検出。監視周期・OSスケジューリング・実停止応答はTBD。T05では一回監視とイベント競合を検証、T06/T08で監視起動/終了・独立期限監視・統括結合を検証。T09以前に実機停止手段、AGV通信・安全条件、設定・座標系・停止観測の適合確認と人の承認が必須。ソフトウェアは安全認証の代替ではない。