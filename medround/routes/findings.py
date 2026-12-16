# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 門王（monou.jp）and MedRound contributors
"""指摘事項と改善報告"""
import datetime as dt

from bottle import HTTPError, request

from .. import auth
from ..auth import audit, current_user, login_required, require
from ..models import (FINDING_STATUS, SEVERITY, Department, Finding, FindingReport, Location, Photo, RoundType)
from ..services import findings as fsvc
from ..services import notify, photos
from ..web import Pager, app, back, f, flist, parse_date, q, render, safe_local_path, to_int

ACTIVE = ["open", "returned", "reported"]


def _visible(u):
    qy = Finding.select()
    if not auth.can(u, "view_all"):
        qy = qy.where(Finding.department == (u.department_id or 0))
    return qy


def _filtered():
    u = current_user()
    qy = _visible(u)
    st = q("status", "active")
    if st == "active":
        qy = qy.where(Finding.status.in_(ACTIVE))
    elif st in FINDING_STATUS:
        qy = qy.where(Finding.status == st)
    if q("overdue") == "1":
        qy = qy.where(Finding.status.in_(ACTIVE), Finding.due_date < dt.date.today())
    for key, field in (("department", Finding.department), ("round_type", Finding.round_type)):
        if to_int(q(key)):
            qy = qy.where(field == to_int(q(key)))
    if q("severity") in SEVERITY:
        qy = qy.where(Finding.severity == q("severity"))
    if q("kw"):
        kw = q("kw")
        qy = qy.where(Finding.title.contains(kw) | Finding.no.contains(kw) | Finding.detail.contains(kw))
    d1, d2 = parse_date(q("from")), parse_date(q("to"))
    if d1:
        qy = qy.where(Finding.created_at >= dt.datetime.combine(d1, dt.time()))
    if d2:
        qy = qy.where(Finding.created_at < dt.datetime.combine(d2 + dt.timedelta(days=1), dt.time()))
    return qy


@app.get("/findings")
@login_required
def finding_list():
    qy = _filtered().order_by(Finding.due_date.asc(nulls="LAST"), Finding.id.desc())
    pager = Pager(qy, 50)
    return render("findings/list.html", pager=pager, statuses=FINDING_STATUS, severities=SEVERITY,
                  round_types=list(RoundType.select().order_by(RoundType.sort)),
                  departments=list(Department.select().order_by(Department.sort)), args=request.query)


def _get(fid):
    x = Finding.get_or_none(Finding.id == fid)
    if not x:
        raise HTTPError(404, "指摘が見つかりません")
    u = current_user()
    if not auth.can(u, "view_all") and x.department_id != u.department_id:
        raise HTTPError(403, "この指摘を閲覧する権限がありません")
    return x


@app.get("/findings/<fid:int>")
@login_required
def finding_detail(fid):
    x = _get(fid)
    u = current_user()
    audit("view", "finding", fid, x.no)
    reports = list(x.reports.order_by(FindingReport.id))
    rphotos = {}
    for p in Photo.select().where(Photo.report.in_([r.id for r in reports] or [0])):
        rphotos.setdefault(p.report_id, []).append(p)
    ans_photos = list(Photo.select().where(Photo.answer == x.answer_id)) if x.answer_id else []
    history = []
    if x.item_code and x.department_id:
        history = list(Finding.select().where(Finding.item_code == x.item_code, Finding.department == x.department_id,
                                              Finding.id != x.id).order_by(Finding.id.desc()).limit(10))
    return render("findings/detail.html", x=x, reports=reports, rphotos=rphotos,
                  fphotos=list(Photo.select().where(Photo.finding == x)), ans_photos=ans_photos,
                  events=list(x.events), history=history, severities=SEVERITY,
                  can_report=auth.can_report_finding(u, x) and x.status in ("open", "returned"),
                  can_review=auth.can_review_finding(u, x),
                  departments=list(Department.select().where(Department.active == True).order_by(Department.sort)))  # noqa: E712


@app.post("/findings/<fid:int>/report")
@login_required
def finding_report(fid):
    x = _get(fid)
    u = current_user()
    if not auth.can_report_finding(u, x):
        raise HTTPError(403, "改善報告の権限がありません")
    if x.status not in ("open", "returned"):
        back(f"/findings/{fid}", "この指摘は報告を受け付けていません", "warn")
    content = f("content")
    if not content:
        back(f"/findings/{fid}", "改善内容を入力してください", "err")
    rep = fsvc.submit_report(x, u, content, parse_date(f("completed_on"), dt.date.today()))
    for up in request.files.getall("photos"):
        try:
            photos.save_upload(up, user=u, report=rep)
        except ValueError as e:
            back(f"/findings/{fid}", f"報告は登録しましたが写真を保存できませんでした：{e}", "warn")
    audit("create", "finding_report", rep.id, f"{x.no} 改善報告")
    back(f"/findings/{fid}", "改善報告を送信しました。ラウンドチームの確認をお待ちください。")


@app.post("/findings/<fid:int>/review")
@login_required
def finding_review(fid):
    x = _get(fid)
    u = current_user()
    if not auth.can_review_finding(u, x):
        raise HTTPError(403, "承認の権限がありません")
    approve = f("decision") == "approve"
    if not approve and not f("comment"):
        back(f"/findings/{fid}", "差戻しの理由を入力してください", "err")
    # 承認は対応中の指摘のみ、差戻しは改善報告が出ている（確認待ち）指摘のみ
    if approve and x.status not in ("reported", "open", "returned"):
        back(f"/findings/{fid}", "この指摘は承認できません", "warn")
    if not approve and x.status != "reported":
        back(f"/findings/{fid}", "差戻しできるのは確認待ちの指摘だけです", "warn")
    fsvc.review(x, u, approve, f("comment"))
    audit("update", "finding", fid, f"{x.no} {'承認' if approve else '差戻し'} {f('comment')[:100]}")
    back(f"/findings/{fid}", "完了として承認しました" if approve else "差し戻しました")


@app.post("/findings/<fid:int>/edit")
@login_required
def finding_edit(fid):
    x = _get(fid)
    u = current_user()
    if not auth.can_review_finding(u, x):
        raise HTTPError(403)
    before = {"title": x.title, "severity": x.severity, "due_date": str(x.due_date), "department": x.department_id}
    x.title = f("title") or x.title
    x.detail = f("detail")
    if f("severity") in SEVERITY:
        x.severity = f("severity")
    new_due = parse_date(f("due_date"), x.due_date)
    new_dep = to_int(f("department")) or x.department_id
    if new_dep and not Department.get_or_none(Department.id == new_dep):
        back(f"/findings/{fid}", "部署が見つかりません", "err")
    changes = []
    if new_due != x.due_date:
        changes.append(f"期限 {x.due_date} → {new_due}")
    if new_dep != x.department_id:
        changes.append("担当部署変更")
    x.due_date, x.department = new_due, new_dep
    x.save()
    fsvc.event(x, u, "修正", " / ".join(changes) + (" " + f("reason") if f("reason") else ""))
    if new_dep != before["department"]:
        notify.notify(notify.dept_managers(new_dep), f"【改善依頼】{x.no} {x.title}", link=f"/findings/{x.id}",
                      kind="request")
    audit("update", "finding", fid, {"before": before, "after": {"title": x.title, "severity": x.severity,
                                                                "due_date": str(x.due_date), "department": x.department_id}})
    back(f"/findings/{fid}", "指摘を修正しました")


@app.post("/findings/<fid:int>/cancel")
@login_required
def finding_cancel(fid):
    x = _get(fid)
    if not auth.can_review_finding(current_user(), x):
        raise HTTPError(403)
    if not f("reason"):
        back(f"/findings/{fid}", "取消の理由を入力してください", "err")
    if x.status == "cancelled":
        back(f"/findings/{fid}", "この指摘は既に取り消されています", "warn")
    x.status = "cancelled"
    x.save()
    fsvc.event(x, current_user(), "取消", f("reason"))
    audit("update", "finding", fid, f"{x.no} 取消 {f('reason')}")
    back(f"/findings/{fid}", "指摘を取り消しました")


@app.post("/findings/<fid:int>/reopen")
@login_required
def finding_reopen(fid):
    x = _get(fid)
    if not auth.can_review_finding(current_user(), x):
        raise HTTPError(403)
    if x.status not in ("closed", "cancelled"):
        back(f"/findings/{fid}", "再開できるのは完了・取消の指摘だけです", "warn")
    x.status, x.closed_at, x.closed_by = "open", None, None
    x.save()
    fsvc.event(x, current_user(), "再開", f("reason"))
    audit("update", "finding", fid, f"{x.no} 再開")
    back(f"/findings/{fid}", "指摘を再開しました")


@app.post("/findings/remind")
@require("finding.review")
def finding_remind():
    ids = [to_int(i) for i in flist("ids") if to_int(i)]
    n = 0
    for x in Finding.select().where(Finding.id.in_(ids or [0]), Finding.status.in_(ACTIVE)):
        n += len(notify.notify(notify.dept_managers(x.department_id),
                               f"【督促】{x.no} {x.title}（期限 {x.due_date:%m/%d}）の改善報告をお願いします",
                               link=f"/findings/{x.id}", kind="remind"))
    audit("notify", "finding", ",".join(map(str, ids)), f"督促通知 {n}件")
    back(safe_local_path(request.headers.get("Referer"), "/findings"), f"{n}件の督促通知を送りました")


@app.route("/findings/new", method=["GET", "POST"])
@require("finding.create")
def finding_new():
    """ラウンド外で気づいた指摘を登録（随時の巡視など）"""
    if request.method == "POST":
        rt = RoundType.get_or_none(RoundType.id == to_int(f("round_type")))
        dep = Department.get_or_none(Department.id == to_int(f("department")))
        if not rt or not dep or not f("title"):
            back("/findings/new", "ラウンド種別・部署・指摘内容は必須です", "err")
        loc = Location.get_or_none(Location.id == to_int(f("location"))) if to_int(f("location")) else None
        sev = f("severity") if f("severity") in SEVERITY else "mid"
        x = fsvc.create(round_type=rt, department=dep,
                        location=loc, title=f("title"), detail=f("detail"),
                        severity=sev, due_date=parse_date(f("due_date"), fsvc.default_due(sev)), user=current_user())
        for up in request.files.getall("photos"):
            try:
                photos.save_upload(up, user=current_user(), finding=x)
            except ValueError as e:
                back(f"/findings/{x.id}", str(e), "err")
        audit("create", "finding", x.id, f"{x.no} {x.title}")
        back(f"/findings/{x.id}", f"指摘 {x.no} を登録しました")
    return render("findings/new.html", severities=SEVERITY,
                  round_types=list(RoundType.select().where(RoundType.active == True).order_by(RoundType.sort)),  # noqa: E712
                  departments=list(Department.select().where(Department.active == True).order_by(Department.sort)),  # noqa: E712
                  locations=list(Location.select().where(Location.active == True).order_by(Location.code)))  # noqa: E712


@app.get("/findings/repeat")
@require("view_all")
def finding_repeat():
    rows = fsvc.repeat_items(to_int(q("department")), to_int(q("months")), to_int(q("threshold")))
    from .. import settings
    return render("findings/repeat.html", rows=rows,
                  months=to_int(q("months")) or settings.get_int("repeat_window_months", 12),
                  threshold=to_int(q("threshold")) or settings.get_int("repeat_threshold", 3),
                  dep=to_int(q("department")), departments=list(Department.select().order_by(Department.sort)))
