# アーム シーケンス図 v0.5
2026-12-01 / AI実装用基本設計案

関連：arm_external_interface.md、arm_operation_spec.md、arm_class_diagram.md。内部呼び出しは提案であり実機APIではない。数値、監視方式、原点復帰手順はTBD。全図に異常監視・停止優先を適用する。Sはシステム統括、MはArmManager、CはArmController、DはArmCommunication、RはDobot。

## SEQ-01 初期化・接続再試行（IF-020, OP-011, OP-012）
```mermaid
sequenceDiagram
 participant S as システム統括
 participant M as ArmManager
 participant C as ArmController
 participant D as ArmCommunication
 participant R as Dobot
 S->>S: AGV停止確認・ARM排他許可取得
 S->>M: initialize()
 M->>M: 必須設定・許可確認
 alt 設定または許可が不足
  M-->>S: 失敗、移動なし
 else 条件成立
  M->>C: initialize()
  loop 初回と設定上限内の再接続（成功で終了）
   C->>D: connect()
   D->>R: 接続
   R-->>D: 接続結果
   D-->>C: 成否
  end
  alt 接続失敗
   C-->>M: FAULT
  else 接続成功
   C->>D: read_status()
   D-->>C: 状態
   C->>C: 位置基準・原点復帰要否を確認
   alt 安全条件と承認済み位置基準手順が成立
    Note over C: 必要な場合のみ承認済み原点復帰手順を実行
    C->>C: move_to_standby() / SEQ-05
    C-->>M: 到達確認結果
   else 条件不明または失敗
    C-->>M: FAULT、移動禁止
   end
  end
  M-->>S: OperationResult
 end
```
再試行回数・間隔、接続時の機器挙動、原点復帰手順は未確定。自動再試行は起動接続に限る提案。

## SEQ-02 受粉可能判定（IF-022, OP-008）
```mermaid
sequenceDiagram
 participant S as システム統括
 participant M as ArmManager
 participant P as Pollination
 participant C as ArmController
 participant W as WorkspaceChecker
 S->>M: can_pollinate(target)
 M->>C: get_pose()
 C-->>M: current_pose
 M->>P: generate_path(target, current_pose)
 P-->>M: 補正済みMotionPath
 M->>C: check_path(path)
 C->>W: check_path(path, current_pose)
 W-->>C: PathDecision
 C-->>M: PathDecision
 M-->>S: bool（許可のみtrue）
 Note over S,W: 判定のみ、移動しない。実行時は最新姿勢で再判定
```
花の向きでは選別しない。全検出花を候補とし、到達・安全判定は必要。

## SEQ-03 一括受粉（IF-021, IF-030〜045, OP-013〜014）
```mermaid
sequenceDiagram
 participant S as システム統括
 participant M as ArmManager
 participant P as Pollination
 participant C as ArmController
 S->>S: AGV停止・校正・座標鮮度・ID除外・排他許可確認
 S->>M: pollinate_batch(targets)
 M->>M: 全入力検証・許可確認
 alt 不正入力または許可なし
  M-->>S: REJECTED、動作なし
 else 受付
  M->>M: BUSYへ遷移
  loop 入力順（異常で中断）
   M->>C: get_pose()
   C-->>M: current_pose
   M->>P: generate_path(target, current_pose)
   P-->>M: path
   M->>C: check_path(path)
   C-->>M: PathDecision
   alt 幾何学的な到達不可または経路不許可、安全に継続可能
    M->>M: UNREACHABLE または UNSAFE_PATHを記録
   else 許可
    M->>P: execute(path)
    loop 移動区間（異常で中断）
     P->>C: move_to(segment) / SEQ-04
     C-->>P: MotionOutcome
    end
    Note over P: POLLEN_CONTACT → STROKE → RETREAT。撫で終了後は保持なし
    P-->>M: 区間結果と接触段階
    alt 正常完了
     M->>M: COMPLETEDを記録
    else 異常
     M->>M: 結果分類、残りNOT_EXECUTED、処理中断
    end
   else 状態不明・異常
    M->>M: 処理中断、SEQ-06
   end
  end
  alt 異常なし
   M->>C: move_to_standby() / SEQ-05
   C-->>M: 帰還結果
   M-->>S: FINISHED（帰還確認成功）またはABORTED（失敗・花別結果保持）
  else 異常中断
   Note over M,C: SEQ-06の停止処理。自動帰還なし
   M-->>S: ABORTED、部分結果、待機未確認
  end
 end
```
正常時のみ帰還後に一括返却。異常時の返却例外は提案。全有効入力ID分の結果を保持する。CONTACT開始の可能性があり正常退避未確認ならUNKNOWN。

## SEQ-04 座標指定移動（OP-007〜010）
```mermaid
sequenceDiagram
 participant P as 呼出元
 participant C as ArmController
 participant W as WorkspaceChecker
 participant F as SafetyManager
 participant D as ArmCommunication
 participant R as Dobot
 P->>C: move_to(segment)
 C->>F: motion_allowed()
 F-->>C: 許可判定
 C->>W: 最新姿勢から区間の経路確認
 W-->>C: 判定
 alt 許可済み・経路許可
  C->>D: send_move(segment) / IF-057世代再検証・受付
  D->>R: 検証済み移動命令
  R-->>D: 受付応答
  D-->>C: CommandToken
  loop 完了または異常・期限まで
   C->>D: read_completion(token)
   D-->>C: MotionOutcome
   C->>F: motion_allowed()
   F-->>C: 継続可否
  end
  alt 完了確認
   C-->>P: COMPLETED
  else 異常または期限超過
   C->>F: request_stop(reason)
   C-->>P: FAILED または UNKNOWN
  end
 else 不許可
  C-->>P: 移動なし、理由
 end
```
受付応答は完了ではない。実API、完了判定、監視周期、移動モードはTBD。停止要求と命令発行の競合を防ぐ設計が必要。

## SEQ-05 待機位置移動・AGV許可（IF-023, IF-027, IF-036）
```mermaid
sequenceDiagram
 participant S as システム統括
 participant M as ArmManager
 participant C as ArmController
 participant G as AGV
 S->>S: AGV停止、アーム動作許可保持
 S->>M: move_to_standby()
 M->>C: move_to_standby()
 C->>C: 安全な帰還経路生成・検証・移動（SEQ-04）
 C-->>M: 位置と停止の確認結果
 M-->>S: OperationResult
 S->>M: is_standby_confirmed()
 M-->>S: 確認結果
 alt 最新確認が有効かつアーム新規動作を禁止済み
  S->>G: 移動・回転許可
 else 確認不能または異常
  S->>S: AGV移動禁止、異常通知
 end
```
バッチ内部の帰還時も同じCの手順を使う。許可の変更はIF-051に従い原子的に行う提案。待機姿勢・許可の有効期限はTBD。

## SEQ-06 異常停止と復旧（IF-025, IF-032, IF-046）
```mermaid
sequenceDiagram
 participant S as システム統括
 participant M as ArmManager
 participant F as SafetyManager
 participant D as ArmCommunication
 participant R as Dobot
 participant H as 人
 par 実行中の異常監視
  F->>D: read_status()
  D-->>F: 状態または通信異常
 and 外部からの停止要求（発生時）
  S->>M: stop()
  M->>F: request_stop(reason)
 end
 F->>F: 新規命令禁止・異常ラッチ
 F->>D: request_stop()
 D->>R: 検証済み停止命令（通信可能時）
 D-->>F: 命令送信結果と停止確認または確認不能
 F-->>M: StopOutcome
 M->>M: IF-059に従いOperationResultと状態へ変換
 M-->>S: 異常通知、部分結果（バッチ中の場合）
 S->>S: AGV移動禁止、受粉禁止
 S-->>H: 実機安全確認を要求
 Note over H,M: 確認不能なら実機側の停止手段を使用。自動帰還・自動再開禁止
 H->>S: 安全確認・復旧許可
 S->>M: initialize()（復旧手順承認後のみ）
```
監視と外部停止はどちらか一方でも発動する。並行図は両イベントが必須という意味ではない。停止処理の重複を防止する提案。UNKNOWNは復旧後も自動再処理しない。

## SEQ-07 次の植物を待つ・終了（IF-026, OP-016）
```mermaid
sequenceDiagram
 participant S as システム統括
 participant M as ArmManager
 participant C as ArmController
 participant D as ArmCommunication
 S->>M: is_standby_confirmed()
 M-->>S: true（正常帰還時）
 alt 通常運用
  Note over S,M: 接続を維持し次の植物を待つ
 else 明示的な終了要求（提案）
  S->>S: 新規動作禁止
  S->>M: close()
  M->>C: close()
  alt 安全停止確認済み
   C->>D: disconnect()
   C-->>M: 終了結果
  else 安全確認不能
   C-->>M: 終了失敗、異常通知
  end
  M-->>S: OperationResult
 end
```
終了要求の発行条件はTBD。切断は停止手段の代替ではない。

## SEQ-08 校正・花ID・AGV回転との連携（IF-004, IF-016, IF-042）
```mermaid
sequenceDiagram
 participant S as システム統括
 participant V as 画像処理
 participant M as ArmManager
 participant G as AGV
 S->>G: 停止確認
 G-->>S: 停止状態
 S->>V: 校正有効性確認・必要時自動校正
 V-->>S: 校正結果
 alt 校正失敗または無効
  S->>S: 受粉禁止・異常通知
 else 有効
  S->>V: 花検出・台基準ID照合・アーム基準XYZ取得
  V-->>S: 花情報と座標の有効性
  S->>S: 今回巡回のCOMPLETEDと再実行禁止UNKNOWNを除外
  S->>M: pollinate_batch(targets) / SEQ-03
  M-->>S: BatchResult
  S->>S: 花別状態と巡回履歴を更新
  alt 正常帰還かつ未処理花あり、位置変更で改善可能
   S->>M: is_standby_confirmed()
   M-->>S: 最新確認
   S->>S: 排他許可を切替（確認成功時のみ）
   S->>G: 位置変更（許可成立時のみ）
   G-->>S: 移動完了・停止確認
   Note over S,V: 古い座標を無効化し再検出・ID照合する
  else 異常または待機未確認
   S->>S: AGV移動禁止
  else 正常終了
   Note over S,M: 次の植物を待つ
  end
 end
```
回転後も同じIDであることを画像処理が確認できない場合は再受粉を許可しない提案。探索回数・全花検出の完了条件、校正閾値はTBD。AGV回転で花の向きが必ず改善するとは限らない。

## SEQ-09 再訪・日をまたぐ受粉（統括側、設計提案）
```mermaid
sequenceDiagram
 participant S as システム統括
 participant V as 画像処理
 participant H as 永続履歴管理
 participant M as ArmManager
 S->>V: 台識別・花ID照合・最新XYZ取得
 V-->>S: 花情報・照合状態
 S->>H: 台IDと花IDの履歴取得
 H-->>S: 巡回履歴・前回結果
 alt ID照合確定かつ計画受粉の対象
  S->>M: pollinate_batch(targets) / SEQ-03
  M-->>S: BatchResult
  S->>H: 巡回ID・時刻・結果保存
 else ID不明または再実行禁止
  S->>S: 自動実行保留・確認要求
 end
```
40日保持の起算点・受粉間隔・照合アルゴリズムはTBD。台IDは搬送台車IDと分ける案（台車が交換される可能性があるため）。


## v0.4 開発範囲
`feature_priority.md` を参照。長期ID・40日履歴は将来要件として維持するが、今回のデモの必須完成条件ではない。優先度はチーム承認前の案。安全条件は省略不可。

## v0.5 共通注記
IF-051〜056を全図に適用する。統括がARM許可を保持している間はAGV許可を付与しない。正常帰還確認後のみARM許可を解除してAGV許可へ切替可能。異常時は双方禁止を維持し人の復旧許可を待つ。接続・通信・移動・停止の待機は有限期限を持つ。期限値・実機停止手段・監視方式はTBD。SEQ-03の入力拒否ではBUSYへ遷移しない。

## SEQ-10 許可失効と指令受付（T01追補）
```mermaid
sequenceDiagram
 participant S as 統括・許可管理
 participant D as 単一通信実行者
 participant F as 安全管理
 D->>S: 世代付き予約の受付を要求
 alt 失効が受付より先
  S-->>D: 拒否・送信なし
 else 有効な受付が先
  S-->>D: 送信中記録を登録
  Note over D: 物理送信の前後で失効し得る
  S->>S: 失効・世代更新・双方禁止
  S->>F: 停止要求ラッチ
  Note over D,F: 進行中通信は有限期限で終結・未解消なら異常
  F->>D: 停止処理を最優先
  D-->>F: StopOutcome
  Note over S,F: 遅延通常送信なしと物理停止を確認できなければFAULT
 end
```
通常経路はSEQ-04。失効と受付の線形化点、書込み前取消しの扱い、停止確認条件はIF-057/059を正とする。図は物理停止保証ではない。
