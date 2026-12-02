# V-B 校正候補処理
2026-12-03。基準main 8a9ca74c8b29c3d841f37b9b55ca0916b6c14f99。PR #19マージ済み。既存コード不変。
## 人向け
保存済みカメラ校正データを読み、対応する既知点から座標変換を計算し、設置環境ごとに候補を保存する。別の検証点で誤差を計算する。実機を動かさない。
## AI向け
calibration.py: legacy NPZのcamera_matrix/dist_coeffs/image_width/height/rmsをallow_pickle=Falseで読込、5係数のみ。識別は呼出側宣言で実機同一性を証明しない。K形状/有限/焦点/解像度/歪み/RMS検査、読込元SHA256。fit_rigidはNumPy Kabsch/SVD、非共線・重複・全ランク鏡映・最大残差を拒否。平面の鏡映曖昧性は独立点で検査。verify_independentは重複点拒否・異なる高さ・最大誤差。実測独立性や作業領域全体の品質は人/統括の確認が必要。T_B_C合成は既存変換再利用。工具補正なし。
calibration_store.py: 候補専用JSON、schema/kind/digest/機器・環境・校正・工具・ボード版の一致、原子的置換。同一ファイルに数値をまとめる内部選択。digestは破損検出で認証ではない。候補のみ、active/運動許可APIなし。検証結果の永続化、承認済み有効版・失効監視、実機識別、設定全体、CLI、ArUco solvePnP/部分可視、画像からの内部校正、歪み補正は後続。C01/C03/C04/C05/C06/C07の部分範囲。C02/V05/V16未完。実機閾値は未確定、試験値のみ。
15 testメソッド予定、未実測。指定Windows Anaconda plant-shuttle Python 3.14.10で新規試験。既存コード不変。Claude Code未使用。実機・新PRマージなし。
