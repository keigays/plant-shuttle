# T10-V 画像処理詳細設計・クラス図
2026-12-03 / 設計案。基準 main 7acd772。実装・実機・閾値確定なし。関連 P07–09/P11、IF-002/004/010/012/014–016/042/044/051–059。既存アーム公開型を変更しない。
## 1 責任とデータ境界
画像処理は観測・推定・ID照合を担当し、移動許可、受粉済み台帳、AGV命令、アーム命令は統括の責任。カメラとアームは運転中固定、配置変更は再校正。台を持ち上げた状態で観測する。造花を使う。推定できない花を黙って正常としない。
| クラス候補 / 配置 | 責任・メソッド案 |
|---|---|
| vision/models.py | immutable FrameStamp, Detection2D, RigidTransform, PlatformPose, ViewObservation, FlowerEstimate, VisionResult, VisionContext |
| vision/camera.py / CameraSource | 明示 open(config), capture(deadline), close。生成/import時に機器アクセスしない。テスト用画像ソースを差し替え |
| vision/detection.py / FlowerDetector | detect(frame) -> tuple[Detection2D,...]。YOLO実装を隔離、色・描画・推論分離、クラス名検証 |
| vision/markers.py / MarkerPoseEstimator | estimate(frame, calibration, board) -> PoseResult。台ボードとアーム固定ボードを別識別 |
| vision/calibration.py / CalibrationRegistry | load_candidate, validate, activate。環境改訂と校正IDを管理。詳細 environment_calibration_design.md |
| vision/triangulation.py / Triangulator | reconstruct(view_a,view_b,matches) -> estimates。純粋幾何、失敗理由付き |
| vision/association.py / ViewMatcher | match(a,b) -> 対応と曖昧/未対応。画像・幾何に基づく一対一対応 |
| vision/identity.py / FlowerIdRegistry | associate(platform_id, visit_id, estimates) -> ID付き推定。台座標で一対一照合、曖昧なら保留 |
| vision/vision_manager.py / VisionManager | observe(context), reconstruct(context,a,b), build_targets(context,estimates)。統括から観測条件を渡される。自らAGV/アームを動かさない |
| system/統括（別工程） | 観測順・移動要求・停止証拠・受粉台帳・最終座標の鮮度・排他を管理 |
実装ファイル名は案。外部境界は次節を優先。

```mermaid
classDiagram
class VisionManager {
  +observe(context) ViewObservation
  +reconstruct(context, viewA, viewB) VisionResult
  +build_targets(context, estimates) TargetBatch
}
class CameraSource {
  +open(config)
  +capture(deadline) FrameStamp
  +close()
}
class FlowerDetector {
  +detect(frame) Detection2D
}
class MarkerPoseEstimator {
  +estimate(frame, calibration, board) PlatformPose
}
class CalibrationRegistry {
  +load_candidate()
  +validate()
  +activate()
}
class ViewMatcher {
  +match(viewA, viewB)
}
class Triangulator {
  +reconstruct(viewA, viewB, matches)
}
class FlowerIdRegistry {
  +associate(platformId, visitId, estimates)
}
class SystemCoordinator
class ArmManager {
  +pollinate_batch(targets) BatchResult
}
SystemCoordinator --> VisionManager
SystemCoordinator --> ArmManager
VisionManager --> CameraSource
VisionManager --> FlowerDetector
VisionManager --> MarkerPoseEstimator
VisionManager --> CalibrationRegistry
VisionManager --> ViewMatcher
VisionManager --> Triangulator
VisionManager --> FlowerIdRegistry
ViewMatcher --> Triangulator : matched observations
```
図は提案、レンダラによる構文確認未実施。CameraSource.capture は画像と時刻メタデータの組を返す。FlowerDetector は複数検出を返す（図は要素型の略記）。
## 2 データ契約
| 型 | 必須情報・不変条件 |
|---|---|
| FrameStamp / CapturedFrame | camera_id, source_epoch, frame_id, captured_at（ホスト単調時計で保証可能な取得時刻/区間）, resolution, immutable image ownership, context revision。古いバッファ映像の再利用不可 |
| Detection2D | frame_id, class_name, bbox_xyxy_px, center_uv_px（float）, confidence, center_method。範囲外・非有限拒否。検出枠中心は受粉点の近似であり雌しべ位置の実測ではない |
| RigidTransform | from_frame,to_frame, matrix 4×4, units=mm, revision, source/quality。有限、下行[0,0,0,1]、Rの直交・det +1、方向一致 |
| PlatformPose | platform_id, T_C_P, frame_id, board_revision, reprojection_error_px, observed_at, quality/reason。台が複数見える/ID競合は拒否 |
| ViewObservation | 同一FrameStampからの検出と台姿勢、停止証拠ID、environment_revision、calibration_id、platform_id、visit_id。欠落項目を成功扱いしない |
| FlowerEstimate | point_P_mm, flower_id（確定前はなし）, source_views, reprojection errors, uncertainty/quality, status, reason。非有限・負深度は拒否 |
| VisionContext | visit_id, platform_id, environment_revision, calibration_id, current_stop_evidence, deadline。統括発行の世代を再取得して古い要求に貼り直さない |
| VisionResult/TargetBatch | OK/PARTIAL/EMPTY/INVALID/UNKNOWN, 推定/拒否の一覧と理由、対象最終観測の版/時刻/停止証拠、valid_until。EMPTYは観測成功で候補なしであり全花発見とは違う |
上記時刻の真の撮影時刻取得可能性は現物確認。取得できない場合は上限評価可能な取得区間を使用し、その鮮度を証明できなければ受粉対象にしない。画像配列の可変共有禁止（コピーまたは不変所有）。モデル名/閾値/デバイスは設定で管理、無断GPU/CPU切替で成功扱いしない。
## 3 幾何・2視点方式
右手系、mm。C: カメラ（OpenCV x右,y下,z前）、P: 植物台、B: アーム基準、M: アーム固定ボード、S: ステーション（将来の全体位置管理）。T_A_B はB座標の列ベクトルをA座標に写す。T_B_C = T_B_M * inverse(T_C_M)。
固定カメラが植物台の移動前後を撮影する。各観測iの台姿勢 T_C_Pi = [R_i,t_i] を独立取得。花が台に対して静止している仮定を用い、歪み補正した正規化画素 q_i について q_i ~ [R_i|t_i] * X_P を満たすX_Pを線形三角測量（DLT/SVD、必要時再投影最小化）する。カメラが固定でも台座標から見た視点が変わる。歪み補正でKを除いた正規化点にK付き投影行列を混ぜない。実際の移動量/姿勢を使用し、指令距離を真値にしない。優先案は台ArUcoの両観測。AGV推定は独立整合確認/代替候補（座標変換、時刻、精度を検証できる場合だけ）。両者が不一致なら拒否。ArUco採否・枚数・配置はQ06。
2視点の対応は台姿勢からの相対幾何（エピポーラ残差）、クラス、外観等を候補にし、一対一割当と閾値・次善との差を検査。単純に画像上の近い順で対応させない。候補が曖昧なら再観測か保留。DLTの退化・基線不足・低視差・ランク不足、両視点正深度、両側再投影誤差、推定誤差上限を検査。深度の精度閾値は現物測定で確定。花の揺れ/変形は仮定違反として残差と追加観測で検査する（残差だけで真値は保証しない）。
最後の停止姿勢 T_C_Pfinal で point_B = T_B_C * T_C_Pfinal * point_P。観測AからBへの意図した世代変更は統括の対応する移動命令と停止証拠で追跡する。Aを再利用可能なのは同一巡回・台・校正・連続移動の明示履歴がある二視点推定入力のみ。Aのアーム座標をBで使わない。第三の姿勢へ移動したら新観測・照合・最終座標生成が必要。校正変更、台ID変更、不明移動ではペア破棄。
## 4 花ID・回転
IDの範囲は (platform_id, visit_id, plant_slot_id, flower_id)。今回は固定のplant_slot 1を使う案。アーム境界では既存int型flower_idに衝突しない巡回内割当を行う。台/植物/花の将来の一対多をデータ境界で保持。照合は台座標で距離・推定誤差・一対一性を検査し、同点/重複/揺れの疑いで曖昧保留。未照合を直ちに新IDにしない（既存花でない証拠が必要）。既存受粉済み/UNKNOWNは統括台帳に残す。見失っても別IDで自動再実行しない。COMPLETED等の分類は既存IF-030–046。
回転前はアーム待機・停止確認→AGV排他、回転後はAGV停止・新環境証拠→再観測。回転と三角測量の水平移動を別の目的として扱う。見える全花が届くとき回転不要という要求と全花発見の終了基準はQ07（追加観測・角度・回数上限は未確定）。到達不可は統括が位置変更を判断、アームの結果UNKNOWNでは再実行しない。
## 5 安全・運用
画像だけで運動の停止確認を保証しない。停止状態と有効な校正、期限・世代・IDを統括が採用前/アーム投入前に照合し、変化時は旧結果破棄。動作中の監視失効は既存排他停止契約へ。推定不明/期限超過/カメラ切断/校正欠落は動作を許可しない。写真から人検出する将来拡張は別SafetyEvidenceProvider、追加装置の実装は今回対象外。既存現場停止手段の確認必須。
## 6 実装順案
V-A データ型・純粋変換・合成幾何・テスト→V-B 校正/設定検証→V-C 画像ソース/YOLO/ArUco（録画/静止画から）→V-D 対応・ID・VisionManager→V-E 許可済み観測の精度評価と統合。GPU/カメラ/AGVがなくても純粋計算を検証する。既存実験コードは移動/削除せず必要な処理を抽出する。実機/カメラ操作は別承認。テスト仕様 vision_test_spec.md。
