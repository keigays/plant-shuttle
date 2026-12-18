# 独立レビュー依頼：C0共通関数とC1/C2判定・集計（2026-12-16）
実装者（Claude Code）以外のレビュー担当向け。AGENTS.md に従い、指定範囲だけを確認し、全体の再探索はしない。未確認の範囲は合格扱いしない。

## 対象
| 項目 | 内容 |
|---|---|
| リポジトリ・ブランチ | keigays/plant-shuttle、feature/aruco-monitor（PR #37、open、未マージ） |
| 比較（確定） | 基準 857dd1e0bb1bd8bd9194326a726240888ae07d4f → 対象 c0b2dc10e9c9945099354ac729817cbb1c41712d。間の2コミット：af902efe621d7e5f477afd68be814d4f84417356（C0共通関数、C1/C2判定・集計）、c0b2dc1（暫定判定方法の印付け、段階Aの手順詳細化）。本書と HANDOFF の追記はその次のコミットで、レビュー対象のコードは含まない |
| 新規 | vision/frames.py、vision/step_evaluation.py、tests/test_frames.py、tests/test_step_evaluation.py |
| 変更（再利用のための切り出し） | vision/calibration.py（kabsch、read_legacy_npz）、vision/aruco_calibration_record.py（load_consistent、board_points、read_gray、find_chessboard）、vision/aruco_monitor_record.py（write_new_files） |
| 文書 | docs/aruco_real_device_test_procedure.md §2・§3・§10、docs/staged_construction_alignment.md、docs/decisions.md（2026-12-16の3節） |
| 範囲外 | ArUcoツールのGUI・ライブ取得（ba40610 で別レビュー済み）、arm/、system/、calibration/ 以下の旧スクリプト |

## 要件
- 先生の段階的構築手順書（2026-12-16版、PDFはリポジトリ外）の C0（共通関数）、C1（RMS 0.5px以下、fx・fy差0.5%以内、100mm遠ざけ100±2mm）、C2（静止10回で位置0.5mm・向き0.2°以内、100mm平行移動100±2mm、90°回転90±0.5°、2枚以上見えれば同じ精度）。
- ユーザー決定 D1〜D10（decisions.md）。特に D2：設計書7.5③・7.6・8.6は未確認のため pose_error 等を推測で作らない。D3：新規コードで記号 B を使わない。
- 判定：手順書に定義のない解釈は候補ごとに計算上の比較を出し、正式な合否は空欄。暫定の判定方法（decisions.md 2026-12-16）は provisional_adopted で印を付け、他の候補も出し続ける。
- 既存機能の重複実装をしない。既存校正データ（camera_params.npz）を変更しない。出力は新規ファイルのみ。

## 重点的に見てほしい点
1. 数式：average_T（SVD射影と反射の補正）、fit_rigid／kabsch（平面点群の法線反転の補正、全階数の鏡映の拒否）、wrap（[−π, π)）、pose2d_from_T（投影したx軸の向き）、yawの円平均と±180°跨ぎ、標準偏差の ddof=1、3次元角度偏差。
2. C1の100mm遠ざけ：solvePnP（反復法）でのチェスボード姿勢、コーナー順序が前後で反転した場合の影響（3次元移動量はボード原点に依存する）。
3. C2の系列読み込み：除外と停止の区別（計測ゲート不許可・未検出・推定不可・姿勢版不一致は除外、校正・配置・補正方式・昇降状態・解像度・取得条件の混在は停止）が妥当か。基準セットに対する相対値（core.relative）とカメラ座標の扱い。
4. 判定：CRITERIA の数値が手順書どおりか、provisional_adopted の付け先が decisions.md の暫定案と一致するか、formal_result が常に null か。
5. 出力：write_new_files の「全部書くか何も残さない」、JSONの NaN 拒否、絶対パスを記録しないこと。
6. 切り出しによる既存動作の変化：load_legacy_intrinsics の例外の順序（カメラ行列の検査が解像度・RMSの検査より先になった）。

## 試験の証拠
- 213/213 OK（af902ef と同一内容、ArUco 79、frames 15、step_evaluation 22、既存vision 97）。暫定方法の印付け後は step_evaluation 24/24 OK。詳細は test_results.md 2026-12-16 の2節。
- 実画像・実物での確認はなし。既存 camera_params.npz の C1 計算（読み取りのみ）：全体RMS 0.596 px、画像平均 0.450 px、fx・fy差 0.077%。

## 報告の形
重大度（重大・重要・軽微）、ファイルと行、理由、修正方法、追加すべき試験。確認しなかった範囲を明記する。
