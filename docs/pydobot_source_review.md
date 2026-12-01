# T03 pydobotソース調査
2026-12-01。ユーザー提供のpydobot_source.zipを展開せずテキストとして調査。実機接続・import・実行なし。使用版1.3.2との申告に基づくが、現在のインストール済みファイルとの同一性はCodexがハッシュで確認する。
ZIP SHA256: 4f03535e57e5420210448fc61f76a7c038f7d3bf1361862757b6002584fb4874
| ファイル | SHA256 |
|---|---|
| dobot.py | 8a8acedd6cfca0028d867f9f4e71878bee975084504f2460eeff2aa8f6a5fc27 |
| message.py | 0786b9770ac3747a1036049df6d7f1faf493c2d0f8dc574d043ab07a2bb2cb46 |
| enums/CommunicationProtocolIDs.py | 3c784c2d3f44b43aa3b54b75c8a867d0d4eb94022b166b3f29052c3e6258ee37 |
| enums/ControlValues.py | 231b31021c5b54f765a71481448d8b6da8615080ebca99aa41609858c44f5436 |
| enums/ptpMode.py | db6af97e4124883cea05597d144fd8af8fa0a3fa82e5b17a9fc13ce0e35ba619 |
## 観察事項（アーカイブ内の行番号）
| 機能 | ソース | 観察と制約 |
|---|---|---|
| 接続 | dobot.py 15–36 | Serialを開き、キュー開始→クリア→速度等の設定→姿勢取得。安全確認前の実行開始を避ける必要。read/write timeout明示なし |
| 姿勢 | 51–74,322–332 | 応答から8個のfloatを読む。長さ・ID・検査値の検証なし |
| 送受信 | 76–116 | 固定sleep、read_all、一度の応答処理。例外時lock.release保証なし。部分応答・混在応答・書込み件数を十分扱わない |
| 完了待ち | 41–46,95–110 | native L、等値比較、無限ループ。公式の64bitキュー番号とWindowsのL幅が不一致 |
| 移動 | 222–232,306–307 | 内部PTPは応答を返すが公開move_toは返さない。MOVL_XYZを選択 |
| 速度 | 183–217,315–317 | 共通比率と座標パラメータへ同じ値を送る。物理単位と比率を混同しないこと |
| 停止・キュー | 237–250,265–269 | private queue clear/start/stop。強制停止実装なし。停止応答から物理停止は証明できない |
| 切断 | 294–300 | ポートcloseのみ。停止保証なし |
| Alarm/Home | enums/CommunicationProtocolIDs.py 10–13 | ID定義のみ。Dobotクラスに対応メソッドなし |
| フレーム | message.py 9–15,27–50 | 受信時にヘッダー・長さ・チェックサムを検証しない。送信チェックサム末尾のmod 255は8bit二の補数と異なる場合あり（payload和の下位8bitが0または1の場合） |
## 外部資料
- Dobot Magician Communication Protocol V1.1.4 (2019-05-05): https://download.dobot.cc/development-protocol/dobot-magician/pdf/V1.1.4/en/Dobot-Communication-Protocol-V1.1.4.pdf — §1.1,1.2,1.19。USB 115200 8N1、little endian、8bit二の補数、キュー番号uint64、キュー停止と強制停止を別命令として定義。テキスト抽出で確認、PDF画像取得は失敗。
- Dobot Magician API Description V1.2.3: https://download.dobot.cc/development-protocol/dobot-magician/pdf/api/en/Dobot-Magician-API-DescriptionV1.2.3.pdf — 検索抜粋のキュー番号比較例を参照。PDF全文取得はタイムアウト。実機ファームウェア適合は未検証。
## 方針案
既存pydobotを無改変のまま研究用に保持し、本番の安全境界でそのDobotコンストラクタ・無限待ち・private APIを直接利用しない。モック先行。将来の実機アダプタ候補はpyserial上の独立した検証済みプロトコル実装。依存ライブラリやsite-packagesの変更なし。従来のpydobot利用方針からの変更候補であり、人の承認とT03レビュー後に確定する。プロトコル・機器バージョン、停止観測、独立停止手段、起動手順、速度単位は実機前のゲート。ソース本体は公開リポジトリに転載しない。

## T03独立レビュー結果（Codex報告、対象040b28e）
インストール済みの指定5ファイルとZIPのSHA256が全件一致。コンストラクタ、move_toの戻り値、無期限待ち、例外時ロック、応答検証、WindowsのL幅、チェックサム、停止・Home/Alarmの記述は照合したソースと一致。実行・import・実機接続なし。pydobotを安全境界で直接利用しない案は妥当だが、独立バックエンドを最終採用する根拠はまだ不足。T04は抽象境界とモックに限定し、実機方式は機種・ファームウェア適合と停止・期限・応答検証能力を確認後に別途選定する。