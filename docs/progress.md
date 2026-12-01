# 開発進捗
更新：2026-12-01 / T05実装・検証済み（PR作成前）
| 対象 | 状態 | 根拠 |
|---|---|---|
| 開発環境・GitHub・Codex連携 | 完了報告済み | 初回コミット ed9ed43、ユーザーの同期確認 |
| 基本設計 v0.5 | main反映済み | IF-051〜059と関連資料を更新 |
| 共通データ型詳細・テスト設計 | レビュー完了 | arm_models_design.md、arm_models_test_spec.md |
| 共通データ型実装 | main反映済み | arm/models.py、tests/test_arm_models.py。指定環境でMD-01〜40全件成功（T02） |
| 通信詳細設計 | main反映済み | T03: pydobot_source_review.md、arm_communication_design.md、arm_communication_test_spec.md |
| モック通信 | main反映済み | T04：AC-01〜38、MC-01〜05、MD-01〜40成功。AC競合スイート3回成功 |
| 可動範囲・安全管理 | 実装・モック検証完了、PR作成前 | `arm/workspace.py`、`system/motion_interlock.py`、`arm/safety_manager.py`。WS/IL/SM全仕様とMD/AC/MC回帰成功 |
| 制御・受粉・統括 | 未着手 | T06〜T08 |
| 実機・統合検証 | 未実施 | 安全条件未確定 |
画像処理は過去の技術検証で映像・内部校正・花検出と中心抽出の完了報告あり。XYZ推定・座標変換の精度検証・花ID照合は未完了。AGV側の最新実装状況は未確認。
次：実装差分の最終確認後、feature/t05-workspace-safetyへcommit/pushし、main向けPRを作成する。PR #4はmain反映済み（a088db0）。T05のPRマージは未承認。PR #3はmain反映済み（69eca07）、PR #2はmainへマージ済み（fbe49aa）。T04/T05はモックのみ。実機操作は不要。
初回T01レビュー：重大1・重要2・軽微1。指摘への設計追補を実施、再レビューでT02開始可能と判定。通信競合の具体化はT03/T04、モデルテスト具体化はT02へ引継ぎ。

T03初回レビュー（040b28e）：ハッシュ全件一致、重要2件。接続失敗理由取得と完了証拠・純粋姿勢判定を追補。実機方式の最終選定は別ゲート。
T03再レビュー（660c034）：2件解消、新規重大・重要指摘なし。ハッシュ全件一致。T04開始可能。モック先行と実機方式保留を人が承認（2026-12-01）。

T05初回レビュー（7e14ac5）：重大2、重要2。明示券、使い捨て区間承認、共有同期台帳、監視世代照合を追補。新規仕様90項目、実装前。

T05再レビュー（3d20532）：重大2件と共有ロック指摘解消。監視メタデータ契約を追補、96新規仕様。実装未着手。

T05最終確認（61de4f5）：Codex報告で残存指摘解消、実装開始可。人が設計PR #5マージ・T05モック実装・テスト・実装PR作成を承認。目的別証拠期限と観測失敗契約を追補。実機操作・実装PRマージは未承認。

T05実装・検証（2026-12-01）：`arm/workspace.py` に仮想線分/AABB判定と専用区間承認発行器、`system/motion_interlock.py` に単一RLockの券・証拠・予約台帳、`arm/safety_manager.py` に監視・停止協調を実装。既存 `ArmCommunication` はMockPermit互換経路を維持し、明示PermitTicket経路・一回承認・StatusEvidenceを追加。Python 3.14.10（sys.executable確認）。MD40/40、AC38/38、MC5/5、WS28/28、IL37/37、SM31/31成功、失敗0、スキップ0。さらに統括連携の追加テスト4件が成功。IL/SM競合スイートを各3回反復し全成功。IT-09は排他grant競合、IT-13/14は統括連携worker前後の失効、IT-15/16/17/18はT04モック境界・台帳のテストで確認。実機・実AGV・実停止保証・T06/T08統合は未検証。実装PR作成前。
