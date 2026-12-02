# V-E3 カメラ単体プレビュー準備
2026-12-03、基準69ebc67。PR24 main反映。ユーザー承認はツール作成のみ、実カメラ起動は禁止。アーム/AGV操作なし、モデル再学習なし。
## 機能
vision/evaluate_live.py は明示CLI。信頼済み既存best.pt SHA照合、pistil、明示CPU/cuda:N、GPU不在なら拒否、カメラ番号/バックエンド/解像度/期限/数値逆投影許容差を入力。既存校正NPZ構造検査と要求解像度照合。実機同一性は未確認として表示。CameraSourceを利用、Q/Esc/ウィンドウ閉鎖で終了、finallyでrelease/window cleanup。実行には別承認と明示フラグが必要（フラグは真正な安全許可ではない）。設定値は運用既定値なし。
vision/live_evaluation.py は元画像を変更せず緑枠・赤十字・暗色背景付き短いラベルと右側の数値パネルを生成。raw画素と歪み補正後のK付きpixelを区別（補正座標を歪みあり画像には重ねない）。検出番号は画像内番号。FPSは処理サイクルの近似値でセンサーFPSでない。期限後結果は表示しないが同期read/推論の硬期限・真の撮影時刻は保証しない。最初の処理周期と以降の計測区間は異なる。数値補正が失敗したフレームは例外で終了。画像保存・校正有効化・アーム座標出力・運動許可なし。
## 試験
tests/test_vision_live_evaluation.py 8件、合成画像/注入時計・偽source/model/UI。指定Windows Anaconda plant-shuttle Python3.14.10で未実測。GPU実推論、GUI実表示、デバイス接続/終了実測、取得遅延/画角/精度は別途許可後。旧プログラム不変。実機前の安全条件・独立レビュー維持。V-E1/E2は保存画像1枚の推論とNPZ構造成功のみ、精度合否は保留。
## 次
新規8件実測、結果記録・PRマージ承認、カメラ単体の実行承認。カメラの校正時機器・設定一致確認、アーム/AGVを操作しない環境でプレビュー。実機精度基準は人と決定。V-E4/5、校正有効化、混在ボード、新規花ID、全体統括は未完。

## 承認・実測済み事項の更新（2026-12-03）
8合成試験は指定環境で全成功、GPU認識済み。カメラ単体起動・診断はユーザー承認済み、学校での実測待ち。冒頭の起動禁止は今回のカメラ単体承認に限り更新。アーム/AGV操作は禁止。再開時にmain/PR25を照合し、試験済みコード同一性を確認。カメラ番号は現物で確認し旧実験の1を固定しない。同じ校正時カメラ/レンズ設定/1280x720で試す。CLI引数は --weights best.pt --intrinsics camera_params.npz --camera-index <現物確認値> --camera-id calibration-camera --backend dshow --width 1280 --height 720 --device cuda:0 --confidence 0.5 --timeout-s 30 --roundtrip-limit-px 0.1 --trusted-local-weights --camera-preview-authorized。30秒/0.1pxは初回診断用の提案で硬期限や安全・実機精度合否ではない。表示されるFPSは近似、GPU実推論・GUI・カメラ解放は未実測。Q/Escで終了、画面/ログを共有、同一機器の確認結果も記録。モデルは信頼済み自作のみ。新規開発は別承認。
