# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 門王（monou.jp）and MedRound contributors
"""デモ用ダミーデータ（架空の病院・人物・記録）

python manage.py demo で投入。デモモード（MEDROUND_DEMO=1）では一定時間ごとに自動で初期化。
デモアカウントのパスワードはすべて demo1234
"""
import datetime as dt
import random
import shutil
import struct
import zlib

from .. import auth, config, settings
from ..models import (ALL_MODELS, Answer, Assignment, Checklist, ChecklistVersion, Department, Finding,
                      FindingEvent, FindingReport, GoodPractice, Location, Plan, PlanMember, Round, RoundType, User, UserTeam,
                      db, init_db)
from . import findings as fsvc
from . import photos, samples, scoring

DEMO_PASSWORD = "demo1234"

DEPARTMENTS = [
    ("W3", "3階病棟（急性期）", "病棟"), ("W4", "4階病棟（急性期）", "病棟"), ("W5", "5階病棟（地域包括ケア）", "病棟"),
    ("OPD", "外来", "外来"), ("ER", "救急外来", "外来"), ("OR", "手術室", "中央部門"), ("DIA", "透析室", "中央部門"),
    ("RAD", "放射線科", "中央部門"), ("LAB", "臨床検査科", "中央部門"), ("PHA", "薬剤部", "中央部門"),
    ("REH", "リハビリテーション科", "中央部門"), ("NUT", "栄養科", "中央部門"), ("ADM", "事務部", "事務"),
]

LOC_TEMPLATES = {
    "病棟": [("NS", "ナースステーション", "area"), ("SH", "処置室", "room"), ("DU", "汚物処理室", "room"),
           ("EX", "非常口・避難経路", "area"), ("CART", "救急カート", "equipment"), ("FR", "薬品冷蔵庫", "equipment")],
    "外来": [("WA", "待合", "area"), ("SH", "処置室", "room"), ("EX", "非常口・避難経路", "area"),
           ("CART", "救急カート", "equipment")],
    "中央部門": [("MAIN", "作業室", "room"), ("EX", "非常口・避難経路", "area")],
    "事務": [("MAIN", "事務室", "room"), ("SV", "サーバ室", "room"), ("EX", "非常口・避難経路", "area")],
}

# login, name, role, dept, teams
USERS = [
    ("admin", "システム管理者", "admin", None, []),
    ("anzen", "山田 恵子（医療安全管理者）", "lead", None, ["ANZEN"]),
    ("ict", "佐藤 真理（感染管理認定看護師）", "lead", None, ["ICT"]),
    ("ict2", "鈴木 健太（ICT・臨床検査技師）", "rounder", "LAB", ["ICT"]),
    ("fire", "田中 誠（防火管理者）", "lead", "ADM", ["BOSAI", "5S"]),
    ("rounder", "高橋 由美（医療安全推進者）", "rounder", "W4", ["ANZEN", "5S"]),
    ("joku", "伊藤 直子（皮膚・排泄ケア）", "rounder", "W3", ["JOKU"]),
    ("nst", "渡辺 彩（管理栄養士）", "rounder", "NUT", ["NST"]),
    ("w3", "中村 裕子（3階病棟 師長）", "dept", "W3", []),
    ("w4", "小林 美穂（4階病棟 師長）", "dept", "W4", []),
    ("w5", "森 順子（5階病棟 師長）", "dept", "W5", []),
    ("opd", "吉田 恵美（外来 師長）", "dept", "OPD", []),
    ("pha", "松本 隆（薬剤部長）", "dept", "PHA", []),
    ("adm", "林 和也（事務部長）", "dept", "ADM", []),
    ("viewer", "井上 修（医療安全管理委員長）", "viewer", None, []),
]

FINDING_DETAILS = {
    "ANZ-02": "ハイリスク薬が一般薬と同じ棚に置かれていた",
    "ANZ-04": "救急カートの点検表の記載が月初で止まっていた",
    "ICT-01": "手指消毒剤が空のまま設置されていた",
    "ICT-05": "清潔物品と使用済み物品が同じワゴンに載っていた",
    "ICT-06": "シンク横に清潔物品が置かれ、水はねがあった",
    "ICT-07": "冷蔵庫の温度が記録上 9.2℃ の日があった",
    "ICT-08": "針捨て容器が規定量を超えていた",
    "FIRE-01": "非常口前に段ボール・物品が置かれていた",
    "FIRE-04": "消火器の前にワゴンが置かれていた",
    "FIRE-05": "防火扉の閉鎖範囲に車椅子が置かれていた",
    "FIRE-06": "ナースステーションでたこ足配線があった",
    "5S-02": "物品棚の定位置表示がなく、探す時間がかかる",
}
REPORT_TEXTS = [
    "部署会議で共有し、担当者を決めて毎日の確認項目に追加しました。",
    "物品の定位置を決め、表示ラベルを貼付しました。写真を添付します。",
    "勤務帯ごとのチェック表に追加し、師長が週1回確認する運用にしました。",
    "不要物品を撤去し、保管場所を変更しました。",
    "マニュアルを再周知し、新人・異動者向けに説明を行いました。",
]
GOOD_TEXTS = [
    "手指衛生のポスターを部署独自に作成し、実施率が上がっている",
    "救急カートの点検表が見やすく工夫されている",
    "物品の定位置表示が色分けされ、誰でも取り出せる",
    "インシデント事例の振り返りを毎朝のミーティングで実施している",
    "避難経路の確保について勤務交代時に声かけしている",
]


def _png(w, h, rgb, rgb2):
    raw = b""
    for yy in range(h):
        row = b"\x00"
        for xx in range(w):
            c = rgb if ((xx // 24 + yy // 24) % 2 == 0) else rgb2
            row += bytes(c)
        raw += row
    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def wipe():
    db.drop_tables(ALL_MODELS, safe=True)
    db.create_tables(ALL_MODELS, safe=True)
    if config.UPLOAD_DIR.exists():
        shutil.rmtree(config.UPLOAD_DIR, ignore_errors=True)
    config.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    settings.clear_cache()


def seed(keep_admin=None, months_back=9, deactivate_others=False):
    rnd = random.Random(20261020)
    admin_info = None
    if keep_admin is not None:
        admin_info = (keep_admin.login_id, keep_admin.name, keep_admin.password_hash)
    hospital = settings.get("hospital_name") if keep_admin is not None else "門王デモ総合病院"
    with db.atomic():
        wipe()
    with db.atomic():
        settings.set("hospital_name", hospital or "門王デモ総合病院")
        deps = {}
        for i, (code, name, cat) in enumerate(DEPARTMENTS):
            deps[code] = Department.create(code=code, name=name, category=cat, sort=i * 10)
        locs = {}
        for code, d in deps.items():
            for lc, ln, kind in LOC_TEMPLATES[d.category]:
                loc = Location.create(code=f"{code}-{lc}", name=f"{d.name.split('（')[0]} {ln}", department=d, kind=kind,
                                      floor=code[1] + "F" if code.startswith("W") else "1F",
                                      external_ref=(f"ME-{code}-{lc}" if kind == "equipment" else ""))
                locs.setdefault(code, []).append(loc)
        users = {}
        for lid, name, role, dcode, _ in USERS:
            if lid == "admin" and admin_info:
                u = User.create(login_id=admin_info[0], name=admin_info[1], password_hash=admin_info[2], role="admin")
            else:
                u = User.create(login_id=lid, name=name, role=role, department=deps.get(dcode),
                                password_hash=auth.hash_password(DEMO_PASSWORD))
            users[lid] = u
        start_valid = dt.date.today().replace(day=1) - dt.timedelta(days=31 * (months_back + 3))
        samples.create_samples(users["admin"], valid_from=start_valid)
        rts = {rt.code: rt for rt in RoundType.select()}
        for lid, _, _, _, teams in USERS:
            for t in teams:
                UserTeam.create(user=users[lid], round_type=rts[t])
        wards = [deps["W3"], deps["W4"], deps["W5"]]
        cls = {c.round_type.code: c for c in Checklist.select()}
        for code in ("JOKU", "NST"):
            for w in wards:
                Assignment.create(checklist=cls[code], target_type="department", department=w)

        # 感染対策チェック表を途中で改訂（版管理のデモ）：第2版で項目を追加
        ict_cl = cls["ICT"]
        v1 = ict_cl.current_version()
        rev_date = dt.date.today().replace(day=1) - dt.timedelta(days=62)
        rev_date = rev_date.replace(day=1)
        v1.valid_to = rev_date - dt.timedelta(days=1)
        v1.status = "retired"
        v1.save()
        v2 = ChecklistVersion.create(checklist=ict_cl, version_no=2, status="published", valid_from=rev_date,
                                     revision_note="手指衛生の5つのタイミングの観察項目を追加（サンプル）",
                                     basis="院内感染対策マニュアル 第○版", created_by=users["ict"], published_at=dt.datetime.now())
        items = [(it.section, it.item_code, it.text, it.eval_type,
                  {"scale_max": it.scale_max, "num_min": it.num_min, "num_max": it.num_max, "unit": it.unit,
                   "photo": it.photo_required, "allow_na": it.allow_na, "guidance": it.guidance})
                 for it in v1.ordered_items()]
        items.insert(2, ("手指衛生", "ICT-09", "患者に触れる前の手指衛生が実施されている（観察）", "yesno", {}))
        samples.add_items(v2, items)

        # 計画（年間）
        today = dt.date.today()
        first = (today.replace(day=1) - dt.timedelta(days=31 * months_back)).replace(day=1)
        from ..web import fiscal_range, fiscal_year_of
        _, fy_end = fiscal_range(fiscal_year_of(today))
        months = []
        d = first
        while d <= fy_end:
            months.append(d)
            d = (d.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
        others = [deps[c] for c in ("OPD", "ER", "OR", "DIA", "RAD", "LAB", "PHA", "REH", "NUT", "ADM")]
        plan_specs = []  # (rt_code, dept, location, date, leader, members)
        for mi, m in enumerate(months):
            def day(n):
                dd = m.replace(day=min(n, 28))
                while dd.weekday() >= 5:
                    dd += dt.timedelta(days=1)
                return dd
            for k, dpt in enumerate([wards[mi % 3], others[mi % len(others)]]):
                plan_specs.append(("ANZEN", dpt, None, day(8 + k * 7), "anzen", ["rounder"]))
            for k, dpt in enumerate(wards + [deps["OPD"]]):
                plan_specs.append(("ICT", dpt, None, day(12 + k), "ict", ["ict2"]))
            for k, dpt in enumerate([others[(mi * 2) % len(others)], others[(mi * 2 + 1) % len(others)]]):
                ex = [x for x in locs[[c for c, v in deps.items() if v == dpt][0]] if x.code.endswith("-EX")]
                plan_specs.append(("BOSAI", dpt, ex[0] if ex else None, day(20 + k), "fire", []))
            if mi % 3 == 0:
                for k, dpt in enumerate(wards + others[:3]):
                    plan_specs.append(("5S", dpt, None, day(3 + k), "fire", ["rounder"]))
            for k, dpt in enumerate(wards):
                plan_specs.append(("JOKU", dpt, None, day(5 + k * 7), "joku", []))
                plan_specs.append(("NST", dpt, None, day(14 + k * 3), "nst", []))

        weak = {d.id: rnd.uniform(0.04, 0.22) for d in deps.values()}
        demo_imgs = [_png(320, 240, (210, 220, 230), (150, 170, 190)), _png(320, 240, (230, 220, 200), (190, 170, 140)),
                     _png(320, 240, (210, 230, 210), (150, 190, 150))]
        photo_budget = [40]
        for code, dpt, loc, pd, leader, members in plan_specs:
            rt = rts[code]
            cl = cls[code]
            p = Plan.create(round_type=rt, checklist=cl, department=dpt, location=loc, planned_date=pd,
                            leader=users[leader], created_by=users[leader])
            for mm in members:
                PlanMember.create(plan=p, user=users[mm])
            if pd >= today:
                continue
            if rnd.random() < 0.07 and (today - pd).days < 75:
                continue  # 実施漏れのまま
            if rnd.random() < 0.02:
                p.status, p.cancel_reason = "cancelled", "感染対策上の理由で延期"
                p.save()
                continue
            cdate = pd + dt.timedelta(days=rnd.choice([0, 0, 0, 1, 2]))
            if cdate >= today:
                cdate = pd
            v = cl.current_version(cdate)
            _make_round(rnd, p, v, rt, dpt, loc, cdate, users[leader], [users[x] for x in members], weak,
                        (today - cdate).days, users, demo_imgs, photo_budget)
            p.status = "done"
            p.save()
        # ラウンド外の随時指摘
        fsvc.create(round_type=rts["BOSAI"], department=deps["RAD"], title="CT室前の廊下に搬送用ストレッチャーが常時置かれている",
                    detail="夜間巡視で確認。避難経路の有効幅が狭くなっている", severity="high",
                    due_date=today + dt.timedelta(days=5), user=users["fire"], notify_dept=False)
        if keep_admin is not None and deactivate_others:
            _deactivate_demo_users(keep_admin)
    return users


def _make_round(rnd, plan, v, rt, dpt, loc, cdate, leader, members, weak, age, users, imgs, photo_budget):
    improve = max(0.35, 1 - (270 - min(age, 270)) / 270 * 0.55)  # 最近ほど改善傾向
    r = Round.create(plan=plan, checklist_version=v, round_type=rt, department=dpt, location=loc, conducted_on=cdate,
                     started_at=dt.datetime.combine(cdate, dt.time(14, rnd.randint(0, 50))),
                     submitted_at=dt.datetime.combine(cdate, dt.time(15, rnd.randint(0, 59))), leader=leader,
                     members_text="、".join(m.name.split("（")[0] for m in members), created_by=leader)
    ans_objs = []
    for it in v.ordered_items():
        base_ng = weak[dpt.id] * improve * (1.6 if it.item_code in FINDING_DETAILS else 0.7)
        val, na, comment = None, False, ""
        if it.allow_na and rnd.random() < 0.04:
            na = True
        elif it.eval_type == "yesno":
            val = "ng" if rnd.random() < base_ng else "ok"
        elif it.eval_type == "scale":
            score = it.scale_max - (rnd.random() < base_ng * 2.2) * rnd.randint(2, 3) - (rnd.random() < 0.4)
            val = str(max(1, score))
        elif it.eval_type == "number":
            if it.num_max is not None:
                val = str(round(rnd.uniform(3.0, 7.5) if rnd.random() > base_ng else rnd.uniform(8.3, 10.5), 1))
            elif it.unit.startswith("mL"):
                val = str(round(rnd.uniform(6, 22), 1))
            else:
                val = str(rnd.randint(0, 6))
        else:
            val = rnd.choice(["", "", "特記事項なし", "前回指摘事項は改善されていた", "夜勤帯の運用を確認したい"])
        res, num, txt = scoring.evaluate(it, val, na)
        if res == "ng":
            comment = FINDING_DETAILS.get(it.item_code, "基準を満たしていない状況が見られた")
        good = res == "ok" and rnd.random() < 0.025
        if good:
            comment = rnd.choice(GOOD_TEXTS)
        a = Answer.create(round=r, item=it, value_text=txt, value_num=num, result=res, comment=comment, good=good)
        a.item = it
        ans_objs.append(a)
        if good:
            GoodPractice.create(round=r, answer=a, department=dpt, text=comment, shared=rnd.random() < 0.5)
        if res == "ng":
            if photo_budget[0] > 0 and it.photo_required != "none":
                photos.save_bytes(rnd.choice(imgs), user=leader, round=r, answer=a)
                photo_budget[0] -= 1
            sev = "high" if it.item_code.startswith("FIRE-0") and rnd.random() < 0.4 else rnd.choice(["mid", "mid", "low"])
            x = fsvc.create(round_type=rt, department=dpt, location=loc, rnd=r, answer=a, title=it.text,
                            detail=comment, severity=sev, due_date=fsvc.default_due(sev, cdate), user=leader,
                            notify_dept=False)
            x.created_at = dt.datetime.combine(cdate, dt.time(15, 30))
            x.save()
            FindingEvent.update(at=x.created_at).where(FindingEvent.finding == x).execute()
            _progress_finding(rnd, x, age, users, dpt, leader, imgs, photo_budget)
    if rnd.random() < 0.12:
        txt = rnd.choice(GOOD_TEXTS)
        r.good_summary = txt
        GoodPractice.create(round=r, department=dpt, text=txt, shared=rnd.random() < 0.6)
    r.summary = rnd.choice(["全体的に良好。前回指摘事項は改善されていた。", "一部改善が必要な項目あり。期限までに報告をお願いします。",
                            "整理整頓が進んでいる。継続をお願いします。", "繁忙時間帯のため短時間で実施。"])
    r.ok_count, r.ng_count, r.na_count, r.compliance, r.score_avg = scoring.round_stats(ans_objs)
    r.save()


def _progress_finding(rnd, x, age, users, dpt, reviewer, imgs, photo_budget):
    mgr = User.select().where(User.department == dpt, User.role == "dept").first() or users["admin"]
    created = x.created_at
    if age > 40 or (age > 12 and rnd.random() < 0.6):
        if rnd.random() < 0.06 and age < 120:
            return  # 長期未対応（期限超過）
        rep_at = created + dt.timedelta(days=rnd.randint(3, 20))
        rep = FindingReport.create(finding=x, content=rnd.choice(REPORT_TEXTS), completed_on=rep_at.date(),
                                   reported_by=mgr, reported_at=rep_at)
        if photo_budget[0] > 0 and rnd.random() < 0.4:
            photos.save_bytes(rnd.choice(imgs), user=mgr, report=rep)
            photo_budget[0] -= 1
        fsvc.event(x, mgr, "改善報告", rep.content, at=rep_at)
        if age > 18 or rnd.random() < 0.5:
            if rnd.random() < 0.1:
                rep.review, rep.review_comment = "returned", "写真で改善状況が確認できないため、再度報告をお願いします"
                rep.reviewed_by, rep.reviewed_at = reviewer, rep_at + dt.timedelta(days=2)
                rep.save()
                x.status = "returned"
                fsvc.event(x, reviewer, "差戻し", rep.review_comment, at=rep.reviewed_at)
            else:
                rep.review, rep.reviewed_by = "approved", reviewer
                rep.reviewed_at = rep_at + dt.timedelta(days=rnd.randint(1, 4))
                rep.save()
                x.status, x.closed_at, x.closed_by = "closed", rep.reviewed_at, reviewer
                fsvc.event(x, reviewer, "承認（完了）", "", at=rep.reviewed_at)
        else:
            x.status = "reported"
        x.save()


def _deactivate_demo_users(keep_admin):
    User.update(active=False).where(User.login_id != keep_admin.login_id).execute()


def reset():
    init_db(config.DB_PATH)
    seed()
    from . import findings  # noqa: F401
    print("[MedRound] demo data reset", dt.datetime.now())
