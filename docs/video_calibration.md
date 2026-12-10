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
