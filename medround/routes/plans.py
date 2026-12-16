# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 門王（monou.jp）and MedRound contributors
"""ラウンド計画（年間・月間）と実施漏れ"""
import calendar
import datetime as dt

from bottle import HTTPError, request

from ..auth import audit, current_user, require
from ..models import (PLAN_STATUS, Checklist, Department, Location, Plan, PlanMember, RoundType, User, db)
from ..services import notify
from ..web import (app, back, f, fiscal_range, fiscal_year_of, flist, month_range, parse_date, q, render,
                   to_int)


def _form_ctx():
    return {
        "round_types": list(RoundType.select().where(RoundType.active == True).order_by(RoundType.sort)),  # noqa: E712
        "checklists": list(Checklist.select().where(Checklist.active == True).order_by(Checklist.round_type, Checklist.id)),  # noqa: E712
        "departments": list(Department.select().where(Department.active == True).order_by(Department.sort)),  # noqa: E712
        "locations": list(Location.select().where(Location.active == True).order_by(Location.code)),  # noqa: E712
        "users": list(User.select().where(User.active == True, User.role.in_(["admin", "lead", "rounder"]))  # noqa: E712
                      .order_by(User.name)),
    }


@app.get("/plans")
@require("view_all")
def plan_month():
    today = dt.date.today()
    ym = q("month") or today.strftime("%Y-%m")
    try:
        y, m = [int(x) for x in ym.split("-")]
        start, end = month_range(y, m)
    except Exception:
        y, m = today.year, today.month
        start, end = month_range(y, m)
    qy = Plan.select().where(Plan.planned_date.between(start, end)).order_by(Plan.planned_date, Plan.round_type)
    rt = to_int(q("round_type"))
    if rt:
        qy = qy.where(Plan.round_type == rt)
    if q("mine") == "1":
        u = current_user()
        ids = [pm.plan_id for pm in PlanMember.select().where(PlanMember.user == u)]
        qy = qy.where((Plan.leader == u) | (Plan.id.in_(ids or [0])))
    plans = list(qy)
    by_day = {}
    for p in plans:
        by_day.setdefault(p.planned_date, []).append(p)
    cal = calendar.Calendar(firstweekday=0).monthdatescalendar(y, m)
    prev_m = (start - dt.timedelta(days=1)).strftime("%Y-%m")
    next_m = (end + dt.timedelta(days=1)).strftime("%Y-%m")
    return render("plans/month.html", plans=plans, by_day=by_day, cal=cal, y=y, m=m, prev_m=prev_m, next_m=next_m,
                  rt=rt, mine=q("mine"), round_types=_form_ctx()["round_types"], status_labels=PLAN_STATUS)


@app.get("/plans/year")
@require("view_all")
def plan_year():
    fy = to_int(q("fy")) or fiscal_year_of(dt.date.today())
    start, end = fiscal_range(fy)
    rt = to_int(q("round_type"))
    qy = Plan.select().where(Plan.planned_date.between(start, end))
    if rt:
        qy = qy.where(Plan.round_type == rt)
    months = []
    d = start
    while d <= end:
        months.append((d.year, d.month))
        d = (d.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
    matrix = {}
    for p in qy:
        key = (p.round_type_id, p.department_id or 0, p.location_id or 0)
        cell = matrix.setdefault(key, {"rt": p.round_type, "label": p.target_label, "m": {}})
        c = cell["m"].setdefault((p.planned_date.year, p.planned_date.month), {"planned": 0, "done": 0, "missed": 0, "cancelled": 0, "plans": []})
        if p.status == "done":
            c["done"] += 1
        elif p.status == "cancelled":
            c["cancelled"] += 1
        elif p.is_missed:
            c["missed"] += 1
        else:
            c["planned"] += 1
        c["plans"].append(p)
    rows = sorted(matrix.values(), key=lambda r: (r["rt"].sort, r["label"]))
    return render("plans/year.html", fy=fy, months=months, rows=rows, rt=rt,
                  round_types=_form_ctx()["round_types"])


@app.get("/plans/new")
@app.get("/plans/<pid:int>")
@require("view_all")
def plan_form(pid=None):
    p = Plan.get_or_none(Plan.id == pid) if pid else None
    if pid and not p:
        raise HTTPError(404)
    member_ids = {pm.user_id for pm in p.members} if p else set()
    return render("plans/form.html", p=p, member_ids=member_ids, d=parse_date(q("date")),
                  **_form_ctx())


@app.post("/plans/save")
@require("plan.edit")
def plan_save():
    pid = to_int(f("id"))
    p = Plan.get_by_id(pid) if pid else Plan(created_by=current_user())
    rt = to_int(f("round_type"))
    d = parse_date(f("planned_date"))
    if not rt or not d:
        back(f"/plans/{pid}" if pid else "/plans/new", "ラウンド種別と予定日は必須です", "err")
    p.round_type = rt
    p.checklist = to_int(f("checklist")) or None
    p.department = to_int(f("department")) or None
    p.location = to_int(f("location")) or None
    p.planned_date = d
    p.leader = to_int(f("leader")) or None
    p.note = f("note")
    with db.atomic():
        p.save()
        PlanMember.delete().where(PlanMember.plan == p).execute()
        for uid in flist("members"):
            if to_int(uid):
                PlanMember.create(plan=p, user=to_int(uid))
    audit("update" if pid else "create", "plan", p.id, f"{p.planned_date} {p.target_label}")
    back(f"/plans?month={d:%Y-%m}", "計画を保存しました")


@app.post("/plans/<pid:int>/cancel")
@require("plan.edit")
def plan_cancel(pid):
    p = Plan.get_by_id(pid)
    if p.status == "done":
        back(f"/plans/{pid}", "実施済みの計画は中止にできません", "err")
    p.status = "cancelled" if f("undo") != "1" else "planned"
    p.cancel_reason = f("reason") if f("undo") != "1" else ""
    p.save()
    audit("update", "plan", pid, f"状態: {p.status_label} {p.cancel_reason}")
    back(f"/plans?month={p.planned_date:%Y-%m}", "計画を更新しました")


@app.post("/plans/<pid:int>/delete")
@require("plan.edit")
def plan_delete(pid):
    p = Plan.get_by_id(pid)
    if p.rounds.count():
        back(f"/plans/{pid}", "実施記録がある計画は削除できません（中止にしてください）", "err")
    ym = p.planned_date.strftime("%Y-%m")
    audit("delete", "plan", pid, f"{p.planned_date} {p.target_label}")
    p.delete_instance(recursive=True)
    back(f"/plans?month={ym}", "計画を削除しました")


# ------------------------------------------------------------------ 一括作成（年間計画）
def _nth_weekday(y, m, nth, wd):
    days = [d for d in calendar.Calendar().itermonthdates(y, m) if d.month == m and d.weekday() == wd]
    if nth == -1:
        return days[-1]
    return days[min(nth, len(days)) - 1]


@app.route("/plans/bulk", method=["GET", "POST"])
@require("plan.edit")
def plan_bulk():
    fy = to_int(f("fy") or q("fy")) or fiscal_year_of(dt.date.today())
    if request.method == "POST":
        rt = to_int(f("round_type"))
        deps = [to_int(x) for x in flist("departments") if to_int(x)]
        locs = [to_int(x) for x in flist("locations") if to_int(x)]
        months = [to_int(x) for x in flist("months") if to_int(x)]
        if not rt or not months or not (deps or locs):
            back("/plans/bulk", "ラウンド種別・対象・月を選んでください", "err")
        start, end = fiscal_range(fy)
        mode = f("mode")
        day = max(1, min(28, to_int(f("day"), 10)))
        nth, wd = to_int(f("nth"), 2), to_int(f("weekday"), 2)
        rotate = f("rotate") == "1"
        targets = [("d", x) for x in deps] + [("l", x) for x in locs]
        created = 0
        members = [to_int(x) for x in flist("members") if to_int(x)]
        with db.atomic():
            for mi, mo in enumerate(months):
                y = start.year if mo >= start.month else start.year + 1
                if start.month == 1:
                    y = start.year
                base = dt.date(y, mo, day) if mode == "day" else _nth_weekday(y, mo, nth, wd)
                if rotate:  # 対象を月ごとに順番に回す（毎月1部署ずつ等）
                    tlist = [targets[mi % len(targets)]]
                else:
                    tlist = targets
                for ti, (kind, tid) in enumerate(tlist):
                    d = base
                    if f("spread") == "1" and not rotate:  # 同じ月の対象を平日に1日ずつずらす
                        d = base
                        for _ in range(ti):
                            d += dt.timedelta(days=1)
                            while d.weekday() >= 5:
                                d += dt.timedelta(days=1)
                    p = Plan.create(round_type=rt, checklist=to_int(f("checklist")) or None,
                                    department=(tid if kind == "d" else (Location.get_by_id(tid).department_id)),
                                    location=(tid if kind == "l" else None), planned_date=d,
                                    leader=to_int(f("leader")) or None, note=f("note"), created_by=current_user())
                    for uid in members:
                        PlanMember.create(plan=p, user=uid)
                    created += 1
        audit("create", "plan", "", f"年間計画を一括作成 {created}件（{fy}年度）")
        back(f"/plans/year?fy={fy}&round_type={rt}", f"{created}件の計画を作成しました")
    start, _ = fiscal_range(fy)
    month_order = [((start.month - 1 + i) % 12) + 1 for i in range(12)]
    return render("plans/bulk.html", fy=fy, month_order=month_order, **_form_ctx())


# ------------------------------------------------------------------ 実施漏れ
@app.get("/plans/missed")
@require("view_all")
def plan_missed():
    today = dt.date.today()
    qy = Plan.select().where(Plan.status == "planned", Plan.planned_date < today).order_by(Plan.planned_date)
    rt = to_int(q("round_type"))
    if rt:
        qy = qy.where(Plan.round_type == rt)
    soon = list(Plan.select().where(Plan.status == "planned",
                                    Plan.planned_date.between(today, today + dt.timedelta(days=7)))
                .order_by(Plan.planned_date))
    return render("plans/missed.html", items=list(qy), soon=soon, rt=rt, round_types=_form_ctx()["round_types"])


@app.post("/plans/remind")
@require("plan.edit")
def plan_remind():
    ids = [to_int(x) for x in flist("ids") if to_int(x)]
    n = 0
    for p in Plan.select().where(Plan.id.in_(ids or [0])):
        users = [p.leader] + [pm.user for pm in p.members]
        msg = (f"【実施漏れ】{p.planned_date:%m/%d}予定の{p.round_type.name}（{p.target_label}）が未実施です"
               if p.is_missed else f"【予定】{p.planned_date:%m/%d} {p.round_type.name}（{p.target_label}）")
        n += len(notify.notify([u for u in users if u], msg, link=f"/rounds/start?plan={p.id}", kind="remind"))
    audit("notify", "plan", ",".join(map(str, ids)), f"リマインド送信 {n}件")
    back("/plans/missed", f"{n}件のリマインドを送信しました")
