# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 門王（monou.jp）and MedRound contributors
"""管理：監査ログ・バックアップ・CSV入出力・デモ"""
import datetime as dt
import shutil
import tempfile
from pathlib import Path

from bottle import HTTPError, request, response, static_file

from .. import config
from ..auth import audit, current_user, require
from ..models import AuditLog, Checklist, ChecklistVersion, Finding, User
from ..services import backup, csvio
from ..web import Pager, app, back, f, fiscal_range, fiscal_year_of, parse_date, q, render, to_int


def _csv_response(name, header, rows):
    response.content_type = "text/csv; charset=utf-8"
    response.set_header("Content-Disposition", f'attachment; filename="{name}"')
    return csvio.to_csv_bytes(header, rows)


# ------------------------------------------------------------------ 監査ログ
@app.get("/admin/audit")
@require("audit.view")
def audit_list():
    qy = AuditLog.select().order_by(AuditLog.id.desc())
    if q("action"):
        qy = qy.where(AuditLog.action == q("action"))
    if q("user"):
        qy = qy.where(AuditLog.user_name.contains(q("user")))
    if q("target"):
        qy = qy.where(AuditLog.target_type == q("target"))
    d1, d2 = parse_date(q("from")), parse_date(q("to"))
    if d1:
        qy = qy.where(AuditLog.at >= dt.datetime.combine(d1, dt.time()))
    if d2:
        qy = qy.where(AuditLog.at <= dt.datetime.combine(d2, dt.time.max))
    if q("id"):
        qy = qy.where(AuditLog.target_id == q("id"))
    actions = [a.action for a in AuditLog.select(AuditLog.action).distinct()]
    targets = [a.target_type for a in AuditLog.select(AuditLog.target_type).distinct() if a.target_type]
    return render("admin/audit.html", pager=Pager(qy, 100), actions=sorted(actions), targets=sorted(targets),
                  args=request.query)


@app.get("/admin/audit.csv")
@require("audit.view")
def audit_csv():
    d1 = parse_date(q("from"), dt.date.today() - dt.timedelta(days=30))
    d2 = parse_date(q("to"), dt.date.today())
    audit("export", "audit_log", "", f"{d1}〜{d2}")
    h, rows = csvio.export_audit_log(d1, d2)
    return _csv_response(f"medround_auditlog_{d1:%Y%m%d}_{d2:%Y%m%d}.csv", h, rows)


# ------------------------------------------------------------------ バックアップ
@app.get("/admin/backup")
@require("backup")
def backup_page():
    return render("admin/backup.html", items=backup.list_backups(), backup_dir=str(config.BACKUP_DIR))


@app.post("/admin/backup/create")
@require("backup")
def backup_create():
    p = backup.create("manual", note=f("note"))
    audit("backup", "system", "", p.name)
    back("/admin/backup", f"バックアップを作成しました：{p.name}")


@app.get("/admin/backup/download/<name>")
@require("backup")
def backup_download(name):
    try:
        p = backup.safe_path(name)
    except ValueError:
        raise HTTPError(400)
    if not p.exists():
        raise HTTPError(404)
    audit("export", "backup", "", p.name)
    return static_file(p.name, root=str(p.parent), download=p.name)


@app.post("/admin/backup/delete/<name>")
@require("backup")
def backup_delete(name):
    try:
        p = backup.safe_path(name)
    except ValueError:
        raise HTTPError(400)
    p.unlink(missing_ok=True)
    audit("delete", "backup", "", p.name)
    back("/admin/backup", "削除しました")


@app.post("/admin/backup/restore")
@require("backup")
def backup_restore():
    if config.DEMO_MODE:
        back("/admin/backup", "デモモードでは復元できません", "warn")
    if f("confirm") != "復元する":
        back("/admin/backup", "確認欄に「復元する」と入力してください", "err")
    name = f("name")
    up = request.files.get("file")
    me = current_user().login_id
    tmpdir = None
    try:
        if up and up.filename:
            tmpdir = tempfile.mkdtemp(prefix="medround_restore_")
            tmp = Path(tmpdir) / "restore.zip"
            up.save(str(tmp))
            src = tmp
        else:
            src = backup.safe_path(name)
        man, pre = backup.restore(src)
    except Exception as e:
        back("/admin/backup", f"復元できませんでした：{e}", "err")
    finally:
        if tmpdir:
            shutil.rmtree(tmpdir, ignore_errors=True)
    u = User.get_or_none(User.login_id == me)
    audit("restore", "system", "", f"{src.name}（{man.get('created_at', '')}）復元前バックアップ: {pre.name}", user=u)
    back("/login", f"復元しました（{man.get('created_at', '')[:16]} 時点）。再度ログインしてください。")


# ------------------------------------------------------------------ CSV
EXPORTS = {
    "departments": ("部署", csvio.export_departments),
    "locations": ("場所・設備（QRトークン含む）", csvio.export_locations),
    "users": ("ユーザー", csvio.export_users),
}


@app.get("/admin/csv")
@require("csv.import")
def csv_hub():
    fy = fiscal_year_of(dt.date.today())
    s, e = fiscal_range(fy)
    return render("admin/csv.html", s=s, e=e,
                  checklists=list(Checklist.select().order_by(Checklist.round_type, Checklist.id)))


@app.get("/admin/csv/export/<kind>")
@require("csv.import")
def csv_export(kind):
    s = parse_date(q("from"), fiscal_range(fiscal_year_of(dt.date.today()))[0])
    e = parse_date(q("to"), dt.date.today())
    if kind in EXPORTS:
        if kind == "users" and current_user().role != "admin":
            raise HTTPError(403)
        h, rows = EXPORTS[kind][1]()
    elif kind == "plans":
        h, rows = csvio.export_plans(s, e)
    elif kind == "rounds":
        h, rows = csvio.export_rounds(s, e, to_int(q("round_type")), to_int(q("department")))
    elif kind == "answers":
        h, rows = csvio.export_answers(s, e, to_int(q("round_type")), to_int(q("department")))
    elif kind == "findings":
        h, rows = csvio.export_findings(Finding.select().where(
            Finding.created_at.between(dt.datetime.combine(s, dt.time()), dt.datetime.combine(e, dt.time.max)))
            .order_by(Finding.no))
    elif kind == "items":
        v = ChecklistVersion.get_or_none(ChecklistVersion.id == to_int(q("version")))
        if not v:
            raise HTTPError(404)
        h, rows = csvio.export_items(v)
        kind = f"items_{v.checklist.id}_v{v.version_no}"
    elif kind.startswith("template_"):
        tpl = {"template_departments": csvio.DEPT_HEADER, "template_locations": csvio.LOC_HEADER,
               "template_users": csvio.USER_HEADER, "template_plans": csvio.PLAN_HEADER,
               "template_items": csvio.ITEM_HEADER}.get(kind)
        if not tpl:
            raise HTTPError(404)
        h, rows = tpl, []
    else:
        raise HTTPError(404)
    audit("export", "csv", kind, f"{len(rows)}行")
    return _csv_response(f"medround_{kind}_{dt.date.today():%Y%m%d}.csv", h, rows)


@app.post("/admin/csv/import/<kind>")
@require("csv.import")
def csv_import(kind):
    up = request.files.get("file")
    if not up or not up.filename:
        back("/admin/csv", "CSVファイルを選んでください", "err")
    rows = csvio.read_rows(up.file.read())
    me = current_user()
    if kind in ("departments", "locations", "users") and me.role != "admin":
        raise HTTPError(403)
    extra = ""
    redirect_to = "/admin/csv"
    if kind == "departments":
        c, u, errs = csvio.import_departments(rows)
    elif kind == "locations":
        c, u, errs = csvio.import_locations(rows, default_kind=f("default_kind") or "area")
    elif kind == "users":
        c, u, errs, temps = csvio.import_users(rows)
        audit("import", "csv", kind, {"created": c, "updated": u, "errors": errs[:20]})
        # 仮パスワードは Cookie（フラッシュ）に載せず、この画面でのみ表示する
        return render("admin/csv_result.html", created=c, updated=u, errs=errs, temps=temps)
    elif kind == "plans":
        c, u, errs = csvio.import_plans(rows, me)
    elif kind == "items":
        cl = Checklist.get_or_none(Checklist.id == to_int(f("checklist")))
        if not cl:
            back("/admin/csv", "チェックリストを選んでください", "err")
        v = cl.draft_version()
        if not v:
            latest = cl.versions.order_by(ChecklistVersion.version_no.desc()).first()
            v = ChecklistVersion.create(checklist=cl, version_no=(latest.version_no + 1 if latest else 1),
                                        status="draft", created_by=me)
        n, errs = csvio.import_items(v, rows, replace=f("mode") != "append")
        c, u = n, 0
        redirect_to = f"/checklists/{cl.id}/draft"
    else:
        raise HTTPError(404)
    audit("import", "csv", kind, {"created": c, "updated": u, "errors": errs[:20]})
    msg = f"取込完了：新規 {c} 件・更新 {u} 件" + (f"・エラー {len(errs)} 件（{'; '.join(errs[:5])}）" if errs else "") + extra
    back(redirect_to, msg, "warn" if errs else "ok")


# ------------------------------------------------------------------ デモ
@app.post("/admin/demo/reset")
@require("master.edit")
def demo_reset():
    if not config.DEMO_MODE:
        back("/", "デモモードではありません", "err")
    from ..services import demo
    demo.reset()
    back("/login", "デモデータを初期化しました")
