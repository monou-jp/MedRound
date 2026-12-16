# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 門王（monou.jp）and MedRound contributors
"""マスタ管理：部署・場所（QR）・ラウンド種別・ユーザー・設定"""
import re
import secrets
import uuid

from bottle import HTTPError, request, response

from .. import auth, config, settings
from ..auth import audit, current_user, require
from ..models import (LOCATION_KINDS, Department, Location, RoundType, Session, User, UserTeam)
from ..services import qr
from ..web import app, back, base_url, f, flist, q, render, to_int

COLOR_RE = re.compile(r"^#[0-9a-fA-F]{3,8}$")


def _get(model, oid):
    obj = model.get_or_none(model.id == oid)
    if obj is None:
        raise HTTPError(404, "見つかりません")
    return obj


# ------------------------------------------------------------------ 部署
@app.get("/masters/departments")
@require("view_all")
def departments():
    items = list(Department.select().order_by(Department.sort, Department.code))
    edit = Department.get_or_none(Department.id == to_int(q("edit"))) if q("edit") else None
    return render("masters/departments.html", items=items, edit=edit)


@app.post("/masters/departments/save")
@require("master.edit")
def department_save():
    did = to_int(f("id"))
    code, name = f("code"), f("name")
    if not code or not name:
        back("/masters/departments", "コードと名称は必須です", "err")
    dup = Department.select().where(Department.code == code)
    if did:
        dup = dup.where(Department.id != did)
    if dup.exists():
        back("/masters/departments", f"コード {code} は既に使われています", "err")
    d = _get(Department, did) if did else Department()
    before = {"code": d.code, "name": d.name} if did else None
    d.code, d.name, d.category = code, name, f("category")
    d.sort = to_int(f("sort"), 0)
    d.active = f("active", "1") == "1"
    d.save()
    audit("update" if did else "create", "department", d.id, {"before": before, "after": {"code": code, "name": name}})
    back("/masters/departments", "部署を保存しました")


# ------------------------------------------------------------------ 場所・設備
@app.get("/masters/locations")
@require("view_all")
def locations():
    qy = Location.select().order_by(Location.department, Location.code)
    dep = to_int(q("department"))
    if dep:
        qy = qy.where(Location.department == dep)
    if q("kind"):
        qy = qy.where(Location.kind == q("kind"))
    if q("show") != "all":
        qy = qy.where(Location.active == True)  # noqa: E712
    edit = Location.get_or_none(Location.id == to_int(q("edit"))) if q("edit") else None
    return render("masters/locations.html", items=list(qy), edit=edit, kinds=LOCATION_KINDS,
                  departments=list(Department.select().where(Department.active == True).order_by(Department.sort)),  # noqa: E712
                  dep=dep, kind=q("kind"), show=q("show"))


@app.post("/masters/locations/save")
@require("master.edit")
def location_save():
    lid = to_int(f("id"))
    code, name = f("code"), f("name")
    if not code or not name:
        back("/masters/locations", "コードと名称は必須です", "err")
    dup = Location.select().where(Location.code == code)
    if lid:
        dup = dup.where(Location.id != lid)
    if dup.exists():
        back("/masters/locations", f"コード {code} は既に使われています", "err")
    loc = _get(Location, lid) if lid else Location()
    loc.code, loc.name = code, name
    loc.department = to_int(f("department")) or None
    loc.kind = f("kind") if f("kind") in LOCATION_KINDS else "area"
    loc.floor, loc.note, loc.external_ref = f("floor"), f("note"), f("external_ref")
    loc.active = f("active", "1") == "1"
    loc.save()
    audit("update" if lid else "create", "location", loc.id, {"code": code, "name": name})
    back("/masters/locations", "場所を保存しました")


@app.post("/masters/locations/<lid:int>/regen")
@require("master.edit")
def location_regen(lid):
    loc = _get(Location, lid)
    loc.qr_token = uuid.uuid4().hex[:12]
    loc.save()
    audit("update", "location", lid, "QRコードを再発行（旧ラベルは無効）")
    back("/masters/locations", f"{loc.name} のQRコードを再発行しました。新しいラベルを貼り替えてください。")


@app.get("/masters/locations/<lid:int>/qr.svg")
@require("view_all")
def location_qr(lid):
    loc = _get(Location, lid)
    response.content_type = "image/svg+xml"
    response.set_header("Content-Disposition", f'inline; filename="qr_{loc.code}.svg"')
    return qr.svg_bytes(qr.location_url(base_url(), loc))


@app.get("/masters/locations/labels")
@require("view_all")
def location_labels():
    ids = [to_int(x) for x in request.query.getall("id") if to_int(x)]
    qy = Location.select().where(Location.active == True).order_by(Location.department, Location.code)  # noqa: E712
    if ids:
        qy = qy.where(Location.id.in_(ids))
    dep = to_int(q("department"))
    if dep:
        qy = qy.where(Location.department == dep)
    b = base_url()
    labels = [{"loc": loc, "url": qr.location_url(b, loc), "svg": qr.svg(qr.location_url(b, loc), scale=3)} for loc in qy]
    audit("print", "location", "", f"QRラベル印刷 {len(labels)}件")
    return render("masters/qr_labels.html", labels=labels, base=b)


# ------------------------------------------------------------------ ラウンド種別
@app.get("/masters/round-types")
@require("view_all")
def round_types():
    edit = RoundType.get_or_none(RoundType.id == to_int(q("edit"))) if q("edit") else None
    items = list(RoundType.select().order_by(RoundType.sort))
    members = {}
    for ut in UserTeam.select().join(User).where(User.active == True):  # noqa: E712
        members.setdefault(ut.round_type_id, []).append(ut.user)
    return render("masters/round_types.html", items=items, edit=edit, members=members)


@app.post("/masters/round-types/save")
@require("checklist.edit")
def round_type_save():
    rid = to_int(f("id"))
    code, name = f("code"), f("name")
    if not code or not name:
        back("/masters/round-types", "コードと名称は必須です", "err")
    dup = RoundType.select().where(RoundType.code == code)
    if rid:
        dup = dup.where(RoundType.id != rid)
    if dup.exists():
        back("/masters/round-types", f"コード {code} は既に使われています", "err")
    rt = _get(RoundType, rid) if rid else RoundType()
    rt.code, rt.name, rt.team_name = code, name, f("team_name")
    rt.color = f("color") if COLOR_RE.match(f("color")) else "#2f6f8f"
    rt.description = f("description")
    rt.contains_personal_info = f("contains_personal_info") == "1"
    rt.sort = to_int(f("sort"), 0)
    rt.active = f("active", "1") == "1"
    rt.save()
    audit("update" if rid else "create", "round_type", rt.id, {"code": code, "name": name})
    back("/masters/round-types", "ラウンド種別を保存しました")


# ------------------------------------------------------------------ ユーザー
@app.get("/masters/users")
@require("user.manage")
def users():
    qy = User.select().order_by(User.active.desc(), User.role, User.login_id)
    if q("role"):
        qy = qy.where(User.role == q("role"))
    items = list(qy)
    teams = {}
    for ut in UserTeam.select():
        teams.setdefault(ut.user_id, []).append(ut.round_type)
    audit("view", "user_list", "", f"ユーザー一覧（{len(items)}件）")
    return render("masters/users.html", items=items, teams=teams, role=q("role"))


@app.get("/masters/users/new")
@app.get("/masters/users/<uid:int>")
@require("user.manage")
def user_form(uid=None):
    u = _get(User, uid) if uid else None
    if u:
        audit("view", "user", uid, u.login_id)
    team_ids = {t.round_type_id for t in UserTeam.select().where(UserTeam.user == u)} if u else set()
    return render("masters/user_form.html", u=u, team_ids=team_ids, role_desc=auth.ROLE_DESC,
                  departments=list(Department.select().where(Department.active == True).order_by(Department.sort)),  # noqa: E712
                  round_types=list(RoundType.select().where(RoundType.active == True).order_by(RoundType.sort)))  # noqa: E712


@app.post("/masters/users/save")
@require("user.manage")
def user_save():
    uid = to_int(f("id"))
    login_id, name, role = f("login_id"), f("name"), f("role")
    if not login_id or not name or role not in auth.ROLES:
        back(f"/masters/users/{uid}" if uid else "/masters/users/new", "ログインID・氏名・役割は必須です", "err")
    dup = User.select().where(User.login_id == login_id)
    if uid:
        dup = dup.where(User.id != uid)
    if dup.exists():
        back(f"/masters/users/{uid}" if uid else "/masters/users/new", "そのログインIDは既に使われています", "err")
    me = current_user()
    u = _get(User, uid) if uid else User(password_hash="")
    before = {"role": u.role, "active": u.active, "department": u.department_id} if uid else None
    if uid == me.id and (role != "admin" or f("active", "1") != "1"):
        back(f"/masters/users/{uid}", "自分自身の管理者権限・有効状態は変更できません", "err")
    u.login_id, u.name, u.role = login_id, name, role
    u.department = to_int(f("department")) or None
    u.email = f("email")
    u.active = f("active", "1") == "1"
    temp = None
    if not uid:
        pw = f("password")
        if pw:
            prob = auth.password_problem(pw)
            if prob:
                back("/masters/users/new", prob, "err")
        else:
            pw = temp = "Mr-" + secrets.token_urlsafe(6)
        u.password_hash = auth.hash_password(pw)
        u.must_change_pw = True
    u.save()
    UserTeam.delete().where(UserTeam.user == u).execute()
    for rt in flist("teams"):
        if to_int(rt):
            UserTeam.create(user=u, round_type=to_int(rt))
    if not u.active:
        Session.delete().where(Session.user == u).execute()
    audit("update" if uid else "create", "user", u.id,
          {"login_id": login_id, "before": before, "after": {"role": role, "active": u.active,
                                                             "department": u.department_id}})
    msg = "ユーザーを保存しました"
    if temp:
        msg += f"。初期パスワード: {temp}（初回ログイン時に変更を求めます）"
    back("/masters/users", msg)


@app.post("/masters/users/<uid:int>/reset")
@require("user.manage")
def user_reset(uid):
    if config.DEMO_MODE:
        back("/masters/users", "デモモードではパスワードを変更できません", "warn")
    u = _get(User, uid)
    temp = "Mr-" + secrets.token_urlsafe(6)
    u.password_hash = auth.hash_password(temp)
    u.must_change_pw = True
    u.failed_count = 0
    u.locked_until = None
    u.save()
    Session.delete().where(Session.user == u).execute()
    audit("update", "user", uid, "パスワードリセット")
    back("/masters/users", f"{u.name} さんの仮パスワード: {temp}（本人に伝え、初回ログインで変更）")


# ------------------------------------------------------------------ 設定
@app.route("/admin/settings", method=["GET", "POST"])
@require("master.edit")
def settings_page():
    if request.method == "POST":
        changed = {}
        for it in settings.all_items():
            key = it["key"]
            if config.DEMO_MODE and key in settings.DEMO_LOCKED:
                continue  # 公開デモでは外部への送信や URL 書き換えにつながる設定を変更させない
            if it["kind"] == "bool":
                val = "1" if f(key) == "1" else "0"
            else:
                val = f(key, it["value"])
                if it["kind"] == "password":
                    if f(key + "__clear") == "1":
                        val = ""
                    elif val == "":
                        continue
                if it["kind"] == "int":
                    iv = to_int(val)
                    lo, hi = settings.INT_RANGES.get(key, (0, 100000))
                    if iv is None or not lo <= iv <= hi:
                        continue
                    val = str(iv)
            if str(val) != str(it["value"]):
                changed[key] = "***" if it["kind"] == "password" else val
                settings.set(key, val)
        audit("update", "settings", "", changed)
        back("/admin/settings", "設定を保存しました")
    return render("admin/settings.html", items=settings.all_items())


