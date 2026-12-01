# アームクラス図 v0.5
2026-12-01 / 設計提案。公開契約は arm_external_interface.md、動作要件は arm_operation_spec.md を参照。実機APIではない。

```mermaid
classDiagram
class ArmManager {
  -state : ArmState
  -controller : ArmController
  -pollination : Pollination
  -safety : SafetyManager
  +initialize() OperationResult
  +pollinate_batch(targets) BatchResult
  +can_pollinate(target) bool
  +move_to_standby() OperationResult
  +is_standby_confirmed() bool
  +get_state() ArmState
  +stop() OperationResult
  +close() OperationResult
}
class Pollination {
  -tool_offset : Vector3
  -approach_distance : float
  -transfer_clearance : float
  -contact_speed : float
  -pollen_radius_mm : float
  -stroke_radius_mm : float
  -stroke_turns : float
  -stroke_waypoint_count : int
  +generate_pollen_path(target) MotionPath
  +generate_stroke_path(target) MotionPath
  -travel_speed : float
  +generate_path(target, current_pose) MotionPath
  +execute(path) PollinationMotionOutcome
}
class ArmController {
  -standby_pose : Pose
  -acceleration : float
  -communication : ArmCommunication
  -workspace : WorkspaceChecker
  -safety : SafetyManager
  +initialize() OperationResult
  +get_pose() Pose
  +check_path(path) PathDecision
  +move_to(segment) MotionOutcome
  +move_to_standby() OperationResult
  +is_standby_confirmed() bool
  +close() OperationResult
}
class WorkspaceChecker {
  -workspace_limits
  -collision_check_policy
  +check_path(path, current_pose) PathDecision
}
class ArmCommunication {
  -serial_port : str
  -device
  -connected : bool
  +connect() bool
  +read_pose() Pose
  +read_status() DeviceStatus
  +send_move(segment) CommandToken
  +read_completion(token) MotionOutcome
  +request_stop() StopOutcome
  +disconnect()
}
class SafetyManager {
  -stop_requested : bool
  -fault_reason : str
  -motion_timeout_s : float
  +motion_allowed() bool
  +monitor()
  +request_stop(reason) StopOutcome
}
class Vector3 {
  +x : float
  +y : float
  +z : float
}
class Pose {
  +x : float
  +y : float
  +z : float
  +r : float
}
class FlowerTarget {
  +flower_id : int
  +position : Vector3
}
class PollinationResult {
  +flower_id : int
  +status : ResultStatus
  +reason : str
}
class BatchResult {
  +status : BatchStatus
  +results : tuple
  +final_state : ArmState
  +standby_confirmed : bool
  +reason : str
}
class OperationResult {
  +ok : bool
  +state : ArmState
  +reason : str
}
class MotionPath {
  +segments : tuple
}
class MotionSegment {
  +command_pose : Pose
  +speed : float
  +phase : MotionPhase
}
class PathDecision {
  +status : PathStatus
  +reason : str
}
class MotionOutcome {
  +status : MotionStatus
  +reason : str
}
ArmManager --> Pollination
ArmManager --> ArmController
ArmManager --> SafetyManager
ArmManager ..> FlowerTarget
ArmManager ..> BatchResult
ArmManager ..> OperationResult
Pollination --> ArmController
Pollination ..> MotionPath
ArmController --> WorkspaceChecker
ArmController --> ArmCommunication
ArmController --> SafetyManager
SafetyManager --> ArmCommunication
FlowerTarget *-- Vector3
BatchResult *-- PollinationResult
MotionPath *-- MotionSegment
MotionSegment *-- Pose
WorkspaceChecker ..> PathDecision
ArmController ..> MotionOutcome
```

## 内部データ契約（提案）
- MotionPath: 開始姿勢からの移動区間の順序付き集合。MotionSegment は指令姿勢、速度、段階（TRANSFER, APPROACH, POLLEN_CONTACT, STROKE, RETREAT, STANDBY）を持つ。移動モードは設定に従う（TBD）。POLLEN_CONTACT と STROKE は複数区間を許容。一連の完了を1回と数える。
- PathStatus: ALLOWED, UNREACHABLE, UNSAFE, UNKNOWN。UNKNOWN は許可しない。状態・通信異常ならバッチ中断、安全な幾何学的拒否ならスキップ。
- MotionStatus: PENDING, COMPLETED, FAILED, UNKNOWN。命令受付と動作完了を区別する。CommandToken と DeviceStatus の論理型は arm_models_design.md に定義する。実APIとの対応は通信詳細設計で検証する。
- Pollination.execute の PollinationMotionOutcome は全区間の結果に加え、接触予定区間が開始された可能性と退避完了の情報を保持する設計とする（詳細型は arm_models_design.md）。
- 安全管理は停止の窓口を一本化し、アーム制御からも利用する。通信の所有者は ArmCommunication のみ。並行監視の実装は TBD。統括の排他許可機構を注入する案はIF-051を参照。
- ブラシ補正は従来どおり Pollination に集約。待機座標は補正済みの機器指令姿勢として設定する。二重補正禁止。
- クラスの関連矢印は利用関係であり実行順序ではない。内部メソッド名・型は設計案、公開型は外部仕様書を正とする。
- 花IDの生成・照合、AGV移動許可、校正、再受粉の判断はアームの範囲外。

- 日をまたぐ花ID、40日履歴、巡回スケジュールは統括・画像処理の責務。アーム公開契約は維持する。円状経路の具体的な補間はTBD。


## v0.4 開発範囲
`feature_priority.md` を参照。長期ID・40日履歴は将来要件として維持するが、今回のデモの必須完成条件ではない。優先度はチーム承認前の案。安全条件は省略不可。

## v0.5 内部型の補足
- StopOutcomeは停止要求・送信結果・物理停止確認を区別する。MotionOutcomeは区間結果。Pollination.executeは全経路の結果として PollinationMotionOutcome を返す（図の戻り型もこの型を正とする）。
- 公開型は外部仕様書、内部型のフィールド・不変条件は arm_models_design.md を正とする。実機APIへの対応はTBD。

T01追補：ArmManagerが花別終端結果・StopOutcomeからOperationResultへの変換を担当する。変換表は arm_models_design.md。ArmCommunicationの通常指令受付はIF-057の世代検証・単一通信実行者を経由する。許可管理クラスの具体的APIはT03/T05で設計する。

## T05詳細設計への参照
WorkspaceCheckerの判定契約は workspace_design.md、SafetyManagerと統括所有のMotionInterlockは safety_manager_design.md を参照。既存公開ArmManager APIを維持。T04通信境界への明示券・予約連携の具体APIはレビューで確定する設計案。実機通信方式・実機判定器は別ゲート。

## T06内部詳細設計案
arm_controller_design.md を参照。公開ArmManager APIは変更せず、内部Controllerは明示ticketを受け、move_toの詳細戻り型SegmentExecutionとexecute_pathのPathExecutionを提案（受理可能性・幾何拒否・部分結果を保持）。既存通信/監視/排他を再利用。T06設計レビュー後に内部型・境界追補を確定する。

T06レビュー追補：内部Controller.close(*,ticket=None)で期待所有権を明示し、MotionInterlock.begin_arm_closeとArmCommunication.shutdownを利用する提案。ArmManager公開close()は維持。PathExecutionはpreflight/requested_count/results/completed/reasonを持つ。詳細はarm_controller_design.md。
