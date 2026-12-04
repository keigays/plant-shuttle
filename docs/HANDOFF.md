# 開発再開ガイド（2026-12-05）
GitHub正本。AGENTS.md→本書→README.md→関連仕様・台帳。main基準439b8a1cdff566851bf01fe5fe2f7797df292f5c（PR30反映）、feature/marker-xyz-validation。実際のHEAD/PRを照合。
## 最新状況
段階別456件成功（一括回帰ではない）。PR27〜30反映済み。印刷写真27試行、通常1280/conf0.25暫定検証、重複前9→後7、正解15、TP5維持 FP4→2 FN10、precision55.6→71.4%、recall33.3%、中心平均1.545px。単一印刷写真のみ、400mm仮値、造花精度未評価。再学習保留。学習661枚、pistil学習1059、短辺20未満24。PR20別案保全。指定Windows Anaconda plant-shuttle Python3.14.10。既存best.pt/NPZ保全、機器同一性未確認。
## 次の作業
ArUco最優先。新規XYZ保存再生6合成試験を指定環境で実行。実物ボード辞書/ID/黒枠寸法/配置/原点/カメラ同一性/閾値を人に確認、カメラ起動は別承認。既存A/B撮影→独立測定点→保存XYZ評価。詳細vision_evaluation_plan.md、vision_marker_comparison.md。XYZ実測、外部校正、真正鮮度、日跨ぎID、統括未完。T09 M1/M2、N1、現場停止、監視、帰還未解決。実機安全ゲート維持。2027年2月上旬完成・下旬発表、造花模擬受粉、AGV内部別担当。
## 承認
PR30マージ済み。ArUco既存確認・修正・試験、XYZ手順、文書・自己レビュー・commit/push/新PR承認済み。カメラ実機起動は設定現物確認後別判断。新PRマージ、再学習、校正変更、アーム/AGV、既存ファイル削除移動禁止。過去証拠はtest_results.md/decisions.mdに保全。

## 2026-12-05 E4/E5 実測準備（Q04/Q06、P08/P09）
PR30 main反映439b8a1。印刷写真実験一区切り、造花評価まで再学習保留。ArUco最優先。既存evaluate_markers/marker_evaluation/markersを静的確認。既存ライブCLIは未変更。新規xyz_evaluation/evaluate_xyzはA/B manifestと原PNGのSHA、校正SHA、同一カメラ/epoch/環境/解像度/台/限界、別画像/順序、保存角点からの再推定・保存姿勢一致を確認。手指定対応点を歪み補正し台座標の最近接光線中点を算出、独立測定値と軸別/3D誤差・平均/RMSE/最大・拒否数を比較。運用停止証拠を捏造しないため診断専用計算、既存triangulationと同じ数式だが別実装（同一性試験は今後）。閾値は全て明示、物理合格なし。6合成試験未実行、manifest実ファイル再生・GUI・実測未実施。カメラ起動は別承認。実物辞書、ID、黒枠寸法、配置、原点、カメラ同一性、試験閾値、測定点の座標が未確定。再学習・校正変更・アーム/AGV・新PRマージ禁止。
