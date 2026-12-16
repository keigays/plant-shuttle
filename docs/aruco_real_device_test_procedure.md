# ArUco共通検証ツール 実機検証手順書（4K校正を含む）
2026-12-16 作成。Issue #35 / PR #37。状態：**手順案・未実施**。各段階の実施には人の明示許可が必要。

## 0. 前提と禁止事項
- この手順はカメラの観測だけを扱う。AGV・アームの移動、原点復帰、停止試験は含まない。AGV・アームは電源を切るか、少なくとも操作しない状態で行う（AGENTS.md の実機安全ゲートは変わらない）。
- USBカメラの起動は、段階ごとに人の許可を得てから `--live-approved` を付けて行う。この引数は手続き上の確認であり、技術的な強制ではない。
- 既存の `camera_params.npz`（1280×720）と `calibration/` 以下のスクリプトは変更・上書きしない。4K校正は新しいファイル名で作る。
- 出力（画像・NPZ・記録JSON）は `my_test_images/` など .gitignore 済みの場所へ置く。PC固有パスを文書へ書かない。
- 本ツールの値は診断用であり、AGV・アームの制御入力や安全判断の根拠にしない。
- 合格基準は、先生の「段階的構築手順書」（2026-12-16版）のC1・C2を基準とする（2026-12-16ユーザー指示）。対応表は §9、全体の整理は staged_construction_alignment.md。記録は step_record_template.md の形式で残す。
- 手順書にない値（実測の繰り返し回数以外の補助試験の許容差、採用する補正方式など）はTBDのまま、人が決める。
- 解像度は4K優先で決定済み。取得性能・認識精度・処理速度を評価してから本番設定を確定する（alignment D10）。本番設定が変わった場合は、手順書0.4の4によりC1からやり直す。

## 1. 事前準備（カメラ不要）
| 項目 | 内容 | 記録先 |
|---|---|---|
| マーカー寸法 | 印刷したマーカーの黒枠の一辺を定規で実測（印刷倍率の誤差を確認） | test_results.md |
| 配置JSON | セットごとに、各IDの4隅（左上・右上・右下・左下、上から見て時計回り）をセット座標のmmで記入。AGVは昇降状態ごとに記入 | 新規JSON（ローカル） |
| ID確認 | パレット0〜199（4枚）、ステーション200〜211（4枚）、AGV220〜249（3枚）。同じIDを2個所に貼らない | 写真・メモ |
| チェスボード | 内側コーナー数（既存は9×6）とマス寸法を実測。平らな板に貼る | test_results.md |

配置JSONの形（値は例。実測値に置き換える）：
```json
{
  "pallet_1": {"0": [[0,40,0],[40,40,0],[40,0,0],[0,0,0]], "1": "...", "2": "...", "3": "..."},
  "agv_1": {"lift_states": {
    "down": {"220": [[-20,110,120],[20,110,120],[20,70,120],[-20,70,120]], "221": "...", "222": "..."},
    "up":   {"220": [[-20,110,150],[20,110,150],[20,70,150],[-20,70,150]], "221": "...", "222": "..."}}}
}
```
- セット座標は +X前方、+Y左、+Z上、反時計回り正（agv_interface_proposal.md の案。先生の座標系設計書との最終照合は未完）。
- AGVの原点は床面の旋回中心、パレットの原点は左手前（実装文書の要約による）。同じセット内のマーカーは同じ高さで、水平でなければならない。
- AGVの各セットには、`lift_states` で状態ごとの配置が必須。実行時に `--lift-state agv_1=down` で宣言する（AGVのセンサー値ではない）。

## 2. 段階A：カメラ起動確認（計測なし）※要許可
目的：4Kが実際に取得できるか、焦点の読取値が安定しているかを確かめる。
```
python -m vision.aruco_monitor_live --camera <番号> --live-approved --fourcc MJPG --focus <焦点値> --font <日本語フォント> --output my_test_images/aruco_check_01
```
- 画面下の「解像度」が [3840, 2160] か確認する。違う場合は右上に「解像度不一致」と出る。計測は無効のまま。
- 「AF」と「焦点」の読取値を記録し、30秒ほど置いて変わらないか確認する。
- S で1枚保存し、`report.json` の `backend`、`fourcc`、`focus_raw`、`autofocus_raw`、`focus_request_result` を確認する。
- 中止条件：映像が途切れる、解像度が要求と違う、焦点の読取値が変わり続ける。

## 3. 段階B：4K校正画像の撮影 ※要許可
- 段階Aと同じ引数（同じ `--focus`、`--fourcc`、`--backend`）で起動し、**撮影中は焦点・AF・解像度を変えない**（A・M・[ ] を押さない）。
- チェスボードを画面の中央・四隅・端、傾き（左右上下に約20〜40度）、距離の違う位置に置き、20枚以上 S で保存する。保存先は校正専用の新しいフォルダにする。
- 照明を一定にし、ボードのぶれ・反射がない画像だけ残す。不要な画像は撮り直し、フォルダごと別の場所に退避する（削除しない）。

## 4. 段階C：校正の計算と条件記録（カメラ不要）
```
python -m vision.aruco_calibration_record --captures my_test_images/calib4k_01 --board-cols 9 --board-rows 6 --square-mm <実測値> --camera-id <カメラ名> --calibration-id <校正名> --max-rms <許容値> --npz my_test_images/calib4k_01.npz --record my_test_images/calib4k_01_conditions.json
```
- すべての保存画像で、取得方式・映像形式・焦点要求値・焦点読取値・AF読取値・解像度が一致しないと計算しない（混在を防ぐ）。
- 出力NPZは既存と同じ形式。条件記録JSONは NPZ の SHA256、識別名、解像度、取得条件、使用画像、画像ごとの誤差を持つ。
- 既存ファイルがあれば書き込まずに止まる。
- 記録する：使用枚数、RMS、ボードが見つからなかった画像、出力ファイルのSHA256。
- **C1の合格判定**（§9）：`--max-rms 0.5` を使う。fx と fy の差（0.5%以内）と100mm遠ざけ試験は `vision.step_evaluation c1` で計算する（§10）。
- 参考：既存の `camera_params.npz`（1280×720）は RMS 0.596 px で、C1の基準（0.5 px以下）を満たさない。fx 1035.37、fy 1034.57 で差は約0.08%（基準内）。既存ファイルは変更しない。

## 5. 段階D：静止配置での実寸検証 ※要許可（AGV・アームは動かさない）
1. AGV（電源オフ）とパレットを床に置き、基準位置からのずれ（X・Y mm）と回転角を巻尺・分度器で実測する。少なくとも3配置（回転0度・+30度・-30度、距離を変える）。
2. 計測モードで起動する。
```
python -m vision.aruco_monitor_live --camera <番号> --live-approved --fourcc MJPG --focus <校正時と同じ値> --font <フォント> --calibration my_test_images/calib4k_01.npz --conditions-record my_test_images/calib4k_01_conditions.json --camera-id <カメラ名> --calibration-id <校正名> --geometry <配置JSON> --lift-state agv_1=down --max-rms <値> --max-corner-error <値> --min-solution-gap <値> --output my_test_images/aruco_verify_01
```
3. 右上の「計測:」が「校正条件と読取値一致」になっていることを確認する。不一致の理由が出た場合は計測値を使わない。
4. 各配置で S を押し、`measurements.csv` の x/y/z、方向角、相対回転角を実測値と比べる。同じ配置で5回以上保存してばらつきも記録する。
5. 回転方向の確認：パレットを上から見て反時計回りに回したとき、相対回転角が正になること。
6. 中止条件：「ID重複」の表示、焦点の読取値の変化、「推定不可」の多発、映像の途切れ。
7. **C2の合格判定**は §9 の4試験で行う（上の3配置は補助の確認）。動かない基準セット（ステーションの基準マーカー、例：station_B＝ID 204〜207）を `--base` にし、パレットの相対値で比べる。または JSON の T_cam_board で比べる。どちらを使ったかを記録用紙に書く。10回分のばらつきや前後の差は `vision.step_evaluation c2` で集計する（§10）。1回の試験ごとに保存先フォルダを分ける（例：repeat、move_before、move_after）。
8. AGVの車体マーカーは1台3枚（220〜249を3枚ずつ、alignment D1で決定済み）。AGVは電源を切って手で置き、パレットと同じ4試験を行う。

## 6. 段階E：角の補正方式の比較（カメラ不要）
- 段階Dの `raw.png` を使い、補正方式ごとの差を出す。
```
python -m vision.aruco_monitor my_test_images/aruco_verify_01/<フォルダ>/raw.png --report my_test_images/refine_cmp_01.json --compare-refinement --calibration my_test_images/calib4k_01.npz --camera-id <カメラ名> --calibration-id <校正名> --geometry <配置JSON> --lift-state agv_1=down --max-rms <値> --max-corner-error <値> --min-solution-gap <値> --base agv_1
```
- 出力の差は「方式どうしの差」で、精度ではない。精度は段階Dの実測値との比較で判断する。
- 合成画像（2026-12-16）では「補正なし」に対する差が最大0.7〜1.6px あり、どの方式が良いかは決まらなかった。既定は「補正なし」のまま。実画像の結果で人が決め、決定を decisions.md へ記録する。

## 7. 記録（各段階）
test_results.md に、日付、HEAD、環境、段階、許可した人、カメラの識別名、解像度、取得方式、映像形式、焦点要求値と読取値、使用した NPZ・条件記録・配置JSON の SHA256、昇降状態、配置ごとの実測値と計測値、判定、中止の有無を書く。画像そのものはコミットしない。

## 8. 未確定事項（人が決める）
- 手順書にない補助試験の許容差、採用する補正方式、本番の解像度。
- AGVの車体マーカーは1台3枚で決定済み（設計書8.2の2個とは異なる、チーム決定）。パレット・ステーションの番号は設計書と一致を確認済み。
- AGVの昇降状態の名前と高さの実測値。
- 焦点の読取値が一致しても、物理的に固定されている保証はない。焦点リングの固定やテープ止めなど、物理的な対策をとるかどうか。

## 9. 先生の手順書のC1・C2合格基準と本手順の対応
| ステップ | 試験 | 合格基準（手順書） | 本手順での実施 | 計算・判定の手段 |
|---|---|---|---|---|
| C1 | 再投影誤差 | 0.5 px以下 | 段階B・C | aruco_calibration_record の `--max-rms 0.5` |
| C1 | fx と fy の差 | 0.5%以内 | 段階C | step_evaluation c1（｜fx−fy｜÷平均） |
| C1 | ボードを100mm遠ざける | 100 ± 2 mm | 段階Bの後に、遠ざける前と後をSで1枚ずつ（同じ条件） | step_evaluation c1 --near --far（ボード姿勢の差） |
| C2 | 繰り返し（静止10回） | 位置0.5 mm以内、向き0.2°以内 | 段階D：同じ配置でSを10回 | step_evaluation c2（各系列の統計） |
| C2 | 平行移動100mm | 100 ± 2 mm | 段階D：定規に沿って動かし前後でS | step_evaluation c2 --compare translation |
| C2 | 回転90° | 90 ± 0.5° | 段階D：直角定規で回し前後でS | step_evaluation c2 --compare rotation |
| C2 | 一部が隠れたとき | 2枚以上で上と同じ精度 | 段階D：1枚ずつ隠して上の3試験 | step_evaluation c2 --compare occlusion（値のみ、判定なし） |

- 結果は step_record_template.md の C1・C2 の節を写して記入し、docs/step_records/ に保存する。
- 79件の無接続試験の成功は、これらの合格を意味しない（alignment §3）。

## 10. C1・C2の計算と集計（カメラ不要）
保存済みのファイルだけを読む。出力は新しいファイルだけで、同じ名前があれば何も書かずに止まる。
```
python -m vision.step_evaluation c1 --calibration my_test_images/calib4k_01.npz --near my_test_images/c1_move/<遠ざける前> --far my_test_images/c1_move/<遠ざけた後> --inner-corners 9 6 --square-mm <実測値> --output-prefix my_test_images/c1_eval_01
python -m vision.step_evaluation c2 --target pallet_1 --base station_B --series repeat my_test_images/c2/repeat --series move_before my_test_images/c2/move_before --series move_after my_test_images/c2/move_after --compare translation move_before move_after --output-prefix my_test_images/c2_eval_01
```
- 出力：`<名前>.json`（全部の値）、`<名前>_checks.csv`（判定に使える値の一覧）、`<名前>_samples.csv`（C2、1回ごとの値と除外理由）、`<名前>_record.md`（付録2の形の下書き）。下書きを docs/step_records/ へ写して、合否を人が記入する。
- C1：RMS（全体と画像ごとの平均）、fx・fyの差、100mm遠ざけ（3次元の移動量・奥行きの差・ボード法線方向の移動量。遠ざける間にボードが傾いた角度も出す）。--near と --far は条件記録の照合と同じく、取得条件が一致し手動焦点の要求が成功した保存だけを受け付ける。
- C2：系列ごとに平均・標準偏差（n−1で割る）・最小・最大・範囲・平均からの最大偏差（軸ごとと3次元）、向き（yawの円平均と偏差、平均姿勢からの3次元角度）、マーカー枚数。2系列の比較で、平均位置の差（3次元・水平面内・高さ）と回転の差（yaw、反時計回りが正。3次元の回転角）。
- 使わない保存は理由つきで除外して一覧に出す：計測ゲート不許可、対象・基準の未検出、推定不可、姿勢の版の不一致。校正・配置・角の補正方式・昇降状態・解像度が混ざっている場合と、取得条件が違う場合は計算しない。
- 判定の扱い：数値は手順書の値。ただし「ばらつき」の定義（標準偏差か、最大偏差か、範囲か）、移動量を3次元で見るか水平面で見るか、回転をyawで見るか3次元で見るか、「同じ精度」の比べ方は手順書に書かれていない。そのため、考えられる定義ごとに「基準内（計算上）／基準外（計算上）」を出し、解釈欄に「未確定」または「要確認」と書く。正式な合否（formal_result）は常に空で、人が記入する。定義を決めたら decisions.md に記録する。
- 手順書の繰り返し回数は10回。保存数が10未満でも計算はするので、記録用紙で回数を確認する。
