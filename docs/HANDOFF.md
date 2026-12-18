# 開発再開ガイド（2026-12-05）
GitHub正本。AGENTS.md→本書→README.md→関連仕様・台帳。main基準3dd4d4396d959306a83a78b749a9e4a654103a79（PR29反映）、feature/pistil-annotation。実際のHEAD/PRを照合。
## 最新状況
（2026-12-16追記）feature/aruco-monitor・PR37（open、未マージ）：ArUco共通検証ツール、先生の段階的構築手順書（2026-12-16版）との対応整理、C0共通関数 vision/frames.py、C1/C2判定・集計 vision/step_evaluation.py。無接続213件OK（AI実行）。実測（C1/C2）未実施。詳細は末尾の2026-12-16の各節。
PR27/28/29反映済み。段階別456件成功（一括回帰ではない）。カメラ単体6/6、保存画像27試行。640/960/1280 conf0.25ライブpistil3/7/14、同一保存画像1/4/9。通常1280/conf0.25暫定検証設定承認。分割は重なり多く2段階は検出不足。400mm仮値、正解なし、精度未評価。実測詳細test_results.md。学習661枚、pistil学習1059、短辺20未満24、30未満83。PR20別案保全。指定Windows Anaconda plant-shuttle Python3.14.10。既存モデル/NPZ保全、機器同一性未確認。
## 次
新規7合成試験成功、同一保存画像の抑制9→7確認済み。次は注釈ツール7試験、GUI実測、独立した正解bbox/中心付け、保存report評価と実距離で評価。ArUco/XYZ/外部校正/真正鮮度/有効化/日跨ぎID/統括未完。T09 M1/M2、N1、現場停止、監視、帰還未解決。実機安全ゲート維持。2027年2月上旬完成・下旬発表、造花模擬受粉、AGV内部別担当。
## 承認
PR29マージ済み。注釈GUI・正解評価・試験・記録・commit/push/PR承認済み。重複対策・正解評価・試験・自己レビュー・記録・commit/push/PR承認済み。新PRマージ、再学習、校正変更、アーム/AGV、既存ファイル削除移動禁止。

## 2026-12-05 認識品質評価（P07/Q08）
PR28 main反映3656be9。通常1280/conf0.25暫定検証設定を定数化し保存reportの該当1試行のみを対象。新規vision/recognition_quality.pyとevaluate_quality.py、既存運用/診断CLI不変。雌しべのみ信頼度降順（同点入力順）、IoU>=0.5かつ中心距離<=小さい短辺の0.25倍を暫定重複候補として抑制、元index・抑制根拠保持、他クラス不変。連鎖結合なし。近接する別花の誤抑制/重複残存あり得るので運用使用禁止。正解は原画像SHA・解像度・全可視pistil注釈完了フラグ・各bboxと独立手入力中心。信頼度順で未対応正解最大IoU>=0.5に1対1対応、TP/FP/FN、precision/recall、中心平均/RMSE/最大px。未定義はnull。未注釈は精度未評価、空の完全注釈とは区別。IoU/中心閾値はAI選択の試験案、物理合格基準ではない。CLIは原画像/report/任意labelsを読み取り標準出力のみ。7合成試験未実測、実際の抑制・正解評価未実測。独立レビュー未実施。新PRマージ、再学習、校正変更、アーム/AGV禁止。

## PR29 無接続試験・保存画像の重複抑制実測（2026-12-05）
ユーザー実測HEAD d333e95a1ebeb0d409e9affa0b7dd8124690826f、plant-shuttle、test_recognition_quality.py 7/7、0.001秒、ExitCode0。段階別449件（一括回帰ではない）。evaluate_quality実測、原画像SHA256 3d72ffe9b4ac79b9f619a35e301f7af334849448302db12d2540955c7534d991、1280x720、full1280/conf0.25、IoU0.5/中心比0.25/照合IoU0.5。pistil9→7、元index13を8に対し抑制（IoU0.6729686029048789、距離3.1798542036706445px）、16を11に対し抑制（IoU0.6576058709468656、距離2.6842297740105687px）。残存元index 0,1,2,3,4,5,6,7,8,9,10,11,12,14,15,17,18。他クラス維持。正解注釈なし、accuracy:not_evaluated、before/after:null。重複候補の真偽・検出率・誤検出・中心誤差・物理精度未評価。PR29未マージ、マージ別承認。次は原画像に独立した全可視pistilのbbox/中心注釈を作成して比較、注釈支援GUIは追加承認。再学習・校正変更・アーム/AGV操作禁止。

## 2026-12-05 独立正解注釈（P07/Q08）
PR29 main反映3dd4d43。ユーザー承認：条件付きPR29マージ、マウス正解ラベル作成、重複前後評価、試験・自己レビュー・記録・commit/push/PR。vision/annotation.pyの純粋状態とvision/annotate_pistils.pyの保存画像GUIを分離。原画像だけ表示、予測は表示しない。1:1ピクセル表示、W/A/X/Dで上下左右パン（Sは保存）、ドラッグbbox、独立中心クリック、Uで未完了取消/直前削除、Cで全可視pistil完了の明示確認、Sで新規JSONのみ保存、Q/Esc終了。編集で確認失効。原画像SHA/解像度/完了フラグ/全pistil bbox・中心が既存evaluate_quality契約と一致。既存画像・ラベル上書き禁止、my_test_images配下、カメラ/モデル起動なし。全可視の範囲、中心判定の一貫性は人の責任、機械的に完全性を保証しない。正解なしの現時点では実精度未評価。7無接続試験作成、指定環境未実測。GUIマウス操作・DPI・パンは現物PCで検証必要、独立レビュー未実施。再学習・校正変更・アーム/AGV・新PRマージは禁止。

## PR30 試験・注釈保存実測（2026-12-05）
ユーザー提供HEAD 32be929eab94929a27b1ca7ad646283d5e4c9cf5、plant-shuttle Python3.14.10、test_pistil_annotation.py 7/7成功、0.006秒、ExitCode0。段階別累計456件（一括回帰ではない）。保存画像raw_11871.pngのGUI注釈保存成功ログ（pistil_truth_01.json）。注釈内容、全操作、DPI座標精度、正解評価結果は未確認。印刷写真での二次元認識・重複対策・画像座標誤差の比較に限定し、造花実物の認識性能・立体XYZ・受粉性能の合格根拠にはしない。次は既存evaluate_qualityで注釈付き比較。PR30未マージ、別承認必要。

## PR30 印刷写真・独立正解注釈による評価（2026-12-05）
ユーザー提供evaluate_qualityログ、原画像SHA256 3d72ffe9b4ac79b9f619a35e301f7af334849448302db12d2540955c7534d991、1280x720、full1280/conf0.25、抑制IoU0.5/中心比0.25、正解照合IoU0.5、accuracy:annotation_relative_only。正解数15。抑制前TP5 FP4 FN10、precision0.5555555555555556、recall0.3333333333333333、F1=0.4166666667。後TP5 FP2 FN10、precision0.7142857142857143、recall同値、F1=0.4545454545。両方中心平均1.5451599504305853px、RMSE1.6154359571787px、最大2.2900257272881097px。対応正解index 7,8,13,10,6、未対応0,1,2,3,4,5,9,11,12,14。元index13→8、16→11抑制、今回2件とも評価上FP。afterのprediction_indexは残存配列内indexで元indexとは異なる。正解注釈そのものは未取得・目視未確認、未対応理由未確定。単一印刷写真に限る結果、実物造花・物理中心mm・受粉性能・一般化未評価。400mmは仮値。画像・注釈は公開しない。印刷写真の比較は一区切りの候補、通常1280/conf0.25暫定設定と重複対策は診断用途に維持。実物で独立注釈付き評価が必要。PR30マージ未承認、ArUco/XYZ実測は別途許可・現物情報確認、安全ゲート維持。


## 2026-12-16 Issue #35 ArUco共通検証ツール着手
ユーザー一括承認（無接続の設計・実装・試験作成・commit/push/PR、実機起動・校正変更・再学習・マージ対象外）。先生の座標系設計書2026-12-16版、AGV3枚、DICT_4X4_250、4K優先、サイズ未確定。feature/aruco-monitor はmainから分離、PR31〜34未マージのため変更しない。第1段階は保存画像の複数セット識別・画素寸法・日本語PNG/JSON、実測配置/校正/明示閾値がある場合のみ相対計測候補。詳細 docs/aruco_monitor_implementation.md。新規6無接続試験作成、指定Anaconda環境未実行、成功件数なし。次は合成姿勢試験、ライブ・動画・色付き距離線・俯瞰図・CSV・UI、4K実測は別承認。現時点の診断ツールは運用許可・物理精度を保証しない。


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


## 2026-12-16 選択修正後の回帰ログ確定
ユーザー提供の git rev-parse HEAD と unittest ログを確認：56f5f034974ed8c2e532973c5ecc5dca19c8b781、plant-shuttle、41/41 OK、0.306秒。再GUI左/右/Cは成功（GUI11項目は2版の累計）。8d71ed6d7e05ff22a87445212971f6f8c0675bb5との差分は文書3本と選択試験4件のみ、既存実装不変。45件の一括試験は未実行。独立レビューと実機起動の許可は別途必要。


## 2026-12-16 独立レビュー指摘No.1〜14の対応（Claude Code実装・PR37更新）
ユーザー一括承認の範囲で実装（詳細 docs/aruco_monitor_implementation.md 末尾、手順 docs/aruco_real_device_test_procedure.md）。主な追加：校正条件記録と毎フレーム照合（ライブ実寸計測は --conditions-record 必須）、4K校正計算ツール vision/aruco_calibration_record.py（入力はS保存のみ、カメラ起動なし、新規出力のみ）、JSON/CSVの記録拡充、原子的保存、補正方式の選択と比較、AGV昇降状態ごとの配置、GUI選択の改善。既存 camera_params.npz・calibration/ スクリプトは不変。試験79/79 OK（AI実行、test_results.md）。実装者がレビュー担当と同じため独立レビューなし。次の人の作業：合成GUIの再操作確認（R、保存、表示）、手順書の段階A以降の許可判断、許容差の決定、先生の設計書との照合。USBカメラ起動・4K校正実施・AGV/アーム操作・再学習・マージは未承認。


## 2026-12-16 先生の段階的構築手順書との対応整理（文書のみ）
ユーザー指示で手順書（2026-12-16版、ローカルPDF）を基準資料とした。新規 docs/staged_construction_alignment.md（C0〜I3と既存実装の対応、ArUcoツールのC2利用可否、無接続試験と実測試験の区別、C0取り決めの決定・未決定・相違、M1優先計画）、docs/step_record_template.md（付録2形式、C0〜P4の試験項目入り）。aruco_real_device_test_procedure.md にC1・C2の合格基準を反映。主な相違：AGVマーカー2個（設計書）と3個（ツール）、設計書PDFに手順書が参照する7.5③・7.6・8.6がない、記号Bの衝突、AGV指令・通信・ファイル形式、昇降の有無、本番解像度。既存 camera_params.npz はRMS 0.596pxでC1基準0.5pxを満たさない。コード・校正データ不変、試験の実行なし、未コミット。次：D1〜D10の回答、C0の不足関数とC1/C2集計道具の実装承認、カメラ起動の許可。

## 2026-12-16 C0共通関数・C1/C2の判定と集計（無接続、ユーザー承認範囲）
対象ブランチ feature/aruco-monitor、基準 857dd1e。追加：vision/frames.py（設計書8章の形の共通関数、pose_errorはD2で保留）、vision/step_evaluation.py（c1：RMS・fx/fy差・100mm遠ざけ、c2：系列の平均・標準偏差・最小・最大・最大偏差、移動前後の差、回転角の差、隠れ比較）、JSON・CSV・付録2形式の下書き出力（新規のみ）。既存関数から kabsch・read_legacy_npz を切り出して再利用（動作不変）。解釈が未確定の判定は候補ごとの計算上の比較のみで、正式な合否は空欄（decisions.md 同日）。無接続213件OK（test_results.md）。既存校正データ・calibration/ スクリプト不変。実機・カメラ起動なし。独立レビューは実装者と同じため未実施。次の人の作業：ばらつき等の定義の決定、カメラ起動の許可判断（4K校正・C1・C2の実測）、最新版設計書の入手（D2）。PR37の説明文更新は gh が使えないため未実施（人がGitHub上で更新）。

## 2026-12-16 暫定判定方法の反映・4K取得確認手順・独立レビュー依頼の整理
af902ef が origin と一致することを確認。コミット c0b2dc10e9c9945099354ac729817cbb1c41712d（暫定判定の印付け・手順書）。独立レビュー（ChatGPT）の対象は 857dd1e→c0b2dc1 で確定、依頼書 docs/review_request_c0_c2.md。ユーザー決定の暫定判定方法（decisions.md 同日、先生の承認前）を step_evaluation の出力に印付け（provisional_adopted）、全候補の出力は維持。試験 24/24 OK（影響範囲）。手順書の段階A（4K取得確認）を A-1 取得、A-2 手動焦点、A-3 再起動確認に分け、画面の確認項目・中止条件・記録項目を記載。段階BにC1の100mm試験の撮影を追加。独立レビュー依頼は docs/review_request_c0_c2.md。commit/push はユーザー承認済み。段階A-1（DW50 Pro、3840×2160要求、DirectShow・MJPG、計測なし）のUSBカメラ起動はユーザー承認済み、人が実行し結果を記録する。A-2以降・実際の校正は未承認。アーム・AGV操作、既存校正データの上書き、再学習、PRマージは禁止。

## 2026-12-17 A-1の黒画面調査・ChArUco対応（無接続）
コミット 7768b14（言語方針 AGENTS.md・CLAUDE.md、ChArUco予定の文書）をプッシュ。A-1（DirectShow・MJPG・4K、DW50 Pro、--camera 1）は映像が真っ黒で不成立、S保存なし。原因はDW50 ProのDirectShow 4K（2026-12-11 probe でも真っ黒、MSMFは正常）と判断。画面下端の値が見えないのは表示倍率125%でウィンドウが画面より高くなるため（表示処理の誤りではない）。手順書を MSMF に変更。ChArUco対応（vision/aruco_calibration_record.py の Chessboard/Charuco、vision/step_evaluation.py の c1、vision/charuco_board_image.py、tests/test_charuco_calibration.py 15件）を実装、230/230 OK。印刷用画像を my_test_images に作成（コミットしない）。以上の実装と記録は未コミット（commit/push はユーザー承認待ち）。次：MSMFでのA-1再実施（要承認）、ボード印刷と実寸測定、表示の縮小（下端が見える）修正の承認判断。禁止：既存校正データ変更、AGV・アーム操作、PRマージ。


## 2026-12-17 表示の縮小修正・ズーム記録（無接続）
ユーザー承認に基づき、ライブ表示を画面の作業領域に収まるよう縮小（表示だけ、検出・保存は元のサイズ）、下端に2行（解像度・FPS・取得方式・映像形式／AF・焦点・ズーム、読めない値は「未確認」）を表示。ズームは読むだけで、校正の条件一致と計測時の照合に追加（読めない場合は未確認、固定とは扱わない）。tests/ 全体 597/597 OK。合成モードで125%表示の画面に収まることを実測。ChArUco対応と合わせてコミット（承認済み）。次：MSMFでのA-1再実施（承認済み、人が実行）、結果の report.json をAIが確認・記録。A-2以降・既存校正データ変更・AGV・アーム操作・再学習・PRマージは未承認。


## 2026-12-17 A-1・A-2の成果と優先順位の変更
A-1（MSMF・4K）成立、A-2で焦点の要求によりピントが変わることを確認（焦点・AF・ズームの読取値は常に0で使えない）。記録 aace9cc と作業ツリー（test_results.md・decisions.md・手順書、未コミット）。ユーザー決定で、最適焦点値とA-3は保留し、既存ArUcoツールで配置・マーカーサイズを決める実験を先に行う（decisions.md 同日）。未校正で使えるのは検出・ID・セット判定・重複・画素での大きさと位置・検出時間・FPS。mm・角度・座標の値には校正（ライブでは4K校正の条件記録が必須）と配置JSONが要る。マーカー印刷データの生成ツールはない（ChArUco用のみ）。


## 2026-12-18 ArUco配置検討ツール（feature/aruco-layout-tool）
ユーザー一括承認（段階1〜3の開発、tkinterの日本語GUI、既存処理の再利用、新ブランチ、無接続試験・修正・セルフレビュー・文書・commit/push/PR作成）。補足実験①'は保留。`python -m vision.layout_app --font C:/Windows/Fonts/meiryo.ttc` で起動（カメラは `--live-approved` 付きのみ）。校正なし：検出・ID・先生の割当て・ユーザーのセット・重複の個別表示・画素数・px/mm・検出率・揺れ・画像上の距離・焦点の要求値と読取値の区別。仮校正の後：マーカー単体とセットの姿勢、基準/対象の XYZ・距離・方向角・仰角・相対回転、座標軸・補助線・俯瞰図、カメラの高さ・俯角、ばらつき。マーカー設定（ID別サイズ・任意のセット・貼り付け位置と向き）は再起動なしで反映、JSONで保存・読込。案A：校正条件が合わなければ画素診断。0同士の読取値は根拠にしない。条件記録に purpose（provisional/c1）。既存の正式モニターは照合を変えず注意表示のみ追加。625/625 OK。詳細 docs/aruco_layout_tool.md。gh がないためPRは人がGitHubで作成する。次：実機でのカメラ起動の承認判断（DW50 Pro、MSMF、4K）、仮校正用ChArUcoボードの撮影。禁止：実機カメラ起動（未承認）、アーム・AGV操作、既存校正データの変更、PRマージ。
