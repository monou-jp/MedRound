# コントリビューションガイド

MedRound への関心をお寄せいただきありがとうございます。不具合報告・改善提案・Pull Request を歓迎します。

## はじめに必ずお読みください

- **患者情報・個人情報・院内の実データを Issue や Pull Request に含めないでください。** スクリーンショットや CSV を添付する場合は、
  デモデータ（`python manage.py demo`）または架空のデータを使ってください。
- **セキュリティ上の問題（脆弱性）は公開の Issue に書かないでください。** [SECURITY.md](SECURITY.md) の手順で非公開で報告してください。

## コントリビューターライセンス契約（CLA）への同意が必要です

MedRound は AGPL-3.0-or-later と商用ライセンスのデュアルライセンスで提供しています（[LICENSING.md](LICENSING.md)）。
外部からのコードを両方のライセンスで提供し続けるため、**Pull Request をマージするには [CLA](CLA.md) への同意が必要です。**

- 著作権はあなたに残ります（譲渡ではなく利用許諾です）。
- あなたのコントリビューションは、AGPL-3.0-or-later 版にも商用ライセンス版にも含まれる可能性があります。
- 初めての Pull Request では CLA Assistant（自動チェック）が同意を求めるコメントを付けます。内容を確認のうえ、指示された文をコメントしてください。
  同意が確認できるまでチェックが失敗し、マージできません。
- 勤務先の業務として作成したコードの場合は、勤務先の承諾が必要です（CLA 第6条）。法人として契約する場合は事前にご連絡ください。

CLA に同意いただけない場合でも、Issue での不具合報告・提案はいつでも歓迎します。

## 開発環境

```bash
git clone https://github.com/monou-jp/MedRound.git
cd MedRound
python -m venv .venv
# Windows: .venv\Scripts\activate   macOS/Linux: source .venv/bin/activate
pip install -r requirements-dev.txt
MEDROUND_DEMO=1 python manage.py run      # Windows PowerShell: $env:MEDROUND_DEMO="1"; python manage.py run
python -m pytest                          # テスト
```

開発中は `MEDROUND_DATA_DIR` を指定すると、作業用の DB を本番データと分けられます。

## Pull Request の流れ

1. 大きな変更（新機能・画面構成の変更・依存ライブラリの追加）は、先に Issue で方針を相談してください。
2. `main` から作業ブランチを作成します。
3. 変更に対応するテストを `tests/` に追加し、`python -m pytest` がすべて通ることを確認します。
4. Pull Request テンプレートのチェックリストを埋めて送信します。
5. CLA への同意（初回のみ）とレビューを経てマージします。

## コーディング方針

- **院内 LAN で完結すること**：外部 API・CDN・クラウドサービスへの通信を追加しないでください。JS/CSS はすべて同梱します。
- **依存を増やさないこと**：閉域網へ wheel を持ち込んで導入する病院があるため、純 Python で動く最小限の依存に留めます。
  追加する場合は AGPL-3.0 と両立し、かつ商用ライセンス版にも同梱できる寛容型ライセンス（MIT / BSD / Apache-2.0 等）のものに限ります。
  GPL / AGPL のライブラリは商用ライセンス版に含められないため追加できません。
- **病院ごとの差は設定で吸収すること**：制度・通知・院内規程の数値をコードに固定しないでください（`medround/settings.py`）。
- **DB の変更**：モデルにフィールドを追加する場合は必ず `null=True` または `default` を付けてください。起動時に自動で列が追加されます
  （`models.migrate_add_columns`）。列の削除・型変更が必要な場合は Issue で相談してください。
- **セキュリティ**：POST はすべて CSRF トークンを検証します（`auth.login_required`）。リダイレクト先にユーザー入力を使う場合は
  `web.safe_local_path` を通してください。閲覧・出力・変更は `auth.audit()` で監査ログに残します。
- **画面の文言は日本語**、医療現場の職員が迷わない平易な表現にしてください。
- コードスタイルは既存コードに合わせてください（PEP 8 準拠、1 行 120 文字程度まで）。
- 新しいソースファイルの先頭には次のヘッダを付けてください。

  ```python
  # SPDX-License-Identifier: AGPL-3.0-or-later
  # Copyright (c) 2026 門王（monou.jp）and MedRound contributors
  ```

## Issue の書き方

- 不具合：再現手順、期待した動作、実際の動作、MedRound のバージョン（画面フッター）、OS・Python・ブラウザのバージョン
- 提案：どの業務で困っているか（「誰が・いつ・何をするときに」）を書いていただけると、優先度を判断しやすくなります
