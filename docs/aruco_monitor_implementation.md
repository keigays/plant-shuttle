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


## 2026-12-16 俯瞰・ライブ回帰結果と映像オーバーレイ
ユーザー提供ログ HEAD 8d23dc2b2d72b4eb8e4e8cd749ea0402324701d2、指定Anaconda環境、test_aruco_monitor_view.py 5/5 OK 0.006秒、test_aruco_monitor_live.py 9/9 OK 0.038秒。異なる試験累計25件、段階別。追加 vision/aruco_monitor_overlay.py：同一フレームの有効姿勢と校正で3D軸、原点間距離、方向・yawの方向線を元画像へ投影。赤X・緑Y・青Z・黄距離・橙方向・紫yaw。軸長50mmは描画用仮値、マーカー実寸ではない。背面点・異常投影・未校正を拒否、原画像保全。ライブで左クリック対象、右クリック基準（検出マーカーのポリゴンでセット選択、重複/曖昧拒否）、C対象解除、X/D/Gで映像上の軸/距離/角度線を切替。選択IDを保持し当該フレームで計測できなければ値なし。任意画素の3D推定ではなくセット原点間計測。俯瞰・数値表は全セット表示のまま。追加7試験 test_aruco_monitor_overlay.py 未実行、変更したライブの9試験回帰も必要。GUIのクリック座標/DPI、描画の視認性、実際の校正条件、統合CLIは未確認。角度は方向線と数値（弧は未実装）。実機起動、既存校正変更、再学習、マージなし。独立レビュー未実施。


## 2026-12-16 オーバーレイ試験結果・統合デモ
ユーザー提供ログ HEAD d41e11ebbff9937c682d07e3a58b399ae3e7ce80、指定Anaconda環境、test_aruco_monitor_overlay.py 7/7 OK 0.351秒、test_aruco_monitor_live.py 9/9 OK 0.049秒。異なる試験累計32件（段階別、回帰重複除外）。追加 vision/aruco_monitor_demo.py は合成投影した実際の辞書マーカー画像から認識・姿勢推定・相対計測・描画・俯瞰・保存を通すオフライン専用デモ。仮想40mmマーカー、仮想校正と配置のみ、本番サイズ・校正値ではない。期待相対XYZは (230,-40,150) mm。追加 tests/test_aruco_monitor_demo.py 3件未実行、合成検出・相対計算・消失処理。合成許容差20mmはスモークテスト専用。指定環境で試験後、python -m vision.aruco_monitor_demo --font C:/Windows/Fonts/meiryo.ttc --output my_test_images/aruco_demo_01（フォント存在確認、新規出力先）で画像・JSON・CSVを生成。カメラなし。GUIクリック/DPI・実機精度・独立レビュー未確認。実機起動、既存校正変更、再学習、マージなし。


## 2026-12-16 合成デモ統合試験の修正・再試験
ユーザー提供ログ：HEAD a145600a9a7d1851a1d68b6fafc8a1049db31493 では test_aruco_monitor_demo.py 3件すべてTypeError、0.040秒。原因はデモの歪み係数にNumPy float64を渡したこと。08159433a1b1986f6c7944bdfad0a646e72315cd でPython floatへ変換、既存型チェック・校正・試験条件不変。同HEADで指定Anaconda plant-shuttle、python -m unittest discover -s tests -p test_aruco_monitor_demo.py -v、3/3 OK、0.342秒。異なる試験累計35件（段階別、一括回帰ではない）。合成マーカー検出、相対XYZスモークテスト、消失処理確認。物理精度・日本語PNG・GUI操作・独立レビューは未確認。次はカメラなしデモのPNG/JSON/CSV生成と確認。実機起動・既存校正変更・再学習・マージなし。


## 2026-12-16 合成デモ出力確認・画面改修
ユーザー提供 preview と report(5).json：1280×720、7/7枚、検出3.6507ms、処理6.5561ms（描画を含まない）。期待XYZ (230,-40,150) mm、推定 (230.36618,-41.76607,152.84926) mm、位置誤差約3.37mm。RMS AGV 0.67883px、パレット0.83528px。合成1枚のみ、実機精度ではない。日本語PNG出力確認、文字重なりと余白を確認。新規共通dashboardをデモ/ライブに接続し、ID引出しラベル・T詳細切替、右側数値欄、登録マーカー四隅の基準XY投影と自動mmグリッド、日本語セット名、軸長既定80mm（--axis-mm、描画用）、映像上の数値ラベル抑制。クリック座標変換は実際のプレビュー寸法を使用。実車外形は未登録のため描かない。新規dashboard試験6件未実行、既存35件も一括回帰対象。次は python -m unittest discover -s tests -p 'test_aruco_monitor*.py' -v と新規出力先 aruco_demo_02 でデモ再生成。GUI実操作、描画の目視再確認、独立レビュー、実機精度は未確認。実機起動・既存校正変更・再学習・マージなし。


## 2026-12-16 一括回帰41件・画面最終調整（初期）
ユーザー提供ログ：HEAD be8d13fe824d7337dd400ccf10bb37b9d3a5b489、指定Anaconda環境、python -m unittest discover -s tests -p "test_aruco_monitor*.py" -v、41/41 OK、0.453秒。改修後preview・report(6).jsonで7枚認識、XYZ (230.36618,-41.76607,152.84926) mm、前回と一致。検出3.6202ms、認識推定6.4369ms、描画除外。下部目盛りと凡例重複、軸文字欠落、右下余白を確認。今回の変更：俯瞰を右下、認識状況を左下、目盛り専用領域とXY軸名、映像の軸文字復活、ライブCLI --synthetic で仮想画像を繰り返し表示（VideoCaptureを作らない、仮想校正のみ）。既存の計算・実機校正不変。新HEADで41件一括回帰と新しいPNG、合成GUI操作は未確認。GUI試験は python -m vision.aruco_monitor_live --synthetic --font C:/Windows/Fonts/meiryo.ttc。マウス左右、B/C/T/X/D/G、S、Q/Esc を確認する。合成固定画像なので動的追跡・実機性能は検証しない。独立レビュー未実施、実機起動・再学習・校正変更・マージなし。


## 2026-12-16 GUI操作試験・選択修正の確認
ユーザー提供ログ：HEAD b240817725550555cb38af0121edb2dfbdac12ee、指定Anaconda環境、python -m unittest discover -s tests -p "test_aruco_monitor*.py" -v、41/41 OK、0.353秒。合成GUI操作は起動/B/X/D/G/T/S/Qの8項目成功、左/右クリック/Cは未確認または失敗。選択ラベルのクリック対応、明示的解除と初期自動選択の分離、基準/対象色分けを56f5f034974ed8c2e532973c5ecc5dca19c8b781までに実装。ユーザー再GUI試験で左/右クリック/Cの3項目成功。GUI累計11/11（変更前後の累計、再試験時のHEADログ未提示）。新規 test_aruco_monitor_selection.py 4件、ラベルの縮小座標、マーカー本体、曖昧なラベル、パネル外選択拒否。未実行。最新コードで45件一括回帰が必要。独立レビュー・実機精度未確認。実機起動・校正変更・再学習・マージなし。


## 2026-12-16 独立レビュー指摘No.1〜14への対応（Claude Code実装）
ユーザー一括承認：指摘の妥当性確認と修正、回転・座標・異常系試験、校正条件の記録・照合、JSON/CSV拡充、保存保護、補正比較、AGV昇降状態の配置管理、GUI改善、実機検証手順書、無接続試験、commit/push/PR37更新。USBカメラ起動・実際の4K校正・AGV/アーム操作・再学習・マージは対象外。注意：レビュー担当のClaude Codeが今回は実装も担当したため、本変更に独立レビューはない（自己レビューのみ）。基準HEAD c6416ec。
- No.1 回転方向：式は正しいことを確認。姿勢・画像・4K合成で yaw ±30/90/±150/179度、方向角4象限と±180度、鏡映配置拒否、残差・曖昧解拒否の試験を追加（tests/test_aruco_monitor_rotation.py 7件）。
- No.2/7/8 校正条件：新 vision/aruco_monitor_record.py。条件記録JSON（形式 plant-shuttle.aruco-calibration-conditions v1）はNPZのSHA256・カメラ名・校正名・解像度・取得方式・FOURCC・焦点要求値/読取値・AF読取値を持ち、読込時にNPZと照合。ライブ実寸計測は --conditions-record 必須（旧 --calibration-focus/--calibration-af-raw は廃止）。毎フレーム metric_gate で照合し、不一致理由を画面とJSONに出す。保存動画は「撮影条件未確認」、保存画像も同様に記録。カメラ識別は declared_unverified と記録。
- 4K校正：新 vision/aruco_calibration_record.py。ライブ表示のS保存フォルダだけを入力に、条件が全画像で一致する場合のみ calibrateCamera を行い、既存形式のNPZと条件記録を新規ファイルに出力（上書きしない）。既存 camera_params.npz・calibration/ のスクリプトは不変。
- No.3 記録：JSONに record（撮影時刻UTC、検出設定、校正要約、閾値、配置ファイル名とSHA256、昇降状態、コミットと未コミット変更の有無、条件記録のSHA256）。CSVを29列に拡充（is_base、理由、枚数/登録枚数、RMS、昇降状態、補正方式、校正/配置ハッシュ、コミット）。PC固有パスは記録しない。
- No.4 保存：JSON/CSV/PNGをすべて作ってから一時フォルダへ書き、fsync後に改名。失敗時は一時フォルダを消し、既存フォルダは変えない。GUIは保存失敗を表示して継続。焦点の生値の非数はNoneに変換。
- No.5 補正：--refinement none/subpix/contour/apriltag（既定none、記録される）。保存画像ツール --compare-refinement で方式間の角のずれと姿勢を出力（精度ではない）。合成画像では明確な優劣なし。
- No.6 昇降状態：配置JSONのAGVは lift_states 必須、--lift-state agv_N=STATE で宣言。未宣言・未登録状態・余分な宣言・不正ID表記を拒否。
- No.9/10 GUI：選択を Selection に分離。推定不可のセットを基準にしない、基準と同じ対象を拒否、R で自動選択に戻る、基準/対象の「今フレーム未検出」「推定不可: 理由」を表示、操作メッセージ表示。
- No.11 ID重複：解析経路で姿勢・相対値を出さない試験を追加。No.12 FOURCC指定を手順書とヘルプに記載。No.13 相対計算で校正版名を保持し混在を拒否。No.14 未使用import削除。
- 試験追加：rotation 7件、records 15件、states 12件（計34件）。手順書 docs/aruco_real_device_test_procedure.md。
- 未確認：GUI実操作（新表示・Rキー・保存失敗表示）、実カメラでの値、先生の設計書との照合、実物の精度、許容差。

## 2026-12-16 C0共通関数とC1/C2の判定・集計（先生の手順書対応、無接続）
- vision/frames.py：設計書8.1〜8.5の形の共通関数（check_T、make_T、inv_T、apply、apply_dir、rot_z、turn_about、average_T、fit_rigid、fit_circle_xy、wrap、T_from_pose2d、pose2d_from_T、rotation_angle、to_rigid/from_rigid）。fit_rigid は vision/calibration.py から切り出した kabsch を再利用（fit_arm_board も同じ関数を使う）。pose_error は D2 により未実装。記号は D3（新規は a、s_B、cam、pallet、agv。既存の RigidTransform の記号は境界で変換）。
- vision/step_evaluation.py：c1（NPZの品質、保存画像2枚から100mm遠ざけ）、c2（保存の系列統計と2系列比較）。既存の read_legacy_npz（load_legacy_intrinsics から切り出し）、aruco_calibration_record の load_consistent・board_points・read_gray・find_chessboard、aruco_monitor_core の relative・measurements、frames の average_T・rotation_angle・wrap を再利用し、同じ計算を重複実装しない。
- 判定の形：judge() が手順書の数値と比べた「計算上の比較」だけを返す。解釈が手順書にない項目は候補の定義ごとに出し、interpretation を「未確定」「要確認」、formal_result を常に null とする。
- 出力：aruco_monitor_record.write_new_files（すべて新規で書くか、何も残さない）で JSON・判定CSV・系列CSV・付録2形式の下書きMD。ローカルの絶対パスは書かない（フォルダ名・ファイル名・SHA256のみ）。
- 試験：tests/test_frames.py 15件、tests/test_step_evaluation.py 22件（合成チェスボード、合成のsnapshot report、除外理由、来歴・取得条件の混在、yawの±180°跨ぎ、回転の符号、NaN時に何も書かない、既存出力を上書きしない、CLI）。
- 未確認：実画像での値、判定値の定義（人が決める）、camera_<ステーション>.npz の名前付け、設計書7.5③・7.6・8.6。
