# ローカル資産の整理方針（調査待ち）
2026-12-03。GitHub mainの.gitignoreと既存ソースを静的確認。VS Code/PCの実ファイルは未取得。実際の削除、移動、git add/commit、ignore変更は今回承認外。
| 分類 | 候補 | 扱い |
|---|---|---|
| Gitで管理 | arm/system/tests/docs、再利用可能な画像処理ソース、将来の非秘密サンプル設定・再現手順 | 差分と公開可否を確認後、明示したファイルだけ登録 |
| ローカル保全 | best.pt、その他学習重み、camera_params.npz、変換.npy、撮影元画像、dataset、学習ログ | サイズ/ハッシュ/版/ライセンス/個人情報を確認。モデル/校正の再現可能性を確保するまで削除しない |
| アーカイブ候補 | 旧技術検証スクリプト、旧モデル/実験成果 | 依存関係/未コミット差分/必要な証拠を確認し別承認。現在は変更なし |
| 削除候補 | __pycache__等の再生成キャッシュ | 実際の内容と不要性確認後に別承認 |
| 要確認 | .vscode、環境スナップショット、ZIP、.npy、未登録コード、空ファイル | PC固有パス/秘密、必要性、別コピー、公開可否を確認 |
.gitignoreは*.pt、*.npz、runs/、dataset/、my_test_images/、calibration/images/、calibration/undistort_results/、calibration/config/output/、.vscode/、environment_full.yml、requirements_full.txt、pydobot_source.zip等を除外。calibration/config直下の.npy一般は除外されない。実機校正データを誤登録しない。Git未登録は不要とは限らない。
PC側ではプロジェクトルートを確認し、git status --short、git ls-files、git ls-files --others --exclude-standard、git ls-files --others --ignored --exclude-standard --directory、ルート一覧、.pt/.npz/.npy/.yaml/.ymlの相対パス・サイズを収集する。内容や秘密を無断共有しない。結果が届いたらGitHubのHEAD/ファイル一覧と照合し個別分類する。git clean / git add . / 一括削除は禁止（別承認まで）。
