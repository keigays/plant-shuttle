# 共通データクラス詳細設計 v0.5
2026-12-01 / レビュー案 / 実装対象 arm/models.py
## 目的と境界
外部契約IF-010〜016、IF-020〜027、IF-030〜056と内部クラス図をPython標準ライブラリのみで表現する。機器通信、座標変換、経路生成、時刻取得、設定読込、状態遷移、排他ロックは別クラスの責務。import時に副作用なし。pydobotや既存検証スクリプトをimportしない。
## 型の実装方針
dataclass(frozen=True) と Enum を利用。公開型の名前・フィールド順・Enum.value は外部仕様書を維持する。内部型は下表を正とする。数値はintまたはfloat（bool除外）、有限、floatへ正規化。範囲や正負の物理制約は設定が必要な場合は別クラスへ委ねる。型不一致はTypeError、値不正はValueError。巨大intのfloat変換不能はValueError。tupleは厳密にtuple、要素型も検証。reasonはstr、失敗・拒否・不明の理由は空白のみ不可。花IDは厳密なint（bool除外）、符号の制約は設けない。command_idは非負。外部入力が不正な場合はArmManagerが捕捉し、移動せずREJECTEDに変換する。モデル自体に実機安全保証の意味はない。
## 公開型
| 型 | フィールド・制約 |
|---|---|
| Vector3 | x,y,z: float（mm） |
| Pose | x,y,z,r: float（mm,度）。R範囲・物理的意味はTBD |
| FlowerTarget | flower_id:int, position:Vector3 |
| PollinationResult | flower_id:int, status:ResultStatus, reason:str=""。COMPLETED以外は理由必須 |
| OperationResult | ok:bool, state:ArmState, reason:str=""。ok=Falseは理由必須。意味は呼出元の契約による |
| BatchResult | status:BatchStatus, results:tuple[PollinationResult,...], final_state:ArmState, standby_confirmed:bool, reason:str="" |
ArmState: DISCONNECTED, INITIALIZING, STANDBY, BUSY, STOPPED, FAULT, READY。
ResultStatus: COMPLETED, UNREACHABLE, UNSAFE_PATH, NOT_EXECUTED, ABORTED_BEFORE_CONTACT, UNKNOWN。
BatchStatus: FINISHED, REJECTED, ABORTED。
Enum.value は名前の小文字（外部仕様と同じ）。
BatchResult不変条件：
- resultsのIDは重複不可。順序は呼出元の入力順。入力との一致はArmManagerで検証。
- standby_confirmed=Trueならfinal_state=STANDBY。逆も成立（この結果が最新確認を持つ場合のみSTANDBYとして返す）。後続のAGV許可には別途最新確認が必要。
- FINISHEDは非空、STANDBY、待機確認True、花別結果はCOMPLETED/UNREACHABLE/UNSAFE_PATHのみ。
- REJECTEDは結果空（入力不正）または全件NOT_EXECUTED（妥当な入力・許可なし）。reason必須。ABORTEDは非空・待機確認False・final_state STOPPEDまたはFAULT、reason必須。確定済みCOMPLETEDを取り消さない。
## 内部型
| 型 | フィールド・制約 |
|---|---|
| MotionPhase | TRANSFER, APPROACH, POLLEN_CONTACT, STROKE, RETREAT, STANDBY |
| MotionSegment | command_pose:Pose, speed:float（有限かつ正。実機単位TBD）, phase:MotionPhase |
| MotionPath | segments:tuple[MotionSegment,...]（非空） |
| PathStatus | ALLOWED, UNREACHABLE, UNSAFE, UNKNOWN |
| PathDecision | status:PathStatus, reason:str=""（ALLOWED以外理由必須） |
| MotionStatus | PENDING, COMPLETED, FAILED, UNKNOWN |
| MotionOutcome | status:MotionStatus, reason:str=""（FAILED/UNKNOWN理由必須） |
| CommandToken | session_id:str（非空白）, command_id:int（非負）。論理識別子であって機器キュー番号とは限らない |
| StopSendStatus | NOT_ATTEMPTED, SENT, FAILED, UNKNOWN（SENTは送信結果のみ） |
| StopConfirmation | NOT_CONFIRMED, CONFIRMED, UNKNOWN |
| StopOutcome | requested:bool, send_status:StopSendStatus, confirmation:StopConfirmation, reason:str="" |
| DeviceStatus | connected:bool, pose:PoseまたはNone, motion:DeviceMotion, fault:boolまたはNone |
| DeviceMotion | MOVING, STOPPED, UNKNOWN |
| PollinationMotionOutcome | status:MotionStatus, contact_may_have_started:bool, retreat_confirmed:bool, reason:str="" |
内部Enum.valueも小文字。StopOutcomeはrequested=FalseならNOT_ATTEMPTEDかつNOT_CONFIRMED。停止未確認・送信失敗/不明は理由必須。要求なしの場合も停止未確認なので理由必須。CONFIRMEDは別の検証済み観測で物理停止を確認した場合のみで、送信成功と独立。DeviceStatusがconnected=Falseならpose=None、motion=UNKNOWN、fault=None。connected=Trueでも不明を許す。PollinationMotionOutcomeは終端専用でPENDING禁止。COMPLETEDならcontact_may_have_started=Trueかつretreat_confirmed=True、FAILED/UNKNOWNは理由必須。全経路の完了を表し、実際の花接触を証明しない。
## 呼出元の責務
ArmManager: targetsが非空list、各要素FlowerTarget、ID重複なしを検証し、処理前にtupleへスナップショット化。許可・状態の変更は別途同期機構で扱う。無効入力でBUSYへ遷移しない。
ArmCommunication: トークンは接続セッションを越えて再利用しない。受理不明を成功としない。物理停止確認や完了確認の根拠・API、通信期限値、速度単位は通信詳細設計で検証する。
Pollination: 接触予定区間の指令が受理された可能性があればcontact_may_have_started=Trueとし、確実に否定できない場合もTrue。正常に全区間完了かつ退避確認の場合のみCOMPLETED。その他は接触可能性によりUNKNOWN/ABORTED_BEFORE_CONTACTへ分類。幾何学的スキップは別契約。
## 実装範囲
arm/__init__.py（副作用なし）、arm/models.py、tests/test_arm_models.py。標準unittestを採用（外部依存なし）。モデルのみ、実機・通信・設定ローダー・ArmManagerは今回実装しない。設定の実数値はTBD。
## T01レビュー対応：不変条件と変換
全フィールドの型を検証する（Enumは指定Enumのメンバーのみ、文字列を暗黙変換しない。boolは厳密なbool、reasonはstr、Noneは明示された型のみ）。DeviceStatusの接続済みでも型検証を省略しない。OperationResultは複数APIで共有するため、成功とstateの組合せをモデルで一律制限しない。ArmManagerが各API契約に従って生成する責任を持つ（initialize/standby成功はSTANDBY、close成功はDISCONNECTED、stopは下表）。失敗理由は必須。
### 花別終端結果分類（実行開始後）
C=contact_may_have_started、R=retreat_confirmed。PENDINGは全組合せでValueError（区間MotionOutcomeでは許容）。次表は実行に入った花のみ対象。
| status | C | R | モデル/花別結果 |
|---|---|---|---|
| COMPLETED | true | true | COMPLETED |
| COMPLETED | true | false | ValueError |
| COMPLETED | false | true/false | ValueError |
| FAILED/UNKNOWN | true | true/false | UNKNOWN |
| FAILED/UNKNOWN | false | true/false | ABORTED_BEFORE_CONTACT |
FAILED/UNKNOWNは理由必須。C=falseは接触予定指令が受理されていないことを根拠付きで確認できる場合のみ。退避未確認でも接触前中断と判定できるが、アームの安全・停止を保証しないためバッチは中断し、AGVは禁止。実行開始前の未着手はNOT_EXECUTED、幾何学的拒否はUNREACHABLE/UNSAFE_PATH。モデルの不正な組合せは生成時に拒否。異常な内部データを受け取った場合はArmManagerがバッチを停止し、接触なしを確証できなければUNKNOWN。正常完了済みの花は保持する。
### 停止結果の公開API変換
| requested | confirmation | send_status | stop() の結果 |
|---|---|---|---|
| true | CONFIRMED | 任意 | ok=True,state=STOPPED。reasonは内部理由を保持 |
| true | NOT_CONFIRMED/UNKNOWN | 任意 | ok=False,state=FAULT。reason必須 |
| false | NOT_CONFIRMED | NOT_ATTEMPTED | ok=False,state=FAULT。reason必須（停止要求処理失敗） |
requested=falseの他組合せはモデルで拒否。送信FAILED/UNKNOWNまたは確認NOT_CONFIRMED/UNKNOWNならreason必須、その他は空可。CONFIRMEDは有効な物理停止観測と未解消命令なしの確認が両方成立した場合に限る（IF-057/059）。送信成功のみで確認済みにしない。停止要求のない平常状態をこの変換に渡さない。既存の異常ラッチを解除しない。STOPPEDでもAGV移動・再開は不可。状態更新と結果の発行はArmManagerが同期機構下で行い、バッチ側が後からSTANDBYで上書きしない。
### 後工程の責任
許可世代・送信予約・受付線形化点・停止優先はIF-057に従う。CommandTokenは通信セッション内の命令識別子であり、許可世代とは別物。排他管理クラス・通信実装・実機の停止能力は今回のモデル実装範囲外。
