# 花認識改善（2026-12-05）
最優先の未解決課題。既存モデルと校正は変更しない。認識診断は運用コードと分離。full/tiles/two-stage、640/960/1280、conf0.5/0.25/0.1。タイル640/重複160px、切出し余白15%は比較用内部選択。全座標を元画像へ戻す。同クラス重なり候補を報告し自動削除しない。2段階はfrontからのpistil再検出のみ、初回pistilを混ぜない。候補数は精度でない。正解ラベル付きの同一画像でTP/FP/FN/中心誤差/重複を人が評価。時間は初回ウォームアップ含む概算。
ライブは1/2/3サイズ、S原画像、Q/Esc終了。新規ライブ起動は未承認。保存画像比較は vision.evaluate_recognition の compare、距離は実測値を入力。dataset監査は vision.audit_dataset --root <data.yamlの親>、読み取りのみ、ディレクトリ形式YOLO検出ラベル限定。完全一致ハッシュのみ重複、近似重複未評価。画像サイズ・枠寸法・640換算短辺・クラス件数・欠損/不正ラベル集計。ローカルデータ実体未確認。YAML特殊形式は拒否。
新規6+2合成試験未実行。指定環境で test_recognition_diagnostics.py と test_dataset_audit.py を各1回。実モデル/GUI/実データは未検証。既存プログラム不変、動作許可なし。

## PR27 初版実測と修正（2026-12-05）
対象59a2b3d8db15322edb86df2c0b65eac664e4986b、指定環境Python3.14.10。認識診断6/6成功0.100秒ExitCode0。データ監査初回2件ModuleNotFoundError yaml（0.028秒ExitCode1）、pip show PyYAML未検出、pip check問題報告なし。ユーザーによる依存追加後2/2成功0.165秒ExitCode0（PyYAML版未報告）。旧段階合計438件、同一一括試験ではない。実データ監査は絶対path拒否で失敗。設定はtrain/images、valid/images、test/images、3クラス、ローカル絶対pathは記録しない。修正：明示rootを正としYAML pathは無視、相対splitだけroot内へ解決、先頭../の既知形式のみroot内別名として扱う。外部split拒否、原設定不変。データ監査4件（既存2＋追加2）再実測待ち、認識6件コード不変のため反復不要。実データ集計未取得。PR27未マージ、実機・再学習・校正変更禁止。
