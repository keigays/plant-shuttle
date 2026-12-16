# Issue #35 ArUco共通検証ツール 第1段階
2026-12-16。ユーザー承認：調査、設計、実装、無接続試験作成、commit/push/PR。実機起動、校正変更、再学習、AGV・アーム操作、マージは対象外。
## 設計
先生の2026-12-16座標系設計書3章、6.2、8.2とIssue #35の最新方針を採用。DICT_4X4_250、パレット0〜199（4枚）、固定A/B/C 200〜211（4枚）、212〜219予約、AGV220〜249（3枚）。長さmm、内部角rad、表示度。パレット左手前原点、AGV床面旋回中心。実寸は未確定。
既存markers.pyは台・アーム役割限定、z=0かつ正の角順、他ID混入を拒否する。既存受粉経路を変更せず、aruco_monitor_core.pyで検出を1回行いIDで振分け、重複セットを拒否。水平平面の高さを明示した配置を旧推定器へ変換し、物体・画像双方の角順を同じように反転、推定後に原点高さを戻す。傾斜・非平面ボードは未対応。AGV昇降状態ごとの実測配置が必要。最低2枚、誤差・曖昧性閾値は明示入力のみ。フレーム内だけで相対計算、別フレームの混用は禁止。相対XY距離は基準面上、方向は+Xから+Y、yawは対象+Xの基準XYへの投影角。物理安全の根拠にしない。
## 使い方（保存画像のみ）
指定Anaconda環境で実行。例：python -m vision.aruco_monitor image.png --report monitor.json
日本語PNG：上記に --preview monitor.png --font <日本語対応フォントの実在パス> を追加。既存出力は上書きしない。
距離推定は --geometry <JSON> --calibration <既存NPZ> --camera-id <ID> --calibration-id <ID> --max-rms <試験値> --max-corner-error <試験値> --min-solution-gap <試験値> --base agv_1 が必要。JSONはセット名からID文字列、印刷方向順（左上、右上、右下、左下）の4つのXYZ mmへの対応。全セットの実測配置は未確定なので本番用設定は提供しない。NPZは既存読み取り専用ローダー、解像度一致必須。フォーカス・カメラ同一性は操作者確認が必要。
## テスト
python -m unittest discover -s tests -p test_aruco_monitor.py -v
6試験作成（割当境界、重複、画素寸法、距離、回転した基準、合成マーカー検出）。指定Windows環境で未実行、成功件数なし。既存テスト回帰も未実行。姿勢アダプタの合成投影試験、日本語フォント描画、実際の4K画像を追加検証する必要あり。
## 残り
ライブ映像・動画再生、4Kカメラ設定とフォーカスUI、任意点選択、色付き距離/角度線・軸・俯瞰図、CSV、全セットの未検出表示、品質診断強化、複数視点三角測量は未実装。既存PR31〜34は未マージのため取り込まない。今回の変更は保存画像の初期版のみ。独立レビュー未実施。実機操作・マージ不可。


## 2026-12-16 第1段階の試験結果・姿勢追加試験
ユーザー提供ログ：HEAD d817f57c2ea43ad15654e065ce4c3ae5a1188931、Windows Anaconda plant-shuttle の python.exe、python -m unittest discover -s tests -p test_aruco_monitor.py -v、6/6 OK、0.361秒。合成検出・基本計算のみ、実機精度や姿勢アダプタの合格ではない。未追跡ローカルファイルは保全。PR37はopen/draft、マージなし。追加 tests/test_aruco_monitor_pose.py（5件、コミット82eed6c30773ecf1768c29d569e044b2ca334242）：床面原点への高さ補正、パレット2枚観測と相対座標、1枚拒否、配置欠落拒否、非平面拒否。指定環境未実行。次は python -m unittest discover -s tests -p test_aruco_monitor_pose.py -v を1回。既存6件はコード不変のため再試験不要。ライブ機能・日本語画面・色付き距離線・俯瞰図は引き続き未実装、独立レビュー未実施。実機起動・校正変更・マージは禁止。


## 2026-12-16 姿勢試験結果・ライブ取得初期実装
ユーザー提供ログ：HEAD a0a7707268322d0a01d5acd5407f0ef87d2495bf、Windows Anaconda plant-shuttle、python -m unittest discover -s tests -p test_aruco_monitor_pose.py -v、5/5 OK、0.286秒。先行6件と合計11件（段階別、回帰一括ではない）。物理精度未評価。
新規 vision/aruco_monitor_live.py：既存analyze/render再利用、保存動画または別途許可されたUSBカメラ、4K初期要求、DShow/MSMF選択、FOURCC任意、実画像解像度・ドライバ報告FPS・ループFPS・検出時間・AF/焦点生値を記録。元画像で検出、画面のみ縮小。Sで新規フォルダへ元PNG/描画PNG/JSON、Q/Esc終了。AF/手動は要求と読取値を区別（ドライバ動作未確認）。現段階のライブは未校正の画素診断のみ。M/[ ]には起動時の明示焦点値が必要。動画の再生速度は実時間に同期しない。カメラreadのブロック上限は保証しない。実機を起動せず、既存校正・制御経路不変。
新規 tests/test_aruco_monitor_live.py 9件（模擬バックエンド、保存一時フォルダのみ）：承認ガード、4K要求と実解像度の差、open/read失敗時解放、動画EOF、フォーカス成功/失敗、FOURCC、保存上書き拒否。指定環境未実行。次は python -m unittest discover -s tests -p test_aruco_monitor_live.py -v。GUI描画、実カメラAF値、4K能力は未確認。ライブ校正値・配置入力、距離線/俯瞰図、選択UI、CSVは残り。独立レビュー未実施、PR37マージなし。


## 2026-12-16 ライブ試験結果・俯瞰表示初期版
ユーザー提供ログ HEAD 3900e3c95d8bec85c1a9adfd64204c62ddc25b9c、指定Anaconda環境、test_aruco_monitor_live.py 9/9 OK、0.115秒。段階別累計20件、実機未検証。追加 vision/aruco_monitor_view.py、ライブCLIに校正/配置/明示閾値入力、基準切替B、同一フレームの基準XY俯瞰図、S保存時のCSVを接続。ライブ実寸計測は実解像度一致と手動焦点要求成功、宣言された校正時のAF/焦点読取値一致が条件。これは物理的焦点固定・機器同一性を証明しない。固定値未登録時は画素診断のみ。距離線は俯瞰上のセット原点間、回転方向は対象+Xの投影。表示は診断専用。任意2点選択、映像上の3D軸/距離/角度描画、全表示切替、非平面対応は未実装。追加5試験 test_aruco_monitor_view.py（基準切替・座標・欠落・CSV・未校正）未実行。ライブCLI変更に伴い既存9試験も回帰対象。描画・統合CLI・フォーカス条件の試験は追加必要。実機・再学習・既存校正変更・マージなし。独立レビュー未実施。
