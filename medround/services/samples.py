# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 門王（monou.jp）and MedRound contributors
"""サンプルのラウンド種別・チェックリスト

※ここに含まれる項目・数値（温度範囲など）は「サンプル」です。
  各病院の院内マニュアル・指針・委員会決定に合わせて、チェックリスト画面で改訂してから使ってください。
"""
import datetime as dt

from ..models import Assignment, Checklist, ChecklistItem, ChecklistVersion, RoundType, now

SAMPLE_NOTE = "【サンプル】初期値は例示です。院内マニュアル・指針に合わせて改訂してから運用してください。"

# (code, name, team, color, personal_info, description)
ROUND_TYPES = [
    ("ANZEN", "医療安全ラウンド", "医療安全管理室", "#2f6f8f", False, "患者確認・薬剤・医療機器・転倒転落など"),
    ("ICT", "感染対策ラウンド", "感染対策チーム（ICT）", "#3a9a5b", False, "手指衛生・PPE・環境・廃棄物など"),
    ("5S", "5Sラウンド", "5S推進委員会", "#d9822b", False, "整理・整頓・清掃・清潔・しつけ"),
    ("BOSAI", "防火・防災巡視", "防火管理者", "#c2553a", False, "避難経路・消火設備・電気設備など"),
    ("JOKU", "褥瘡対策ラウンド", "褥瘡対策チーム", "#7a5cc2", True, "危険因子評価・体圧分散・ケア計画"),
    ("NST", "栄養サポートラウンド", "NST", "#8c7a3f", True, "栄養スクリーニング・摂取量・介入状況"),
]

Y, S, N, T = "yesno", "scale", "number", "text"

# code -> (checklist name, [(section, item_code, text, type, opts)])
CHECKLISTS = {
    "ANZEN": ("医療安全ラウンド 標準チェック表", [
        ("患者確認", "ANZ-01", "リストバンドを装着し、2つ以上の識別子で患者確認を行っている", Y, {"photo": "none"}),
        ("薬剤", "ANZ-02", "ハイリスク薬が他の薬剤と区別して保管・表示されている", Y, {"photo": "on_ng"}),
        ("薬剤", "ANZ-03", "定数配置薬の数量・期限が管理されている", Y, {}),
        ("救急対応", "ANZ-04", "救急カートの点検記録が当月分記載されている", Y, {"photo": "on_ng"}),
        ("転倒転落", "ANZ-05", "転倒転落リスク評価が入院時・状態変化時に実施されている", Y, {}),
        ("医療機器", "ANZ-06", "医療機器のアラームが聞こえる音量・適切な設定になっている", Y, {}),
        ("部署の取り組み", "ANZ-07", "インシデント事例の共有・振り返りが部署内で行われている", S,
         {"scale_max": 5, "guidance": "5:定期的に実施し記録あり / 3:不定期 / 1:実施なし"}),
        ("その他", "ANZ-99", "気づいた点・ヒアリング内容", T, {"allow_na": False}),
    ]),
    "ICT": ("感染対策ラウンド 環境チェック表", [
        ("手指衛生", "ICT-01", "手指消毒剤が所定の場所に配置され、残量がある", Y, {"photo": "on_ng"}),
        ("手指衛生", "ICT-02", "手指衛生の実施状況（観察）", S,
         {"scale_max": 5, "guidance": "5:全場面で実施 / 3:一部未実施 / 1:ほぼ未実施"}),
        ("手指衛生", "ICT-03", "手指消毒剤の使用量（前月・部署集計値）", N, {"unit": "mL/患者日"}),
        ("PPE", "ICT-04", "個人防護具が清潔に保管され、すぐ使える状態にある", Y, {}),
        ("環境", "ICT-05", "清潔区域と不潔区域が区別されている", Y, {"photo": "on_ng"}),
        ("環境", "ICT-06", "シンク周囲が乾燥・清潔に保たれ、物品が置かれていない", Y, {"photo": "on_ng"}),
        ("薬剤", "ICT-07", "薬品用冷蔵庫の温度（記録表の最新値）", N,
         {"unit": "℃", "num_min": 2, "num_max": 8, "guidance": "範囲は院内基準に合わせて設定（初期値はサンプル）"}),
        ("廃棄物", "ICT-08", "感染性廃棄物容器・針捨て容器が規定量を超えていない", Y, {"photo": "on_ng"}),
        ("その他", "ICT-99", "気づいた点", T, {"allow_na": False}),
    ]),
    "5S": ("5Sラウンド 評価表", [
        ("整理", "5S-01", "不要なもの・期限切れのものが置かれていない", S, {"scale_max": 5}),
        ("整頓", "5S-02", "物品の定位置・表示があり、誰でも取り出せる", S, {"scale_max": 5, "photo": "on_ng"}),
        ("清掃", "5S-03", "床・作業台・棚にほこりや汚れがない", S, {"scale_max": 5}),
        ("清潔", "5S-04", "清掃・点検の担当とルールが決まっている", S, {"scale_max": 5}),
        ("しつけ", "5S-05", "決められたルールが守られている", S, {"scale_max": 5}),
        ("その他", "5S-99", "改善提案・良い取り組み", T, {"allow_na": False}),
    ]),
    "BOSAI": ("防火・防災 自主点検表", [
        ("避難", "FIRE-01", "避難経路・非常口の前に物が置かれていない", Y, {"photo": "on_ng"}),
        ("避難", "FIRE-02", "誘導灯が点灯し、視認を妨げるものがない", Y, {}),
        ("避難", "FIRE-03", "避難経路図が掲示されている", Y, {}),
        ("消火設備", "FIRE-04", "消火器が所定位置にあり、前に障害物がない", Y, {"photo": "on_ng"}),
        ("防火区画", "FIRE-05", "防火扉・防火シャッターの閉鎖範囲に障害物がない", Y, {"photo": "on_ng"}),
        ("電気", "FIRE-06", "たこ足配線・コンセント周りのほこりがない", Y, {"photo": "on_ng"}),
        ("その他", "FIRE-99", "気づいた点", T, {"allow_na": False}),
    ]),
    "JOKU": ("褥瘡対策ラウンド チェック表", [
        ("対象", "JOK-01", "褥瘡保有・ハイリスク患者数", N, {"unit": "名"}),
        ("評価", "JOK-02", "危険因子評価が入院時に実施されている", Y, {}),
        ("評価", "JOK-03", "褥瘡の評価（スケール）が定期的に記録されている", Y, {}),
        ("ケア", "JOK-04", "体圧分散寝具が適切に選択・使用されている", Y, {"photo": "on_ng"}),
        ("ケア", "JOK-05", "ケア計画の立案・評価の状況", S, {"scale_max": 5}),
        ("所見", "JOK-99", "所見（患者氏名は記載せず、病室番号・イニシャル等で記録）", T, {"allow_na": False}),
    ]),
    "NST": ("栄養サポートラウンド チェック表", [
        ("対象", "NST-01", "介入対象患者数", N, {"unit": "名"}),
        ("評価", "NST-02", "入院時の栄養スクリーニングが実施されている", Y, {}),
        ("評価", "NST-03", "食事摂取量が記録されている", Y, {}),
        ("介入", "NST-04", "提案内容が診療録に反映されている", S, {"scale_max": 5}),
        ("所見", "NST-99", "所見（患者氏名は記載せず記録）", T, {"allow_na": False}),
    ]),
}


def create_samples(user=None, valid_from=None):
    """サンプルのラウンド種別・チェックリスト（第1版・公開済）を作成。既存コードはスキップ"""
    valid_from = valid_from or dt.date.today().replace(month=1, day=1) - dt.timedelta(days=365)
    created = []
    for i, (code, name, team, color, pii, desc) in enumerate(ROUND_TYPES):
        rt = RoundType.get_or_none(RoundType.code == code)
        if rt is None:
            rt = RoundType.create(code=code, name=name, team_name=team, color=color,
                                  contains_personal_info=pii, description=desc, sort=i)
        if Checklist.select().where(Checklist.round_type == rt).exists():
            continue
        clname, items = CHECKLISTS[code]
        cl = Checklist.create(round_type=rt, name=clname, description=SAMPLE_NOTE, is_sample=True)
        v = ChecklistVersion.create(checklist=cl, version_no=1, status="published", valid_from=valid_from,
                                    revision_note="初版（サンプル）", basis="院内マニュアル（版数を記入）",
                                    created_by=user, published_at=now())
        add_items(v, items)
        if code not in ("JOKU", "NST"):
            Assignment.create(checklist=cl, target_type="all")
        created.append(cl)
    return created


def add_items(version, items):
    for seq, (section, code, text, et, opts) in enumerate(items, 1):
        ChecklistItem.create(
            version=version, seq=seq, section=section, item_code=code, text=text, eval_type=et,
            scale_max=opts.get("scale_max", 5), pass_value=opts.get("pass_value"),
            num_min=opts.get("num_min"), num_max=opts.get("num_max"), unit=opts.get("unit", ""),
            photo_required=opts.get("photo", "none"), allow_na=opts.get("allow_na", True),
            guidance=opts.get("guidance", ""), basis=opts.get("basis", ""))
