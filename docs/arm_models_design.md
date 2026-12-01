# 共通データクラス詳細設計 v0.5
2026-12-01 / レビュー案 / 実装対象 arm/models.py
## 目的と境界
外部契約IF-010〜016、IF-020〜027、IF-030〜056と内部クラス図をPython標準ライブラリのみで表現する。機器通信、座標変換、経路生成、時刻取得、設定読込、状態遷移、排他ロックは別クラスの責務。import時に副作用なし。pydobotや既存検証スクリプトをimportしない。
## 型の実装方針
dataclass(frozen=True) と Enum を利用。公開型の名前・フィールド順・Enum.value は外部仕様書を維持する。内部型は下表を正とする。数値はintまたはfloat（bool除外）、有限、floatへ正規化。範囲や正負の物理制約は設定が必要な場合は別クラスへ委ねる。型不一致はTypeError、値不正はValueError。巨大intのfloat変換不能はValueError。tupleは厳密にtuple、要素型も検証。reasonはstr、失敗・拒否・不明の理由は空白のみ不可。識別子は厳密なint（bool除外）、符号の制約は設けない。外部入力が不正な場合はArmManagerが捕捉し、移動せずREJECTEDに変換する。モデル自体に実機安全保証の意味はない。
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
内部Enum.valueも小文字。StopOutcomeはrequested=FalseならNOT_ATTEMPTEDかつNOT_CONFIRMED。停止未確認・送信失敗/不明は理由必須。CONFIRMEDは別の検証済み観測で物理停止を確認した場合のみで、送信成功と独立。DeviceStatusがconnected=Falseならpose=None、motion=UNKNOWN、fault=None。connected=Trueでも不明を許す。PollinationMotionOutcomeはCOMPLETEDならcontact_may_have_started=Trueかつretreat_confirmed=True、FAILED/UNKNOWNは理由必須。全経路の完了を表し、実際の花接触を証明しない。
## 呼出元の責務
ArmManager: targetsが非空list、各要素FlowerTarget、ID重複なしを検証し、処理前にtupleへスナップショット化。許可・状態の変更は別途同期機構で扱う。無効入力でBUSYへ遷移しない。
ArmCommunication: トークンは接続セッションを越えて再利用しない。受理不明を成功としない。物理停止確認や完了確認の根拠・API、通信期限値、速度単位は通信詳細設計で検証する。
Pollination: 接触予定区間の指令が受理された可能性があればcontact_may_have_started=Trueとし、確実に否定できない場合もTrue。正常に全区間完了かつ退避確認の場合のみCOMPLETED。その他は接触可能性によりUNKNOWN/ABORTED_BEFORE_CONTACTへ分類。幾何学的スキップは別契約。
## 実装範囲
arm/__init__.py（副作用なし）、arm/models.py、tests/test_arm_models.py。標準unittestを採用（外部依存なし）。モデルのみ、実機・通信・設定ローダー・ArmManagerは今回実装しない。設定の実数値はTBD。