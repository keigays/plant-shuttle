# 共通データクラス テスト仕様 v0.5
対象：arm/models.py。標準 unittest、実機なし。AT-01のモデル部分、IF-010〜015、IF-052〜054に対応。実装後にテストする。以下は計画であり実行結果ではない。
| ID | 条件 | 期待結果 |
|---|---|---|
| MD-01 | Vector3/Poseへ有限int/float、負値・ゼロ | floatに正規化、値を保持 |
| MD-02 | 座標にNaN、±inf、float変換不能な巨大int | ValueError |
| MD-03 | 座標にbool、str、None | TypeError |
| MD-04 | frozen型の属性再代入 | FrozenInstanceError |
| MD-05 | FlowerTargetのint IDとVector3 | 正常、負IDも許容 |
| MD-06 | bool/float ID、Poseをpositionへ | TypeError |
| MD-07 | 全公開・内部Enumの名称とvalue | 設計に一致 |
| MD-08 | PollinationResultの非COMPLETEDで空/空白理由 | ValueError |
| MD-09 | OperationResultにbool以外のok、失敗で理由なし | TypeError/ValueError |
| MD-10 | FINISHED・複数結果（完了/到達不可/経路不許可）・待機確認 | 正常、順序保持 |
| MD-11 | FINISHEDにUNKNOWN/未実施、空結果、待機未確認 | ValueError |
| MD-12 | 同一花IDの重複、resultsにlistや不正要素 | ValueError/TypeError |
| MD-13 | REJECTEDの空結果、全件NOT_EXECUTEDと理由 | 正常 |
| MD-14 | REJECTEDにCOMPLETED、理由なし | ValueError |
| MD-15 | ABORTED・確定COMPLETEDとUNKNOWN/NOT_EXECUTED、FAULT、待機未確認 | 正常、部分結果保持 |
| MD-16 | ABORTEDで待機確認、空結果、BUSY、理由なし | ValueError |
| MD-17 | standby_confirmedとfinal_stateの不一致 | ValueError |
| MD-18 | MotionSegment正常・速度0/負/非有限/型不正 | 正常または規定例外 |
| MD-19 | MotionPathの非空tuple、空/list/不正要素 | 正常または規定例外 |
| MD-20 | PathDecision/MotionOutcomeの拒否・不明理由 | 理由あり正常、なしValueError |
| MD-21 | CommandTokenの空session_id、負ID、bool ID | ValueError/TypeError |
| MD-22 | StopOutcome送信成功・停止UNKNOWN・理由あり | 正常、停止CONFIRMEDに変換されない |
| MD-23 | StopOutcome要求なしなのに送信済み/確認済み | ValueError |
| MD-24 | StopOutcome停止確認済み、送信失敗だが独立確認・理由あり | 正常、送信状態保持 |
| MD-25 | DeviceStatus未接続・状態不明 | 正常 |
| MD-26 | DeviceStatus未接続で姿勢・停止・fault既知 | ValueError |
| MD-27 | PollinationMotionOutcome COMPLETED・接触可能性True・退避True | 正常 |
| MD-28 | COMPLETEDで接触可能性Falseまたは退避未確認 | ValueError |
| MD-29 | 接触可能性True・UNKNOWN・退避未確認・理由あり | 正常 |
| MD-30 | モデルimport時にpydobot/serial/既存スクリプトを読み込まない | 副作用なし |
| MD-31 | DeviceStatus接続済み：既知/不明の正常値、各フィールドの型違反 | 正常またはTypeError |
| MD-32 | StopOutcomeの要求bool・送信Enum・確認Enum・reason型の違反 | TypeError |
| MD-33 | requestedの2値×送信4値×確認3値、reason空/空白/非空 | 全組合せを設計の許容・理由必須条件と照合 |
| MD-34 | PollinationMotionOutcomeの4状態×C/R各2値 | PENDING全拒否、COMPLETEDは両Trueのみ、FAILED/UNKNOWNは全組合せ許容（理由必須） |
| MD-35 | PollinationMotionOutcomeのbool/Enum/reason型違反、FAILED/UNKNOWN理由なし | TypeError/ValueError |
| MD-36 | OperationResultの全ArmState×ok両値、失敗理由必須、状態/reason型違反 | モデルはAPI固有の状態制約を課さない。型・理由のみ検証 |
| MD-37 | 全データ型のEnum・ネスト型・reason・識別子等の型違反 | TypeError。暗黙変換なし |
| MD-38 | BatchResultの各状態・結果・待機確認・理由の境界（空/重複/順序含む） | 詳細設計の不変条件に一致 |
| MD-39 | 全frozenデータ型の再代入とtuple保持 | FrozenInstanceError、順序維持 |
| MD-40 | CommandTokenの正常値（ID=0含む）、空白session_id、型違反 | 正常または規定例外 |

### 後工程テスト（T02のモデル実装には含めない）
IT-13〜20を通信・安全・統括の詳細テストへ引き継ぐ。IT-19はStopOutcomeからOperationResultへの全許容組合せの変換と異常ラッチ、IT-20は花別終端分類表の全許容組合せと未着手・幾何学的拒否、異常な内部結果の扱い。APIごとのOperationResult成功状態も後工程で検証する。MD-01〜40はテストIDであり実際のテストメソッド数とは区別する。

## 実行手順
指定のplant-shuttle環境のpython.exeを使用しsys.executableを確認する。プロジェクトルートで `python -m unittest discover -s tests -p test_arm_models.py -v`（pythonは指定exeに置換）。他ディレクトリを収集しない。実行結果・件数・失敗理由をdocs/test_results.mdに記録。モデル以外の実機検証は対象外。ArmManagerの入力検証や排他、通信タイムアウト等は後工程のテストで検証する。