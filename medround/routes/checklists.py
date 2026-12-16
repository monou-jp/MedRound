# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 門王（monou.jp）and MedRound contributors
"""チェックリスト（版管理・項目編集・割り当て）"""
import datetime as dt

from bottle import HTTPError

from ..auth import audit, current_user, require
from ..models import (ASSIGN_TYPES, EVAL_TYPES, LOCATION_KINDS, Assignment, Checklist, ChecklistItem,
                      ChecklistVersion, Department, Location, Round, RoundType, db, now)
from ..web import app, back, f, parse_date, q, render, to_float, to_int

PHOTO_REQ = {"none": "任意", "on_ng": "不適合のとき必須", "always": "常に必須"}


def _cl(cid):
    cl = Checklist.get_or_none(Checklist.id == cid)
    if not cl:
        raise HTTPError(404, "チェックリストが見つかりません")
    return cl


@app.get("/checklists")
@require("view_all")
def checklist_list():
    rts = list(RoundType.select().order_by(RoundType.sort))
    groups = []
    for rt in rts:
        cls = list(Checklist.select().where(Checklist.round_type == rt).order_by(Checklist.active.desc(), Checklist.id))
        groups.append((rt, [(c, c.current_version(), c.draft_version()) for c in cls]))
    return render("checklists/list.html", groups=groups, round_types=rts)


@app.post("/checklists/new")
@require("checklist.edit")
def checklist_new():
    rt = to_int(f("round_type"))
    if not rt or not f("name"):
        back("/checklists", "ラウンド種別と名称を入力してください", "err")
    cl = Checklist.create(round_type=rt, name=f("name"), description=f("description"))
    ChecklistVersion.create(checklist=cl, version_no=1, status="draft", created_by=current_user())
    audit("create", "checklist", cl.id, cl.name)
    back(f"/checklists/{cl.id}/draft", "チェックリストを作成しました。項目を追加して公開してください。")


@app.get("/checklists/<cid:int>")
@require("view_all")
def checklist_detail(cid):
    cl = _cl(cid)
    versions = list(cl.versions.order_by(ChecklistVersion.version_no.desc()))
    vid = to_int(q("v"))
    cur = cl.current_version()
    show = ChecklistVersion.get_or_none(ChecklistVersion.id == vid) if vid else (cur or (versions[0] if versions else None))
    if show and show.checklist_id != cl.id:
        raise HTTPError(404)
    counts = {v.id: Round.select().where(Round.checklist_version == v).count() for v in versions}
    return render("checklists/detail.html", cl=cl, versions=versions, show=show, cur=cur, counts=counts,
                  assignments=list(cl.assignments), assign_types=ASSIGN_TYPES, kinds=LOCATION_KINDS,
                  departments=list(Department.select().where(Department.active == True).order_by(Department.sort)),  # noqa: E712
                  locations=list(Location.select().where(Location.active == True).order_by(Location.code)),  # noqa: E712
                  photo_req=PHOTO_REQ, round_types=list(RoundType.select().order_by(RoundType.sort)))


@app.post("/checklists/<cid:int>/meta")
@require("checklist.edit")
def checklist_meta(cid):
    cl = _cl(cid)
    cl.name = f("name") or cl.name
    cl.description = f("description")
    cl.round_type = to_int(f("round_type")) or cl.round_type_id
    cl.active = f("active", "1") == "1"
    if f("is_sample") != "1":
        cl.is_sample = False
    cl.save()
    audit("update", "checklist", cid, {"name": cl.name, "active": cl.active})
    back(f"/checklists/{cid}", "保存しました")


# ------------------------------------------------------------------ 下書き（改訂）
def _clone_items(src, dst):
    for it in src.ordered_items():
        data = {k: getattr(it, k) for k in ("seq", "section", "item_code", "text", "eval_type", "scale_max",
                                            "pass_value", "num_min", "num_max", "unit", "photo_required",
                                            "allow_na", "guidance", "basis")}
        ChecklistItem.create(version=dst, **data)


@app.post("/checklists/<cid:int>/revise")
@require("checklist.edit")
def checklist_revise(cid):
    cl = _cl(cid)
    if cl.draft_version():
        back(f"/checklists/{cid}/draft")
    latest = cl.versions.order_by(ChecklistVersion.version_no.desc()).first()
    with db.atomic():
        v = ChecklistVersion.create(checklist=cl, version_no=(latest.version_no + 1 if latest else 1),
                                    status="draft", created_by=current_user(),
                                    basis=latest.basis if latest else "")
        src = cl.current_version() or latest
        if src:
            _clone_items(src, v)
    audit("create", "checklist_version", v.id, f"{cl.name} 第{v.version_no}版（下書き）を作成")
    back(f"/checklists/{cid}/draft", f"第{v.version_no}版の下書きを作成しました。公開するまで現在の版が使われます。")


@app.get("/checklists/<cid:int>/draft")
@require("checklist.edit")
def checklist_draft(cid):
    cl = _cl(cid)
    v = cl.draft_version()
    if not v:
        back(f"/checklists/{cid}", "下書きがありません。「改訂する」から作成してください。", "warn")
    edit = ChecklistItem.get_or_none(ChecklistItem.id == to_int(q("item"))) if q("item") else None
    cur = cl.current_version()
    return render("checklists/draft.html", cl=cl, v=v, items=v.ordered_items(), edit=edit, cur=cur,
                  eval_types=EVAL_TYPES, photo_req=PHOTO_REQ, today=dt.date.today())


@app.post("/checklists/<cid:int>/draft/item")
@require("checklist.edit")
def draft_item_save(cid):
    cl = _cl(cid)
    v = cl.draft_version()
    if not v:
        back(f"/checklists/{cid}", "下書きがありません", "err")
    iid = to_int(f("id"))
    it = ChecklistItem.get_by_id(iid) if iid else ChecklistItem(version=v)
    if it.version_id != v.id:
        raise HTTPError(403, "公開済みの版は編集できません。改訂版を作成してください。")
    if not f("text"):
        back(f"/checklists/{cid}/draft", "項目の内容を入力してください", "err")
    it.section, it.item_code, it.text = f("section"), f("item_code"), f("text")
    it.eval_type = f("eval_type") if f("eval_type") in EVAL_TYPES else "yesno"
    it.scale_max = max(2, min(10, to_int(f("scale_max"), 5)))
    it.pass_value = to_int(f("pass_value"))
    it.num_min, it.num_max = to_float(f("num_min")), to_float(f("num_max"))
    it.unit = f("unit")
    it.photo_required = f("photo_required") if f("photo_required") in PHOTO_REQ else "none"
    it.allow_na = f("allow_na") == "1"
    it.guidance, it.basis = f("guidance"), f("basis")
    if not iid:
        last = v.items.order_by(ChecklistItem.seq.desc()).first()
        it.seq = (last.seq + 1) if last else 1
    it.save()
    back(f"/checklists/{cid}/draft#item-{it.id}", "項目を保存しました")


@app.post("/checklists/<cid:int>/draft/item/<iid:int>/<op>")
@require("checklist.edit")
def draft_item_op(cid, iid, op):
    cl = _cl(cid)
    v = cl.draft_version()
    it = ChecklistItem.get_or_none(ChecklistItem.id == iid)
    if not v or not it or it.version_id != v.id:
        raise HTTPError(403)
    items = v.ordered_items()
    idx = [x.id for x in items].index(it.id)
    if op == "delete":
        it.delete_instance()
    elif op in ("up", "down"):
        j = idx - 1 if op == "up" else idx + 1
        if 0 <= j < len(items):
            items[idx], items[j] = items[j], items[idx]
        for n, x in enumerate(items, 1):
            if x.seq != n:
                x.seq = n
                x.save()
    back(f"/checklists/{cid}/draft#item-{iid}")


@app.post("/checklists/<cid:int>/draft/publish")
@require("checklist.edit")
def draft_publish(cid):
    cl = _cl(cid)
    v = cl.draft_version()
    if not v:
        back(f"/checklists/{cid}", "下書きがありません", "err")
    if not v.items.count():
        back(f"/checklists/{cid}/draft", "項目が1つもありません", "err")
    vf = parse_date(f("valid_from"), dt.date.today())
    prev = (ChecklistVersion.select().where(ChecklistVersion.checklist == cl, ChecklistVersion.status == "published")
            .order_by(ChecklistVersion.version_no.desc()).first())
    if prev and prev.valid_from and vf <= prev.valid_from:
        back(f"/checklists/{cid}/draft", f"適用開始日は現行版（{prev.valid_from}〜）より後の日付にしてください", "err")
    with db.atomic():
        if prev:
            prev.valid_to = vf - dt.timedelta(days=1)
            prev.status = "retired" if prev.valid_to < dt.date.today() else "published"
            prev.save()
        v.status = "published"
        v.valid_from = vf
        v.revision_note = f("revision_note")
        v.basis = f("basis")
        v.published_at = now()
        v.save()
    audit("update", "checklist_version", v.id, f"{cl.name} 第{v.version_no}版を公開（{vf}〜）")
    back(f"/checklists/{cid}", f"第{v.version_no}版を公開しました（適用開始 {vf:%Y/%m/%d}）。過去の記録は当時の版のまま表示されます。")


@app.post("/checklists/<cid:int>/draft/meta")
@require("checklist.edit")
def draft_meta(cid):
    cl = _cl(cid)
    v = cl.draft_version()
    if v:
        v.revision_note, v.basis = f("revision_note"), f("basis")
        v.save()
    back(f"/checklists/{cid}/draft", "改訂メモを保存しました")


@app.post("/checklists/<cid:int>/draft/discard")
@require("checklist.edit")
def draft_discard(cid):
    cl = _cl(cid)
    v = cl.draft_version()
    if v and not Round.select().where(Round.checklist_version == v).exists():
        no = v.version_no
        v.delete_instance(recursive=True)
        audit("delete", "checklist_version", "", f"{cl.name} 第{no}版の下書きを破棄")
    back(f"/checklists/{cid}", "下書きを破棄しました")


# ------------------------------------------------------------------ 割り当て
@app.post("/checklists/<cid:int>/assign")
@require("checklist.edit")
def assign_add(cid):
    cl = _cl(cid)
    tt = f("target_type")
    if tt not in ASSIGN_TYPES:
        back(f"/checklists/{cid}", "割り当て先を選んでください", "err")
    a = Assignment(checklist=cl, target_type=tt)
    if tt == "department":
        a.department = to_int(f("department"))
    elif tt == "location":
        a.location = to_int(f("location"))
    elif tt == "kind":
        a.kind = f("kind")
    if (tt == "department" and not a.department_id) or (tt == "location" and not a.location_id):
        back(f"/checklists/{cid}", "割り当て先を選んでください", "err")
    a.save()
    audit("create", "assignment", a.id, f"{cl.name} → {a.target_label}")
    back(f"/checklists/{cid}#assign", "割り当てを追加しました")


@app.post("/checklists/<cid:int>/assign/<aid:int>/delete")
@require("checklist.edit")
def assign_delete(cid, aid):
    a = Assignment.get_or_none(Assignment.id == aid, Assignment.checklist == cid)
    if a:
        audit("delete", "assignment", aid, a.target_label)
        a.delete_instance()
    back(f"/checklists/{cid}#assign", "割り当てを削除しました")


@app.get("/checklists/<cid:int>/v/<vid:int>/print")
@require("view_all")
def checklist_print(cid, vid):
    cl = _cl(cid)
    v = ChecklistVersion.get_or_none(ChecklistVersion.id == vid, ChecklistVersion.checklist == cl)
    if not v:
        raise HTTPError(404)
    return render("checklists/print.html", cl=cl, v=v, items=v.ordered_items())


def checklists_for(department=None, location=None, round_type=None):
    """対象（部署・場所）に割り当てられたチェックリスト"""
    dep_id = department.id if department else (location.department_id if location else None)
    result = []
    qy = Checklist.select().where(Checklist.active == True)  # noqa: E712
    if round_type:
        qy = qy.where(Checklist.round_type == round_type)
    for cl in qy.order_by(Checklist.round_type, Checklist.id):
        hit = False
        for a in cl.assignments:
            if a.target_type == "all":
                hit = True
            elif a.target_type == "department" and dep_id and a.department_id == dep_id:
                hit = True
            elif a.target_type == "location" and location and a.location_id == location.id:
                hit = True
            elif a.target_type == "kind" and location and a.kind == location.kind:
                hit = True
            if hit:
                break
        if hit and cl.current_version():
            result.append(cl)
    return result
