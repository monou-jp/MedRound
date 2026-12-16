# ライセンスについて（デュアルライセンス）

MedRound は **デュアルライセンス** で提供しています。利用者は次のどちらかを選べます。

| | オープンソース版 | 商用ライセンス版 |
|---|---|---|
| ライセンス | [GNU Affero General Public License v3.0 以降](LICENSE)（AGPL-3.0-or-later） | 門王（monou.jp）との個別契約 |
| 費用 | 無償 | 有償 |
| 改変したソースコードの公開義務 | **あり**（下記） | **なし** |
| 向いている利用 | 院内でそのまま／改変して使い、改変内容も公開できる場合 | 自社製品・SaaS への組み込み、改変内容を非公開にしたい場合、AGPL の条件を社内規程上受け入れられない場合 |

Copyright (c) 2026 門王（monou.jp）

---

## 1. オープンソース版（AGPL-3.0-or-later）

[AGPL 第3版](LICENSE) または Free Software Foundation が公開するそれ以降の版を選択できます。選んだ版の条件に従う限り、誰でも無償で利用・改変・再配布できます。
要点は次のとおりです（正確な内容は必ず LICENSE 本文を確認してください）。

- **改変せずに院内で使う**：特別な義務はありません。画面フッターの「ソースコード」リンクはそのまま残してください。
- **改変して院内で使う（ネットワーク越しに職員が利用する）**：AGPL 第13条により、システムを利用する人（職員など）に対して、
  **改変後のソースコードを入手できる手段を提供する** 必要があります。
  環境変数 `MEDROUND_SOURCE_URL` を改変後のソースの公開先（社内 Git サーバ等でも可）に設定すると、画面フッターのリンク先が変わります。
- **再配布する（他の病院・顧客に渡す）**：AGPL-3.0-or-later のまま、ソースコードとライセンス文を添えて配布してください。
  改変部分を含めて AGPL-3.0-or-later で提供する必要があります。
- **保証なし**：AGPL-3.0 第15条・第16条のとおり、本ソフトウェアは無保証です。

## 2. 商用ライセンス版

AGPL-3.0-or-later の条件（特にソースコード公開義務）を受け入れられない場合は、有償の商用ライセンスを提供します。例：

- 自社の製品・パッケージ・SaaS に組み込み、改変部分のソースコードを公開せずに提供したい
- 院内向けにカスタマイズしたが、そのソースを公開できない（委託先との契約・セキュリティ上の理由など）
- 調達・契約の都合で OSS ライセンスではなく通常の使用許諾契約が必要
- 保守・サポートを含む契約を結びたい

条件・費用は個別にご相談ください。お問い合わせ先：**門王（https://monou.jp/）のお問い合わせ窓口**

## 3. コントリビューション（Pull Request）について

デュアルライセンスを維持するため、Pull Request を送っていただく際は
[コントリビューターライセンス契約（CLA）](CLA.md) への同意をお願いしています。
CLA により、コントリビューターは著作権を保持したまま、門王（monou.jp）が当該コントリビューションを
AGPL-3.0-or-later および商用ライセンスの両方で提供できる権利を許諾します。詳しくは [CONTRIBUTING.md](CONTRIBUTING.md) を参照してください。

## 4. 同梱しているサードパーティ製ソフトウェア

同梱物・依存ライブラリのライセンスは [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) を参照してください。
いずれも AGPL-3.0 と両立する寛容型ライセンス（MIT / BSD / Apache-2.0 / ZPL）です。

## 5. 商標

「MedRound」「門王」の名称・ロゴは本ライセンスの対象外です。改変版を配布・提供する場合は、
公式版と誤認されない名称を使ってください（AGPL-3.0 第7条に基づく追加条項ではなく、お願いです）。

---

## English summary

MedRound is dual-licensed:

1. **GNU Affero General Public License v3.0 or later** ([LICENSE](LICENSE)). If you modify MedRound and let users interact
   with it over a network, you must offer them the corresponding source code of your modified version (AGPL §13).
   Set `MEDROUND_SOURCE_URL` to point the in-app "Source code" link to your published source.
2. **Commercial license** from 門王 (monou.jp), for use without the AGPL's source-disclosure obligations
   (e.g. embedding in proprietary products or SaaS). Contact: https://monou.jp/

Contributions are accepted under the [Contributor License Agreement](CLA.md), which allows the project owner
to distribute contributions under both licenses.
