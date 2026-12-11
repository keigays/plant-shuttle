# 動画内部校正ツール（候補版）
2026-12-10：ユーザー承認済み。既存 camera.CameraSource / opencv_backend と calibration.load_legacy_intrinsics を利用。候補NPZを有効化しない。

## 起動
指定 Anaconda plant-shuttle 環境でリポジトリのルートから実行。USBカメラ単体起動はユーザー承認済み。アーム/AGVは接続・操作しない。

```powershell
conda activate plant-shuttle
$py = Join-Path $env:CONDA_PREFIX 'python.exe'
& $py -c "import sys; print(sys.executable)"
& $py -m unittest discover -s tests -p test_video_calibration.py -v
& $py -m vision.video_calibration --video calib.mp4 --camera-id pollination --out my_test_images/calib_01
& $py -m vision.video_calibration --camera 0 --approve-camera --camera-id pollination --out my_test_images/calib_02
```
動画は本番と同じカメラ・モード・固定ピントで撮影。ゆっくり移動し、位置・距離・傾きを変える。ライブでは Q で終了・計算、Esc で取消。自動選別40枚で終了。ライブは動画ファイルを保存せず直接選別。動画入力は5フレームごとに検査。閾値は暫定的な選別ヒューリスティックで、画面9領域はボード中心の分布。角度・距離は角点四辺形で間接評価、独立した達成判定なし。鮮明度70、最小面積1.5%、類似距離0.035は調整・実測が必要。最低15枚・4領域。RMSは物理XYZ精度を保証しない。外れ値の自動除去は未実装。AF設定の戻り値は実際の固定ピントを保証しない。動画入力の撮影設定は自己申告。出力先は新規ディレクトリのみ。候補NPZ、採用原画像、比較画像、JSON/Markdownを出力。--baseline で同解像度の既存NPZを読み取り比較可能。
## 試験と引き継ぎ
指定環境では未実行。5件の無接続試験を追加。ZIP初版から入力検査と比較元NPZの事前検査を追加。実機・既存校正変更・アーム/AGV操作・再学習・main変更なし。実測後、画像選別の閾値、撮影条件、物理XYZ精度を確認する。独立レビュー未実施。新PRマージは別承認。


## 2026-12-11 PR34 実測と品質改善
ユーザー提供ログ：HEAD 12f12cd288139d34284cf624d7f2a3108d54eae2、Windows Anaconda plant-shuttle、対象5/5成功0.327秒。camera0 AF無効化失敗、camera1 AF/focus readback 2/515、物理固定未確認。1280×720、9×6、28mm、calib_01 40枚、8/9領域、2935フレーム、RMS0.6932016420、画角63.35258/38.28859、K fx1036.58546 fy1033.36739 cx610.14533 cy294.91367。個別RMS配列broadcast不具合、全体RMSはOpenCV直接値。修正版HEAD bf5dbb712630ed39c6d7c262e4e2a18cbc9679e4、10/10成功0.516秒。calib_02 同40枚RMS0.6932016420、calib_03 除外後0.6508210322（詳細未取得）。calib_04 ライブ1980フレーム、40枚、全9領域、2傾き/3面積分類、RMS0.9223694999、AF2/focus515固定未確認、MJPG AVI保存。calib_05 保存画像38枚、645/1480除外、RMS0.6911181176。calib_06 AVI再選別37枚、645/1480/595除外、初期0.9299116821→0.6693862745。両方9領域維持。K (fx,fy,cx,cy) 04=(1027.026,1030.461,563.677,294.926),05=(1026.858,1025.754,553.224,293.136),06=(1022.620,1022.091,574.055,306.535)。全体RMSと個別RMS整合、候補のみ、XYZ物理精度未評価。元動画/画像/JSONは公開しない。ユーザー承認：記録、品質選別、入替、ピント改善、未使用評価、安定性、試験・設計・commit/push PR34。
追加 vision/video_calibration_quality.py：動画全体から最大240学習候補/80評価候補、100フレーム時間ブロックで5番目を評価専用、境界15フレーム除外、近似姿勢重複排除、条件別鮮明度・多様性選別、同条件候補に最大8回入替、学習RMS改善のみで採否、評価画像は調整に使わない。評価は交点半数で姿勢推定、残り半数の誤差、5枚未満/失敗ありは不足。単一動画内評価で独立撮影・物理真値ではない。学習内時間ブロック除外でK変動を診断、合否未確定。ライブはサンプリング時のAF/focus読値変化監視、manual変化時中断、external/fixedは記録のみ、物理固定証明ではない。追加6試験＋従来10件、指定環境未実行。自己静的確認のみ、独立レビューなし。既存校正/アーム/AGV/再学習/main変更なし。次は保存AVIで新CLI実測。

最新操作（旧手順は履歴）：
```powershell
& $py -m unittest discover -s tests -p "test_video_calibration*.py" -v
& $py -m vision.video_calibration_quality --video my_test_images/calib_04.avi --camera-id pollination --out my_test_images/calib_07
```
評価不足でも候補のみ。動画再撮影不要。ピント物理固定は別途確認。
