# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 門王（monou.jp）and MedRound contributors
"""集計（遵守率・評価点・指摘状況）"""
import datetime as dt

from peewee import JOIN, Case, fn

from ..models import (Answer, ChecklistItem, Department, Finding, GoodPractice, Plan, Round,
                      RoundType)


def _round_q(start, end, round_type=None, department=None):
    q = Round.select().where(Round.conducted_on.between(start, end))
    if round_type:
        q = q.where(Round.round_type == round_type)
    if department:
        q = q.where(Round.department == department)
    return q


def _rate(ok, ng):
    return round(ok / (ok + ng) * 100, 1) if (ok or 0) + (ng or 0) else None


def by_group(start, end, group="department", round_type=None, department=None):
    field = {"department": Round.department, "round_type": Round.round_type}[group]
    q = (Round.select(field.alias("g"), fn.COUNT(Round.id).alias("n"), fn.SUM(Round.ok_count).alias("ok"),
                      fn.SUM(Round.ng_count).alias("ng"), fn.AVG(Round.score_avg).alias("score"))
         .where(Round.conducted_on.between(start, end)))
    if round_type:
        q = q.where(Round.round_type == round_type)
    if department:
        q = q.where(Round.department == department)
    q = q.group_by(field)
    model = Department if group == "department" else RoundType
    objs = {o.id: o for o in model.select()}
    rows = []
    for r in q.dicts():
        o = objs.get(r["g"])
        rows.append({"obj": o, "name": o.name if o else "（未設定）", "rounds": r["n"], "ok": r["ok"] or 0,
                     "ng": r["ng"] or 0, "rate": _rate(r["ok"] or 0, r["ng"] or 0),
                     "score": round(r["score"], 1) if r["score"] is not None else None,
                     "sort": getattr(o, "sort", 0) if o else 9999})
    rows.sort(key=lambda r: (r["sort"], r["name"]))
    return rows


def months_between(start, end):
    out = []
    y, m = start.year, start.month
    while (y, m) <= (end.year, end.month):
        out.append(f"{y:04d}-{m:02d}")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def monthly(start, end, group="round_type", round_type=None, department=None, limit_series=8):
    months = months_between(start, end)
    field = {"department": Round.department, "round_type": Round.round_type, "all": None}[group]
    ym = fn.strftime("%Y-%m", Round.conducted_on)
    cols = [ym.alias("ym"), fn.SUM(Round.ok_count).alias("ok"), fn.SUM(Round.ng_count).alias("ng"),
            fn.AVG(Round.score_avg).alias("score"), fn.COUNT(Round.id).alias("n")]
    if field is not None:
        cols.insert(0, field.alias("g"))
    q = Round.select(*cols).where(Round.conducted_on.between(start, end))
    if round_type:
        q = q.where(Round.round_type == round_type)
    if department:
        q = q.where(Round.department == department)
    q = q.group_by(*( [field, ym] if field is not None else [ym]))
    data = {}
    for r in q.dicts():
        data.setdefault(r.get("g"), {})[r["ym"]] = r
    if field is None:
        names = {None: "全体"}
    else:
        model = Department if group == "department" else RoundType
        names = {o.id: o.name for o in model.select()}
    series = []
    for g, md in sorted(data.items(), key=lambda kv: -sum(x["n"] for x in kv[1].values()))[:limit_series]:
        vals = [(_rate(md[m]["ok"] or 0, md[m]["ng"] or 0) if m in md else None) for m in months]
        series.append((names.get(g, "（未設定）"), vals))
    labels = [m[2:].replace("-", "/") for m in months]
    return labels, series


def by_item(start, end, round_type=None, department=None, checklist=None, limit=None):
    """項目別の遵守率（版をまたいで item_code で集約）"""
    key = fn.COALESCE(fn.NULLIF(ChecklistItem.item_code, ""), ChecklistItem.text)
    q = (Answer.select(key.alias("k"), fn.MAX(ChecklistItem.text).alias("txt"),
                       fn.MAX(ChecklistItem.section).alias("sec"),
                       fn.SUM(Case(None, [(Answer.result == "ok", 1)], 0)).alias("ok"),
                       fn.SUM(Case(None, [(Answer.result == "ng", 1)], 0)).alias("ng"),
                       fn.SUM(Case(None, [(Answer.result == "na", 1)], 0)).alias("na"),
                       fn.MAX(Round.round_type).alias("rt"))
         .join(Round, on=(Answer.round == Round.id))
         .switch(Answer).join(ChecklistItem, on=(Answer.item == ChecklistItem.id))
         .where(Round.conducted_on.between(start, end), Answer.result.in_(["ok", "ng", "na"])))
    if round_type:
        q = q.where(Round.round_type == round_type)
    if department:
        q = q.where(Round.department == department)
    if checklist:
        from ..models import ChecklistVersion
        q = q.join(ChecklistVersion, on=(ChecklistItem.version == ChecklistVersion.id)).where(
            ChecklistVersion.checklist == checklist)
    q = q.group_by(key)
    rts = {r.id: r for r in RoundType.select()}
    rows = []
    for r in q.dicts():
        rows.append({"code": r["k"], "text": r["txt"], "section": r["sec"], "ok": r["ok"], "ng": r["ng"],
                     "na": r["na"], "rate": _rate(r["ok"], r["ng"]), "round_type": rts.get(r["rt"])})
    rows.sort(key=lambda r: (r["rate"] if r["rate"] is not None else 101, -r["ng"]))
    return rows[:limit] if limit else rows


def finding_summary(start, end, round_type=None, department=None):
    q = Finding.select().where(fn.DATE(Finding.created_at).between(start, end))
    if round_type:
        q = q.where(Finding.round_type == round_type)
    if department:
        q = q.where(Finding.department == department)
    items = list(q)
    today = dt.date.today()
    s = {"total": len(items), "closed": 0, "open": 0, "reported": 0, "overdue": 0, "cancelled": 0,
         "ontime": 0, "days": []}
    for x in items:
        if x.status == "closed":
            s["closed"] += 1
            if x.closed_at and x.due_date and x.closed_at.date() <= x.due_date:
                s["ontime"] += 1
            if x.closed_at:
                s["days"].append((x.closed_at.date() - x.created_at.date()).days)
        elif x.status == "cancelled":
            s["cancelled"] += 1
        elif x.status == "reported":
            s["reported"] += 1
        else:
            s["open"] += 1
        if x.status in ("open", "returned", "reported") and x.due_date and x.due_date < today:
            s["overdue"] += 1
    valid = s["total"] - s["cancelled"]
    s["close_rate"] = round(s["closed"] / valid * 100, 1) if valid else None
    s["ontime_rate"] = round(s["ontime"] / s["closed"] * 100, 1) if s["closed"] else None
    s["avg_days"] = round(sum(s["days"]) / len(s["days"]), 1) if s["days"] else None
    return s


def plan_summary(start, end, round_type=None, department=None):
    q = Plan.select().where(Plan.planned_date.between(start, end))
    if round_type:
        q = q.where(Plan.round_type == round_type)
    if department:
        q = q.where(Plan.department == department)
    today = dt.date.today()
    total = done = missed = cancelled = upcoming = 0
    for p in q:
        if p.status == "cancelled":
            cancelled += 1
            continue
        total += 1
        if p.status == "done":
            done += 1
        elif p.planned_date < today:
            missed += 1
        else:
            upcoming += 1
    due = total - upcoming
    return {"total": total, "done": done, "missed": missed, "cancelled": cancelled, "upcoming": upcoming,
            "rate": round(done / due * 100, 1) if due else None}


def good_practices(start, end, round_type=None, department=None, shared_only=False, limit=50):
    q = (GoodPractice.select().join(Round).where(Round.conducted_on.between(start, end))
         .order_by(Round.conducted_on.desc()))
    if round_type:
        q = q.where(Round.round_type == round_type)
    if department:
        q = q.where(GoodPractice.department == department)
    if shared_only:
        q = q.where(GoodPractice.shared == True)  # noqa: E712
    return list(q.limit(limit))


def department_ranking_rows(rows):
    return [(r["name"], r["rate"], f'{r["rounds"]}回') for r in rows]


__all__ = ["by_group", "monthly", "by_item", "finding_summary", "plan_summary", "good_practices",
           "JOIN"]
