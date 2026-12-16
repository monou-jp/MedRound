# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 門王（monou.jp）and MedRound contributors
"""指摘事項の作成・改善報告・承認の流れ"""
import datetime as dt

from peewee import fn

from .. import settings
from ..models import Answer, Finding, FindingEvent, FindingReport, db, now
from . import notify


def next_no(on=None):
    on = on or dt.date.today()
    prefix = f"F{on.year}-"
    last = (Finding.select(fn.MAX(Finding.no)).where(Finding.no.startswith(prefix)).scalar())
    n = int(last.split("-")[1]) + 1 if last else 1
    return f"{prefix}{n:04d}"


def default_due(severity, base=None):
    base = base or dt.date.today()
    days = settings.get_int(f"due_days_{severity}", 14)
    return base + dt.timedelta(days=days)


def event(finding, user, action, comment="", at=None):
    FindingEvent.create(finding=finding, user=user, action=action, comment=comment or "", at=at or now())


def create(*, round_type, department, title, detail="", severity="mid", due_date=None, user=None,
           rnd=None, answer: Answer = None, location=None, notify_dept=True):
    item = answer.item if answer else None
    # 採番〜登録を1トランザクションで行い、同時登録で番号が重複しないようにする
    # （外側のトランザクション内で呼ばれた場合はセーブポイントになる）
    with db.atomic("IMMEDIATE"):
        fobj = Finding.create(
            no=next_no(), round=rnd, answer=answer, item_code=(item.item_code if item else ""),
            item_text=(item.text if item else ""), round_type=round_type, department=department,
            location=location, title=title[:250], detail=detail, severity=severity,
            due_date=due_date or default_due(severity), status="open", created_by=user)
        event(fobj, user, "改善依頼", detail[:500] if detail else "")
    if notify_dept and department:
        notify.notify(notify.dept_managers(department.id if hasattr(department, "id") else department),
                      f"【改善依頼】{fobj.no} {fobj.title}（期限 {fobj.due_date:%m/%d}）",
                      link=f"/findings/{fobj.id}", kind="request")
    return fobj


def submit_report(finding, user, content, completed_on):
    rep = FindingReport.create(finding=finding, content=content, completed_on=completed_on, reported_by=user)
    finding.status = "reported"
    finding.save()
    event(finding, user, "改善報告", content[:500])
    to = notify.team_reviewers(finding.round_type_id)
    if finding.created_by:
        to.append(finding.created_by)
    notify.notify(to, f"【改善報告】{finding.no} {finding.title}（{finding.department.name if finding.department else ''}）",
                  link=f"/findings/{finding.id}", kind="report")
    return rep


def review(finding, user, approve: bool, comment=""):
    rep = finding.reports.order_by(FindingReport.id.desc()).first()
    if rep and rep.review == "pending":
        rep.review = "approved" if approve else "returned"
        rep.review_comment = comment
        rep.reviewed_by = user
        rep.reviewed_at = now()
        rep.save()
    if approve:
        finding.status = "closed"
        finding.closed_at = now()
        finding.closed_by = user
        event(finding, user, "承認（完了）", comment)
        msg = f"【完了】{finding.no} {finding.title} の改善が承認されました"
    else:
        finding.status = "returned"
        event(finding, user, "差戻し", comment)
        msg = f"【差戻し】{finding.no} {finding.title}：{comment[:60]}"
    finding.save()
    notify.notify(notify.dept_managers(finding.department_id), msg, link=f"/findings/{finding.id}",
                  kind="review")


def repeat_items(department_id=None, months=None, threshold=None):
    """繰り返し指摘：同じ部署×同じ項目コードの不適合回数"""
    from ..models import Round, ChecklistItem, Department
    months = months or settings.get_int("repeat_window_months", 12)
    threshold = threshold or settings.get_int("repeat_threshold", 3)
    since = dt.date.today() - dt.timedelta(days=int(months * 30.5))
    key = fn.COALESCE(fn.NULLIF(ChecklistItem.item_code, ""), ChecklistItem.text)
    qy =(Answer.select(Round.department.alias("dep"), key.alias("k"), fn.MAX(ChecklistItem.text).alias("txt"),
                        fn.COUNT(Answer.id).alias("cnt"), fn.MAX(Round.conducted_on).alias("last"),
                        fn.MAX(Round.round_type).alias("rt"))
          .join(Round, on=(Answer.round == Round.id))
          .switch(Answer).join(ChecklistItem, on=(Answer.item == ChecklistItem.id))
          .where(Answer.result == "ng", Round.conducted_on >= since, Round.submitted_at.is_null(False)))
    if department_id:
        qy = qy.where(Round.department == department_id)
    qy = qy.group_by(Round.department, key).having(fn.COUNT(Answer.id) >= threshold).order_by(fn.COUNT(Answer.id).desc())
    deps = {d.id: d for d in Department.select()}
    from ..models import RoundType
    rts = {r.id: r for r in RoundType.select()}
    out = []
    for r in qy.dicts():
        out.append({"department": deps.get(r["dep"]), "code": r["k"], "text": r["txt"], "count": r["cnt"],
                    "last": r["last"], "round_type": rts.get(r["rt"])})
    return out
