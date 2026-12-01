# T05 WorkspaceChecker 詳細設計（レビュー案）
2026-12-01 / IF-010,022,031,051,057 / OP-008,017 / AT-03
## 責務
指令座標系の現在姿勢から補正済みMotionPath全体を判定する。工具補正、経路生成、通信、停止、花ID管理は責務外。判定は動作許可ではない。T05は仮想空間限定。実機の逆運動学、関節限界、リンク・工具の掃引体積、障害物地図、許可接触条件はTBD。直方体や先端の線分だけで実機の安全を保証しない。
## APIと型
arm/workspace.py、tests/test_workspace.py。WorkspaceChecker(policy: WorkspacePolicy | None)。check_path(path:MotionPath,current_pose:Pose)->PathDecision。既存公開型を維持。
- AxisRange(minimum:float,maximum:float)：有限、bool不可、minimum<maximum。閉区間。
- WorkspaceLimits(x,y,z,r:AxisRange)：全軸必須。
- AABB(minimum:Vector3,maximum:Vector3)：各軸minimum<maximum、閉領域。
- WorkspacePolicy(limits,obstacles:tuple[AABB,...],clearance_mm:float,max_speed:float,allowed_phases:tuple[MotionPhase,...],revision:str,mock_only:bool=True)：不変型。clearance有限非負、max_speed有限正、phase非空・重複不可、revision非空、mock_only厳密True。数値は仮想試験のみ。障害物なしは明示的な仮想空間のみ許容。未測定を空tupleで代用しない。
- SegmentEvaluator Protocol: evaluate(start:Pose,segment:MotionSegment,policy:WorkspacePolicy)->PathDecision。純粋、有限時間、副作用なし。MockLinearEvaluatorを仮想直線専用で実装する案。テスト用評価器で例外・不正戻り値を注入可能。実機有効化APIは設けない。
型違反は生成時TypeError、値違反はValueError。判定入口の無効入力、policyなし、評価不能はUNKNOWN（理由必須）。実機設定は作らない。
## 判定手順
1. 設定と入力型を検証し、現在姿勢の全軸範囲と膨張障害物との非接触を確認。現在姿勢が不明・範囲外・障害物内/境界上ならUNKNOWN。現在状態の異常を花のスキップ扱いしない。
2. current_poseから順番に全区間を検査。各目標XYZ/Rの範囲外はUNREACHABLE、速度超過・phase不許可はUNSAFE。境界値の速度・軸範囲は許容。速度単位の実機対応はTBD。
3. 仮想直線モデルではXYZ線分と各軸をclearance_mmで膨張した閉AABBの交差を解析的に判定（slab法等）。始終点・途中・接線・面/辺/角への接触はUNSAFE。平行軸・零長線分も扱う。離散点のみのサンプリングは使わない。非有限中間値・数値例外はUNKNOWN。仮想Rは数値範囲のみで実回転形状は保証しない。明確な非交差を確証できない数値条件は許可しない。
4. 各区間の開始点は直前の指令姿勢。最初の不許可で返す。現在状態の確認を最優先し、各区間では範囲外→速度/phase→障害物の順。評価器例外・不正型・UNKNOWNを許可に変換しない。全区間ALLOWEDのみALLOWED。不許可の理由に区間番号と分類を含める。優先分類は継続安全の証明ではない。
5. 計画時の判定は実行許可に流用しない。T06で各区間直前に新鮮な現在姿勢を取得し、policy revision・環境世代・許可世代に紐付けて再判定。受付までに失効した場合はIF-057の共有ロックで拒否。幾何学的拒否でスキップ可能なのは当該花未送信・未接触かつ継続安全が確認済みの場合のみ。開始後の不許可は中断分類。UNKNOWNは異常停止の対象。
## 接触
POLLEN_CONTACT/STROKEでも検査を省略しない。仮想障害物は全て接触禁止。将来の許可接触対象、工具部分、範囲、速度・力・花形状は別途決定。工具オフセットはPollinationの責務。
## ゲート
T06/T07で再判定と補正済み経路、T08で花別結果分類を検証。T09以前に座標基準・運動モード・関節限界・工具/リンク/障害物形状・余裕・精度・許可接触条件を確定し、実機用判定器を別途設計・検証・承認する。T05のALLOWEDは仮想モデル内に限る。
## T05レビュー追補：区間承認への接続
WorkspaceCheckerのPathDecisionは純粋な判定結果のまま変更しない。区間承認発行器は最新PoseEvidenceから1区間のMotionPathを作り、check_pathをロック外で実行。ALLOWEDのみ、判定前後の券・環境・policy revision・最新姿勢証拠の一致を共有ロックで確認し、MotionInterlockへ一回限りのSegmentAuthorizationを登録する。対象segment（姿勢・速度・phase）、開始姿勢証拠ID/時刻/セッション/epoch、券・環境・policy revision、期限を固定。判定途中の更新・失効・期限切れで登録拒否。承認の消費・予約・受付は safety_manager_design.md の具体APIを正とする。任意のPathDecisionを実行許可として受け取らない。T05では発行器の仮想接続をテスト、T06で上位制御を接続。
