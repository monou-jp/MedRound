# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 門王（monou.jp）and MedRound contributors
"""ログイン・初期設定・ダッシュボード・通知・写真・QR読み取り"""
import datetime as dt
import hmac

import bottle
from bottle import HTTPError, request, static_file

from .. import auth, config, settings
from ..auth import audit, current_user, login_required
from ..models import (Checklist, Finding, Location, Notification, Photo, Plan, PlanMember, Round, RoundType,
                      User, UserTeam, now)
from ..services import analytics, samples
from ..web import app, back, f, fiscal_range, fiscal_year_of, q, render, safe_local_path, to_int


# ------------------------------------------------------------------ 静的ファイル
@app.get("/static/<path:path>")
def static(path):
    resp = static_file(path, root=str(config.BASE_DIR / "static"))
    resp.set_header("Cache-Control", "public, max-age=3600")
    return resp


@app.get("/sw.js")
def service_worker():
    # キャッシュ名にバージョンを埋め込み、アップデート時に古い CSS/JS が残らないようにする
    src = (config.BASE_DIR / "static" / "js" / "sw.js").read_text(encoding="utf-8")
    bottle.response.content_type = "application/javascript; charset=utf-8"
    bottle.response.set_header("Service-Worker-Allowed", "/")
    bottle.response.set_header("Cache-Control", "no-cache")
    return src.replace("__VERSION__", config.APP_VERSION)


@app.get("/health")
def health():
    return {"status": "ok", "app": config.APP_NAME, "version": config.APP_VERSION}


# ------------------------------------------------------------------ 初期設定
@app.route("/setup", method=["GET", "POST"])
def setup():
    if User.select().exists():
        bottle.redirect("/")
    error = None
    # サーバ自身（localhost）以外からの初期設定にはセットアップトークンを要求する
    # （院内 LAN に公開した直後に第三者が先に管理者を作ってしまうのを防ぐ）
    need_token = not auth.is_local_request()
    if request.method == "POST":
        login_id, name, pw = f("login_id"), f("name"), f("password")
        problem = auth.password_problem(pw)
        fsm = to_int(f("fiscal_start_month") or "4")
        if need_token and not hmac.compare_digest(f("setup_token"), config.setup_token()):
            error = ("セットアップトークンが違います。サーバの起動画面に表示されたトークン、"
                     "または data/setup_token.txt の内容を入力してください。")
        elif not login_id or not name:
            error = "管理者のログインIDと氏名を入力してください"
        elif problem:
            error = problem
        elif pw != f("password2"):
            error = "確認用パスワードが一致しません"
        elif fsm is None or not 1 <= fsm <= 12:
            error = "年度開始月は 1〜12 で入力してください"
        else:
            settings.set("hospital_name", f("hospital_name") or "サンプル病院")
            settings.set("base_url", f("base_url"))
            settings.set("fiscal_start_month", str(fsm))
            u = User.create(login_id=login_id, name=name, password_hash=auth.hash_password(pw), role="admin")
            if f("samples") == "1":
                samples.create_samples(u)
            audit("setup", "system", "", "初期設定を完了", user=u)
            if f("demo") == "1":
                from ..services import demo
                # 本番インストールで既知のパスワード（demo1234）のアカウントを有効にしない
                demo.seed(keep_admin=u, deactivate_others=not config.DEMO_MODE)
            config.clear_setup_token()
            auth.create_session(u)
            back("/", "初期設定が完了しました。次に「マスタ」で部署・場所を登録してください。")
    if need_token:
        config.setup_token()  # 未生成なら data/setup_token.txt を作る
    return render("setup.html", error=error, need_token=need_token)


# ------------------------------------------------------------------ ログイン
@app.route("/login", method=["GET", "POST"])
def login():
    error = None
    nxt = q("next") or f("next") or "/"
    if not nxt.startswith("/") or nxt.startswith("//"):
        nxt = "/"
    if request.method == "POST":
        u = User.get_or_none(User.login_id == f("login_id"))
        if u and u.locked_until and u.locked_until > now():
            error = "ログイン失敗が続いたため一時的にロックされています。しばらくしてからお試しください。"
        elif u and u.active and auth.verify_password(f("password"), u.password_hash):
            u.failed_count = 0
            u.locked_until = None
            u.last_login = now()
            u.save()
            auth.create_session(u)
            audit("login", "user", u.id, "ログイン", user=u)
            bottle.redirect(nxt)
        else:
            if u:
                u.failed_count += 1
                if u.failed_count >= config.LOGIN_MAX_FAIL:
                    u.locked_until = now() + dt.timedelta(minutes=config.LOGIN_LOCK_MINUTES)
                    u.failed_count = 0
                u.save()
            audit("login_failed", "user", u.id if u else "", f"ID: {f('login_id')[:40]}", user=u)
            error = error or "ログインIDまたはパスワードが違います"
    demo_users = []
    if config.DEMO_MODE:
        demo_users = list(User.select().where(User.active == True).order_by(User.id).limit(8))  # noqa: E712
    return render("login.html", error=error, next=nxt, demo_users=demo_users)


@app.get("/logout")
def logout():
    u = current_user()
    if u:
        audit("logout", "user", u.id, "ログアウト")
    auth.destroy_session()
    bottle.redirect("/login")


@app.route("/account/password", method=["GET", "POST"])
@login_required
def account_password():
    u = current_user()
    error = None
    if request.method == "POST":
        if config.DEMO_MODE:
            back("/", "デモモードではパスワードを変更できません", "warn")
        if not auth.verify_password(f("current"), u.password_hash):
            error = "現在のパスワードが違います"
        elif f("new") != f("new2"):
            error = "確認用パスワードが一致しません"
        else:
            error = auth.password_problem(f("new"))
        if not error:
            u.password_hash = auth.hash_password(f("new"))
            u.must_change_pw = False
            u.save()
            auth.destroy_other_sessions(u)
            audit("update", "user", u.id, "パスワード変更（他の端末のログインは無効化）")
            back("/", "パスワードを変更しました")
    return render("account_password.html", error=error)


# ------------------------------------------------------------------ ダッシュボード
@app.get("/")
@login_required
def dashboard():
    u = current_user()
    today = dt.date.today()
    week = today + dt.timedelta(days=7)
    ctx = {}
    if auth.can(u, "view_all"):
        my_plan_ids = [pm.plan_id for pm in PlanMember.select().where(PlanMember.user == u)]
        ctx["upcoming"] = list(Plan.select().where(Plan.status == "planned", Plan.planned_date.between(today, week))
                               .order_by(Plan.planned_date).limit(30))
        ctx["my_plan_ids"] = set(my_plan_ids)
        ctx["missed"] = list(Plan.select().where(Plan.status == "planned", Plan.planned_date < today)
                             .order_by(Plan.planned_date).limit(10))
        ctx["missed_count"] = Plan.select().where(Plan.status == "planned", Plan.planned_date < today).count()
        ctx["overdue"] = list(Finding.select().where(Finding.status.in_(["open", "returned", "reported"]),
                                                     Finding.due_date < today).order_by(Finding.due_date).limit(10))
        ctx["overdue_count"] = Finding.select().where(Finding.status.in_(["open", "returned", "reported"]),
                                                      Finding.due_date < today).count()
        reviewable = Finding.select().where(Finding.status == "reported").order_by(Finding.id)
        ctx["to_review"] = [x for x in reviewable if auth.can_review_finding(u, x)][:10]
        ctx["recent"] = list(Round.select().order_by(Round.conducted_on.desc(), Round.id.desc()).limit(8))
        fy = fiscal_year_of(today)
        s, e = fiscal_range(fy)
        ctx["fy"] = fy
        ctx["by_type"] = analytics.by_group(s, e, "round_type")
        ctx["fsum"] = analytics.finding_summary(s, e)
    if u.role == "dept" or u.department_id:
        ctx["dept_open"] = list(Finding.select().where(Finding.department == u.department_id,
                                                       Finding.status.in_(["open", "returned", "reported"]))
                                .order_by(Finding.due_date))
        ctx["dept_rounds"] = list(Round.select().where(Round.department == u.department_id)
                                  .order_by(Round.conducted_on.desc()).limit(8))
    ctx["notes"] = list(Notification.select().where(Notification.user == u, Notification.read_at.is_null())
                        .order_by(Notification.id.desc()).limit(8))
    return render("dashboard.html", **ctx)


# ------------------------------------------------------------------ 通知
@app.get("/notifications")
@login_required
def notifications():
    u = current_user()
    items = list(Notification.select().where(Notification.user == u).order_by(Notification.id.desc()).limit(200))
    return render("notifications.html", items=items)


@app.post("/notifications/read")
@login_required
def notifications_read():
    u = current_user()
    nid = to_int(f("id"))
    qy = Notification.update(read_at=now()).where(Notification.user == u, Notification.read_at.is_null())
    if f("id"):
        qy = qy.where(Notification.id == (nid or 0))
    qy.execute()
    back(safe_local_path(f("link"), "/notifications"))


# ------------------------------------------------------------------ 写真
def photo_visible(u, p: Photo):
    if auth.can(u, "view_all"):
        return True
    # 指摘・改善報告の写真は指摘の閲覧範囲（自部署のみ）に合わせる
    if p.finding_id:
        return bool(u.department_id) and p.finding.department_id == u.department_id
    if p.report_id:
        return bool(u.department_id) and p.report.finding.department_id == u.department_id
    dep = None
    if p.round_id:
        dep = p.round.department_id
    elif p.answer_id:
        dep = p.answer.round.department_id
    return auth.can_view_department(u, dep)


@app.get("/photo/<uid>")
@login_required
def photo(uid):
    p = Photo.get_or_none(Photo.uuid == uid)
    if not p or not photo_visible(current_user(), p):
        raise HTTPError(404)
    resp = static_file(p.filename, root=str(config.UPLOAD_DIR), mimetype=p.mime)
    resp.set_header("Cache-Control", "private, max-age=86400")
    return resp


# ------------------------------------------------------------------ QR 読み取り・場所
@app.get("/scan")
@login_required
def scan_page():
    return render("scan.html")


@app.get("/s/<token>")
@login_required
def scan_token(token):
    loc = Location.get_or_none(Location.qr_token == token)
    if not loc:
        back("/scan", "QRコードに対応する場所が見つかりません（登録が削除された可能性があります）", "warn")
    bottle.redirect(f"/rounds/start?location={loc.id}")


@app.get("/outbox")
@login_required
def outbox():
    return render("outbox.html")


# ------------------------------------------------------------------ ヘルプ
@app.get("/help")
@login_required
def help_page():
    return render("help.html", round_types=list(RoundType.select().order_by(RoundType.sort)),
                  teams=list(UserTeam.select().where(UserTeam.user == current_user())),
                  checklists_count=Checklist.select().count())
