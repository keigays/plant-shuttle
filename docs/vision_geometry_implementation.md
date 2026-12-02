# T10-V-A 座標計算基盤（実装PR）
2026-12-03。基準main 1bc90c75b6a16d1d63528b5967617036109d5e34。PR #18マージ済み。新規純粋Pythonコードのみ。実機、既存アームコード、AGV内部、設定値変更なし。
## 人向け説明
仮想の花を2方向から見たときの位置と、移動前後の植物台の姿勢を入力すると、台を基準に花のXYZを求める。最後の台姿勢とカメラ・アームの位置関係からアーム座標候補へ変換できる。視点が同じ、視差不足、観測の組違い、矛盾した光線などは結果を拒否する。実際の画像から花やマーカーを検出する処理はまだない。計算候補は動作許可ではない。
## AI向け詳細
- vision/models.py: immutable metadata, Detection2D, RigidTransform, PlatformPose, ViewObservation, CameraIntrinsics, NormalizedMatch, GeometryLimits, PairContext, FlowerEstimate。将来のVisionContext/TargetBatch/CameraSource/画像データ型/ID照合は未実装。厳密型・有限値・識別・方向・単位・姿勢の形状を検査。
- vision/transforms.py: T_to_from convention, apply/inverse/compose, T_B_C=T_B_M inverse(T_C_M), latest T_C_Pで数値候補変換。工具補正は行わない。変換チェーンの校正版一致を要求。
- vision/triangulation.py: 設計案DLT/SVDから純粋Pythonの2光線最近接点の中点に変更（内部実装選択）。各視点の逆姿勢から台座標における光線の原点と方向を求め、最小二乗の2変数を解析的に解く。交点がない場合も光線間隔・再投影残差を評価し、基線/視差/深度/誤差条件を外部から明示入力。数値安定性のためほぼ平行を拒否。外部依存追加なし。合成の正解点で検証する。誤差は正規化光線からの非歪み相当pixelであり、原画像の歪みを含むpixelではない。
- NormalizedMatchは対応確定済み・歪み補正済みの入力契約。今は仮想入力専用。実際の画素からの歪み補正と光線の由来証明、検出の意味クラス、複数花の一対一照合、期限の実時間保証、真の台移動/停止証拠、誤差上限（姿勢/画素不確かさの伝播）、校正有効性は後工程。PairContextは合成の連続性宣言であり、認証された安全証拠ではない。受粉用の実運用ターゲット生成APIを公開しない。
- 全閾値は呼出側必須。テスト数値は物理設定に使わない。回転の直交性1e-9と分母1e-14は数値計算上の判定で物理精度基準ではない。
## 試験対応（未実測）
tests/test_vision_geometry.py の21 testメソッド。V06、V07（歪み補正済み合成）、V08（基線/視差/負深度/残差）、V10（合成の識別/世代/停止宣言/時系列）、V11（純粋変換）、C07（数値変換の一部）、V02/03/04/13/15の型境界のみ。V01のimport/生成はコード静的確認と新規試験のimport範囲。V05、V09、V12、V14、V16、校正有効化、実機、統合、検出器、画像入力は未完。V08の誤対応をすべて検出できるとは主張しない。V10の実証拠の連続性・取得期限は未完。実機で使える精度は未確認。
指定環境で実施：PowerShellで仮想環境のpython.exeを明示取得し、sys.executableと3.14.10を確認してから、リポジトリルートで -m unittest discover -s tests -p test_vision_geometry.py -v を1回。対象HEAD、環境、件数、ExitCodeを共有。既存コード不変のため333件は前回の実測として保持し、今回は影響対象の新規スイートを先行。最終統合時の回帰を省略しない。ChatGPTは指定環境で実行不可、成功未判定。独立レビュー未実施。重要な安全境界の独立確認は実機適用前に必要。
