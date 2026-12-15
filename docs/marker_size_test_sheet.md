# ArUcoマーカー サイズ比較シート（2026-12-15）
Issue #35 の承認済み方針「マーカーサイズは比較実験の後に確定」に基づく。本番用マーカーPDFではない。

## 仕様
| 項目 | 値 |
|---|---|
| 辞書 | OpenCV DICT_4X4_50 |
| ID / 黒枠一辺 | 45=20mm、46=30mm、47=40mm、48=50mm、49=60mm |
| 白余白 | 四辺10mm（切り取り線は余白の外周） |
| 用紙 | A4縦、印刷倍率100%（PDFにPrintScaling=Noneを指定） |
| 記載 | 切り取り線、ID、黒枠サイズ、上方向矢印は余白の外側。縦横100mmスケール、実測記入欄 |
| 生成 | cv2.aruco.generateImageMarker の6×6セルを実寸ベクトル矩形でPDF化。外部ライブラリ不要 |

ファイル：vision/marker_print.py（生成・検証の純粋処理）、vision/make_marker_size_sheet.py（CLI、既存ファイルは上書き拒否）、tests/test_marker_print.py（8試験）、markers/aruco_size_test_A4.pdf。
生成：`python -m vision.make_marker_size_sheet --output markers/aruco_size_test_A4.pdf`

## 無接続検証（カメラ・アーム・AGV・校正データ・モデル不使用）
- PDF内容の矩形からラスタ化し、ArUco検出でID 45〜49が各1個、6×6セルがOpenCV生成と完全一致、角0が左上（正立）、辺長、白余白に他の描画なしを確認。
- 90度回転でも検出でき、正立判定が回転を検出すること、改ざんしたPDFを拒否することを確認。
- 実施環境：Claudeクラウド作業環境 Python 3.13.18 / OpenCV 5.0.0（指定Windows Anaconda環境ではない）。tests/test_marker_print.py 8/8成功。
- 独立レンダラ（poppler pdftoppm）で300dpi・600dpiに描画し同じ検証に成功。600dpiの辺長は各サイズとも設計値との差0.06mm以内（検出角点の精度による）。
- 指定環境での試験は未実施。

## 未確認・人の作業
- 実際の印刷倍率、プリンタの黒の濃さ・にじみ、紙の反射。印刷後に縦横スケールと各黒枠を実測し記入する。
- カメラでの検出距離・角度・精度の比較は別承認（カメラ起動を伴う）。
- 文字は標準PDFフォント（英数字のみ）。日本語は使っていない。
