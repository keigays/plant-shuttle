# テスト結果台帳
更新：2026-12-01
| 対象 | 状態 | 結果 |
|---|---|---|
| v0.5設計資料 | T01レビュー完了 | 文書レビュー済み。Mermaid描画未検証 |
| MD-01〜40 | 成功 | T02検証：40件成功、失敗0、スキップ0（下記記録） |
| T04通信境界・モック | 成功 | AC-01〜38、MC-01〜05、MD-01〜40成功。ACは3回実行 |
| T05仮想可動範囲・統括排他・安全管理 | 成功 | WS-01〜28、IL-01〜37、SM-01〜31、MD/AC/MC回帰。IL/SM競合スイート各3回反復 |
| 実機通信・実機検証 | 未実行 | T04範囲外。実機バックエンド未実装 |
記録時は日付、ブランチ・コミット、対象テストID、環境、コマンド、成功/失敗/スキップ件数、失敗理由、実機有無を追記する。未実行を成功扱いしない。公開リポジトリなので個人情報やPC固有パス・秘密を記録しない。
T01初回レビュー（Codex報告）：要求消失なし、重大1・重要2・軽微1。Mermaid目視のみ、描画未検証。修正案追補後のCodex再レビュー実施（対象3d6da64）：T02開始可能。Mermaid目視のみ、レンダラー未検証。IT-13〜20未実行。

## T02 検証結果（2026-12-01）
対象：feature/t02-arm-models。レビュー時点の実装コミット：5a5b983d50556ef87fd78152c41f8b8e77732d5f。Python：Anaconda plant-shuttle、Python 3.14.10（sys.executableを確認）。
コマンド：`python -m unittest discover -s tests -p test_arm_models.py -v`（plant-shuttle環境のpython.exeを明示指定）。結果：40テスト実行、成功40、失敗0、スキップ0。実機・通信・既存技術検証スクリプトの実行なし。
独立レビューでモデル実装に仕様不一致なし。MD-39は全14データクラスを対象にfrozen属性を検証していることを確認。実装修正なし。IT-13〜20・実機検証は後工程のため未実行。

## T03（2026-12-01）
ソースアーカイブの静的確認済み。現行環境とのハッシュ照合・初回設計レビューはCodex報告で実施済み。全件一致、重要2件。AC-01〜38/MC-01〜05、IT-13〜20は未実施。メーカー通信PDFはテキストで確認、画像取得失敗。API Description全文取得はタイムアウト。実機接続・Pythonによる機器操作なし。MDの既存結果40件成功はT02の記録でありT04回帰は未実施。

修正差分レビューはCodex報告で実施済み（660c034）。指摘2件解消、新規重大・重要指摘なし、ハッシュ全件一致。last_error()と完了証拠・純粋判定の契約を追補、AC-31〜38追加。通信実装・テスト・実機検証は未実施。
## T04 レビュー・検証結果（2026-12-01）
対象：feature/t04-mock-communication、初回コミット8fa73a12ff84eb47d94608b427a3d1d0c215d647。Python：Anaconda plant-shuttle、Python 3.14.10（sys.executable確認）。
AC-01〜38：38テスト、3回実行、計114成功・失敗0・スキップ0。MC-01〜05：5成功・失敗0・スキップ0。MD-01〜40回帰：40成功・失敗0・スキップ0。通信競合テストはAC全体を3回実行し、各回すべて成功。各テストの同期待ちとjoinに有限上限を設定。
AC-20の初回試験は、同一呼出し内で擬似時計を期限超過させるだけで、呼出元タイムアウト後の遅延応答を検証していなかったため、イベント同期でバックエンド応答を遅延させる非同期テストに修正。期限後応答で接続・命令成功へ戻らず、ラッチと未解消命令を保持することを確認。再実行結果に反映済み。
IT-13〜18はAC-21〜28のモック境界で検証（失効順序、受付後/書込み中失効、後続送信禁止、未解消時隔離、旧世代拒否、同時停止共有）。統括本体の双方禁止状態遷移はT05/T08、実機での保証は未検証。実機・通信ポート・pydobot・既存技術検証スクリプトの実行なし。T04コード修正なし、テスト修正のみ。

## T05設計（2026-12-01）
WS-01〜25、IL-01〜23、SM-01〜20の計68テスト仕様項目を作成。実装・テスト実行・独立レビューは未実施。既存MD/AC/MCのT05回帰も未実施。T04の延べ159成功は過去実測。仮想判定の成功を実機安全とみなさない。

T05初回設計レビュー（Codex報告、7e14ac5）：重大2・重要2。修正案追補とWS-26〜28、IL-24〜37、SM-21〜25追加。計90新規仕様、83回帰仕様。再レビュー、実装、実行は未実施。

T05再レビュー（Codex報告、3d20532）：3件解消、監視API残存1件。StatusEvidence契約追補、SM-26〜31追加。新規96仕様、既存回帰83。限定差分レビュー・実装・テスト実行は未実施。

T05最終限定レビュー（Codex報告61de4f5）：残存指摘解消、実装開始可。軽微2件を既存テスト条件へ追加。実装・テスト実行は未実施。

## T05実装・検証（2026-12-01）
対象：feature/t05-workspace-safety、ベース0ea5ff3e306c85948ccbb235d049a682b3c2f248。Anaconda plant-shuttle、Python 3.14.10（sys.executableを確認）。各ファイルを個別に実行：
実行ファイルは指定環境の `python.exe` を絶対指定した。公開記録からは個人PC固有のパスを省略。
- `python -m unittest discover -s tests -p test_arm_models.py -v`：40成功、0失敗、0スキップ（MD-01〜40）
- `python -m unittest discover -s tests -p test_arm_communication.py -v`：38成功、0失敗、0スキップ（AC-01〜38）
- `python -m unittest discover -s tests -p test_mock_communication.py -v`：5成功、0失敗、0スキップ（MC-01〜05）
- `python -m unittest discover -s tests -p test_workspace.py -v`：28成功、0失敗、0スキップ（WS-01〜28）
- `python -m unittest discover -s tests -p test_motion_interlock.py -v`：37成功、0失敗、0スキップ（IL-01〜37）
- `python -m unittest discover -s tests -p test_safety_manager.py -v`：35成功、0失敗、0スキップ（SM-01〜31と追加統合4件）
仕様IDは179項目（T05新規96、回帰83）。一回の最終6スイート実行は183テストメソッド成功。T05競合スイートIL37件・SM35件をそれぞれ追加で3回反復し、各回成功。有限Event/Barrier待ち・joinを使用。競合反復を含む追加実行は216メソッド成功。IT-09は排他grant競合、IT-13/14は統括連携worker前後の失効、IT-15/16/17はAC-24/25/28およびIL-20、IT-18はSM-15で論理モック境界を確認。実機接続・操作、AGV通信、物理停止保証、T06/T08統合は未検証。

## T05独立静的レビュー（2026-12-01）
対象5ca85a018b6675671489c52dec9de338abdba4c4。重大4・重要5、テスト網羅性不足。詳細 docs/t05_implementation_review.md。183件および反復216件成功はCodex過去実測。今回は静的照合のみ、再現試験・再実行・実機操作なし。全仕様条件の検証完了は保留。

## T05 修正後検証（Codex報告、2026-12-01）
対象：実装修正c7a1e7b、記録3bc445e、対応表b53389e。Anaconda plant-shuttle、Python 3.14.10、sys.executable指定環境確認。個別unittest実行、90秒上限。R05-04期限切れ受付の再現試験は修正途中に1失敗、検証順修正後成功。他の再現試験の修正前実測なし。
| 試験群 | 成功 | 失敗 | スキップ | ファイル |
|---|---:|---:|---:|---|
| WS | 28 | 0 | 0 | test_workspace.py |
| IL | 37 | 0 | 0 | test_motion_interlock.py |
| SM | 37 | 0 | 0 | test_safety_manager.py |
| MD | 40 | 0 | 0 | test_arm_models.py |
| AC | 38 | 0 | 0 | test_arm_communication.py |
| MC | 5 | 0 | 0 | test_mock_communication.py |
| R05追加 | 11 | 0 | 0 | test_t05_review_regressions.py |
| 最終一巡 | 195 | 0 | 0 | 上記7ファイル |
AC/IL/SMを追加各3回、333成功。合計528成功（最終一巡と追加反復）。IT-09/13〜18はCodexによる論理モック検証報告、実機・実AGV・物理停止・T06/T08統合未検証。通常push成功、作業ツリーcleanとの報告。
独立再レビューb53389e：R05-09解消、R05-01〜08一部解消、詳細 docs/t05_implementation_rereview.md。今回は静的レビューのみ、再実行なし。対応表302行の存在は確認したが文字化けと検証不足により条件網羅未認定。破損追記は直前正常版と共有報告から再記録（原文完全復元ではない）。

## T05 残存指摘修正後の最終実測（2026-12-01）
環境：Anaconda `plant-shuttle`、Python 3.14.10、指定環境の `sys.executable` と一致を確認。各ファイル個別実行、各実行上限90秒。

| 対象 | 成功 | 失敗 | スキップ |
|---|---:|---:|---:|
| WS | 28 | 0 | 0 |
| IL | 37 | 0 | 0 |
| SM | 37 | 0 | 0 |
| MD | 40 | 0 | 0 |
| AC | 38 | 0 | 0 |
| MC | 5 | 0 | 0 |
| R05回帰 | 17 | 0 | 0 |
| 最終個別実行 | 203 | 0 | 0 |

AC 38、IL 37、SM 37をそれぞれ3回追加実行し、114+111+111=336件すべて成功。通常競合試験はEvent同期と有限wait/joinを使用。修正前に今回の新規回帰テストを実測しておらず、修正前の失敗件数はなし。実装途中の一時的なAC 36件エラーは旧MockPermit分岐で証拠期限変数が未初期化だったためで、分岐を修正後に個別・反復試験を再実施して全件成功。R05-01/02/03/05/07/08の追加回帰はbackend操作ログ、owner、証拠、期限、予約状態まで確認。195 ID対応表を再作成し、仕様テストとmock統合・実機未実施を区別した。

IT-09は排他台帳テスト、IT-13〜18はAC/IL/SMの通信モック統合条件で確認。実AGV、実機通信、物理停止、T06/T08の実システム接続は未検証。以前の183件、195件、528件成功記録は履歴として保持し、今回の203件・追加336件とは別集計。

T05最終差分レビュー（d6424b5）：静的照合、再実行なし。Codex報告203成功＋追加336成功を保持。F05-01〜03の追加検証未実施、T05完了保留。

## T05 F05-01〜03限定修正後の最終検証（2026-12-01）
環境：Anaconda plant-shuttle / Python 3.14.10。指定 `python.exe` と `sys.executable` の一致を確認。テスト呼出しごとに90秒の実時間上限を設定。テスト対象はtests/内の指定モックテストのみで、実機接続・既存技術検証スクリプト実行なし。

| 個別スイート | 成功 | 失敗 | スキップ |
|---|---:|---:|---:|
| MD / test_arm_models.py | 40 | 0 | 0 |
| AC / test_arm_communication.py | 38 | 0 | 0 |
| MC / test_mock_communication.py | 5 | 0 | 0 |
| WS / test_workspace.py | 28 | 0 | 0 |
| IL / test_motion_interlock.py | 37 | 0 | 0 |
| SM / test_safety_manager.py | 44 | 0 | 0 |
| R05 / test_t05_review_regressions.py | 18 | 0 | 0 |
| 合計 | 210 | 0 | 0 |

修正前の再現試験はSafetyManagerスイート42件中38成功・4失敗。4失敗のうち3件は実装不具合（未解消MOVE中の正常監視失効、現券証拠期限切れでread_completionが失効しない、結果公開前status証拠採用）。残る1件は期限到達時にworkerが例外を返す既存契約に対し、追加テストが正常値返却を誤って期待したテスト条件の誤りで、期待値を修正した。修正後はSafetyManager 44件が全成功。

F05-01はSTANDBYとPOLLINATIONの各2区間を実ArmCommunication/MotionInterlock/SafetyManager/WorkspaceChecker/MockCommunicationで実行。各区間で新しい停止姿勢、承認、send_move、MOVING監視、完了、新姿勢、次区間、待機位置の終了証拠、releaseを確認。未解消MOVEのないMOVING、fault/UNKNOWN/期限切れは拒否。
F05-02は現券証拠期限切れ・未解消MOVE中にread_completionを呼び、券失効・異常ラッチ・stopバックエンド優先実行、completion backendへ到達しないことを検証。旧券で現ownerを失効させない既存回帰も成功。
F05-03はEvent同期で発行とworker結果公開を分離し、未公開採用、発行後取消、context期限後、異常失効後の遅延結果を拒否することを確認。遅延結果は最新status/faultを上書きしない。

AC 38、IL 37、SM 44を各3回追加反復し、114+111+132=357成功。F05-03競合テスト3件を各3回追加実行し9成功。追加反復は合計366成功・0失敗・0スキップ。有限Event待ち、join、subprocess 90秒上限を使用。旧183/195/528件および前回203+336件は履歴として保持し、今回210件+366件と混合しない。

対応表にF05-01〜03の条件・テスト・実測結果を追記。5管理資料のUTF-8再読込と日本語確認済み。旧対応表の文字化け原因は不明のまま記録。IT-09/13〜18は従来どおりモック・台帳テストの範囲のみ。実AGV通信、実機、物理停止、T06/T08実システム統合は未検証。PR #6は未マージ。

T05独立最終限定レビュー（c924929）：修正差分と関連テストの静的照合によりF05-01〜03解消。Codex実測210成功＋追加366成功（576成功）を確認。今回再試験なし。正常2区間統合の終了証拠は仮想注入。実機・実AGV・物理停止・T06/T08接続は未検証。詳細 docs/t05_final_review.md。

## T06設計（2026-12-01）
T05 PR #6マージ済み feff1d6。T05 Codex実測210+366=576成功は過去結果。T06 CT34＋CI12＝46新規仕様項目を設計。T06実装・テスト実行なし、既存210件のT06回帰も未実施。実機検証なし。

## T06初回設計レビューと追補
Codex静的レビュー対象83319ab、重大0・重要2・軽微1、型テスト改善提案1。R06-01〜04追補でCT38＋CI12＝50仕様ID。追加CT-35〜38、既存CT-24/31〜33、CI-03/09を具体化。実測なし、既存210件はT05過去実測。fetchのFETCH_HEAD Permission deniedは原因不明だが対象HEAD一致確認済み。

T06限定再レビュー対象1a286cb：静的レビューでR06-01〜04解消、新規重大・重要0。CT-37/CI-09のshutdown即時拒否と有限待機を明確化。CT38＋CI12＝50仕様ID、既存210件回帰予定。今回テスト実行なし、実装結果未確認。

## T06-A試験準備（未実施）
Codexの途中実装a3063e7相当では指定Python 3.14.10で既存210件成功との報告。ChatGPT引継ぎ後の変更は未実測。tests/test_t06_standby_evidence.pyのA01〜15（15メソッド）を追加。CT-25〜28、CI-08、CI-07の一部を下位統合モックで検証する予定。Controller全体のCT/CI完了を意味しない。関連既存AC/IL/SMおよび新規ファイルを指定環境で実行する。実機検証なし。

## T06-Aユーザー実測（2026-12-02）
対象4a1016660b8a9a542f738e0b6b15cf4c3158c6de、Windows PowerShell (plant-shuttle) 表示。コマンド python -m unittest discover -s tests -p "<各ファイル名>" -v。test_t06_standby_evidence.py 15件/0.022秒、test_arm_communication.py 38件/0.792秒、test_motion_interlock.py 37件/0.012秒は最終OK。test_safety_manager.py 44件/0.494秒は全個別okとRan 44 testsを確認、ログ末尾の最終OKは欠落。合計134個別ok、失敗/skip記載なし。今回ログにはsys.executable/version出力なし（以前の環境確認とは区別）。残り91件の回帰は今回未実行。

## T06-B試験準備（未実施）
tests/test_t06_close.py B01〜18作成。CT-31/32/33/37/38・CI-09関連の実モックworker/Interlock境界を検証予定。指定環境でB18、A15、既存210件を個別実行。実行結果・独立レビュー・実機検証なし。全CT/CI完了ではない。

## T06-B初回実測・修正（2026-12-02）
対象6feeaf9a604fbdd7c294a31586305454451d9f2c。ユーザーの指定Anaconda plant-shuttle Python 3.14.10（sys.executable一致）で9ファイルを個別unittest discover実行。B18中11成功/7失敗（B02/03/04/06/14/16/18、0.084秒）、A15成功（0.022秒）、既存210成功（MD40/AC38/MC5/WS28/IL37/SM44/R05 18）。計243件中236成功・7失敗、skip記載なし。B正常接続済み終了のdisconnect失敗を確認。原因となるコード不整合：T06-B通信境界は厳密True応答を要求する一方、MockCommunication.disconnect正常経路は暗黙None返却だった。正常モック応答TrueとProtocolのbool型を整合、None/False/不正応答の拒否は維持。B19・MC06を追加し、修正後予定245件（B19/A15/既存210+MC06）を再実測する。修正後未実行、独立レビュー・実機未実施。

## T06-B再実測（2026-12-02）
対象a8f2a21b1fb6d3a58c1afb0cb8491c04b0f49abb。ユーザー提供PowerShellログ、指定plant-shuttle Pythonパスを$pyに設定し9ファイル個別unittest discover -v。B19/A15/MD40/AC38/MC6/WS28/IL37/SM44/R05 18、計245件全成功、9スイートOK・ExitCode 0、失敗/skipなし。実行時間順0.089/0.021/0.096/0.773/0.001/0.027/0.010/0.487/0.017秒。直前ログでPython 3.14.10とsys.executable確認済み（今回再表示なし）。B初回失敗7件解消、B19/MC06成功。モック範囲合格。

## T06-C試験準備（未実施）
Controller本体・通信/監視期限伝播・結果型/途中結果・停止通知と待機証拠連携を実装。tests/test_arm_controller.py 3メソッド、tests/test_arm_controller_integration.py 23メソッド追加。既存245＋新規26＝271件予定。全CT/CIの具体条件対応と追加反復はDで確認。実測・独立レビュー・実機未実施。

## T06-C実測（2026-12-02）
対象68fea85dab6c412c500f161ba657df8ac2d345db。ユーザー提供ログで指定Anaconda plant-shuttle Python 3.14.10のsys.executable/version確認。11ファイルを個別 unittest discover -s tests -p <filename> -v で実行。単体3/統合23/B19/A15/MD40/AC38/MC6/WS28/IL37/SM44/R05 18、合計271件全成功。各suite最終OK・ExitCode 0、失敗/skipなし。実行秒数順0.001/0.870/0.076/0.022/0.094/0.788/0.001/0.022/0.014/0.502/0.012。

## T06-Dレビュー・再試験準備
R06-D01/02をコード修正、D01〜12追加。docs/t06_test_traceability.md にCT38/CI12の全行を照合し、40対応・10部分と明示。283件予定、追加反復AC38/IL37/SM44/統合35を各3回=462件、合計745件予定。変更後未実測、独立レビューなし、部分項目残存。完了判定保留。

## T06-D初回最終回帰・反復実測（2026-12-02）
対象6ba9a4fb927284c3aab43530df003e8f353ca8e0。ユーザー提供ログで指定Anaconda plant-shuttle Python 3.14.10とHEAD一致確認。11スイートを個別 unittest discover -s tests -p <filename> -v で実行し、M3/I35/B19/A15/MD40/AC38/MC6/WS28/IL37/SM44/R05 18、計283件全成功。AC38/IL37/SM44/I35を各3回追加実行し462件全成功。合計745件、23実行すべてOK・ExitCode 0、失敗/skipなし。D01〜12成功（反復含む）。R06-D01/02は対象試験範囲で合格。残存10仕様条件の補完・独立レビュー・実機検証は未完了。

## T06-D実測（2026-12-02）
対象6ba9a4fb927284c3aab43530df003e8f353ca8e0。ユーザー提供ログで指定Anaconda plant-shuttle Python 3.14.10確認。11ファイルの個別unittest discoverで283件全成功（3/35/19/15/40/38/6/28/37/44/18）。AC38/IL37/SM44/I35を各3回追加反復、462件全成功。合計745件、23実行すべてOK/ExitCode 0。D01〜12成功。残存10仕様の補完と独立レビューは未完了。実機なし。

## T06-D不足条件補完の試験準備（未実行）
D13〜21/B20〜21の11メソッドを追加。11スイート予定3/44/21/15/40/38/6/28/37/44/18＝294件。AC38/IL37/SM44/I44/B21各3回追加反復＝552件、合計846件。製品コード変更なし。今回追加分・再回帰・反復は未実測、独立レビューなし。過去745件成功と区別する。

## T06-D 補完後の回帰・反復実測（2026-12-02）
対象 `fb5e879a3d1b7868ccef775e3b14f0c5bda136e9`。ユーザー提供PowerShellログでHEAD、WindowsのAnaconda環境 `plant-shuttle` の `sys.executable`、Python 3.14.10を確認。実機操作なし。

- 全回帰：`& $py -m unittest discover -s tests -p $test -v` で11ファイルを個別実行。Controller単体3、統合44、close21、待機証拠15、MD40、AC38、MC6、WS28、IL37、SM44、R05回帰18の計294件成功。D13〜21とB20〜21の個別結果もすべてok。
- 追加反復：同じdiscoverコマンドを `-v` なしで実行。AC38、IL37、SM44、統合44、close21を各3回、計552件成功。
- 合計846件成功（反復を含む）。26実行すべてOK、ExitCode 0。失敗・スキップの記載なし。独立レビュー未実施。

## T06-D 再実測・モック検証完了（2026-12-02）
実測対象 `888edfc2547d3baeff3f3bc2fd9a39c59bf4422d`。ユーザー提供のPowerShellログでWindowsの指定Anaconda環境 `plant-shuttle` の `sys.executable` とPython 3.14.10、対象HEADを確認。全回帰294件・追加反復552件、計846件成功。26実行すべてOK / ExitCode 0。強化後のCI-02は全回帰で個別にok、Controller統合44件の3回反復も成功。CT-01〜38・CI-01〜12の全50仕様について、対応試験の照合とモック実測によるT06-Dを完了と判定。独立レビュー未実施。実機検証とT08のAGV終了証拠再取得は後工程。

全回帰は11ファイルを `& $py -m unittest discover -s tests -p $test -v` で個別実行。AC38、IL37、SM44、統合44、close21、Controller単体3、待機証拠15、MD40、MC6、WS28、R05回帰18。追加反復は先頭5スイートを `-v` なしで各3回実行。失敗・スキップなし。前回 `fb5e879` の846件とは別の実測記録。

## T07 モック実装・試験準備（2026-12-02）
T06はPR #8でmain反映済み。設計PR #9を承認範囲内でマージ。`arm/pollination.py` と `tests/test_pollination.py`（P07-01〜07）を追加。実装・試験の対象コミットは `b2c1779b7167cf2e64067cd3f04157b495956f47`。T06以前の全回帰294件＋新規7件＝301件、AC/IL/SM/Controller統合/close/T07の各3回追加反復573件、計874件を予定。指定環境での実測待ち。成立するまで実装PRのマージ保留。独立レビュー・実機検証は未実施。

## T07 モック実測・完了判定（2026-12-02）
対象 `3d4139eac7edef7c0d5f70ba4fce24f46d5b9ab0`。ユーザー提供のWindows / Anaconda plant-shuttle / Python 3.14.10ログを確認。`unittest discover -s tests -p <filename> -v` で12ファイル301件成功。追加反復はP07 7、AC38、IL37、SM44、Controller統合44、close21を各3回実行し573件成功。計874件、30実行すべてOK・ExitCode 0。P07-01〜07は補正・接近と退避・入力拒否・事前拒否・接触受理可能性・統合正常系・途中失敗分類を確認。自己レビューでマージを妨げる未解決指摘なし。独立レビュー、実機の物理接触・受粉効果は未検証。

## T08 初回実測と自己レビュー（2026-12-02）
指定Anaconda Python 3.14.10、`tests/run_t08_mock.ps1`、対象 `1e32087c3e34a0871a5886d4ed3106a6b8bc26b8`。全回帰308件＋追加反復594件＝902件成功、34実行すべてOK・ExitCode 0。自己レビューで経路生成中の失敗でも当該花をUNKNOWNにする分岐を確認。IF-058に従い、経路をControllerに渡す前と確認できる例外をABORTED_BEFORE_CONTACTに分類する。実行以降の原因不明例外はUNKNOWNを維持。回帰試験を1件追加、修正後309＋597＝906件は未実測。独立レビューなし、マージ保留。

## T08 モック再実測・完了判定（2026-12-02）
実測対象 `9a7a572e6e32fbd959677019050a53ce0fa7e827`。Windowsの指定Anaconda plant-shuttle / Python 3.14.10で `tests/run_t08_mock.ps1` を実行。全回帰13スイート309件、7スイート各3回の追加反復597件、計906件成功。全34実行がOK・ExitCode 0。経路生成失敗時の当該花ABORTED_BEFORE_CONTACT、後続NOT_EXECUTED、追加送信なし、AGV許可拒否を検査する新規試験を含む。初回902件とは別記録。自己レビューでモック実装の完了・マージ可と判定。独立レビュー・実機検証は未実施。AGV移動後の新環境で待機証拠を再取得する方法は未確定。

## 独立監査対応版（2026-12-02、未実測）
対象は fix/t06-t08-review の最終コミット（実行時HEADを記録）。指定Windows Anaconda plant-shuttle / Python 3.14.10で tests/run_t08_mock.ps1 を使用し、既知の無接続13スイートを各1回実行予定。追加反復0回。新規3メソッドの静的計数では計312件予定。合格・失敗・スキップは未確認。旧906件の結果を現修正版の合格に流用しない。実機・実AGVは未検証。

## 独立監査対応版の実測（2026-12-02）
対象 `c75e703f05746e7b62cecce167d0513f23652508`。ユーザー提供PowerShellログで指定Windows Anaconda plant-shuttle Python 3.14.10、HEAD一致、13スイート各1回、全312件成功、失敗0、スキップ報告0、追加反復0、全ExitCode 0、スクリプト最終成功表示を確認。内訳：ArmManager10、Pollination8、ArmCommunication38、MotionInterlock37、SafetyManager44、Controller統合44、close21、Controller3、待機証拠15、models40、mock6、workspace28、T05回帰18。試験内時間の合計4.218秒（起動等を含まない）。修正版の限定独立レビューは未実施。AGV解除・周期監視・物理帰還経路等は未解決。実機接続・mainマージなし。文書のみの追記では同じコードの再実行不要。

## T09 無接続実装・試験準備（2026-12-02）
PR #15は人の承認でmain 4b25ebbfe06df5636aea2e281291a8702a9cd4c3へマージ済み。専用ブランチ feature/t09-offline-adapter に純粋フレーム処理、メモリ専用OfflineAdapter、既存単一workerとの接続、OA01〜10の新規18メソッド、単回実行スクリプトを追加。詳細は t09_offline_implementation.md。既存312＋新規18＝330件予定、14スイート各1回、追加反復0。指定Windows Anaconda plant-shuttle Python 3.14.10で tests/run_t09_offline.ps1 を実行する。未実測、独立レビュー未実施、合格未判定。合成命令・相関情報・静止証拠は実機APIではない。実機方式・設定・接続・操作・今回のPRマージは別承認。AGV解除・周期監視等も残存。

## T09 無接続実測（2026-12-02）
対象 `67d2222b9910c88bd8cbda65d57138135b74e5e0`。ユーザー提供PowerShellログでWindows Anaconda plant-shuttle Python 3.14.10、HEAD一致、tests/run_t09_offline.ps1、全14スイート各1回、既存312＋新規18＝330件成功、失敗0、スキップ報告0、追加反復0、全ExitCode 0、最終成功表示を確認。T09単体18件は全メソッドok（OA01〜04各1、OA05 4、OA06 2、OA07 3、OA08 2、OA09 2、OA10 1）。試験内時間合計4.803秒（起動時間等除外）、新規スイート0.458秒。独立限定レビュー未実施。OA仕様に対する網羅性は別途確認し、実機通信・物理停止・AGV解除・周期監視の保証とは区別する。文書追記のみでは再試験不要。PR #16未マージ、実機操作なし。

## PR #16 限定独立レビュー対応（2026-12-02）
Claude Code静的差分レビュー対象 4b25ebb → 67d2222。重大0、重要2、軽微5。初版330件成功は実測済みだが、OA10の合否条件と実装・試験が不一致（R1）のため初版を仕様合格としない。既存OA10/IF-059を維持する選択(b)：停止サンプルで未解消命令を消去しない。アダプタと上位worker/台帳の未解消・受付・予約なしを確認して初めてCONFIRMED。未解消あり/なしの対照を試験。R2：相関喪失・worker隔離時は無条件再送や別worker送信を行わずNOT_ATTEMPTEDまたはUNKNOWN、確認UNKNOWN、双方禁止を維持。ソフトウェア停止送信は保証しない。実機適用にはPC/USBに依存しない現場停止手段の確認・承認が必須。新規装置の追加は未決定。M1：キュー番号到達時MOVINGの扱い（期限内PENDING案）は実機の番号の意味を確認後に再判定。M2：識別不一致時の安全な通信路閉鎖を実機設計で検証する。現モックの再接続禁止を維持。M3：検査値境界の復号対照追加。M4：PENDING期限超過と停止要求後の遅延応答を追加（単一workerなので実際の停止送信後の別応答到着とは区別）。M5：初版330件の実測台帳は47f568bまでに記録済み、判断台帳にも反映。修正版は21新規メソッド（初版18＋3）、全333件予定、14スイート各1回、追加反復0。修正版の実測・限定再レビュー・マージ未実施。実機設定・接続・操作なし。

## PR #16 レビュー修正版の実測（2026-12-02）
対象 `3015660c3fc1a92df8c7c9a5072289c3855aee8c`。ユーザー提供PowerShellログにより指定Windows Anaconda plant-shuttle Python 3.14.10（プロンプト表示baseでも指定python.exeを使用）、HEAD一致、tests/run_t09_offline.ps1、既存312件＋T09 21件＝333件成功、14スイート各1回、失敗0、スキップ報告0、追加反復0、全ExitCode 0、最終成功表示を確認。OA01〜04各1、OA05 4、OA06 2、OA07 4、OA08 2、OA09 3、OA10 2。R1の未解消あり/なし対照、M3の復号、M4の期限超過・停止要求後の遅延応答を含む。R2の判断記録済み。実機適用・物理停止の保証ではない。修正版の限定独立再レビュー、PR #16マージは未実施。文書のみの追記では再試験不要。

## 2026-12-03 V-A 試験準備（未実施）
feature/vision-geometryのtests/test_vision_geometry.py。対象は新規純粋幾何、指定Windows Anaconda plant-shuttle Python 3.14.10で -m unittest discover -s tests -p test_vision_geometry.py -v を1回予定。21メソッド予定（実際の収集数・ExitCode未確認）。実行ログ未受領、合否未判定。既存333件は過去のコードに対する結果。既存アーム/排他コード変更なし、無理由再試験なし。実機・独立レビューなし。

2026-12-03 ユーザー実測: HEAD 2b598b486670610e65b731dcd55298ae1f083a02、Windows Anaconda plant-shuttle Python 3.14.10、-m unittest discover -s tests -p test_vision_geometry.py -v、21/21成功、0.048秒、ExitCode 0、1回、追加反復なし。実機精度・安全は未確認。best.ptとruns/flower/train_300/weights/best.ptのSHA256一致、両方保全。ユーザーは記録後のPR19マージとV-B実装・試験・PR作成を承認、新規PRマージは対象外。

## 2026-12-03 V-B
PR #19 main反映（8a9ca74）、V-A実測21件成功。V-B候補校正機能・仮想試験23メソッド作成、未実測。詳細vision_calibration_implementation.md。指定環境で -m unittest discover -s tests -p test_vision_calibration.py -v を1回予定。実機・安全閾値・有効化・AGV内部・新規PRマージ対象外。既存試験結果保持。

## V-B実測確認（2026-12-03）
ユーザー提供ログ：HEAD f740348422edc5e00268ecaba9be640d94baeeb5、Windows Anaconda plant-shuttle Python 3.14.10、-m unittest discover -s tests -p test_vision_calibration.py -v、23/23成功、0.339秒、ExitCode 0、1回、追加反復なし。PR #21を採用。別案PR #20 (471fb38) は未試験・未採用、変更/閉鎖せず保全。候補校正のみで実機精度・有効化・安全は未確認。ユーザーは結果記録、条件付きPR21マージ、V-C実装・仮想試験・文書・commit/push/PRまで承認。新PRマージ・実機・安全値確定は対象外。

## 2026-12-03 V-C
PR #21 main反映（6f673d2）、V-B 23/23成功。PR #20未採用・保全。V-C画像取得/YOLO/ArUco候補実装、合成試験22メソッド、未実測。詳細vision_observation_implementation.md。指定環境で -m unittest discover -s tests -p test_vision_observation.py -v を1回予定。既存コード・安全条件不変。実機・実モデル・有効化・新PRマージ対象外。

## V-C実測確認（2026-12-03）
ユーザー提供ログ：HEAD 14d2b15e74097dc3c4307551b1247035c8daedb5、Windows Anaconda plant-shuttle Python 3.14.10、-m unittest discover -s tests -p test_vision_observation.py -v、22/22成功、0.121秒、ExitCode 0、1回、追加反復なし。模擬カメラ/モデル・合成画像のみ。実モデル・撮影鮮度・実機精度・安全は未確認。ユーザーは結果記録、条件付きPR22マージ、V-D照合/ID/統括・仮想統合試験・文書・commit/push/PRを承認。新PRマージ・実機・安全値確定・ローカル削除移動・AGV内部は対象外。

## 2026-12-03 V-D
PR22 main反映（ce021e4）、V-C22件成功。V-D保存/合成画像の照合・巡回内ID・数値候補統合を実装、14試験未実測。指定環境で -m unittest discover -s tests -p test_vision_integration.py -v を1回予定。詳細vision_integration_implementation.md。既存コード不変、実機・安全条件・新PRマージ対象外。

## V-D実測確認（2026-12-03）
ユーザー提供ログ：HEAD 51cce013b13d308739dbe1ffe89d2ae0fefbf046、Windows Anaconda plant-shuttle Python 3.14.10、-m unittest discover -s tests -p test_vision_integration.py -v、14/14成功、0.084秒、ExitCode 0、1回、追加反復なし。仮想統合のみ、実モデル・撮影鮮度・実機精度・安全・新規花登録は未確認/未完。ユーザーは結果記録、条件付きPR23マージ、V-E保存画像検証/表示/NPZ確認/計画・自己レビュー・文書・commit/push/PRを承認。実機接続操作・ローカル削除移動・再学習・安全条件と実機精度基準確定・AGV内部・新PRマージは禁止。

## 2026-12-03 V-E準備
PR23 main反映（109f08b）、V-D14件成功。保存画像検出/描画、NPZ構造検査と実測計画を作成。4合成試験、実モデル・実NPZ未実測。指定環境で -m unittest discover -s tests -p test_vision_evaluation.py -v を予定。詳細vision_evaluation_plan.md。実機・再学習・安全/精度基準確定・新PRマージ対象外。

## V-E1/E2 実測記録（2026-12-03）
ユーザー提供ログ：HEAD 5ddb21ec43f424ac33e45066efc182d64ee86d7e、Windows Anaconda plant-shuttle Python 3.14.10、-m unittest discover -s tests -p test_vision_evaluation.py -v、4/4成功、0.085秒、ExitCode 0、1回。累計417件は別工程合計。保存画像の初回flower指定はクラス不一致でExitCode1、画像未生成。model.names実測 {0: Back_of_SBflower, 1: Front_of_SBflower, 2: pistil}。pistil指定に変更し再実行、CPU、confidence 0.5、flower1.jpg 1254x1254、画像SHA256 d3c47352a0ca8359c23b244aebe978d5a197f9dbe78f3649f6da845901122fcf、モデルSHA256 5113104a49785a922c1de0fda0158b5c5ad190363dde647ad2ca258490a35499、12検出、ExitCode0、PNG生成確認。平均信頼度 0.86707032、最小0.7792937755584717、最大0.9222726225852966。正解ラベルなし、精度・再現率・中心誤差未評価。検出番号は永続花IDではない。pistilのbbox中心を受粉位置候補として採用する方針をユーザー承認（物理精度・真の接触点未確認）。裏表クラスによる回転判断は未確定。
NPZ構造確認成功、SHA256 c45d695ac6e203911574b2e2634a22b811a949210f969851302d305d37a65012、1280x720、K=[[1035.3662183663998,0,609.4179067148345],[0,1034.5721746174386,363.84144074193483],[0,0,1]]、D=[0.03873438847385905,-0.039081672465755384,0.003480896805457501,-0.00019793036833674042,-0.009448378842988915]、RMS 0.5961254312519811 px。device_identity unverified、physical_acceptance not_evaluated。保存画像の解像度は校正と異なるため歪み補正/XYZ推定していない。
承認：結果/方針記録、条件付きPR24マージ、リアルタイム検証ツール・GPU指定・枠/中心/信頼度/FPS/歪み補正表示・文字改善、自己レビュー・文書・commit/push/PR。実カメラ起動、アーム/AGV、再学習、ローカル削除移動、安全/実機精度基準確定、新PRマージ対象外。

| 検出番号 | 中心u px | 中心v px | confidence |
|---|---:|---:|---:|
| 8 | 656.5283203125 | 445.1319580078125 | 0.9222726225852966 |
| 10 | 843.4883728027344 | 644.7339782714844 | 0.9026469588279724 |
| 11 | 398.60260009765625 | 540.1039886474609 | 0.8988313674926758 |
| 12 | 489.8531036376953 | 297.1715087890625 | 0.8916255831718445 |
| 13 | 414.0185089111328 | 856.0829772949219 | 0.8832823038101196 |
| 16 | 769.4474792480469 | 865.953857421875 | 0.8726016879081726 |
| 18 | 251.61769104003906 | 369.10887145996094 | 0.868871808052063 |
| 19 | 1033.218994140625 | 500.2229309082031 | 0.8660735487937927 |
| 20 | 891.0539245605469 | 184.72603607177734 | 0.8642537593841553 |
| 21 | 569.9031982421875 | 1006.9103698730469 | 0.8525088429450989 |
| 22 | 196.49244689941406 | 603.8678283691406 | 0.8025815486907959 |
| 23 | 524.0199737548828 | 654.8558349609375 | 0.7792937755584717 |

## 2026-12-03 V-E3準備
PR24 main反映（69ebc67）、V-E1/E2保存画像推論/NPZ構造確認成功、精度未評価。カメラ単体プレビュー・GPU指定・補正座標・FPS・表示改善を実装。8合成試験未実測、指定環境で -m unittest discover -s tests -p test_vision_live_evaluation.py -v を予定。詳細vision_live_evaluation.md。実カメラ起動・安全/精度基準確定・新PRマージ対象外。

## V-E3 無接続試験・GPU認識確認（2026-12-03）
ユーザー提供ログ：HEAD 722b7d132f705a106072d9037a688373ebf0e134、Windows Anaconda plant-shuttle Python 3.14.10、-m unittest discover -s tests -p test_vision_live_evaluation.py -v、8/8成功、0.088秒、ExitCode 0、1回、追加反復なし。累計425件は各工程の合計。PyTorch 2.14.1+cu126、CUDA available True、NVIDIA GeForce RTX 4050 Laptop GPU、cuda:0候補。GPU認識のみ、実推論速度未測定。ユーザーは結果記録、試験済みコード不変かつ重大問題なしを条件とするPR25マージ、USBカメラ単体接続/起動・GPU YOLO・処理FPS・表示確認を承認。カメラは学校で使用可能、現時点で実測未実施。アーム/AGV操作、再学習、ローカル削除移動、安全条件/実機精度基準確定は対象外。

## 2026-12-04 V-E3実機報告とV-E4準備
main 3d98c3c、ユーザー報告6/6確認、画面5.8 FPS瞬間値、6件検出（印刷写真）、信頼度0.502–0.768。det8/12中心間約4.6px、重複疑い。遠距離で検出困難との報告、原因未確定。カメラ同一性・平均FPS・精度未評価。新規比較CLIは保存画像、距離手入力、imgsz/conf比較、重なり候補報告、原本保全。ArUco CLIは明示ボードJSON、ID/角点番号/XYZ/回転ベクトル/軸、A/B原画像と姿勢保存。新規実機起動・再学習・校正変更・アーム/AGV・新PRマージ禁止。5合成テスト未実行。実測比較未実施。詳細docs/vision_marker_comparison.md。

## 2026-12-04 PR26試験結果
ユーザー実測 HEAD 5140e599a3e83a7fe0f78e0d2c7b8197d325eeca、Windows Anaconda plant-shuttle Python3.14.10、-m unittest discover -s tests -p test_vision_marker_comparison.py -v、5/5成功、0.082秒、ExitCode0、1回。累計430は別工程合計。既存実カメラプレビューconf0.25で近い印刷写真3検出（0.508/0.489/0.472）、遠い写真1検出（0.267）、両画面6.0 FPS瞬間値。距離mm、原画像、正解ラベルなし。低い閾値でも検出漏れ、原因未確定。ユーザー承認：記録、条件付きPR26マージ、推論サイズ切替、全3クラス表示、Sキー原画像保存、設定比較、試験・自己レビュー・文書・commit/push/PR。再学習・校正変更・アーム/AGV操作・新PRマージ・新規プログラム実機起動禁止。

## 2026-12-05 最新追補
花認識性能改善を最優先（P07、Q08）。PR26反映、430件段階別成功。認識比較・データ監査を実装、8合成試験未実行。現状・承認はHANDOFF.md、詳細vision_recognition_diagnostics.md。旧記述は当時の履歴。実機・再学習・校正変更・新PRマージ対象外。

## PR27 初版実測と修正（2026-12-05）
対象59a2b3d8db15322edb86df2c0b65eac664e4986b、指定環境Python3.14.10。認識診断6/6成功0.100秒ExitCode0。データ監査初回2件ModuleNotFoundError yaml（0.028秒ExitCode1）、pip show PyYAML未検出、pip check問題報告なし。ユーザーによる依存追加後2/2成功0.165秒ExitCode0（PyYAML版未報告）。旧段階合計438件、同一一括試験ではない。実データ監査は絶対path拒否で失敗。設定はtrain/images、valid/images、test/images、3クラス、ローカル絶対pathは記録しない。修正：明示rootを正としYAML pathは無視、相対splitだけroot内へ解決、先頭../の既知形式のみroot内別名として扱う。外部split拒否、原設定不変。データ監査4件（既存2＋追加2）再実測待ち、認識6件コード不変のため反復不要。実データ集計未取得。PR27未マージ、実機・再学習・校正変更禁止。

## 2026-12-05 PR27 修正版実測・実データ集計
対象 b5e8fcf95e547cf7341554c8003c0f267001abb2。指定環境で test_dataset_audit.py 4/4成功、0.079秒、ExitCode0。認識診断6/6は59a2b3dで実測済み、コード同一。段階別累計440件（同時回帰ではない）。実データ監査成功、全661枚640x640。train621枚、裏468/表1050/pistil1059、val38枚、裏25/表72/pistil72、test2枚、裏0/表7/pistil7。総ラベル2760。pistil短辺min/median/max px: train13/56/230、val23/52.5/159.5、test32/47/64.5。train幅16.5/65/246、高さ13/62/252、面積比中央値0.00997802734375。issues空、分割間完全一致画像なし。明示root優先・yaml path無視を確認。ラベル意味、近似重複、実環境精度未評価。テスト2枚のみで十分な性能評価不可。ユーザー承認：結果記録、条件付きPR27マージ、USBカメラ単体新診断起動・3クラス/サイズ/原画像実測、保存画像比較、10px刻み分布追加・試験・文書・commit/push/PR。再学習、校正変更、アーム/AGV、既存ファイル削除移動、新PRマージは禁止。自己レビュー：既存運用コード変更なし、読み取り専用監査、診断のみ。実推論・GUI・GPU負荷・同期処理の停止性は未検証。独立レビューなし。

## 10px刻み分布（2026-12-05）
PR27 main反映2562bc7。pistilの推論640換算短辺を0以上10未満、10以上20未満…の半開区間で分割別に集計。空区間も表示、対象なしは空配列。既存統計を維持。追加試験2件、監査スイート計6件未実行。認識6件は変更なし。実データ分布未取得。新PRマージ禁止。ライブ/保存画像比較はPR27 mainの既存CLIで承認済み。実機起動は人のPCでのみ実施、アーム/AGV禁止。

## PR28 分布実測報告（2026-12-05）
ユーザー提供ログ：指定Windows Anaconda plant-shuttle Python3.14.10、test_dataset_audit.py 6/6成功、0.105秒、ExitCode0。実データ監査成功。対象ローカルHEADの表示は未提供のため試験済みコミット同一性は未確定。pistilの640換算短辺10px刻み件数（0以上10未満から順）：train [0,24,59,94,193,231,144,94,60,39,39,25,16,10,4,4,4,2,6,5,2,2,1,1] 計1059、val [0,0,9,18,4,10,6,8,5,2,4,0,2,2,1,1] 計72、test [0,0,0,1,3,2,1] 計7。train20px未満24件2.3%、30px未満83件7.8%、40px未満177件16.7%、40以上70未満568件53.6%。issues空・分割間完全一致なし。実際の認識原因未確定。ライブCLI起動は出力先recognition_live_01既存でFileExistsError、カメラopen前に中断。既存ファイル保全、新規出力名で再試行。認識比較・GUI・実撮影未実測。PR28マージ未承認。次はローカルHEAD確認、カメラ再試行、撮影距離記録・保存画像比較。再学習・校正変更・アーム/AGV操作禁止。

## PR28 同一性確認・カメラ/保存画像比較（2026-12-05）
ユーザーのHEAD報告1734ff7936748b32d8de537116f27bf45079315eと試験対象一致。現HEADとの差分は文書のみ。監査6/6、0.105秒、ExitCode0、段階別累計442（再試験4件を二重加算しない）。カメラ単体チェック6/6成功との本人報告。印刷写真、conf0.25、640/960/1280の裏側0/0/0、表側4/10/13、pistil3/7/14、瞬間FPS11.0/15.7/11.9。別フレーム、正解なし。原画像3枚保存。ZIPのreport.jsonを再照合、27試行完了、cuda:0、既知モデルSHA一致、画像SHA3d72ffe9b4ac79b9f619a35e301f7af334849448302db12d2540955c7534d991。入力距離400mmは未測定の仮値であり距離評価不可。下表は方式/size/conf/表側/pistil/全同クラス重なりペア/pistil重なりペア/単回ms。裏側は全試行0。初回はウォームアップ含む。重なりは重複確定でない。画像・原JSONは公開しない。
|方式|size|conf|表側|pistil|重なり|pistil重なり|ms|
|---|---:|---:|---:|---:|---:|---:|---:|
|full|640|0.5|1|0|0|0|3308.66|
|full|640|0.25|2|1|0|0|24.87|
|full|640|0.1|3|2|0|0|18.64|
|full|960|0.5|5|2|0|0|38.59|
|full|960|0.25|7|4|2|1|15.98|
|full|960|0.1|8|7|4|2|16.54|
|full|1280|0.5|9|4|1|0|29.73|
|full|1280|0.25|10|9|3|2|15.76|
|full|1280|0.1|11|12|7|5|15.87|
|tiles|640|0.5|28|13|76|18|97.82|
|tiles|640|0.25|37|27|117|51|107.52|
|tiles|640|0.1|50|35|189|65|82.18|
|tiles|960|0.5|34|32|117|48|116.62|
|tiles|960|0.25|36|36|120|50|105.35|
|tiles|960|0.1|49|42|178|66|103.32|
|tiles|1280|0.5|38|28|113|42|244.2|
|tiles|1280|0.25|46|36|153|54|237.16|
|tiles|1280|0.1|61|38|193|55|267.32|
|two-stage|640|0.5|1|0|0|0|56.77|
|two-stage|640|0.25|2|0|0|0|69.01|
|two-stage|640|0.1|3|2|0|0|68.51|
|two-stage|960|0.5|5|0|0|0|139.57|
|two-stage|960|0.25|7|0|1|0|129.61|
|two-stage|960|0.1|8|0|2|0|130.52|
|two-stage|1280|0.5|9|0|1|0|327.68|
|two-stage|1280|0.25|10|0|1|0|341.09|
|two-stage|1280|0.1|11|0|2|0|437.01|
ユーザー承認：PR28条件付きマージ、通常1280/conf0.25暫定検証設定、重複対策・正解評価の設計実装、試験・自己レビュー・引継ぎ・commit/push/PR。再学習・校正変更・アーム/AGV・既存ファイル削除移動・新PRマージは禁止。運用採用/物理合格ではない。独立レビューなし。

## 2026-12-05 認識品質評価（P07/Q08）
PR28 main反映3656be9。通常1280/conf0.25暫定検証設定を定数化し保存reportの該当1試行のみを対象。新規vision/recognition_quality.pyとevaluate_quality.py、既存運用/診断CLI不変。雌しべのみ信頼度降順（同点入力順）、IoU>=0.5かつ中心距離<=小さい短辺の0.25倍を暫定重複候補として抑制、元index・抑制根拠保持、他クラス不変。連鎖結合なし。近接する別花の誤抑制/重複残存あり得るので運用使用禁止。正解は原画像SHA・解像度・全可視pistil注釈完了フラグ・各bboxと独立手入力中心。信頼度順で未対応正解最大IoU>=0.5に1対1対応、TP/FP/FN、precision/recall、中心平均/RMSE/最大px。未定義はnull。未注釈は精度未評価、空の完全注釈とは区別。IoU/中心閾値はAI選択の試験案、物理合格基準ではない。CLIは原画像/report/任意labelsを読み取り標準出力のみ。7合成試験未実測、実際の抑制・正解評価未実測。独立レビュー未実施。新PRマージ、再学習、校正変更、アーム/AGV禁止。

## PR29 無接続試験・保存画像の重複抑制実測（2026-12-05）
ユーザー実測HEAD d333e95a1ebeb0d409e9affa0b7dd8124690826f、plant-shuttle、test_recognition_quality.py 7/7、0.001秒、ExitCode0。段階別449件（一括回帰ではない）。evaluate_quality実測、原画像SHA256 3d72ffe9b4ac79b9f619a35e301f7af334849448302db12d2540955c7534d991、1280x720、full1280/conf0.25、IoU0.5/中心比0.25/照合IoU0.5。pistil9→7、元index13を8に対し抑制（IoU0.6729686029048789、距離3.1798542036706445px）、16を11に対し抑制（IoU0.6576058709468656、距離2.6842297740105687px）。残存元index 0,1,2,3,4,5,6,7,8,9,10,11,12,14,15,17,18。他クラス維持。正解注釈なし、accuracy:not_evaluated、before/after:null。重複候補の真偽・検出率・誤検出・中心誤差・物理精度未評価。PR29未マージ、マージ別承認。次は原画像に独立した全可視pistilのbbox/中心注釈を作成して比較、注釈支援GUIは追加承認。再学習・校正変更・アーム/AGV操作禁止。

## 2026-12-05 独立正解注釈（P07/Q08）
PR29 main反映3dd4d43。ユーザー承認：条件付きPR29マージ、マウス正解ラベル作成、重複前後評価、試験・自己レビュー・記録・commit/push/PR。vision/annotation.pyの純粋状態とvision/annotate_pistils.pyの保存画像GUIを分離。原画像だけ表示、予測は表示しない。1:1ピクセル表示、W/A/X/Dで上下左右パン（Sは保存）、ドラッグbbox、独立中心クリック、Uで未完了取消/直前削除、Cで全可視pistil完了の明示確認、Sで新規JSONのみ保存、Q/Esc終了。編集で確認失効。原画像SHA/解像度/完了フラグ/全pistil bbox・中心が既存evaluate_quality契約と一致。既存画像・ラベル上書き禁止、my_test_images配下、カメラ/モデル起動なし。全可視の範囲、中心判定の一貫性は人の責任、機械的に完全性を保証しない。正解なしの現時点では実精度未評価。7無接続試験作成、指定環境未実測。GUIマウス操作・DPI・パンは現物PCで検証必要、独立レビュー未実施。再学習・校正変更・アーム/AGV・新PRマージは禁止。

## PR30 試験・注釈保存実測（2026-12-05）
ユーザー提供HEAD 32be929eab94929a27b1ca7ad646283d5e4c9cf5、plant-shuttle Python3.14.10、test_pistil_annotation.py 7/7成功、0.006秒、ExitCode0。段階別累計456件（一括回帰ではない）。保存画像raw_11871.pngのGUI注釈保存成功ログ（pistil_truth_01.json）。注釈内容、全操作、DPI座標精度、正解評価結果は未確認。印刷写真での二次元認識・重複対策・画像座標誤差の比較に限定し、造花実物の認識性能・立体XYZ・受粉性能の合格根拠にはしない。次は既存evaluate_qualityで注釈付き比較。PR30未マージ、別承認必要。

## PR30 印刷写真・独立正解注釈による評価（2026-12-05）
ユーザー提供evaluate_qualityログ、原画像SHA256 3d72ffe9b4ac79b9f619a35e301f7af334849448302db12d2540955c7534d991、1280x720、full1280/conf0.25、抑制IoU0.5/中心比0.25、正解照合IoU0.5、accuracy:annotation_relative_only。正解数15。抑制前TP5 FP4 FN10、precision0.5555555555555556、recall0.3333333333333333、F1=0.4166666667。後TP5 FP2 FN10、precision0.7142857142857143、recall同値、F1=0.4545454545。両方中心平均1.5451599504305853px、RMSE1.6154359571787px、最大2.2900257272881097px。対応正解index 7,8,13,10,6、未対応0,1,2,3,4,5,9,11,12,14。元index13→8、16→11抑制、今回2件とも評価上FP。afterのprediction_indexは残存配列内indexで元indexとは異なる。正解注釈そのものは未取得・目視未確認、未対応理由未確定。単一印刷写真に限る結果、実物造花・物理中心mm・受粉性能・一般化未評価。400mmは仮値。画像・注釈は公開しない。印刷写真の比較は一区切りの候補、通常1280/conf0.25暫定設定と重複対策は診断用途に維持。実物で独立注釈付き評価が必要。PR30マージ未承認、ArUco/XYZ実測は別途許可・現物情報確認、安全ゲート維持。


## 2026-12-16 Issue #35 ArUco共通検証ツール着手
ユーザー一括承認（無接続の設計・実装・試験作成・commit/push/PR、実機起動・校正変更・再学習・マージ対象外）。先生の座標系設計書2026-12-16版、AGV3枚、DICT_4X4_250、4K優先、サイズ未確定。feature/aruco-monitor はmainから分離、PR31〜34未マージのため変更しない。第1段階は保存画像の複数セット識別・画素寸法・日本語PNG/JSON、実測配置/校正/明示閾値がある場合のみ相対計測候補。詳細 docs/aruco_monitor_implementation.md。新規6無接続試験作成、指定Anaconda環境未実行、成功件数なし。次は合成姿勢試験、ライブ・動画・色付き距離線・俯瞰図・CSV・UI、4K実測は別承認。現時点の診断ツールは運用許可・物理精度を保証しない。


## 2026-12-16 第1段階の試験結果・姿勢追加試験
ユーザー提供ログ：HEAD d817f57c2ea43ad15654e065ce4c3ae5a1188931、Windows Anaconda plant-shuttle の python.exe、python -m unittest discover -s tests -p test_aruco_monitor.py -v、6/6 OK、0.361秒。合成検出・基本計算のみ、実機精度や姿勢アダプタの合格ではない。未追跡ローカルファイルは保全。PR37はopen/draft、マージなし。追加 tests/test_aruco_monitor_pose.py（5件、コミット82eed6c30773ecf1768c29d569e044b2ca334242）：床面原点への高さ補正、パレット2枚観測と相対座標、1枚拒否、配置欠落拒否、非平面拒否。指定環境未実行。次は python -m unittest discover -s tests -p test_aruco_monitor_pose.py -v を1回。既存6件はコード不変のため再試験不要。ライブ機能・日本語画面・色付き距離線・俯瞰図は引き続き未実装、独立レビュー未実施。実機起動・校正変更・マージは禁止。


## 2026-12-16 姿勢試験結果・ライブ取得初期実装
ユーザー提供ログ：HEAD a0a7707268322d0a01d5acd5407f0ef87d2495bf、Windows Anaconda plant-shuttle、python -m unittest discover -s tests -p test_aruco_monitor_pose.py -v、5/5 OK、0.286秒。先行6件と合計11件（段階別、回帰一括ではない）。物理精度未評価。
新規 vision/aruco_monitor_live.py：既存analyze/render再利用、保存動画または別途許可されたUSBカメラ、4K初期要求、DShow/MSMF選択、FOURCC任意、実画像解像度・ドライバ報告FPS・ループFPS・検出時間・AF/焦点生値を記録。元画像で検出、画面のみ縮小。Sで新規フォルダへ元PNG/描画PNG/JSON、Q/Esc終了。AF/手動は要求と読取値を区別（ドライバ動作未確認）。現段階のライブは未校正の画素診断のみ。M/[ ]には起動時の明示焦点値が必要。動画の再生速度は実時間に同期しない。カメラreadのブロック上限は保証しない。実機を起動せず、既存校正・制御経路不変。
新規 tests/test_aruco_monitor_live.py 9件（模擬バックエンド、保存一時フォルダのみ）：承認ガード、4K要求と実解像度の差、open/read失敗時解放、動画EOF、フォーカス成功/失敗、FOURCC、保存上書き拒否。指定環境未実行。次は python -m unittest discover -s tests -p test_aruco_monitor_live.py -v。GUI描画、実カメラAF値、4K能力は未確認。ライブ校正値・配置入力、距離線/俯瞰図、選択UI、CSVは残り。独立レビュー未実施、PR37マージなし。


## 2026-12-16 ライブ試験結果・俯瞰表示初期版
ユーザー提供ログ HEAD 3900e3c95d8bec85c1a9adfd64204c62ddc25b9c、指定Anaconda環境、test_aruco_monitor_live.py 9/9 OK、0.115秒。段階別累計20件、実機未検証。追加 vision/aruco_monitor_view.py、ライブCLIに校正/配置/明示閾値入力、基準切替B、同一フレームの基準XY俯瞰図、S保存時のCSVを接続。ライブ実寸計測は実解像度一致と手動焦点要求成功、宣言された校正時のAF/焦点読取値一致が条件。これは物理的焦点固定・機器同一性を証明しない。固定値未登録時は画素診断のみ。距離線は俯瞰上のセット原点間、回転方向は対象+Xの投影。表示は診断専用。任意2点選択、映像上の3D軸/距離/角度描画、全表示切替、非平面対応は未実装。追加5試験 test_aruco_monitor_view.py（基準切替・座標・欠落・CSV・未校正）未実行。ライブCLI変更に伴い既存9試験も回帰対象。描画・統合CLI・フォーカス条件の試験は追加必要。実機・再学習・既存校正変更・マージなし。独立レビュー未実施。


## 2026-12-16 俯瞰・ライブ回帰結果と映像オーバーレイ
ユーザー提供ログ HEAD 8d23dc2b2d72b4eb8e4e8cd749ea0402324701d2、指定Anaconda環境、test_aruco_monitor_view.py 5/5 OK 0.006秒、test_aruco_monitor_live.py 9/9 OK 0.038秒。異なる試験累計25件、段階別。追加 vision/aruco_monitor_overlay.py：同一フレームの有効姿勢と校正で3D軸、原点間距離、方向・yawの方向線を元画像へ投影。赤X・緑Y・青Z・黄距離・橙方向・紫yaw。軸長50mmは描画用仮値、マーカー実寸ではない。背面点・異常投影・未校正を拒否、原画像保全。ライブで左クリック対象、右クリック基準（検出マーカーのポリゴンでセット選択、重複/曖昧拒否）、C対象解除、X/D/Gで映像上の軸/距離/角度線を切替。選択IDを保持し当該フレームで計測できなければ値なし。任意画素の3D推定ではなくセット原点間計測。俯瞰・数値表は全セット表示のまま。追加7試験 test_aruco_monitor_overlay.py 未実行、変更したライブの9試験回帰も必要。GUIのクリック座標/DPI、描画の視認性、実際の校正条件、統合CLIは未確認。角度は方向線と数値（弧は未実装）。実機起動、既存校正変更、再学習、マージなし。独立レビュー未実施。


## 2026-12-16 オーバーレイ試験結果・統合デモ
ユーザー提供ログ HEAD d41e11ebbff9937c682d07e3a58b399ae3e7ce80、指定Anaconda環境、test_aruco_monitor_overlay.py 7/7 OK 0.351秒、test_aruco_monitor_live.py 9/9 OK 0.049秒。異なる試験累計32件（段階別、回帰重複除外）。追加 vision/aruco_monitor_demo.py は合成投影した実際の辞書マーカー画像から認識・姿勢推定・相対計測・描画・俯瞰・保存を通すオフライン専用デモ。仮想40mmマーカー、仮想校正と配置のみ、本番サイズ・校正値ではない。期待相対XYZは (230,-40,150) mm。追加 tests/test_aruco_monitor_demo.py 3件未実行、合成検出・相対計算・消失処理。合成許容差20mmはスモークテスト専用。指定環境で試験後、python -m vision.aruco_monitor_demo --font C:/Windows/Fonts/meiryo.ttc --output my_test_images/aruco_demo_01（フォント存在確認、新規出力先）で画像・JSON・CSVを生成。カメラなし。GUIクリック/DPI・実機精度・独立レビュー未確認。実機起動、既存校正変更、再学習、マージなし。


## 2026-12-16 合成デモ統合試験の修正・再試験
ユーザー提供ログ：HEAD a145600a9a7d1851a1d68b6fafc8a1049db31493 では test_aruco_monitor_demo.py 3件すべてTypeError、0.040秒。原因はデモの歪み係数にNumPy float64を渡したこと。08159433a1b1986f6c7944bdfad0a646e72315cd でPython floatへ変換、既存型チェック・校正・試験条件不変。同HEADで指定Anaconda plant-shuttle、python -m unittest discover -s tests -p test_aruco_monitor_demo.py -v、3/3 OK、0.342秒。異なる試験累計35件（段階別、一括回帰ではない）。合成マーカー検出、相対XYZスモークテスト、消失処理確認。物理精度・日本語PNG・GUI操作・独立レビューは未確認。次はカメラなしデモのPNG/JSON/CSV生成と確認。実機起動・既存校正変更・再学習・マージなし。


## 2026-12-16 合成デモ出力確認・画面改修
ユーザー提供 preview と report(5).json：1280×720、7/7枚、検出3.6507ms、処理6.5561ms（描画を含まない）。期待XYZ (230,-40,150) mm、推定 (230.36618,-41.76607,152.84926) mm、位置誤差約3.37mm。RMS AGV 0.67883px、パレット0.83528px。合成1枚のみ、実機精度ではない。日本語PNG出力確認、文字重なりと余白を確認。新規共通dashboardをデモ/ライブに接続し、ID引出しラベル・T詳細切替、右側数値欄、登録マーカー四隅の基準XY投影と自動mmグリッド、日本語セット名、軸長既定80mm（--axis-mm、描画用）、映像上の数値ラベル抑制。クリック座標変換は実際のプレビュー寸法を使用。実車外形は未登録のため描かない。新規dashboard試験6件未実行、既存35件も一括回帰対象。次は python -m unittest discover -s tests -p 'test_aruco_monitor*.py' -v と新規出力先 aruco_demo_02 でデモ再生成。GUI実操作、描画の目視再確認、独立レビュー、実機精度は未確認。実機起動・既存校正変更・再学習・マージなし。


## 2026-12-16 一括回帰41件・画面最終調整（初期）
ユーザー提供ログ：HEAD be8d13fe824d7337dd400ccf10bb37b9d3a5b489、指定Anaconda環境、python -m unittest discover -s tests -p "test_aruco_monitor*.py" -v、41/41 OK、0.453秒。改修後preview・report(6).jsonで7枚認識、XYZ (230.36618,-41.76607,152.84926) mm、前回と一致。検出3.6202ms、認識推定6.4369ms、描画除外。下部目盛りと凡例重複、軸文字欠落、右下余白を確認。今回の変更：俯瞰を右下、認識状況を左下、目盛り専用領域とXY軸名、映像の軸文字復活、ライブCLI --synthetic で仮想画像を繰り返し表示（VideoCaptureを作らない、仮想校正のみ）。既存の計算・実機校正不変。新HEADで41件一括回帰と新しいPNG、合成GUI操作は未確認。GUI試験は python -m vision.aruco_monitor_live --synthetic --font C:/Windows/Fonts/meiryo.ttc。マウス左右、B/C/T/X/D/G、S、Q/Esc を確認する。合成固定画像なので動的追跡・実機性能は検証しない。独立レビュー未実施、実機起動・再学習・校正変更・マージなし。


## 2026-12-16 GUI操作試験・選択修正の確認
ユーザー提供ログ：HEAD b240817725550555cb38af0121edb2dfbdac12ee、指定Anaconda環境、python -m unittest discover -s tests -p "test_aruco_monitor*.py" -v、41/41 OK、0.353秒。合成GUI操作は起動/B/X/D/G/T/S/Qの8項目成功、左/右クリック/Cは未確認または失敗。選択ラベルのクリック対応、明示的解除と初期自動選択の分離、基準/対象色分けを56f5f034974ed8c2e532973c5ecc5dca19c8b781までに実装。ユーザー再GUI試験で左/右クリック/Cの3項目成功。GUI累計11/11（変更前後の累計、再試験時のHEADログ未提示）。新規 test_aruco_monitor_selection.py 4件、ラベルの縮小座標、マーカー本体、曖昧なラベル、パネル外選択拒否。未実行。最新コードで45件一括回帰が必要。独立レビュー・実機精度未確認。実機起動・校正変更・再学習・マージなし。


## 2026-12-16 選択修正後の回帰ログ確定
ユーザー提供の git rev-parse HEAD と unittest ログを確認：56f5f034974ed8c2e532973c5ecc5dca19c8b781、plant-shuttle、41/41 OK、0.306秒。再GUI左/右/Cは成功（GUI11項目は2版の累計）。8d71ed6d7e05ff22a87445212971f6f8c0675bb5との差分は文書3本と選択試験4件のみ、既存実装不変。45件の一括試験は未実行。独立レビューと実機起動の許可は別途必要。


## 2026-12-16 独立レビュー指摘対応後の一括回帰（AI実行）
Claude Codeが実行。環境 C:\…\anaconda3\envs\plant-shuttle\python.exe（sys.executable確認、Python 3.14.10）。対象：基準 c6416ec に指摘対応の変更を加えた作業ツリー（このあと同内容を1コミットにまとめる。コミット後の再実行はしていない）。コマンド python -m unittest discover -s tests -p "test_aruco_monitor*.py"、79/79 OK、1.248秒（既存45件＝前回41件＋未実行だった選択試験4件、新規34件）。開発中の途中実行：既存45件で合成デモの型エラー3件（NumPy値をCameraIntrinsicsへ渡した）→修正後OK、states試験1件は provenance の誤りと高さ符号の期待値の誤り（試験側）→修正後OK。カメラ・GUI窓を開く試験はなし（FakeCapture・合成画像・一時フォルダのみ）。追加の確認：合成デモ（yaw 30度）のPNG/JSON/CSV出力と、保存画像の --compare-refinement の出力をスクラッチ領域で確認（相対回転角 +29.92度、4方式とも7枚検出、補正なしとの角の差 最大0.71〜1.64px）。GUI実操作・実カメラ・実物精度は未確認。


## 2026-12-16 C0共通関数・C1/C2判定と集計の追加後の回帰（AI実行）
Claude Codeが実行。環境 C:\…\anaconda3\envs\plant-shuttle\python.exe（sys.executable確認、Python 3.14.10）。対象：857dd1e に今回の変更を加えた作業ツリー（このあと1コミットにまとめる。コミット後の再実行はしていない）。コマンド python -m unittest に tests/test_aruco_monitor*.py、test_frames.py、test_step_evaluation.py、test_vision_*.py の20モジュールを指定、213/213 OK、9.06秒（ArUco 79、frames 15（新規）、step_evaluation 22（新規）、既存vision 97）。vision/calibration.py の切り出し（kabsch、read_legacy_npz）の影響範囲として test_vision_* を含めた。アーム・AGV・安全系の試験は変更の影響範囲外のため実行していない。カメラ・GUI窓・機器接続なし（合成画像・一時フォルダ・合成のsnapshot reportのみ）。実画像・実物でのC1/C2は未実施で、この結果は手順書の合格を意味しない。


## 2026-12-16 最新コミットの確認と暫定判定方法の反映（AI実行）
確認：HEAD af902efe621d7e5f477afd68be814d4f84417356 は origin/feature/aruco-monitor と一致。前節の213/213 OK は af902ef と同一内容の作業ツリーで実行（コミット後の差分なしを git diff で確認）したため、同一コード・同一条件として再実行しない（AGENTS.md の効率化規定）。今回の変更（暫定判定方法の印付け、vision/step_evaluation.py と tests/test_step_evaluation.py のみ）の影響範囲として、指定Anaconda環境 plant-shuttle（Python 3.14.10）で python -m unittest tests.test_step_evaluation を実行、24/24 OK、1.87秒（既存22件＋新規2件、隠れ比較の試験1件を暫定方法に合わせて変更）。他モジュールは step_evaluation を参照しないため再実行していない。カメラ・機器接続なし。


## 2026-12-17 段階A-1（4K取得確認）実施結果：映像が真っ黒（ユーザー実施）
条件（ユーザー承認）：DW50 Pro、--camera 1、DirectShow、MJPG、3840×2160要求、実寸計測なし、AGV・アーム電源OFF。コード e727c4f。結果：GUIは起動、映像領域が真っ黒、検出時間 26.45 ms、右側「計測: 画素診断のみ／校正・配置未指定」。画面下端の解像度・FPS・AF・焦点の行は見えなかった。S保存なし（my_test_images/stageA1_01 は存在しない）ため、実際の解像度・FPS・AF・焦点値の記録はない。判定：A-1不成立（中止条件「映像の異常」）。
調査（AI、カメラ起動なし）：(1) 2026-12-11 の results/probe_*.jpg を数値確認。DirectShow で3840×2160を要求し3840×2160が返った画像は MJPG・YUY2 とも平均輝度0・最大0（真っ黒）。MSMF の3840×2160は MJPG・YUY2 とも正常（平均約110）。DirectShow でも2560×1440以下は正常。probe は約40フレーム読んだ後の画像なので、起動直後だけの黒ではない。(2) 旧 aruco_angle_test.py の既定はWindowsでMSMF、実測メモ「DW50 Pro 実測: MSMF=4K約30fps / DSHOW=MJPGにならず4K 1fps」。以前4Kで動いていた経路はMSMF。(3) 機器一覧（ffmpeg の DirectShow 列挙のみ、ストリームは開かない）：0 Chicony USB2.0 Camera、1 Depstech webcam、2 OBS Virtual Camera。(4) 画面は論理1536×864・表示倍率125%。ツールは最大1400×900で描くが、Windowsが125%に拡大し（スクリーンショットの幅1752≒1400×1.25）、高さが画面を超えるため、下端に描く3つの文字列（解像度等の行、操作説明、「診断専用・実機制御不可」）がすべて画面外に出た。値の表示処理の誤りではない。(5) 検出時間26 msは4K相当の大きさの画像を処理していることと整合（1280×720なら数ms程度）。ただし保存がないため実際の解像度は未確認。
結論：映像が黒い原因は、DW50 Pro で DirectShow・4K を使ったこと（過去記録と一致）で、GUIの描画ではないと判断。最終確認は MSMF での再実施（要承認）。


## 2026-12-17 ChArUco対応の追加後の回帰（AI実行）
指定Anaconda環境 plant-shuttle（Python 3.14.10、OpenCV 5.0.0）。対象：7768b14 に ChArUco 対応を加えた作業ツリー（未コミット）。python -m unittest で test_aruco_monitor*、test_vision_*、test_frames、test_step_evaluation、test_charuco_calibration（新規15件）を指定、230/230 OK、5.6秒。開発中の失敗：新規3件（検出結果の型の期待値誤り1件、合成画像の許容差が厳しすぎた2件。半ピクセルのずれを測定し系統誤差なし（平均0.07px以下）を確認してから、合成用の許容差を再投影1.0px・移動量±1.0mmに変更。先生の基準ではない）。カメラ・機器接続なし。実画像でのChArUco検出・校正は未確認。印刷用画像 my_test_images/charuco_7x10_sq25_mk18_A4_600dpi.png（4961×7016 px、600 dpi、SHA256 6791e0f94dd9623bd24584cf8fa5f4501472969f4c25ae32c8476610e5524f08、コミットしない）を作成。



## 2026-12-17 表示の縮小修正・ズーム読取値の記録と照合（AI実行）
指定Anaconda環境 plant-shuttle（Python 3.14.10、OpenCV 5.0.0）。対象：7768b14 に ChArUco 対応・表示修正・ズーム記録を加えた作業ツリー。python -m unittest discover -s tests を実行、597/597 OK、約9秒（前回の230件は ArUco 関連の一部モジュールだけを指定した件数。今回は tests/ 全体）。新規：表示の縮小4件、ズーム読取2件（test_aruco_monitor_live）、ズーム照合1件・記録の型検査の追加（test_aruco_monitor_records）、未確認表示1件（test_aruco_monitor_dashboard）。開発中の失敗：新規の表示試験1件が、試験側で作った report の項目不足（KeyError）で2回失敗。実際の analyze() の出力を使う形に直して成功。製品コードの誤りではない。
画面の実測（カメラなし、--synthetic で起動して DPI 対応の測定スクリプトで確認、確認後に終了）：作業領域 1920×1020（物理、表示倍率125%）、ウィンドウ 1631×1009（物理、左上0,0）で画面内に収まった。4K相当の画面（1460×870）の縮小率は0.883。修正前の計算（最大1400×900）では作業領域の高さを超える。下端の安全表示、解像度・FPS・取得方式、AF・焦点・ズーム、操作説明がすべて読めることを画像で確認。最初の確認で1行目が安全表示（「合成データ・実測ではありません」）と重なっていたため、1行目を安全表示の右に移して再確認した。PowerShell の画面キャプチャは DPI 非対応のため画面の一部しか写らず、判定に使っていない。

## 2026-12-17 段階A-1 再実施（MSMF）結果（ユーザー実施、AI記録）
条件（ユーザー承認）：DW50 Pro（レンズを覆って確認）、--camera 1、MSMF、MJPG要求、3840×2160要求、焦点指定なし、実寸計測なし、AGV・アーム電源OFF。コード 09c3f3f（変更なし）。
ユーザー観察：映像正常、GUI下端（設定値・操作説明）表示正常、FPS表示9.2、検出時間40.95 ms、AF 0・焦点 0・ズーム 0、映像形式「未確認」。
保存1件（my_test_images/stageA1_02、コミットしない）の report.json：actual_resolution [3840, 2160]、backend msmf、property_set_results {fourcc: false, width: true, height: true}、fourcc（読取）null、reported_fps 30.0、observed_loop_fps 10.46、autofocus_raw 0.0、focus_raw 0.0、zoom_raw 0.0、focus_request_result null（焦点を要求していないため）、detection_ms 37.9、frame_number 999、metric_gate「画素診断のみ」。raw.png は3840×2160、平均輝度110.3（黒画面ではない）、目視でピントは合っている。
判定：A-1の取得確認は成立（4K・MSMFで映像正常、表示も正常）。未確認：(1) 映像形式。MJPGの要求は失敗（false）し、読取値も形式名として読めない。実際の転送形式は不明。(2) AF・焦点・ズームの0が実際の値か、読めない・未対応のために0なのか。保存データだけでは区別できない。旧スクリプトの焦点515はDirectShow・1280×720での値で（capture_usb.py・camera_angle.py）、MSMFでの読取記録は過去にもない。OpenCVのMSMF実装の確認は、ソースの取得が途中で切れたため未確定。A-2で焦点を要求し、設定結果と読取値・映像の変化で確かめる。
FPS：カメラ申告30、処理込みのループ約9〜10（4Kの検出約38〜41 msと画面描画を含む）。基準はなく、D10で評価する。


## 2026-12-17 段階A-2 手動焦点（MSMF）結果（ユーザー実施、AI記録）
条件（ユーザー承認）：DW50 Pro（番号1）、MSMF、MJPG要求、3840×2160、--focus 515、--focus-step 20、ズームは変更しない、実寸計測なし、AGV・アーム電源OFF。コード aace9cc（変更なし）。
保存2件（my_test_images/stageA2_01、コミットしない）：(1) 焦点要求515：focus_request_result {auto_requested: false, auto_set_ok: true, focus_requested: 515, focus_set_ok: true, auto_raw: 0, focus_raw: 0}。(2) 焦点要求555（] を2回）：同じく設定はすべて true、読取値 0。両方とも actual_resolution [3840, 2160]、backend msmf、autofocus_raw 0、focus_raw 0、zoom_raw 0、FOURCC設定 false、ループ8.4〜8.9 fps、検出約48 ms。
ユーザー観察：[ と ] で映像が目で見て分かるほどぼけたり、はっきりしたりした。
判定：MSMFで手動焦点の制御は効いている（ユーザーの目視と、設定の戻り値 true による。2枚の画像はボードの位置が違うため、鮮明さの数値比較はしていない）。AF・焦点・ズームの読取値は、要求値を変えても0のままで、このカメラ・MSMFでは読取値として使えない（実際の状態を表していない）。最適な焦点値は未記録（A-3の前にユーザーが決める）。


## 2026-12-17 予備実験用ArUcoマーカー印刷データの生成（AI実行、カメラなし）
ユーザー承認の仕様：DICT_4X4_250、20mm ID0〜3、30mm ID4〜7、38mm ID8〜11、50mm ID12〜15、60mm ID16〜19、追加比較用ID212を各サイズ1枚（計25枚）、サイズは黒枠の外寸、切り離し用の白い余白（マーカーの周囲10mm、破線の切り取り線）、外側にIDとサイズ、100mm目盛り（10mm刻み）、A4・600dpi のPNGとPDF、必要なページ数に分ける。生成は使い捨てのスクリプト（リポジトリに追加しない）、出力 my_test_images/aruco_sizes_01（.gitignore 済み、コミットしない）：aruco_sizes_p1〜p5.png（4961×7016 px、600 dpi）、aruco_sizes_A4.pdf（5ページ、MediaBox 595.32×841.92 pt＝210.0×297.0 mm、画像は1ビット・600dpi、SHA256 8e5370e01b4ff93e494fe274b75c89e3553a49d0aac54cc552b13b4353f2ad0f）。マーカーは6×6モジュールを最近傍補間で拡大し、1辺の画素数は 472/709/898/1181/1417 px（19.98/30.01/38.02/50.00/59.99 mm）。確認：全5ページを OpenCV の DICT_4X4_250 で検出し、全25枚が期待どおりのIDで検出（各ページ ok=True）、検出された辺の長さは仕様との差0.06mm以内（角の位置の取り方による差）。目視で、ラベル・切り取り線・目盛り・説明文がページ内に収まることを確認（初版で説明文がはみ出し、20mmのID212のラベルが切り取り線を越えたため修正して再生成）。注意：1ページ目にID212が2枚あるため、切り離す前に同じ画面に写すと「ID重複」になる。予備実験用で、先生のC1・C2の正式試験ではない。


## 2026-12-17 予備実験① マーカーサイズと撮影距離（ユーザー実施、AI分析）※C1・C2の正式試験ではない
条件：DW50 Pro（番号1）、MSMF、3840×2160、焦点要求515（全6条件とも515、設定成功true、[ ]での変更なし）、コード 3f3199f、補正なし（CORNER_REFINE_NONE）。保存 my_test_images/layout_size_01（コミットしない）。距離はユーザーの巻尺による（基準点は未記録）。カメラの高さ・印刷物の実測寸法は未記入。
目視結果（ユーザー、○安定・△不安定・×不可）：20mm 全距離×。30mm 600〜1000 △、1200以上×。38mm 600・800 ○、1000〜2000 △。50mm 2000のみ△、他○。60mm 全○。
保存データの検出結果（各条件S1回、1フレームのみ）：検出されたIDはすべて212（追加比較用）。画像では、黒い板に5サイズのID212（上段 左20・中30・右38mm、下段 左50・右60mm）が貼られ、人が手で持ってカメラに向けている（垂直）。ID 0・4・8・12・16 は写っていない。全条件で同じIDが複数あるため状態は「ID重複」（画素の値は記録される）。サイズは板の上の位置から割り当てた（IDでは区別できないため推定）。
1辺の画素数（px）と1mmあたりの画素数（px/mm）：600mm：20mm 未検出、30mm 128.8（4.29）、38mm 170.4（4.48）、50mm 239.0（4.78）、60mm 293.3（4.89）。800mm：38mm 117.5（3.09）、50mm 173.3（3.47）、60mm 212.0（3.53）、20・30 未検出。1000mm：30mm 78.5（2.62）、38mm 102.3（2.69）、50mm 136.0（2.72）、60mm 166.3（2.77）。1200mm：50mm 115.1（2.30）、60mm 139.8（2.33）。1500mm：50mm 93.3（1.87）、60mm 114.0（1.90）。2000mm：38mm 52.8（1.39）、50mm 71.1（1.42）、60mm 86.0（1.43）。検出時間 27.6〜38.8 ms。
目視との違い：保存の1フレームでは、30mm は600・1000で検出、800で未検出。38mm は1200・1500で未検出、2000で検出。目視の「△（不安定）」と整合（1フレームでは安定性は判定できない）。
20mmが600mmで認識できなかった原因（未確認）：(1) 画素数不足ではないと考える。画像上の20mmマーカーは約92 px（目視で黒枠を計測）で、2000mmで検出された38mm（52.8 px）より大きい。(2) ピントのぼけの可能性が高い（未確認）。焦点は全距離で515のまま。黒枠の外側の明暗の立ち上がり幅（10〜90%）は600mmで6〜8 px、800〜1200mmで3〜5 px（1500・2000mmは白い余白が測定範囲より狭く、値が使えない）。20mmの1マス（約15 px）に対しぼけ幅が半分程度ある。(3) 手持ちによる傾き・ぶれ、印刷の品質も否定できない。焦点を合わせ直した再撮影で確かめる必要がある。
その他（未確認）：同じフレームでもサイズによりpx/mmが違う（600mmで4.29〜4.89）。上段ほど小さく、板の傾き（手持ち）または印刷寸法の差が考えられる。旧校正（1280×720）を3倍した推定より、px/mmが約8%小さい（距離の基準点、または4Kと1280×720で画角が違う可能性）。


## 2026-12-18 ArUco配置検討ツール（無接続試験、AI実施）※実機・カメラ起動なし
対象ブランチ feature/aruco-layout-tool（基準 9a191dd）。新規 vision/layout_config.py・layout_measure.py・layout_gate.py・layout_stability.py・layout_session.py・layout_capture.py・layout_draw.py・layout_app.py。変更 vision/aruco_monitor_record.py（読取値0同士・仮校正の注意、purpose の検証）、vision/aruco_calibration_record.py（--purpose）、vision/aruco_monitor_dashboard.py（注意を最大3行）。
試験：指定環境 `python -m unittest discover -s tests`（PowerShell）625/625 OK（新規 tests/test_layout_tool.py 27件、tests/test_aruco_monitor_records.py に1件追加、既存2件の判定を「ズームの注意」に絞る修正）。新規試験の内容：設定の検証・保存読込・編集（IDの移動、空セットの削除、格子作成）、回転の約束（Rz·Ry·Rx の往復）、4K合成画像でのセット推定（床3枚と、上面・前面の非平面2枚の箱。相対 XYZ (320,180,0) mm に 6 mm 以内、yaw 30° に 0.5° 以内、カメラ位置 8 mm 以内、俯角 0.5° 以内）、マーカー単体の相対値（6 mm 以内）、1枚だけ見えるセット、画素診断のみの場合、同じIDの重複（検出ごとの行は残し、推定・相対値は出さない）、サイズ未設定、配置の入力違いを再投影誤差で不採用、案Aのゲート（解像度・取得方式・焦点要求値・設定失敗・読取値の違い・条件記録なし・校正なしで画素診断、0同士は注意のみ）、安定性（検出率・揺れ・基準/対象の変更で系列をやり直す・±180°をまたぐ角度）、保存（4ファイル、上書き拒否、NaNで何も残さない）、保存した report.json を aruco_calibration_record が読めること、NPZと条件記録のSHA256照合、カメラは承認なしで開けないこと、取得スレッドの焦点要求の受け渡しとエラー時の解放、描画が元画像を変えないこと・クリック判定、GUIの合成データでの起動・計測・保存・停止。
合成データでGUIを実際に表示して確認（AI）：映像・枠・ID・座標軸・補助線（280 mm）、計測タブの XYZ (230.6, −42.0, 153.9) mm（合成の期待値 (230, −40, 150)）、カメラの高さ 771 mm・俯角 59.2°、タブの表示崩れなし。セット名ラベルとIDラベルの重なりを修正。
未確認：実機カメラでの動作・4Kでの処理速度・実際のマーカーでの精度。独立レビューは実装者と同じため未実施（セルフレビューのみ）。
