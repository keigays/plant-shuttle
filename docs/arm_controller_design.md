# T06 ArmController 詳細設計（レビュー案）
2026-12-01。基準 main feff1d6d27db77696037d5f766b2d88308c46db8（T05 PR #6 squash merge済み）。IF-020/023/026/027/035/037/040/043/051/054〜059、AT-04/12に対応。標準ライブラリ・統括連携モック限定。公開ArmManager契約は変更しない。
## 1. 責任
ArmControllerは、上位から渡された機器指令姿勢・経路の検証、単一区間の受付、監視、完了、初期化、待機確認、安全終了を同期的に組み立てる。統括だけが許可券を発行/解除する。Controllerは同じ券を全下位呼出しに明示し、現世代を取り直さない。PollinationはT07で花座標補正と経路生成、ArmManagerはT08で花別結果と公開状態管理を担当。経路自動探索、実機通信、実際の原点復帰、花ID、AGV動作、再接続は対象外。起動再接続はSHOULDとして保留（IF-056）。接続失敗は異常通知・双方禁止。
## 2. ファイル・依存と設定
arm/arm_controller.py、tests/test_arm_controller.py、tests/test_arm_controller_integration.py。既存modelsを維持。ControllerPolicy（frozen、mock_only=True、standby_pose:Pose、standby_speed:float、operation_timeout:float、poll_interval:float、standby_proof_ttl:float、max_polls:int）は明示注入、数値は有限正値、max_pollsは正int・bool不可、poll_interval<operation_timeout。standby_poseは工具補正済み機器指令姿勢、Rは度。実機設定ファイルのnullは変更しない。モック用値は試験fixtureのみ。加速度・実機速度単位・ホーム条件・許容誤差・周期はTBD。姿勢一致は通信側と同一の純粋pose_matchesを利用（モック完全一致）。偽の一致や例外は拒否。
Constructor(communication:ArmCommunication, workspace:WorkspaceChecker, safety:SafetyManager, interlock:MotionInterlock, *, policy:ControllerPolicy, clock, wait_interval) 。interlock/clock/共有RLockの同一性、モック専用構成、登録policyを検証。構築時にI/Oしない。wait_intervalは停止割込み可能な有限待機の注入点（実時間Event.wait、試験用ManualClock進行など）。ブロッキング無制限の任意callbackを本番採用しない。SegmentAuthorizationIssuerは同じworkspaceから構築。
## 3. 内部API（提案）
| API | 契約 |
|---|---|
| initialize(*,ticket)->OperationResult | INITIALIZE券、接続、論理設定、完了確認、位置基準証拠、待機移動/確認。既接続時の再初期化拒否。 |
| get_pose(*,ticket)->Pose | read_pose_evidenceの新鮮な停止姿勢。失敗CommunicationError。 |
| check_path(path:MotionPath,*,ticket)->PathDecision | 新鮮な停止姿勢から全経路を判定、診断のみ、MOVEなし。実行許可ではない。 |
| move_to(segment:MotionSegment,*,ticket)->SegmentExecution | 単一区間、終端のみ。 |
| execute_path(path:MotionPath,*,ticket)->PathExecution | 全体事前判定後、各区間を逐次再判定・実行。上位に途中結果を保持。 |
| move_to_standby(*,ticket)->OperationResult | INITIALIZE/STANDBY/POLLINATIONの同じ券、明示standby区間、到達証拠登録。 |
| is_standby_confirmed()->bool | 通信なし、現証拠の有効性を同期確認。古いboolは使わない。 |
| close()->OperationResult | 安全停止を確認して切断。AGV動作中や別ownerに干渉しない。 |
追加内部型（arm_controller.py内frozen）：SegmentExecution(decision:PathDecision, outcome:MotionOutcome, acceptance_may_have_occurred:bool)。outcomeはPENDING不可、COMPLETEDはALLOWEDかつacceptance=True。経路拒否のUNREACHABLE/UNSAFEはFAILEDかつFalseで安全な幾何拒否、UNKNOWNはUNKNOWNでFalse（未送信確実時のみ）。送信受理不明はTrue、token取得済みはTrue、例外後にFalseへ戻さない。上位は接触予定phaseとこのboolでT07の接触可能性を分類する。PathExecution(results:tuple[SegmentExecution,...], completed:bool, reason:str)は実際に検査/試行した区間の順序、未着手区間を成功扱いしない。全経路事前拒否時results空、reason必須、別途preflight:PathDecisionを保持。completed=Trueは全区間COMPLETEDのみ。公開モデルは変更しない。既存クラス図のmove_to戻り型を内部型へ詳細化する理由は受理不明と幾何拒否を区別するため。
## 4. 初期化
通常操作は一つの非再入operation gateで直列化、重複要求は通信なし拒否。内部helperはgateを再取得しない。停止は別経路で割込み可能。共有RLockを通信待ち中保持しない。券・構成を事前検証し、INITIALIZE券でconnect(ticket=...)。論理send_mock_settingと同じtokenの完了を確認し、実機速度/加速度を設定したとは扱わない。現在のT05 _submitはSETTINGにもMOVEの必要証拠を参照するため、T06の初期化モックは統括が位置基準・route_approvedを事前に実証済みとして注入する場合に限定。実機ホームや基準確立を推測で行わない。位置基準未成立時は移動せず失敗。新鮮な停止姿勢を取得、待機経路（直接1区間）を判定し移動、到達確認。直線不可なら拒否し自動迂回しない。正常initializeはSTANDBY。券解除は呼出側。失敗時は下記異常処理。
## 5. 区間実行
全体事前判定は副作用なしの診断（姿勢読取のみ）。区間ごとにread_pose_evidence(ticket=...)、workspace.check_path(MotionPath((segment,)),pose)、issuer.issue(ticket,start,segment,valid_until=...)。期限・現券・姿勢・policyをT05受付で再検証。ALLOWED以外は送信なし。明確な幾何拒否は未受付なら正常なスキップ候補（花分類は上位）。UNKNOWN、現在券証拠消失、通信異常は中断・停止。承認Noneは幾何拒否と同一視せず、古い券の純粋拒否を除き不明として処理。send_moveは一度だけ、token受領後は同じtokenのread_completionを反復。各反復でSafetyManager.monitor()を実行（初回も必須）、PENDINGなら停止割込み可能な有限待機、COMPLETEDなら新しい停止姿勢をread_pose_evidenceで取得し目標一致を確認。通信のCOMPLETEDだけでは停止状態が保証されないためこの再確認が必須。観測がMOVING/不明/異常/不一致ならUNKNOWN・停止。次区間を先行投入しない。正常移動後はREADY相当（公開stateはT08）。停止姿勢取得後のmonitorで新鮮statusを確認。直前のMOVING観測を停止とみなさない。
## 6. 期限・監視・停止
operation開始に単一の絶対論理期限、実時間期限、max_pollsを設定。全区間と設定/初期化/確認に共通、反復や入れ子でリセットしない。個々の下位通信は既存の有限期限・券・証拠・承認期限に従う。現行ArmCommunicationは明示operation deadlineを受け取らないため、厳密に上位期限を下位I/Oに伝播するには追加の最小内部API変更が必要（レビュー対象）。提案：connect/read_pose_evidence/send_mock_setting/send_move/read_completion/read_status_evidenceに任意keyword-only deadlineを追加し、既存_requestのdeadlineへminで伝播。SafetyManager.monitorにも任意deadlineを追加しcontext期限・実時間待機に反映。省略時既存契約維持、旧MockPermit回帰を保つ。T05の命令期限は現状submitの短い通信期限/承認期限にも制限されるため延長しない。全体期限が短い場合も下位を超過させない。期限後は成功公開不可。待機時計停止時も実時間上限/max_pollsで終了、停止処理は独立した既存有限停止期限を使う（全体期限に追加の停止時間があり得る）。数値はモック試験のみ。
同期ループ内の監視と通信待ち中の割込み停止でT06を構成。独立した周期監視スレッド・統括監視ライフサイクルはT08で設計し、実機保証はT09。通信中は単一worker、無制限停止待ち禁止。外部stopはSafetyManager.request_stopへ、Controllerは同じ結果を共有し自動帰還・再送・再接続しない。確定失敗FAILED、受理/完了不明UNKNOWN、reason保持。異常時のOperationResultはStopOutcome確認＋未解消/隔離なしでSTOPPED、そうでなければFAULT。古い券の事前拒否だけで健全な別ownerをrevokeしない。停止/異常後の成功状態公開は共有ロックで再検証して拒否。
## 7. 待機証拠・解除境界（重要）
T05統合試験では終了証拠をfixtureが直接注入した。T06では実モック観測から作る。待機区間完了後、最新PoseEvidenceと採用済StatusEvidence（同session/現券/環境/policy、両方期限内、STOPPED、fault=False、pose一致、status.poseもstandby_pose一致、発行/採用後の変更なし）、下位未解消・予約・accepted・隔離・faultなしを共有ロックで照合。純粋pose_matchesの評価はロック外、評価前後snapshot照合。待機確認の線形化時に4つのARM_END_REQUIRED証拠を同一batchで登録し、観測時刻は両証拠の古い方、valid_until=min(両証拠期限,券/必要証拠期限,観測時刻+standby_proof_ttl)。source_epochは通信session。旧証拠の再時刻付け禁止。T05 update_evidence_batchとset_evidence_epochを使うが、終了証拠の発行に必要な原子的な照合をInterlockの専用内部APIとして最小追加する案（publish_arm_standby(ticket,pose_evidence,status_evidence,*,valid_until,expected_snapshot)）。任意のboolだけから発行しない。Controllerにgrant/release権限なし。
is_standby_confirmedは通信なし、Interlockの読み取り専用確認API（提案 standby_confirmed()）で現在の有効な終了証拠、session、環境、停止/異常なし、未解消/accepted/予約なし、通信隔離なし、最後の移動完了より新しい証拠を確認。正常release後も証拠期限内ならTrue、AGV開始による環境変更・失効・切断・新MOVE・期限切れでFalse。AGV開始可否とは別（統括が原子的にgrant）。終了証拠の登録は現券のまま行い、T05 releaseのticket_id/完了revision契約を維持。監視/姿勢更新で不必要に既存待機証拠の鮮度を延長しない。帰還失敗はTrueを返さない。すでに待機位置でも新鮮な停止観測を取得し、幾何判定後に無移動で確認できる設計。異常時の自動帰還なし。
## 8. close
通常operation gate取得不能ならcloseは拒否（stopのみ割込み可）。AGV券保有中は停止/切断しない。正常NONEまたは自分のARM券のとき、SafetyManager.request_stopで双方禁止と停止確認、未解消/隔離なし、ArmCommunication.disconnect、close_workerを有限待機で行う。所有者確認と停止ラッチを共有ロックで原子的に行う専用内部helperを検討（確認と停止要求の間にAGV grantが通らないこと）。正常待機中は接続維持、closeは明示終了のみ。未接続かつ副作用なしの状態なら通信なしでworker終了可。停止不明時に切断を代替にしない。close後は再利用不可。公開ArmManagerの状態・復旧方針はT08。実機操作禁止。
## 9. 変更範囲とレビュー
既存7スイート210件を回帰。必要最小限のArmCommunication/SafetyManager/MotionInterlock内部API変更は上記3点（期限伝播、待機証拠発行/参照、close所有者原子性）をレビューで確定する。設計段階ではコード変更なし。T07の花別分類や受粉経路、T08の統括状態・周期監視、T09の実機接続/物理停止、実数値は実装しない。設計PRのレビュー/マージと実装は別承認。