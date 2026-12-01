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
現行ArmCommunicationはMockPermitを具体型検査し、request生成時に現在世代を取り込む。これでは上位経路判定と送信の間に世代が切替わると古い指示を新世代で受付し得る。T05実装時に最小変更としてpermit protocol（共有lock・世代検証・失効通知・禁止）を定義し、モック限定を維持。既存MockPermit互換経路は既存テスト限定。統括連携経路では明示的PermitTicketと経路承認を通常動作受付へ渡し、最新世代を取り直さない。既存ArmManager公開APIは維持。T05では明示的なテスト用発行元で新方式を検証し、T06が実際の上位呼出側を接続するまで通常運用の移動は拒否。
通信予約の作成、workerの論理受付、未解消命令の記録・解除、許可release/grantは同じロックで直列化する。受付直前にticketのowner/kind/generation/環境、必要証拠の期限・ラッチを再検証。移動は対象segment/開始姿勢/経路revisionに紐付く一回限りの承認（T06発行）が必要。初期化接続・設定にも適切な券が必要。読み取りはARM券で実行、停止は券なしで可能。AGV許可中に通常ARM通信を行わない。完了発行直前にも再検証。失効が受付より先なら送信なし、受付後なら受理不明として停止優先。通信待ちにロック保持禁止。期限超過の隔離と遅延結果拒否はT04を維持。正常releaseと異常revokeを区別し、正常解除で故障ラッチを立てない。
実装者は通信境界の公開された同期スナップショット/予約APIを使用し、private属性直接参照や別ロックの二重管理を避ける。具体契約は以下のT05レビュー追補を正とする。
## SafetyManager
SafetyManager(interlock,communication,clock,policy)。
motion_allowed()->bool は現在のARM券・証拠・通信異常/停止ラッチを同一共有ロックで評価する観測API。Trueでも指令受付を代替しない。初期化と受粉の条件を分離する。monitor()->bool は一回の監視（周期実行はT06/T08）。ARM動作中は新鮮な通信状態、AGV停止・校正等の必要証拠、期限、通信ラッチを検証。正常な未接続初期状態を異常扱いしない。接続中の状態不明・通信例外・fault True/None・motion UNKNOWN、必要証拠消失、監視期限超過は動作中ならrevokeし停止要求。初期化中は手順に応じて接続前の観測不要とするが許可条件を緩めない。監視は後述のread_status_evidence()を使用し、観測のキャッシュ利用を禁止。監視の同時実行は一回に集約、期限を更新し続けない。
request_stop(reason:str)->StopOutcome：理由非空、即座に統括revoke、停止要求を通信の優先枠へ伝える。通信処理をロック外で行う。重複要求は通信層の同一結果を共有。失敗/例外/無効戻り値/期限超過は確認不能のStopOutcomeを返し双方禁止を維持。停止確認成功でも異常解除なし。ArmManagerがIF-059の表でSTOPPED/FAULTへ変換する（T08）。SafetyManagerはArmStateを独自所有しない。
## 監視期限と後工程
モックの有限正期限を注入し単調時計で管理。期限切れを受付時に拒否し、監視実行時にも検出。監視周期・OSスケジューリング・実停止応答はTBD。T05では一回監視とイベント競合を検証、T06/T08で監視起動/終了・独立期限監視・統括結合を検証。T09以前に実機停止手段、AGV通信・安全条件、設定・座標系・停止観測の適合確認と人の承認が必須。ソフトウェアは安全認証の代替ではない。

## T05レビュー追補：具体API（モック限定・設計案）
### 不変型と所有権
PermitTicket(owner:MotionOwner,generation:int,kind:OperationKind|None,environment_revision:str,issuer_id:str,ticket_id:str)。AGVのkindはNone、ARMは必須。発行元インスタンス固有issuer_idと一意ticket_idを持ち、現在の発行記録との完全一致を要求する。単なる同値世代や外部生成券を受理しない。IDは同一インスタンス内で再利用しない。Pythonプロセス内の論理契約であり、敵対的コードに対する認証ではない。
PoseEvidence(evidence_id:str,pose:Pose,session_id:str,observed_at:float,valid_until:float,environment_revision:str,source_epoch:str,source_sequence:int)。通信境界が検証済み照会から発行し、統括の最新姿勢記録として登録。T05は仮想発行元で検証、T06で実際の取得経路を接続する。時刻は共有単調時計、期限はnow<valid_until。source_sequenceは発行元epoch内で厳密増加。新epochは統括が明示設定し、古いepochを再採用しない。
SegmentAuthorization(authorization_id:str,ticket:PermitTicket,policy_revision:str,start:PoseEvidence,segment:MotionSegment,valid_until:float)。全フィールド不変。対象segmentは速度・phase・姿勢を含む完全一致。開始姿勢は最新PoseEvidenceのID・内容・session・epoch・sequenceまで一致。承認期限は姿勢証拠・券の必要条件の期限を超えない。承認IDは統括発行記録に登録し、一回限り。発行元が変わる、環境/設定/姿勢が更新される、別の移動が受付される場合は未消費承認を無効化する。同一姿勢でも新観測IDなら旧承認を再利用しない。時刻・ID・Enum・入れ子型は厳密検証。
Reservation(reservation_id:str,ticket:PermitTicket,operation:CommandKind,authorization_id:str|None,deadline:float,command_token:CommandToken|None)。CommandKind=CONNECT,READ_POSE,READ_STATUS,SETTING,MOVE,COMPLETION。予約・受付・未解消・終結の可変状態は統括内の台帳のみ。外部には不変参照を返す。
### 許可機構の具体境界
system/motion_interlock.py が上記型とMotionInterlockを所有。arm/communication_backend.pyには依存を循環させないため型参照をTYPE_CHECKING等で整理。共有同期オブジェクトはMotionInterlockが生成する単一RLock。ArmCommunicationはこのオブジェクトからConditionを生成し、SafetyManagerも同一インスタンスを受け取る。構築時に interlock is communication.interlock と lock is communication.sync_lock を検証。不一致はValueError、worker開始前に拒否。外部ロックの差替え不可。公開sync_lockは同一性確認・短い同期区間専用。
| API | 意味 |
|---|---|
| snapshot()->InterlockSnapshot | owner/generation/environment_revision/policy_revision/fault_reason/予約数/受付中数/未解消命令/証拠revision等の不変コピー。許可ではない |
| validate(ticket,operation)->bool | 現在券・目的別条件・期限・ラッチを確認。ロック内で呼んでもよい |
| subscribe_revocation(callback)->None | 同期ラッチとworker通知専用。通信・待機・外部I/O禁止。登録済み通信境界は一つのみ |
| authorize_segment(ticket,start,segment,*,policy_revision,valid_until)->SegmentAuthorization | 信頼された上位発行経路のみ。WorkspaceCheckerの単一区間ALLOWEDを確認する専用発行器がロック外で評価し、ロック内で評価前後の券・環境・policy・最新姿勢ID一致を再検証して登録。T05テストでは専用発行器を仮想で接続。任意のALLOWED boolを登録する公開抜け道禁止 |
| reserve_command(ticket,operation,*,deadline,segment=None,authorization=None,command_token=None)->Reservation | 同一ロックで券・操作・期限・未解消状態・承認を確認して未受付予約登録。MOVEは両引数必須。その他の操作では承認不要。COMPLETIONは現行未解消token一致必須 |
| accept_command(reservation)->bool | workerのみ。同一ロックで再検証し、未受付から受付中へ遷移。MOVE承認を原子的に消費し、他承認無効化。ここが受付線形化点 |
| finish_command(reservation,*,resolution,token=None)->None | 同一ロックで受付中を終結。resolution=NO_EFFECT,RESOLVED,UNRESOLVED。MOVE/SETTING受付成功はUNRESOLVEDかつtoken記録。完了確認でのみ解除。受理不明は未解消保持、遅延成功で解除しない |
| cancel_reservation(reservation)->bool | 未受付のみ取消。受付後は取消成功としない |
| resolve_after_stop(outcome)->None | 確認済み停止かつ下位通信・遅延書込み・キュー未解消なしを確認した場合のみ記録解除。異常ラッチは維持 |
| revoke(reason)->None | 同期失効、双方禁止、未受付取消、承認無効化、通知。ブロッキング停止はロック外 |
全APIは同じRLockを内部で取得する。呼出側が共有ロックを保持して複数操作を原子的に組み合わせられる。重い計算/通信/待機は外で行う。台帳の可変属性を外から直接参照・変更しない。
### ArmCommunicationの明示券経路
構築時に旧MockPermit専用モードか統括連携モックモードを排他的に選択。新経路で省略券・旧互換APIへのフォールバックは禁止。実機バックエンドは両経路で拒否。
- connect(*,ticket) -> bool、read_pose(*,ticket)->Pose、read_status(*,ticket)->DeviceStatus、send_mock_setting(*,ticket)->CommandToken、send_move(segment,*,ticket,segment_authorization)->CommandToken、read_completion(token,*,ticket)->MotionOutcome。旧経路は既存引数で回帰。新経路のread_poseは同じ照会でPoseEvidenceを登録し、専用read_pose_evidence(*,ticket)->PoseEvidenceも提供する。既存Poseの戻り値を変更しない。
- request_stop()は券不要。disconnect()は通常許可なしでも確認済み停止・未解消なし・双方禁止という既存条件で管理操作として可能。正常待機中の接続維持を優先し、AGV許可中の切断は禁止。正常closeの具体条件はT06。
- 操作の対応：CONNECT/SETTINGはINITIALIZE（SETTINGはT06で必要に応じ目的別の明示許可を設計）、MOVEはINITIALIZEの待機移動・STANDBY・POLLINATIONの範囲に限り承認必須。INITIALIZEのMOVEには位置基準確立・経路条件を追加。初期化のホーム命令は未実装。READは有効ARM券、COMPLETIONは受付時と同一券・token。受粉券の必要証拠が失われた場合、待機への切替で異常を隠さない。正常受粉終端の帰還も受粉券の下で安全条件を維持して実施する。
- 要求作成時にticketをそのまま保存しreserve_command、worker受付でaccept_command。現在generationで置換しない。予約の作成と通信キュー追加、受付とactive設定、結果発行とfinish_commandをそれぞれ同一ロックで実施。受付成功後も書込み前に可能なら失効確認するが、受付済みの効果を否定できなければ未解消扱い。
- 予約された承認は同時に二重予約できない。受付時に消費。未受付取消は承認も無効化し再発行を要求。承認が正しくても別の未解消移動/設定があるなら拒否。期限now==deadlineは拒否。初回拒否で送信なしならacceptance_unknown=False。受付後失効はTrue。旧券など通常の事前拒否は現在の健全な別ownerの許可を勝手に失効させない。ただし現行動作の安全条件消失・通信異常はrevoke。
### releaseと完了の原子性
releaseはブロック待機しない。券一致、終了証拠有効、受付中なし、未解消なし、隔離なし、通信workerの通常処理/結果公開が終結済みの場合のみ成功。未受付予約は同じロックで取消してFutureを拒否結果へ確定し、queueから除去（または取消済みとしてworkerが必ずスキップ）。受付中や未解消があればFalseでowner保持、必要な停止は別途revoke。完了確認のtoken解除・結果確定・active解消とreleaseは同じロックで直列化。releaseが先に成功した予約は送信不可、受付が先ならrelease不可。正常release後に新grantする際は新券のみ使用。AGV移動開始時の環境更新は同じロックで行い、旧ARM証拠・承認無効化。AGV自身の券は走行開始の原子遷移で新環境に対応する継続券へ交換し旧券を無効化、走行中の停止・完了記録はその券に対応付ける。実際のAGV指令は未実装。
### 監視結果の世代照合
monitor開始時、共有ロック下でticket（またはowner NONEの状態）、generation、環境/設定revision、発行元ごとのepochとsequence、証拠台帳revision、通信session、絶対期限を不変MonitorContextとして取得。ロック外で同じticketとMonitorContextを渡してread_status_evidenceを実行し、戻ったStatusEvidenceを共有ロック下で照合。具体契約は次節を正とする。全項目が開始時と一致し、現条件・期限・ラッチが有効な場合だけ採用。照会自身による正当な観測の更新は結果採用時に一回だけ行い、競合する別更新とは区別する。旧epoch/世代/環境/セッション、別更新、期限切れは正常証拠として採用しない。旧許可が正常終了してownerが変わった場合は旧監視をFalseで終了し、新ownerを古い応答だけで停止しない。現在のARM許可が継続中に有効証拠不足・異常が判明した場合はrevoke。既に異常ラッチならそのままFalse。監視同時要求は同一context・期限・結果を共有し、後続要求で延長しない。T05は一回監視、周期起動はT06/T08。
### 実装ゲート
T05の仮想統合で上記API・台帳・一回性・競合を検証し、T06で上位発行器と現在姿勢の取得を接続。T04互換テストと新経路テストを分離。実機・実AGV・実機数値は未確定。

## T05再レビュー追補：監視用状態観測API
### 型・発行元
StatusEvidence（frozen dataclass）: evidence_id:str, monitor_id:str, reservation_id:str, ticket:PermitTicket, status:DeviceStatus, session_id:str, observed_at:float, valid_until:float, source_epoch:str, source_sequence:int, environment_revision:str, policy_revision:str。IDは非空、型は厳密、時刻は有限、sequenceは非負整数（bool不可）。MonitorContextに一意monitor_id、開始時刻started_at、通信状態発行元のepoch、採用済みsequence（初期None）を明示追加。既存contextの世代・各発行元のepoch/sequence・証拠revision・session・deadlineは維持する。
通信境界の状態観測ストリームはセッションごとに一意epochを統括へ登録する。epochの切替は共有ロックで行い旧証拠を無効化。sequenceはworkerが検証済みの新規観測ごとに厳密増加させる。発行済みsequenceと統括の採用済みsequenceは区別する。時刻はbackend Observation.observed_atをそのまま使用し、返却時刻や現在時刻で置き換えない。T04のObservation型は変更不要。epoch/sequenceは論理通信境界が付与するものであり、実機応答相関の保証ではない。
### 内部API
- ArmCommunication.read_status_evidence(*, ticket:PermitTicket, context:MonitorContext)->StatusEvidence。統括連携モック専用。CommandKind.READ_STATUSを使う。read_status()の既存戻り値DeviceStatus、MockPermit回帰、公開ArmManager APIは維持。監視はread_status()のフォールバック値を証拠として使用しない。
- MotionInterlock.begin_monitor()->MonitorContext：共有ロックで開始時の全スナップショットを取得し、監視IDを登録する。接続済みARM監視のみに通信contextを発行。NONE/AGV/接続前初期化は既存の通信不要条件判定を行い、証拠を捏造しない。
- MotionInterlock.accept_status_evidence(context,evidence)->bool：登録済みcontextと通信worker発行済みサンプルを照合し、一度だけ採用する。外部から作った未発行サンプル・別監視ID・別予約IDは禁止。発行記録は採用済み安全証拠台帳と分離し、発行だけでは証拠revision/採用済みsequenceを変えない。
### 取得から採用まで
1. monitorは共有ロックでcontextを作成。通信呼出しはロック外。要求作成時に明示券・contextを固定し、deadline=min(context.deadline,通信期限,必要証拠期限)。worker受付前にもcontext・券・期限を照合する。期限一致は失効。
2. workerは同じ予約でbackend.observeを一度呼ぶ。照会開始時刻を保存。T04の検証（session一致、型、照会開始以降・未来でない・期限内の観測）を維持し、観測が無効・切断・応答なしならCommunicationError。DeviceStatusのfault/motion/pose不明は有効な形式でも正常証拠とはしない。
3. workerは結果発行直前に共有ロック下で券・context・セッション・epoch・期限・ラッチを再検証し、StatusEvidenceを発行。valid_until=min(observed_at+モック状態鮮度上限,context.deadline,必要証拠期限)。鮮度上限は有限正のモック注入値、実機値TBD。観測時刻を更新し直さない。予約終結と結果確定は同じロック。失効・タイムアウト済みなら正常結果を発行しない。期限超過の未解消I/OはT04隔離を維持。
4. monitorは共有ロックでaccept_status_evidenceを実行。開始contextと現状態の世代/環境/設定/セッション/全発行元epoch/採用済みsequence/証拠revisionの一致、サンプルのmonitor_id/reservation_id/発行記録/ticket一致、source_epoch一致、source_sequence>開始時採用済みsequence（Noneなら初回可）、started_at<=observed_at<=now<valid_until、now<context.deadlineをすべて検証。別監視や再利用を拒否。同一時刻でもsequenceは厳密増加。採用時のみ最新状態証拠・採用済みsequence・証拠revisionを一度更新しcontextを消費。姿勢証拠は別ストリームとし、この監視で暗黙に更新しない。
5. 監視成功は上記照合に加えconnected=True、fault=False、motionが既知、現目的に必要な姿勢・安全条件が有効な場合のみ。異常サンプルは正常証拠として採用せず、現行ARM券が有効な監視中ならrevokeし停止要求。旧券が正常終了し別ownerになった場合は旧監視をFalseで終了し、旧サンプルだけで新ownerを失効させない。ただし受付済み通信の未解消・実際の通信異常は独立に双方禁止（releaseは未解消時に成功不可）。既ラッチの解除・期限延長は禁止。
6. 同時monitorは同一context・絶対期限・結果を共有。失敗/終了時にcontextと未採用発行記録を無効化。遅延結果からの再発行・採用禁止。通信やFuture待機は共有ロック外。監視用APIはT05で実装・検証するが、実機ポート/停止/監視周期の保証は別ゲート。

## 最終レビュー対応・実装契約（承認済み）
必要証拠の期限は目的別に、共通条件（AGV停止・環境・設定・起動承認等のうち期限付きの全証拠）、STANDBYでは位置基準と経路条件、POLLINATIONではさらに校正・花座標鮮度を加えた集合の最短期限とする。INITIALIZEの移動では位置基準・区間承認も必須。未取得・不明・期限切れの必須証拠を集合から除外して許可しない。静的設定の有効性も別途必須。監視のvalid_untilには監視対象の目的に対応する全必要証拠の期限を含める。read_status_evidenceは失敗時CommunicationErrorを送出し、正常証拠や代替DeviceStatusを返さない。旧券の事前拒否と現在動作の異常失効を区別する。実機期限値はTBD。
