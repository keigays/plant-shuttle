# T05 独立再レビュー（2026-12-01）
対象 b53389ed5ca7ba67543a2f14ebefdd011d6b6a2f。静的差分レビュー。Codex報告の最終195成功、追加333成功、計528成功（途中R05-04再現試験1失敗後修正）を実測履歴として扱う。今回の再実行なし。
## 判定
R05-09は非有限値検出の指摘を解消（全軸計算、商の有限性、実経路でのoverflow試験）。R05-01〜08は一部解消、マージ保留。以下は追加機能でなく承認済み契約の残存不一致。
- R05-01/04（重大）：ARM予約入口のAGV拒否・旧券READ拒否は改善。arm/arm_communication.py:575〜584のread_completionは券検査より先に旧tokenで_fail_lockedを呼ぶため、AGV券や旧ARM券で健全な現ownerを失効可能。全通常APIの入口で券/目的を先に検証、現券の証拠喪失と不正操作の事前拒否を分離。system/motion_interlock.py:675〜681では現券の目的不一致でもrevokeする。AGV validate開始/継続も誤った目的の照会を証拠喪失と混同しない。旧券/AGV券のcompletion、connect、read、move、settingをbackendログと現owner保持で確認。
- R05-02（重大）：新姿勢・受付直前照合と移動後無効化は改善。arm/arm_communication.py:478〜495のread_pose_evidenceはpose Noneだけを拒否し、read_pose(466〜476)と異なりMOVING/fault True/Noneを承認用姿勢として登録可能。停止・異常なしの観測を要求。system/motion_interlock.py:629〜662,740〜835は可変checkerを保存し、受付再判定で登録policy実体との一致を再確認しない。同一revisionの別policy差替えを拒否し、判定前後のpolicy実体を固定。実際の移動命令・backendログで確認。
- R05-03（重大）：開始/継続/終了証拠の分離は改善。system/motion_interlock.py:881〜918のreleaseはARM_END_REQUIREDの期限・sessionを確認するが、移動前に発行した終了証拠を移動受付で失効させておらず、同一session・環境内の古い待機確認を完了後にも利用できる。終了証拠を最終移動/停止観測・現在券に紐付け、移動受付で失効。AGV_END_REQUIREDにarm_stoppedがなく、finish_agv_motion(1015〜1026)は終了証拠の発行元session整合を確認しない。AGV開始予約は多重予約/受付を拒否し、予約deadline後のstart_agv_motionを拒否すること。AGV走行継続条件・終了・releaseを一貫して検証。AGVは仮想のみ。
- R05-05（重要）：実受付予約・context照合・最新証拠保存は改善。system/motion_interlock.py:1108〜1137は同一予約/contextの発行済み証拠の存在を確認せず複数発行可能。発行一回性を台帳で保証、期限now>=valid_untilでは発行しない。arm/arm_communication.py:509〜526の発行とworker最終結果公開は別ロック区間であり、取消/期限競合で未公開証拠が残らないことを検証。SM-21/22/27/28/30/31の各条件を実通信で検証。
- R05-06（重要）：待機者の実時間上限・一回結果確定は改善。arm/safety_manager.py:motion_allowedは最新証拠の環境/policy/revisionと現必要姿勢を確認しない。monitorの非通信分岐は正常NONE/初期化でcontextをcancel=Falseのまま残す。監視終了時のcontext破棄、失効・異常後のFalse、目的別姿勢要件、単独/複数の論理期限・実時間上限を検証。独立周期監視の実装はT06/T08へ据置。
- R05-07（重要）：台帳finish厳密化とrelease取消は改善。system/motion_interlock.py:881〜918でrelease通知は共有ロック外、取消Future確定より先に次grantが可能。arm/arm_communication.py:workerの結果確定とactive解消も別ロック区間。承認済み線形化契約に合わせ、受付中/未解消/隔離/公開途中はrelease不可、未受付取消とFuture確定を同じロックで処理。resolve_after_stop(1031〜1045)はARM停止だけでAGVの未解消記録も全消去するため所有者別に解消、AGV停止証拠なしではAGV記録保持。停止確認と下位idle/隔離を照合し、異常ラッチ維持。新たな実AGV通信は不要。
- R05-08（重大）：共通clock照合・予約期限capは改善。しかしarm/arm_communication.py:232〜263は予約後も_Request.deadlineにabsolute_deadlineを使用するためbackendとFuture待機の期限が予約期限を超える。予約deadlineを実要求へ伝播し、受付・発行・結果公開で現必須証拠最短期限を再照合。R05-08試験はcaptured reservation.deadlineのみ確認、backendが受けるdeadlineと遅延結果の拒否も検証。
## テストの残存不足
SM-12/14は接続済みbackend.stop到達を確認するよう改善、SM-18はwaiter同期を追加。R05-02のworker予約後新姿勢試験、R05-07の実worker未受付取消、WS-22の実経路overflow試験も改善。反面IL-28はrevokeのみ、IL-31は正常lock同一性のみ（誤構成拒否不足）、IL-37追加回帰は旧READのみ、SM-21/22は環境/セッション変化のみ、SM-24/31は期限切れcontextの事前拒否のみで遅延応答・同時期限未検証、WS-09/10は上下限全軸未網羅。SM-14は例外のみで不正戻り値/期限超過未網羅。上記指摘に対応する具体サブケースを追加し、件数より実処理・禁止通信なし・結果確定を検証する。
## 文字化け
GitHub UTF-8取得とbase64取得で保存内容自体にASCII '?' があると確認。docs/progress.md/tasks.md/decisions.md/test_results.mdの追加部分とdocs/t05_test_traceability.mdが対象。原因となったローカル処理は未確認。失われた原文の完全復元は不可。4台帳は直前の正常版とユーザーが共有したCodex報告から再記録し、対応表は既存Git履歴に保全しつつ、検証条件・実テストメソッド・観測結果を再照合して再作成する必要あり。推測で成功や元の対応関係を復元しない。
## 最終判定
T05未完了、PR #6 Draft維持、T06先行なし。修正後の限定レビューと指定環境再試験が必要。実機値/実AGV/物理停止は後工程のまま。