# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 門王（monou.jp）and MedRound contributors
"""分析・委員会報告・監査用出力・連携API"""
import datetime as dt
import hmac
import io
import json
import zipfile

from bottle import HTTPResponse, request, response

from .. import auth, settings
from ..auth import audit, require
from ..models import (Answer, ChecklistItem, Department, Finding, FindingReport, GoodPractice, Plan, Round,
                      RoundType)
from ..services import analytics, charts, csvio
from ..services import findings as fsvc
from ..web import app, fiscal_range, fiscal_year_of, parse_date, q, render, to_int


def _period():
    today = dt.date.today()
    fy = fiscal_year_of(today)
    s0, e0 = fiscal_range(fy)
    preset = q("preset")
    if preset == "lastmonth":
        e = today.replace(day=1) - dt.timedelta(days=1)
        s = e.replace(day=1)
    elif preset == "thismonth":
        s, e = today.replace(day=1), today
    elif preset == "lastfy":
        s, e = fiscal_range(fy - 1)
    elif preset == "half":
        s, e = today - dt.timedelta(days=182), today
    else:
        s, e = parse_date(q("from"), s0), parse_date(q("to"), min(e0, today) if s0 <= today else e0)
    if s > e:
        s, e = e, s
    return s, e


def _filters():
    return to_int(q("round_type")), to_int(q("department"))


def _common():
    return {"round_types": list(RoundType.select().order_by(RoundType.sort)),
            "departments": list(Department.select().order_by(Department.sort))}


@app.get("/reports")
@require("report.view")
def report_dashboard():
    s, e = _period()
    rt, dep = _filters()
    target = settings.get_int("compliance_target", 90)
    by_dep = analytics.by_group(s, e, "department", rt, dep)
    by_type = analytics.by_group(s, e, "round_type", rt, dep)
    group = "department" if rt else "round_type"
    labels, series = analytics.monthly(s, e, group, rt, dep, limit_series=6)
    items = analytics.by_item(s, e, rt, dep)
    ctx = dict(
        s=s, e=e, rt=rt, dep=dep, target=target, by_dep=by_dep, by_type=by_type,
        dep_chart=charts.hbar_chart([(r["name"], r["rate"], "") for r in by_dep], target=target),
        type_chart=charts.hbar_chart([(r["name"], r["rate"], "") for r in by_type], target=target),
        trend_chart=charts.line_chart(labels, series, target=target),
        trend_group="部署別" if rt else "ラウンド種別",
        worst=[i for i in items if i["rate"] is not None][:15],
        fsum=analytics.finding_summary(s, e, rt, dep), psum=analytics.plan_summary(s, e, rt, dep),
        repeats=fsvc.repeat_items(dep)[:10], **_common())
    return render("reports/dashboard.html", **ctx)


@app.get("/reports/items")
@require("report.view")
def report_items():
    s, e = _period()
    rt, dep = _filters()
    rows = analytics.by_item(s, e, rt, dep)
    return render("reports/items.html", s=s, e=e, rt=rt, dep=dep, rows=rows,
                  target=settings.get_int("compliance_target", 90), **_common())


@app.get("/reports/matrix")
@require("report.view")
def report_matrix():
    """部署 × 月 の遵守率ヒートマップ"""
    s, e = _period()
    rt, _ = _filters()
    months = analytics.months_between(s, e)
    from peewee import fn
    ym = fn.strftime("%Y-%m", Round.conducted_on)
    qy = (Round.select(Round.department, ym.alias("ym"), fn.SUM(Round.ok_count).alias("ok"),
                       fn.SUM(Round.ng_count).alias("ng"))
          .where(Round.conducted_on.between(s, e)).group_by(Round.department, ym))
    if rt:
        qy = qy.where(Round.round_type == rt)
    data = {}
    for r in qy.dicts():
        tot = (r["ok"] or 0) + (r["ng"] or 0)
        data.setdefault(r["department"], {})[r["ym"]] = round((r["ok"] or 0) / tot * 100, 1) if tot else None
    deps = [d for d in Department.select().order_by(Department.sort) if d.id in data]
    return render("reports/matrix.html", s=s, e=e, rt=rt, months=months, deps=deps, data=data,
                  target=settings.get_int("compliance_target", 90), **_common())


def _committee_data(s, e, rt, dep):
    target = settings.get_int("compliance_target", 90)
    by_dep = analytics.by_group(s, e, "department", rt, dep)
    by_type = analytics.by_group(s, e, "round_type", rt, dep)
    labels, series = analytics.monthly(s, e, "department" if rt else "round_type", rt, dep, limit_series=6)
    fq = Finding.select().where(Finding.created_at.between(dt.datetime.combine(s, dt.time()),
                                                           dt.datetime.combine(e, dt.time.max)))
    if rt:
        fq = fq.where(Finding.round_type == rt)
    if dep:
        fq = fq.where(Finding.department == dep)
    open_all = Finding.select().where(Finding.status.in_(["open", "returned", "reported"]))
    if rt:
        open_all = open_all.where(Finding.round_type == rt)
    if dep:
        open_all = open_all.where(Finding.department == dep)
    return dict(
        s=s, e=e, target=target, by_dep=by_dep, by_type=by_type,
        rt_obj=RoundType.get_or_none(RoundType.id == rt) if rt else None,
        dep_obj=Department.get_or_none(Department.id == dep) if dep else None,
        trend_chart=charts.line_chart(labels, series, target=target, height=200),
        dep_chart=charts.hbar_chart([(r["name"], r["rate"], "") for r in by_dep], target=target),
        worst=[i for i in analytics.by_item(s, e, rt, dep) if i["rate"] is not None and i["ng"]][:10],
        fsum=analytics.finding_summary(s, e, rt, dep), psum=analytics.plan_summary(s, e, rt, dep),
        major=list(fq.where(Finding.severity == "high").order_by(Finding.created_at)),
        open_list=list(open_all.order_by(Finding.due_date)),
        repeats=[x for x in fsvc.repeat_items(dep) if not rt or (x["round_type"] and x["round_type"].id == rt)][:10],
        goods=analytics.good_practices(s, e, rt, dep, shared_only=False, limit=12),
        rounds_n=analytics._round_q(s, e, rt, dep).count(),
    )


@app.get("/reports/committee")
@require("report.view")
def report_committee():
    s, e = _period()
    rt, dep = _filters()
    audit("print", "report", "committee", f"{s}〜{e} rt={rt} dep={dep}")
    return render("reports/committee.html", rt=rt, dep=dep, **_committee_data(s, e, rt, dep), **_common())


@app.get("/reports/audit")
@require("report.view")
def report_audit():
    """監査・第三者評価向け：実施記録と改善記録の一括出力（印刷用）"""
    s, e = _period()
    rt, dep = _filters()
    rq = Round.select().where(Round.conducted_on.between(s, e)).order_by(Round.round_type, Round.conducted_on)
    if rt:
        rq = rq.where(Round.round_type == rt)
    if dep:
        rq = rq.where(Round.department == dep)
    rounds = list(rq)
    rids = [r.id for r in rounds] or [0]
    findings = list(Finding.select().where(Finding.round.in_(rids)).order_by(Finding.no))
    reps = {}
    for rp in FindingReport.select().where(FindingReport.finding.in_([x.id for x in findings] or [0])).order_by(FindingReport.id):
        reps.setdefault(rp.finding_id, []).append(rp)
    ng = {}
    for a in (Answer.select(Answer, ChecklistItem).join(ChecklistItem)
              .where(Answer.round.in_(rids), Answer.result == "ng")):
        ng.setdefault(a.round_id, []).append(a)
    pq = Plan.select().where(Plan.planned_date.between(s, e))
    if rt:
        pq = pq.where(Plan.round_type == rt)
    if dep:
        pq = pq.where(Plan.department == dep)
    audit("print", "report", "audit", f"{s}〜{e} rounds={len(rounds)} findings={len(findings)}")
    return render("reports/audit.html", s=s, e=e, rt=rt, dep=dep, rounds=rounds, findings=findings, reps=reps,
                  ng=ng, psum=analytics.plan_summary(s, e, rt, dep), plans=list(pq.order_by(Plan.planned_date)),
                  rt_obj=RoundType.get_or_none(RoundType.id == rt) if rt else None, **_common())


@app.get("/reports/audit.zip")
@require("report.view")
def report_audit_zip():
    s, e = _period()
    rt, dep = _filters()
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, (header, rows) in csvio.audit_tables(s, e, rt, dep).items():
            z.writestr(f"{name}.csv", csvio.to_csv_bytes(header, rows))
        z.writestr("README.txt", (f"MedRound 監査用データ\r\n期間: {s} 〜 {e}\r\n出力日時: {dt.datetime.now():%Y-%m-%d %H:%M}\r\n"
                                  "rounds.csv=実施記録 / answers.csv=回答明細 / findings.csv=指摘 / reports.csv=改善報告 / "
                                  "plans.csv=計画\r\n文字コード: UTF-8（BOM付き、Excelでそのまま開けます）\r\n").encode("utf-8-sig"))
    audit("export", "report", "audit.zip", f"{s}〜{e}")
    response.content_type = "application/zip"
    response.set_header("Content-Disposition", f'attachment; filename="medround_audit_{s:%Y%m%d}_{e:%Y%m%d}.zip"')
    return buf.getvalue()


# ------------------------------------------------------------------ 連携 API（委員会運営システム等）
def _api_auth():
    key = settings.get("api_key") or ""
    given = request.headers.get("X-API-Key", "")
    if key and given and hmac.compare_digest(key, given):
        return True
    u = auth.current_user()
    return bool(u and auth.can(u, "report.view"))


@app.get("/api/v1/committee-report")
def api_committee():
    if not _api_auth():
        return HTTPResponse(json.dumps({"error": "unauthorized"}), status=401,
                            headers={"Content-Type": "application/json"})
    s, e = _period()
    rt, dep = _filters()
    d = _committee_data(s, e, rt, dep)
    audit("export", "api", "committee-report", f"{s}〜{e}")
    out = {
        "hospital": settings.get("hospital_name"), "period": {"from": s.isoformat(), "to": e.isoformat()},
        "round_type": d["rt_obj"].name if d["rt_obj"] else None,
        "rounds": d["rounds_n"], "plan": d["psum"],
        "compliance_by_department": [{k: r[k] for k in ("name", "rounds", "ok", "ng", "rate", "score")} for r in d["by_dep"]],
        "compliance_by_round_type": [{k: r[k] for k in ("name", "rounds", "ok", "ng", "rate", "score")} for r in d["by_type"]],
        "findings": {k: v for k, v in d["fsum"].items() if k != "days"},
        "low_items": [{"code": i["code"], "text": i["text"], "rate": i["rate"], "ng": i["ng"]} for i in d["worst"]],
        "repeats": [{"department": x["department"].name if x["department"] else None, "item": x["text"],
                     "count": x["count"]} for x in d["repeats"]],
        "good_practices": [{"date": g.round.conducted_on.isoformat(), "department": g.department.name if g.department else None,
                            "text": g.text} for g in d["goods"]],
        "generated_at": dt.datetime.now().isoformat(timespec="seconds"),
    }
    return HTTPResponse(json.dumps(out, ensure_ascii=False, indent=1), headers={"Content-Type": "application/json; charset=utf-8"})


@app.get("/api/v1/findings")
def api_findings():
    if not _api_auth():
        return HTTPResponse(json.dumps({"error": "unauthorized"}), status=401, headers={"Content-Type": "application/json"})
    qy = Finding.select().order_by(Finding.id.desc()).limit(1000)
    if q("status"):
        qy = qy.where(Finding.status == q("status"))
    out = [{"no": x.no, "status": x.status, "round_type": x.round_type.name,
            "department": x.department.name if x.department else None, "title": x.title, "severity": x.severity,
            "due_date": x.due_date.isoformat() if x.due_date else None,
            "created_at": x.created_at.isoformat(), "closed_at": x.closed_at.isoformat() if x.closed_at else None}
           for x in qy]
    return HTTPResponse(json.dumps(out, ensure_ascii=False), headers={"Content-Type": "application/json; charset=utf-8"})


__all__ = ["GoodPractice"]
