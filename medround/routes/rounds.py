# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 門王（monou.jp）and MedRound contributors
"""ラウンドの実施（入力・送信）と記録の閲覧"""
import datetime as dt
import json

from bottle import HTTPError, HTTPResponse, request

from .. import auth, settings
from ..auth import audit, current_user, login_required, require
from ..models import (Answer, Checklist, ChecklistItem, ChecklistVersion, Department, Finding, GoodPractice,
                      Location, Photo, Plan, PlanMember, Round, RoundMember, RoundType, User, db, now)
from ..services import findings as fsvc
from ..services import photos, scoring
from ..services.findings import default_due
from ..web import Pager, app, back, f, parse_date, q, render, to_int
from .checklists import checklists_for


def _json(data, status=200):
    return HTTPResponse(json.dumps(data, ensure_ascii=False, default=str), status=status,
                        headers={"Content-Type": "application/json; charset=utf-8"})


# ------------------------------------------------------------------ 開始（対象・チェックリスト選択）
@app.get("/rounds/start")
@require("round.do")
def round_start():
    plan = Plan.get_or_none(Plan.id == to_int(q("plan"))) if q("plan") else None
    if plan and plan.status == "planned":
        cl = plan.checklist
        if not cl:
            cands = checklists_for(plan.department, plan.location, plan.round_type_id)
            cl = cands[0] if len(cands) == 1 else None
        if cl and cl.current_version():
            url = f"/rounds/new?checklist={cl.id}&plan={plan.id}"
            if plan.department_id:
                url += f"&department={plan.department_id}"
            if plan.location_id:
                url += f"&location={plan.location_id}"
            back(url)
    loc = Location.get_or_none(Location.id == to_int(q("location"))) if q("location") else None
    dep = Department.get_or_none(Department.id == to_int(q("department"))) if q("department") else None
    if loc and not dep:
        dep = loc.department
    cands = checklists_for(dep, loc) if (dep or loc) else []
    today = dt.date.today()
    plans = []
    if dep or loc:
        pq = Plan.select().where(Plan.status == "planned",
                                 Plan.planned_date.between(today - dt.timedelta(days=31), today + dt.timedelta(days=14)))
        if loc:
            pq = pq.where((Plan.location == loc) | ((Plan.location.is_null()) & (Plan.department == loc.department_id)))
        else:
            pq = pq.where(Plan.department == dep)
        plans = list(pq.order_by(Plan.planned_date))
    my_plans = []
    u = current_user()
    ids = [pm.plan_id for pm in PlanMember.select().where(PlanMember.user == u)]
    my_plans = list(Plan.select().where(Plan.status == "planned", (Plan.leader == u) | (Plan.id.in_(ids or [0])),
                                        Plan.planned_date <= today + dt.timedelta(days=7))
                    .order_by(Plan.planned_date).limit(20))
    return render("rounds/start.html", loc=loc, dep=dep, cands=cands, plans=plans, my_plans=my_plans,
                  departments=list(Department.select().where(Department.active == True).order_by(Department.sort)),  # noqa: E712
                  locations=list(Location.select().where(Location.active == True).order_by(Location.code)),  # noqa: E712
                  all_checklists=list(Checklist.select().where(Checklist.active == True)  # noqa: E712
                                      .order_by(Checklist.round_type, Checklist.id)))


@app.get("/rounds/new")
@require("round.do")
def round_new():
    cl = Checklist.get_or_none(Checklist.id == to_int(q("checklist")))
    if not cl:
        back("/rounds/start", "チェックリストを選んでください", "warn")
    v = cl.current_version()
    if not v:
        back("/rounds/start", "このチェックリストには公開中の版がありません", "err")
    loc = Location.get_or_none(Location.id == to_int(q("location"))) if q("location") else None
    dep = Department.get_or_none(Department.id == to_int(q("department"))) if q("department") else None
    if loc and not dep:
        dep = loc.department
    plan = Plan.get_or_none(Plan.id == to_int(q("plan"))) if q("plan") else None
    items = v.ordered_items()
    definition = {
        "checklist_id": cl.id, "checklist_name": cl.name, "version_id": v.id, "version_no": v.version_no,
        "round_type": cl.round_type.name, "round_type_color": cl.round_type.color,
        "personal_info": cl.round_type.contains_personal_info,
        "department_id": dep.id if dep else None, "department_name": dep.name if dep else "",
        "location_id": loc.id if loc else None, "location_name": loc.name if loc else "",
        "plan_id": plan.id if plan else None,
        "photo_max_px": settings.get_int("photo_max_px", 1600),
        "due_days": {s: settings.get_int(f"due_days_{s}", 14) for s in ("high", "mid", "low")},
        "items": [{
            "id": it.id, "section": it.section, "code": it.item_code, "text": it.text, "type": it.eval_type,
            "scale_max": it.scale_max, "pass_value": scoring.scale_pass_value(it) if it.eval_type == "scale" else None,
            "num_min": it.num_min, "num_max": it.num_max, "unit": it.unit, "photo": it.photo_required,
            "allow_na": it.allow_na, "guidance": it.guidance,
        } for it in items],
    }
    # 前回同じ対象で「否」だった項目（重点確認の目印。オフラインでも使えるよう埋め込む）
    prev_ng, prev_info = [], None
    if dep:
        pr = (Round.select().join(ChecklistVersion).where(Round.department == dep, ChecklistVersion.checklist == cl)
              .order_by(Round.conducted_on.desc()).first())
        if pr:
            prev_info = {"date": pr.conducted_on.strftime("%Y/%m/%d"), "compliance": pr.compliance}
            prev_ng = [(a.item.item_code or a.item.text) for a in
                       Answer.select().join(ChecklistItem).where(Answer.round == pr, Answer.result == "ng")]
    definition["prev_ng"] = prev_ng
    definition["prev"] = prev_info
    members = []
    if plan:
        members = [pm.user.name for pm in plan.members]
    return render("rounds/entry.html", cl=cl, v=v, dep=dep, loc=loc, plan=plan, definition=definition,
                  members_default="、".join(members),
                  departments=list(Department.select().where(Department.active == True).order_by(Department.sort)))  # noqa: E712


# ------------------------------------------------------------------ 送信 API（オフライン後送信にも対応）
@app.post("/api/rounds")
@login_required
def api_round_submit():
    u = current_user()
    if not auth.can(u, "round.do"):
        return _json({"error": "権限がありません"}, 403)
    try:
        payload = json.loads(request.forms.getunicode("payload") or "{}")
    except ValueError:
        return _json({"error": "送信データが壊れています"}, 400)
    uid = str(payload.get("uuid") or "")[:40]
    if not uid:
        return _json({"error": "uuid がありません"}, 400)
    existing = Round.get_or_none(Round.uuid == uid)
    if existing:  # 再送：二重登録しない
        return _json({"ok": True, "id": existing.id, "url": f"/rounds/{existing.id}", "duplicate": True})
    v = ChecklistVersion.get_or_none(ChecklistVersion.id == to_int(payload.get("version_id")))
    if not v:
        return _json({"error": "チェックリストの版が見つかりません"}, 400)
    items = {it.id: it for it in v.items}
    dep = Department.get_or_none(Department.id == to_int(payload.get("department_id"))) if payload.get("department_id") else None
    loc = Location.get_or_none(Location.id == to_int(payload.get("location_id"))) if payload.get("location_id") else None
    if loc and not dep:
        dep = loc.department
    if not dep and not loc:
        return _json({"error": "対象の部署または場所を選んでください"}, 400)
    conducted = parse_date(payload.get("conducted_on"), dt.date.today())
    answers_in = payload.get("answers") or {}

    # 写真ファイルを項目ごとに整理
    files = {}
    for key in request.files.keys():
        for up in request.files.getall(key):
            files.setdefault(key, []).append(up)

    # 必須チェック
    errors = []
    evaluated = {}
    for iid, it in items.items():
        a = answers_in.get(str(iid)) or {}
        res, num, txt = scoring.evaluate(it, a.get("value"), bool(a.get("na")) and it.allow_na)
        evaluated[iid] = (res, num, txt, a)
        nphotos = len(files.get(f"photo_{iid}", []))
        if it.photo_required == "always" and res != "na" and nphotos == 0:
            errors.append(f"「{it.text[:20]}」は写真が必須です")
        if it.photo_required == "on_ng" and res == "ng" and nphotos == 0:
            errors.append(f"「{it.text[:20]}」は不適合のとき写真が必須です")
    if errors:
        return _json({"error": "\n".join(errors)}, 422)

    plan = Plan.get_or_none(Plan.id == to_int(payload.get("plan_id"))) if payload.get("plan_id") else None
    member_ids = [to_int(m) for m in (payload.get("member_ids") or []) if to_int(m)]
    members = list(User.select().where(User.id.in_(member_ids))) if member_ids else []
    try:
        # 指摘番号の採番が同時送信で衝突しないよう、書き込みロックを先に取る
        with db.atomic("IMMEDIATE"):
            existing = Round.get_or_none(Round.uuid == uid)
            if existing:  # ロック待ちの間に同じ記録が登録された（再送）
                return _json({"ok": True, "id": existing.id, "url": f"/rounds/{existing.id}", "duplicate": True})
            r = Round.create(
                uuid=uid, plan=plan, checklist_version=v, round_type=v.checklist.round_type_id,
                department=dep, location=loc, conducted_on=conducted,
                started_at=_parse_dt(payload.get("started_at")), submitted_at=now(), leader=u,
                members_text=str(payload.get("members_text") or "")[:250],
                summary=str(payload.get("summary") or ""), good_summary=str(payload.get("good_summary") or ""),
                created_by=u)
            for m in members:
                RoundMember.create(round=r, user=m)
            ans_objs = []
            for iid, (res, num, txt, a) in evaluated.items():
                ans = Answer.create(round=r, item=iid, value_text=txt, value_num=num, result=res,
                                    comment=str(a.get("comment") or ""), good=bool(a.get("good")))
                ans.item = items[iid]
                ans_objs.append(ans)
                for up in files.get(f"photo_{iid}", []):
                    photos.save_upload(up, user=u, round=r, answer=ans)
                if ans.good:
                    GoodPractice.create(round=r, answer=ans, department=dep,
                                        text=ans.comment or items[iid].text)
                fd = a.get("finding") or {}
                if res == "ng" and fd.get("create", True):
                    sev = fd.get("severity") if fd.get("severity") in ("high", "mid", "low") else "mid"
                    fsvc.create(round_type=r.round_type_id, department=dep, location=loc, rnd=r, answer=ans,
                                title=(fd.get("title") or items[iid].text)[:250],
                                detail=ans.comment, severity=sev,
                                due_date=parse_date(fd.get("due"), default_due(sev, conducted)), user=u)
            for up in files.get("photo_general", []):
                photos.save_upload(up, user=u, round=r)
            if r.good_summary.strip():
                GoodPractice.create(round=r, department=dep, text=r.good_summary.strip())
            r.ok_count, r.ng_count, r.na_count, r.compliance, r.score_avg = scoring.round_stats(ans_objs)
            # 計画との突き合わせ
            if not plan:
                ms, me = conducted.replace(day=1), (conducted.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
                pq = Plan.select().where(Plan.status == "planned", Plan.round_type == r.round_type_id,
                                         Plan.planned_date >= ms, Plan.planned_date < me)
                if dep:
                    pq = pq.where(Plan.department == dep)
                if loc:
                    pq = pq.where((Plan.location == loc) | Plan.location.is_null())
                plan = pq.order_by(Plan.planned_date).first()
                r.plan = plan
            if plan and plan.status == "planned":
                plan.status = "done"
                plan.save()
            r.save()
    except ValueError as e:  # 写真形式エラー等
        return _json({"error": str(e)}, 422)
    audit("create", "round", r.id, f"{r.round_type.name} {r.target_label} 遵守率 {r.compliance}")
    return _json({"ok": True, "id": r.id, "url": f"/rounds/{r.id}"})


def _parse_dt(s):
    if not s:
        return None
    try:
        return dt.datetime.fromisoformat(str(s)[:19])
    except ValueError:
        return None


@app.get("/api/ping")
def api_ping():
    u = current_user()
    return {"ok": True, "login": bool(u), "csrf": auth.csrf_token() if u else ""}


# ------------------------------------------------------------------ 一覧・詳細
def _visible_rounds(u):
    qy = Round.select()
    if not auth.can(u, "view_all") and not settings.get_bool("dept_can_view_all_rounds"):
        qy = qy.where(Round.department == (u.department_id or 0))
    return qy


@app.get("/rounds")
@login_required
def round_list():
    u = current_user()
    qy = _visible_rounds(u).order_by(Round.conducted_on.desc(), Round.id.desc())
    rt, dep = to_int(q("round_type")), to_int(q("department"))
    if rt:
        qy = qy.where(Round.round_type == rt)
    if dep:
        qy = qy.where(Round.department == dep)
    d1, d2 = parse_date(q("from")), parse_date(q("to"))
    if d1:
        qy = qy.where(Round.conducted_on >= d1)
    if d2:
        qy = qy.where(Round.conducted_on <= d2)
    pager = Pager(qy, 50)
    return render("rounds/list.html", pager=pager, rt=rt, dep=dep, d1=d1, d2=d2,
                  round_types=list(RoundType.select().order_by(RoundType.sort)),
                  departments=list(Department.select().order_by(Department.sort)))


def _get_round(rid):
    r = Round.get_or_none(Round.id == rid)
    if not r:
        raise HTTPError(404, "記録が見つかりません")
    u = current_user()
    if not auth.can_view_department(u, r.department_id):
        raise HTTPError(403, "この記録を閲覧する権限がありません")
    return r


def _round_detail_ctx(r):
    v = r.checklist_version
    answers = {a.item_id: a for a in r.answers}
    pmap = {}
    for p in Photo.select().where(Photo.round == r):
        pmap.setdefault(p.answer_id, []).append(p)
    rows = []
    sec = None
    for it in v.ordered_items():
        a = answers.get(it.id)
        rows.append({"item": it, "a": a, "value": scoring.display_value(a) if a else "",
                     "photos": pmap.get(a.id if a else -1, []), "new_section": it.section != sec})
        sec = it.section
    finds = list(r.findings.order_by(Finding.id))
    fmap = {x.answer_id: x for x in finds}
    return {"r": r, "v": v, "rows": rows, "general_photos": pmap.get(None, []), "findings": finds, "fmap": fmap,
            "goods": list(r.goods)}


@app.get("/rounds/<rid:int>")
@login_required
def round_detail(rid):
    r = _get_round(rid)
    audit("view", "round", rid, f"{r.round_type.name} {r.target_label} {r.conducted_on}")
    ctx = _round_detail_ctx(r)
    ctx["latest_v"] = r.checklist_version.checklist.current_version()
    ctx["prev"] = (Round.select().where(Round.department == r.department_id, Round.round_type == r.round_type_id,
                                        Round.conducted_on < r.conducted_on)
                   .order_by(Round.conducted_on.desc()).first())
    return render("rounds/detail.html", **ctx)


@app.get("/rounds/<rid:int>/feedback")
@login_required
def round_feedback(rid):
    r = _get_round(rid)
    audit("print", "round", rid, "フィードバック票")
    ctx = _round_detail_ctx(r)
    ctx["history"] = list(Round.select().where(Round.department == r.department_id, Round.round_type == r.round_type_id,
                                               Round.conducted_on <= r.conducted_on)
                          .order_by(Round.conducted_on.desc()).limit(6))[::-1]
    ctx["repeats"] = [x for x in fsvc.repeat_items(r.department_id) if x["round_type"] and x["round_type"].id == r.round_type_id]
    return render("rounds/feedback.html", **ctx)


@app.post("/rounds/<rid:int>/finding")
@require("finding.create")
def round_add_finding(rid):
    r = _get_round(rid)
    ans = Answer.get_or_none(Answer.id == to_int(f("answer")), Answer.round == r) if f("answer") else None
    if ans and Finding.select().where(Finding.answer == ans, Finding.status != "cancelled").exists():
        back(f"/rounds/{rid}", "この項目には既に指摘があります", "warn")
    sev = f("severity") if f("severity") in ("high", "mid", "low") else "mid"
    title = f("title") or (ans.item.text if ans else "")
    if not title:
        back(f"/rounds/{rid}", "指摘内容を入力してください", "err")
    dep = Department.get_or_none(Department.id == to_int(f("department"))) or r.department
    x = fsvc.create(round_type=r.round_type_id, department=dep, location=r.location, rnd=r, answer=ans,
                    title=title, detail=f("detail"), severity=sev,
                    due_date=parse_date(f("due_date"), default_due(sev)), user=current_user())
    for up in request.files.getall("photos"):
        try:
            photos.save_upload(up, user=current_user(), finding=x)
        except ValueError as e:
            back(f"/findings/{x.id}", str(e), "err")
    audit("create", "finding", x.id, f"{x.no} {x.title}")
    back(f"/rounds/{rid}", f"指摘 {x.no} を作成し、部署へ改善依頼を送りました")


@app.post("/rounds/<rid:int>/edit")
@require("round.do")
def round_edit(rid):
    r = _get_round(rid)
    u = current_user()
    if u.role not in ("admin", "lead") and r.created_by_id != u.id:
        raise HTTPError(403, "記録者本人または責任者のみ修正できます")
    before = {"summary": r.summary, "good_summary": r.good_summary, "members_text": r.members_text}
    r.summary, r.good_summary, r.members_text = f("summary"), f("good_summary"), f("members_text")
    r.save()
    audit("update", "round", rid, {"before": before, "after": {"summary": r.summary, "good_summary": r.good_summary,
                                                              "members_text": r.members_text}})
    back(f"/rounds/{rid}", "総評を修正しました（変更履歴は監査ログに残ります）")


@app.post("/rounds/<rid:int>/good/<gid:int>")
@require("finding.review")
def round_good_toggle(rid, gid):
    g = GoodPractice.get_or_none(GoodPractice.id == gid, GoodPractice.round == rid)
    if g:
        g.shared = not g.shared
        g.save()
        audit("update", "good_practice", gid, f"院内共有: {g.shared}")
    back(f"/rounds/{rid}#goods")


@app.post("/rounds/<rid:int>/delete")
@require("master.edit")
def round_delete(rid):
    r = _get_round(rid)
    reason = f("reason")
    if not reason:
        back(f"/rounds/{rid}", "削除理由を入力してください", "err")
    info = f"{r.round_type.name} {r.target_label} {r.conducted_on} 理由: {reason}"
    with db.atomic():
        if r.plan and r.plan.status == "done":
            r.plan.status = "planned"
            r.plan.save()
        for p in Photo.select().where(Photo.round == r):
            photos.delete_photo(p)
        Finding.update(round=None, answer=None).where(Finding.round == r).execute()
        r.delete_instance(recursive=True)
    audit("delete", "round", rid, info)
    back("/rounds", "記録を削除しました")


# ------------------------------------------------------------------ 前回比較用：部署の直近記録
@app.get("/api/departments/<did:int>/last")
@login_required
def api_dept_last(did):
    u = current_user()
    if not auth.can_view_department(u, did):
        return _json({"error": "forbidden"}, 403)
    cl = to_int(q("checklist"))
    qy = Round.select().where(Round.department == did)
    if cl:
        qy = qy.join(ChecklistVersion).where(ChecklistVersion.checklist == cl)
    r = qy.order_by(Round.conducted_on.desc()).first()
    if not r:
        return _json({"last": None})
    ng_codes = [a.item.item_code or a.item.text for a in r.answers.join(ChecklistItem).where(Answer.result == "ng")]
    return _json({"last": {"date": r.conducted_on, "compliance": r.compliance, "ng": ng_codes}})


__all__ = ["User"]
