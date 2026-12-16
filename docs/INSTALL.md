# インストールガイド

MedRound を自分の PC で試す方法から、院内 LAN で本番運用するまでの手順です。

- [1. まず試す（5分）](#1-まず試す5分)
- [2. 院内 LAN で運用する（Windows）](#2-院内-lan-で運用するwindows)
- [3. 院内 LAN で運用する（Linux）](#3-院内-lan-で運用するlinux)
- [4. Docker で動かす](#4-docker-で動かす)
- [5. HTTPS 化（推奨）](#5-https-化推奨)
- [6. 閉域網（インターネットなし）への導入](#6-閉域網インターネットなしへの導入)
- [7. レンタルサーバ（CGI）で動かす](#7-レンタルサーバcgiで動かす)
- [8. 初期設定](#8-初期設定)
- [9. 環境変数一覧](#9-環境変数一覧)
- [10. うまく動かないとき](#10-うまく動かないとき)

---

## 必要なもの

| 項目 | 内容 |
|---|---|
| サーバ | 事務用 PC 1台で可（Windows 10/11、Windows Server、Linux、macOS）。メモリ 2GB 以上、ディスクは写真の量に応じて（目安：年間数 GB） |
| Python | **3.10 以上**（推奨 3.12 以上）。Windows は [python.org](https://www.python.org/downloads/) のインストーラで「Add python.exe to PATH」にチェック |
| 端末 | PC：Edge / Chrome。スマホ・タブレット：iOS Safari / Android Chrome |

依存ライブラリ（Bottle / peewee / Jinja2 / segno / waitress）はすべて純 Python です。データベースは SQLite（Python に標準で入っています）を使うため、別途 DB サーバは不要です。

---

## 1. まず試す（5分）

デモデータ入りで、自分の PC だけで動かします。

```bash
git clone https://github.com/monou-jp/MedRound.git      # または ZIP をダウンロードして展開
cd MedRound
python -m venv .venv
```

仮想環境を有効にします。

| OS | コマンド |
|---|---|
| Windows（PowerShell） | `.venv\Scripts\Activate.ps1`（エラーになる場合は `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` を一度実行） |
| Windows（コマンドプロンプト） | `.venv\Scripts\activate.bat` |
| macOS / Linux | `source .venv/bin/activate` |

```bash
pip install -r requirements.txt
```

デモモードで起動します。

| OS | コマンド |
|---|---|
| Windows（PowerShell） | `$env:MEDROUND_DEMO="1"; python manage.py run` |
| Windows（コマンドプロンプト） | `set MEDROUND_DEMO=1` を実行してから `python manage.py run` |
| macOS / Linux | `MEDROUND_DEMO=1 python manage.py run` |

ブラウザで **http://localhost:8080/** を開くと、ログイン画面にデモ用アカウントのボタンが表示されます（パスワードはすべて `demo1234`）。

| ログインID | 役割 | 試せること |
|---|---|---|
| `admin` | 管理者 | すべて（マスタ、ユーザー、設定、バックアップ、監査ログ） |
| `anzen` / `ict` / `fire` | ラウンド責任者 | チェックリストの改訂、年間計画、承認、委員会報告 |
| `rounder` / `ict2` / `joku` / `nst` | ラウンド実施者 | スマホでのラウンド入力、指摘作成 |
| `w3` / `w4` / `w5` / `opd` / `pha` / `adm` | 部署責任者 | 自部署の指摘への改善報告 |
| `viewer` | 閲覧者（委員会） | 分析・帳票の閲覧 |

> デモモードはデータが一定時間（既定 6 時間）ごとに初期化され、誰でもワンクリックでログインできます。**本番運用では絶対に使わないでください。**
> 試し終わったら `Ctrl+C` で停止し、`data` フォルダを削除すれば元に戻ります。

スマホから試す場合は、同じ Wi-Fi に接続し、`MEDROUND_HOST=0.0.0.0` を付けて起動して `http://PCのIPアドレス:8080/` を開きます
（Windows ファイアウォールの許可ダイアログが出たら「プライベート ネットワーク」を許可）。

---

## 2. 院内 LAN で運用する（Windows）

1. Python をインストールし、MedRound を `C:\medround` などに展開します（パスに日本語・空白を含まない場所を推奨）。
2. 管理者のコマンドプロンプトで次を実行します。

   ```bat
   cd C:\medround
   python -m venv .venv
   .venv\Scripts\python -m pip install -r requirements.txt
   ```

3. 院内の端末からアクセスできるように起動します。

   ```bat
   set MEDROUND_HOST=0.0.0.0
   .venv\Scripts\python manage.py run
   ```

   画面に **セットアップトークン** が表示されます（初期設定で使います）。

4. Windows ファイアウォールで受信ポート 8080（TCP）を、院内 LAN のプロファイルに限って許可します。
5. 院内の PC のブラウザで `http://サーバのIPアドレス:8080/` を開き、[8. 初期設定](#8-初期設定) に進みます。
6. **常時起動**：`deploy\start-medround.bat` をタスクスケジューラに登録します。
   - トリガー：コンピューターの起動時
   - 操作：プログラムの開始 → `C:\medround\deploy\start-medround.bat`
   - 「ユーザーがログオンしているかどうかにかかわらず実行する」を選択
   - サービスとして動かしたい場合は [NSSM](https://nssm.cc/) で `C:\medround\.venv\Scripts\python.exe manage.py run`（開始ディレクトリ `C:\medround`）を登録する方法もあります
7. サーバの IP アドレスは固定してください（QR コードに URL が埋め込まれるため）。

---

## 3. 院内 LAN で運用する（Linux）

```bash
sudo useradd --system --home /opt/medround medround
sudo git clone https://github.com/monou-jp/MedRound.git /opt/medround
cd /opt/medround
sudo python3 -m venv .venv
sudo .venv/bin/pip install -r requirements.txt
sudo mkdir -p /var/lib/medround && sudo chown medround: /var/lib/medround
sudo cp deploy/medround.service /etc/systemd/system/
sudo editor /etc/systemd/system/medround.service    # データ・バックアップの保存先、HOST を確認
sudo systemctl daemon-reload
sudo systemctl enable --now medround
journalctl -u medround -n 20      # セットアップトークンを確認
```

同梱の `deploy/medround.service` は nginx 配下（`MEDROUND_HOST=127.0.0.1`）を想定しています。
nginx を使わず直接公開する場合は `MEDROUND_HOST=0.0.0.0` にし、`MEDROUND_COOKIE_SECURE` と `MEDROUND_TRUST_PROXY` の行を削除してください。

---

## 4. Docker で動かす

```bash
docker compose up -d --build
docker compose logs medround      # セットアップトークンを確認
```

`http://localhost:8080/` を開きます。データは名前付きボリューム `medround-data` に保存されます
（`docker compose down -v` を実行するとデータも消えるので注意）。
デモデータで試す場合は `compose.yaml` の `MEDROUND_DEMO` を `"1"` にします。

バックアップ zip を取り出すには、画面（マスタ・管理 › バックアップ）からダウンロードするか、
`docker compose cp medround:/data/backups ./backups` を使います。

---

## 5. HTTPS 化（推奨）

スマホのブラウザは **http 接続ではカメラ（アプリ内の QR スキャナ）と Service Worker を使えません**。

| 機能 | http | HTTPS |
|---|---|---|
| 標準カメラアプリで QR を読んで入力画面を開く | ○ | ○ |
| 写真の撮影・添付（`<input capture>`） | ○ | ○ |
| 入力内容の端末内保存・送信待ち・自動再送（IndexedDB） | ○ | ○ |
| アプリ内 QR スキャナ | × | ○ |
| 電波のない場所で入力画面を開き直す（Service Worker） | × | ○ |
| 通信の暗号化（パスワード・写真の盗聴防止） | × | ○ |

院内 CA で発行した証明書を使い、nginx（`deploy/nginx.conf`）や Caddy（`deploy/Caddyfile`）を前段に置いてください。
MedRound 側では次の環境変数を設定します。

```
MEDROUND_HOST=127.0.0.1          # リバースプロキシからのみ受け付ける
MEDROUND_COOKIE_SECURE=1         # Cookie に Secure 属性を付ける
MEDROUND_TRUST_PROXY=1           # 監査ログにプロキシが付けたクライアント IP を記録する
```

各端末（スマホ・タブレット・PC）には院内 CA のルート証明書をインストールしておく必要があります（MDM 等で配布）。

---

## 6. 閉域網（インターネットなし）への導入

インターネットにつながる PC（サーバと同じ OS・同じ Python のバージョン）で wheel を取得します。

```bash
pip download -r requirements.txt -d wheels
```

`medround` フォルダごと（`wheels` を含めて）サーバに持ち込み、次でインストールします。

```bash
python -m venv .venv
.venv/bin/pip install --no-index --find-links wheels -r requirements.txt     # Windows は .venv\Scripts\pip
```

---

## 7. レンタルサーバ（CGI）で動かす

公開デモサイトや小規模な試用向けです。**患者情報を含みうる本番運用には推奨しません**（院内 LAN で運用してください）。

1. Python 3.10 以上が CGI で動き、`.htaccess` と mod_rewrite が使えるサーバが必要です。
2. ファイル一式をアップロードし、依存ライブラリをサーバの Python にインストールします（例：`python3 -m pip install --user -r requirements.txt`）。
3. `index.cgi` に実行権限（`chmod 755 index.cgi`）を付けます。改行コードは LF にしてください。
4. **`data/` はドキュメントルートの外に置くことを強く推奨します**。`.htaccess` の `SetEnv MEDROUND_DATA_DIR ...` を有効にして指定してください。
   同梱の `.htaccess` は `data/` 等への直接アクセスを遮断しますが、二重の対策として外に出してください。
5. 公開デモにする場合のみ `.htaccess` の `SetEnv MEDROUND_DEMO 1` を有効にします。
6. ブラウザでアクセスすると初期設定画面が表示されます。セットアップトークンは `data/setup_token.txt`（`MEDROUND_DATA_DIR` を指定した場合はそのフォルダ）に作られるので、FTP / SSH で確認して入力してください。
7. CGI ではバックグラウンド処理（リマインド・自動バックアップ・デモの定期初期化）が動かないため、cron で 1 時間〜1 日ごとに次を実行してください。

   ```
   cd /path/to/medround && MEDROUND_DATA_DIR=/path/to/data python3 manage.py daily
   ```

---

## 8. 初期設定

初めてアクセスすると初期設定画面が表示されます。

1. **セットアップトークン**：サーバ以外の端末から初期設定する場合に必要です。起動時のコンソール（またはログ）に表示されるほか、
   `python manage.py setup-token` で表示できます。サーバ自身のブラウザ（`http://localhost:8080/`）から開いた場合は不要です。
   これは、院内 LAN に公開した直後に第三者が先に管理者アカウントを作ってしまうことを防ぐためのものです。
2. **病院名・院内サーバの URL・年度開始月**：院内サーバの URL は QR コードに埋め込まれます（例：`https://medround.hospital.local`）。
3. **管理者アカウント**：8 文字以上、英字と数字（または記号）の組み合わせ。
4. **初期データ**：「サンプルのラウンド種別・チェックリスト」を入れると、医療安全・感染対策・5S・防火防災・褥瘡・NST のひな形が作られます。

その後の設定の流れは [README の「初期設定の流れ」](../README.md#初期設定の流れ) を参照してください。

---

## 9. 環境変数一覧

| 変数 | 既定 | 内容 |
|---|---|---|
| `MEDROUND_HOST` | `localhost` | 待受アドレス。院内 LAN の端末から直接アクセスさせる場合は `0.0.0.0` |
| `MEDROUND_PORT` | `8080` | 待受ポート |
| `MEDROUND_DATA_DIR` | `./data` | DB・写真・秘密鍵の保存先 |
| `MEDROUND_BACKUP_DIR` | `<DATA_DIR>/backups` | バックアップの保存先（別ドライブ・NAS 推奨） |
| `MEDROUND_DEMO` | `0` | `1` でデモモード（公開デモ専用。本番では使用禁止） |
| `MEDROUND_DEMO_RESET_HOURS` | `6` | デモデータの初期化間隔（時間） |
| `MEDROUND_COOKIE_SECURE` | `0` | HTTPS で運用する場合は `1` |
| `MEDROUND_TRUST_PROXY` | `0` | リバースプロキシ配下で `X-Forwarded-For` のクライアント IP を監査ログに記録する場合は `1`（プロキシを置かない構成で `1` にすると IP を偽装されます） |
| `MEDROUND_SESSION_HOURS` | `12` | ログインの有効時間 |
| `MEDROUND_LOGIN_MAX_FAIL` | `5` | 連続ログイン失敗でロックするまでの回数 |
| `MEDROUND_LOGIN_LOCK_MINUTES` | `15` | ロック時間（分） |
| `MEDROUND_MAX_UPLOAD_MB` | `15` | 写真 1 枚あたりの上限（MB） |
| `MEDROUND_SETUP_TOKEN` | （自動生成） | 初期設定のセットアップトークンを固定したい場合に指定 |
| `MEDROUND_SOURCE_URL` | 公式リポジトリ | 画面フッターの「ソースコード」リンク先。**改変して運用する場合は改変後のソースの公開先に変更**（AGPL-3.0 第13条） |

---

## 10. うまく動かないとき

| 症状 | 確認すること |
|---|---|
| 他の PC・スマホから開けない | `MEDROUND_HOST=0.0.0.0` で起動しているか／ファイアウォールでポートを許可したか／同じネットワークにいるか |
| 初期設定で「セットアップトークンが違います」 | 起動時の表示、`python manage.py setup-token`、または `data/setup_token.txt` の値を入力 |
| アプリ内の QR スキャナが使えない | http 接続ではスマホがカメラを許可しません。標準カメラアプリで QR を読むか、HTTPS 化してください |
| 「CSRF トークンが一致しません」 | 画面を長時間開いたままにしてログインが切れた可能性があります。再読み込みしてやり直してください |
| ログインできない（ロック） | 失敗が続くと一定時間ロックされます。管理者がユーザー画面でパスワードをリセットするか、`python manage.py reset-password ログインID` |
| 管理者のパスワードを忘れた | サーバで `python manage.py reset-password ログインID`、または `python manage.py create-admin` で管理者を追加 |
| `database is locked` が出る | 同時書き込みが集中しています。ウイルス対策ソフトのリアルタイムスキャン対象から `data` フォルダを除外する、ネットワークドライブ上に `data` を置かない（SQLite はローカルディスクに置く必要があります） |
