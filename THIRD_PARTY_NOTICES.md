# サードパーティ製ソフトウェア / Third-party notices

## リポジトリに同梱しているもの

| ソフトウェア | 場所 | ライセンス | 著作権者 |
|---|---|---|---|
| jsQR | `medround/static/vendor/jsQR.js` | Apache License 2.0（全文：`medround/static/vendor/jsQR.LICENSE.txt`） | Cosmo Wolfe（https://github.com/cozmo/jsQR） |

## 実行時に pip でインストールする依存ライブラリ（同梱していません）

| ライブラリ | 用途 | ライセンス |
|---|---|---|
| Bottle | Web フレームワーク | MIT |
| peewee | ORM（SQLite） | MIT |
| Jinja2 / MarkupSafe | テンプレート | BSD-3-Clause |
| segno | QR コード生成 | BSD-3-Clause |
| waitress | WSGI サーバ | Zope Public License 2.1 |

いずれも AGPL-3.0 と両立するライセンスです。各ライブラリのライセンス全文は、インストール先（`site-packages/*.dist-info/`）を参照してください。

開発・テスト時のみ使用：WebTest（MIT）、pytest（MIT）。
