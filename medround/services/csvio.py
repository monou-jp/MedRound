# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 門王（monou.jp）and MedRound contributors
"""CSV 入出力（Excel 台帳からの移行用）

- 出力は UTF-8（BOM付き）。Excel でダブルクリックして文字化けしない
- 取込は UTF-8 / UTF-8(BOM) / Shift_JIS(CP932) を自動判別
- 見出しは日本語・英語どちらでもよい（別名を受け付ける）
"""
import csv
import datetime as dt
import io
import secrets

from .. import auth
from ..models import (EVAL_TYPES, LOCATION_KINDS, Answer, AuditLog, ChecklistItem, Department, Finding,
                      FindingReport, Location, Plan, PlanMember, Round, RoundType, User, UserTeam, db)
from . import scoring


_FORMULA_PREFIX = ("=", "+", "-", "@", "\t", "\r")


def cell(v):
    """CSV インジェクション対策：Excel で数式として解釈される文字で始まる文字列の先頭に ' を付ける"""
    if v is None:
        return ""
    if isinstance(v, str) and v.startswith(_FORMULA_PREFIX):
        return "'" + v
    return v


def to_csv_bytes(header, rows):
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\r\n")
    w.writerow(header)
    for r in rows:
        w.writerow([cell(v) for v in r])
    return buf.getvalue().encode("utf-8-sig")


def _int(s, default=0):
    try:
        return int(float(str(s).strip()))
    except (TypeError, ValueError):
        return default


def decode(data: bytes) -> str:
    for enc in ("utf-8-sig", "cp932"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def read_rows(data: bytes):
    text = decode(data)
    rd = csv.DictReader(io.StringIO(text))
    rows = []
    for r in rd:
        rows.append({(k or "").strip(): (v or "").strip() for k, v in r.items() if k is not None})
    return rows


def pick(row, *names, default=""):
    for n in names:
        if n in row and row[n] != "":
            return row[n]
    return default


def truthy(v, default=True):
    if v == "" or v is None:
        return default
    return str(v).strip().lower() in ("1", "true", "yes", "y", "有効", "○", "はい", "可", "必須")


def _date(s):
    if not s:
        return None
    s = s.replace("/", "-").replace(".", "-")
    try:
        y, m, d = [int(x) for x in s.split(" ")[0].split("-")[:3]]
        return dt.date(y, m, d)
    except Exception:
        return None


def _dep_lookup(val):
    if not val:
        return None
    return (Department.get_or_none(Department.code == val) or Department.get_or_none(Department.name == val))


# ------------------------------------------------------------------ 部署
DEPT_HEADER = ["コード", "名称", "区分", "表示順", "有効"]


def export_departments():
    return DEPT_HEADER, [[d.code, d.name, d.category, d.sort, 1 if d.active else 0]
                         for d in Department.select().order_by(Department.sort)]


def import_departments(rows):
    c = u = 0
    errs = []
    with db.atomic():
        for i, r in enumerate(rows, 2):
            code, name = pick(r, "コード", "部署コード", "code"), pick(r, "名称", "部署名", "name")
            if not code or not name:
                errs.append(f"{i}行目: コードと名称は必須")
                continue
            d = Department.get_or_none(Department.code == code)
            new = d is None
            d = d or Department(code=code)
            d.name, d.category = name, pick(r, "区分", "category", default=d.category or "")
            d.sort = _int(pick(r, "表示順", "sort", default=str(d.sort or 0)), d.sort or 0)
            d.active = truthy(pick(r, "有効", "active"))
            d.save()
            c, u = (c + 1, u) if new else (c, u + 1)
    return c, u, errs


# ------------------------------------------------------------------ 場所・設備
LOC_HEADER = ["コード", "名称", "部署コード", "種類", "フロア", "備考", "外部管理番号", "QRトークン", "有効"]
KIND_REV = {v: k for k, v in LOCATION_KINDS.items()}


def export_locations():
    rows = [[x.code, x.name, x.department.code if x.department else "", x.kind_label, x.floor, x.note,
             x.external_ref, x.qr_token, 1 if x.active else 0] for x in Location.select().order_by(Location.code)]
    return LOC_HEADER, rows


def import_locations(rows, default_kind="area"):
    """医療機器点検管理システム（MedEquip 等）の機器台帳CSVもそのまま取り込めるよう別名を広く受け付ける"""
    c = u = 0
    errs = []
    with db.atomic():
        for i, r in enumerate(rows, 2):
            code = pick(r, "コード", "場所コード", "code", "管理番号", "機器番号", "設置場所コード", "location_code")
            name = pick(r, "名称", "場所名", "name", "機器名", "設置場所", "location_name")
            if not code or not name:
                errs.append(f"{i}行目: コード（管理番号）と名称は必須")
                continue
            loc = Location.get_or_none(Location.code == code)
            new = loc is None
            loc = loc or Location(code=code)
            loc.name = name
            dv = pick(r, "部署コード", "部署", "設置部署", "管理部署", "department", "department_code")
            if dv:
                dep = _dep_lookup(dv)
                if dep is None:
                    errs.append(f"{i}行目: 部署「{dv}」が見つからないため部署なしで登録")
                loc.department = dep
            kv = pick(r, "種類", "kind")
            loc.kind = KIND_REV.get(kv, kv if kv in LOCATION_KINDS else (loc.kind if not new else default_kind))
            loc.floor = pick(r, "フロア", "階", "floor", default=loc.floor or "")
            loc.note = pick(r, "備考", "note", default=loc.note or "")
            loc.external_ref = pick(r, "外部管理番号", "external_ref", "管理番号", default=loc.external_ref or "")
            tok = pick(r, "QRトークン", "qr_token")
            if tok and not Location.select().where(Location.qr_token == tok, Location.code != code).exists():
                loc.qr_token = tok
            loc.active = truthy(pick(r, "有効", "active"))
            loc.save()
            c, u = (c + 1, u) if new else (c, u + 1)
    return c, u, errs


# ------------------------------------------------------------------ ユーザー
USER_HEADER = ["ログインID", "氏名", "役割", "部署コード", "メール", "所属チーム", "有効"]
ROLE_REV = {v: k for k, v in auth.ROLES.items()}


def export_users():
    teams = {}
    for t in UserTeam.select():
        teams.setdefault(t.user_id, []).append(t.round_type.code)
    rows = [[x.login_id, x.name, x.role, x.department.code if x.department else "", x.email,
             ";".join(teams.get(x.id, [])), 1 if x.active else 0] for x in User.select().order_by(User.login_id)]
    return USER_HEADER, rows


def import_users(rows):
    c = u = 0
    errs, temps = [], []
    with db.atomic():
        for i, r in enumerate(rows, 2):
            lid, name = pick(r, "ログインID", "login_id", "職員番号"), pick(r, "氏名", "name")
            role = pick(r, "役割", "role", default="viewer")
            role = ROLE_REV.get(role, role)
            if not lid or not name or role not in auth.ROLES:
                errs.append(f"{i}行目: ログインID・氏名・役割（{'/'.join(auth.ROLES)}）を確認")
                continue
            x = User.get_or_none(User.login_id == lid)
            new = x is None
            if new:
                temp = "Mr-" + secrets.token_urlsafe(6)
                x = User(login_id=lid, password_hash=auth.hash_password(temp), must_change_pw=True)
                temps.append((lid, name, temp))
            x.name, x.role = name, role
            dv = pick(r, "部署コード", "部署", "department")
            x.department = _dep_lookup(dv) if dv else x.department
            x.email = pick(r, "メール", "email", default=x.email or "")
            x.active = truthy(pick(r, "有効", "active"))
            x.save()
            tv = pick(r, "所属チーム", "teams")
            if tv:
                UserTeam.delete().where(UserTeam.user == x).execute()
                for code in [t.strip() for t in tv.replace("、", ";").replace(",", ";").split(";") if t.strip()]:
                    rt = RoundType.get_or_none(RoundType.code == code) or RoundType.get_or_none(RoundType.name == code)
                    if rt:
                        UserTeam.create(user=x, round_type=rt)
            c, u = (c + 1, u) if new else (c, u + 1)
    return c, u, errs, temps


# ------------------------------------------------------------------ 計画
PLAN_HEADER = ["予定日", "ラウンド種別コード", "部署コード", "場所コード", "責任者ログインID", "メンバーログインID", "状態", "備考"]


def export_plans(start=None, end=None):
    qy = Plan.select().order_by(Plan.planned_date)
    if start and end:
        qy = qy.where(Plan.planned_date.between(start, end))
    rows = []
    for p in qy:
        rows.append([p.planned_date.isoformat(), p.round_type.code, p.department.code if p.department else "",
                     p.location.code if p.location else "", p.leader.login_id if p.leader else "",
                     ";".join(pm.user.login_id for pm in p.members), p.status_label, p.note])
    return PLAN_HEADER, rows


def import_plans(rows, user=None):
    c = 0
    errs = []
    with db.atomic():
        for i, r in enumerate(rows, 2):
            d = _date(pick(r, "予定日", "date", "planned_date"))
            rtv = pick(r, "ラウンド種別コード", "ラウンド種別", "round_type")
            rt = RoundType.get_or_none(RoundType.code == rtv) or RoundType.get_or_none(RoundType.name == rtv)
            if not d or not rt:
                errs.append(f"{i}行目: 予定日・ラウンド種別を確認")
                continue
            dep = _dep_lookup(pick(r, "部署コード", "部署", "department"))
            lv = pick(r, "場所コード", "location")
            loc = Location.get_or_none(Location.code == lv) if lv else None
            if not dep and not loc:
                errs.append(f"{i}行目: 部署か場所のどちらかが必要")
                continue
            lead = User.get_or_none(User.login_id == pick(r, "責任者ログインID", "leader"))
            p = Plan.create(round_type=rt, department=dep or (loc.department if loc else None), location=loc,
                            planned_date=d, leader=lead, note=pick(r, "備考", "note"), created_by=user)
            for lid in pick(r, "メンバーログインID", "members").replace(",", ";").split(";"):
                m = User.get_or_none(User.login_id == lid.strip()) if lid.strip() else None
                if m:
                    PlanMember.create(plan=p, user=m)
            c += 1
    return c, 0, errs


# ------------------------------------------------------------------ チェックリスト項目
ITEM_HEADER = ["区分", "項目コード", "項目", "評価方法", "段階数", "合格値", "下限", "上限", "単位", "写真", "対象外可",
               "判定基準", "根拠"]
EVAL_REV = {"可否": "yesno", "適否": "yesno", "可否（適・否）": "yesno", "段階評価": "scale", "段階": "scale",
            "数値": "number", "自由記述": "text", "記述": "text"}
PHOTO_REV = {"任意": "none", "なし": "none", "": "none", "否のとき必須": "on_ng", "不適合のとき必須": "on_ng",
             "必須": "always", "常に必須": "always"}
PHOTO_LABEL = {"none": "任意", "on_ng": "不適合のとき必須", "always": "常に必須"}


def export_items(version):
    rows = []
    for it in version.ordered_items():
        rows.append([it.section, it.item_code, it.text, EVAL_TYPES.get(it.eval_type, it.eval_type),
                     it.scale_max if it.eval_type == "scale" else "", it.pass_value or "",
                     "" if it.num_min is None else it.num_min, "" if it.num_max is None else it.num_max, it.unit,
                     PHOTO_LABEL.get(it.photo_required, it.photo_required), 1 if it.allow_na else 0, it.guidance,
                     it.basis])
    return ITEM_HEADER, rows


def _num(s):
    try:
        return float(s) if s != "" else None
    except ValueError:
        return None


def import_items(version, rows, replace=True):
    errs = []
    with db.atomic():
        if replace:
            ChecklistItem.delete().where(ChecklistItem.version == version).execute()
        seq = ChecklistItem.select().where(ChecklistItem.version == version).count()
        for i, r in enumerate(rows, 2):
            text = pick(r, "項目", "確認項目", "text", "チェック項目")
            if not text:
                errs.append(f"{i}行目: 項目が空")
                continue
            ev = pick(r, "評価方法", "eval_type", default="yesno")
            ev = EVAL_REV.get(ev, ev)
            if ev not in EVAL_TYPES:
                errs.append(f"{i}行目: 評価方法「{ev}」不明のため可否で登録")
                ev = "yesno"
            ph = pick(r, "写真", "photo_required")
            seq += 1
            ChecklistItem.create(
                version=version, seq=seq, section=pick(r, "区分", "section"), item_code=pick(r, "項目コード", "code"),
                text=text, eval_type=ev, scale_max=max(2, min(10, int(_num(pick(r, "段階数", "scale_max")) or 5))),
                pass_value=int(_num(pick(r, "合格値", "pass_value"))) if _num(pick(r, "合格値", "pass_value")) else None,
                num_min=_num(pick(r, "下限", "num_min")), num_max=_num(pick(r, "上限", "num_max")),
                unit=pick(r, "単位", "unit"), photo_required=PHOTO_REV.get(ph, ph if ph in PHOTO_LABEL else "none"),
                allow_na=truthy(pick(r, "対象外可", "allow_na")), guidance=pick(r, "判定基準", "guidance"),
                basis=pick(r, "根拠", "basis"))
    return seq, errs


# ------------------------------------------------------------------ 実施記録・指摘（出力のみ）
def _round_rows(qy):
    header = ["記録ID", "実施日", "ラウンド種別", "チェックリスト", "版", "部署", "場所", "記録者", "メンバー", "適", "否",
              "対象外", "遵守率(%)", "評価点", "総評", "良好事例", "計画ID", "送信日時"]
    rows = [[r.id, r.conducted_on.isoformat(), r.round_type.name, r.checklist_version.checklist.name,
             r.checklist_version.version_no, r.department.name if r.department else "",
             r.location.name if r.location else "", r.leader.name if r.leader else "", r.members_text, r.ok_count,
             r.ng_count, r.na_count, r.compliance, r.score_avg, r.summary, r.good_summary, r.plan_id or "",
             r.submitted_at.strftime("%Y-%m-%d %H:%M") if r.submitted_at else ""] for r in qy]
    return header, rows


def _answer_rows(rids):
    header = ["記録ID", "実施日", "部署", "区分", "項目コード", "項目", "評価方法", "回答", "判定", "コメント", "良好事例"]
    rows = []
    qy = (Answer.select(Answer, ChecklistItem, Round).join(ChecklistItem).switch(Answer).join(Round)
          .where(Answer.round.in_(rids or [0])).order_by(Answer.round, ChecklistItem.seq))
    deps = {d.id: d.name for d in Department.select()}
    for a in qy:
        rows.append([a.round_id, a.round.conducted_on.isoformat(), deps.get(a.round.department_id, ""), a.item.section,
                     a.item.item_code, a.item.text, a.item.eval_label, scoring.display_value(a), a.result_label,
                     a.comment, 1 if a.good else 0])
    return header, rows


def _finding_rows(qy):
    header = ["指摘番号", "状態", "重要度", "ラウンド種別", "部署", "場所", "指摘内容", "詳細", "項目コード", "記録ID",
              "改善期限", "期限超過", "作成日", "完了日", "作成者"]
    rows = [[x.no, x.status_label, x.severity_label, x.round_type.name, x.department.name if x.department else "",
             x.location.name if x.location else "", x.title, x.detail, x.item_code, x.round_id or "",
             x.due_date.isoformat() if x.due_date else "", "超過" if x.is_overdue else "",
             x.created_at.strftime("%Y-%m-%d"), x.closed_at.strftime("%Y-%m-%d") if x.closed_at else "",
             x.created_by.name if x.created_by else ""] for x in qy]
    return header, rows


def _report_rows(fids):
    header = ["指摘番号", "報告日時", "報告者", "改善内容", "完了日", "確認結果", "確認コメント", "確認者", "確認日時"]
    rv = {"pending": "確認待ち", "approved": "承認", "returned": "差戻し"}
    rows = [[rp.finding.no, rp.reported_at.strftime("%Y-%m-%d %H:%M"), rp.reported_by.name if rp.reported_by else "",
             rp.content, rp.completed_on.isoformat() if rp.completed_on else "", rv.get(rp.review, rp.review),
             rp.review_comment, rp.reviewed_by.name if rp.reviewed_by else "",
             rp.reviewed_at.strftime("%Y-%m-%d %H:%M") if rp.reviewed_at else ""]
            for rp in FindingReport.select().where(FindingReport.finding.in_(fids or [0])).order_by(FindingReport.id)]
    return header, rows


def export_rounds(start, end, rt=None, dep=None):
    qy = Round.select().where(Round.conducted_on.between(start, end)).order_by(Round.conducted_on)
    if rt:
        qy = qy.where(Round.round_type == rt)
    if dep:
        qy = qy.where(Round.department == dep)
    return _round_rows(qy)


def export_answers(start, end, rt=None, dep=None):
    qy = Round.select(Round.id).where(Round.conducted_on.between(start, end))
    if rt:
        qy = qy.where(Round.round_type == rt)
    if dep:
        qy = qy.where(Round.department == dep)
    return _answer_rows([r.id for r in qy])


def export_findings(qy=None):
    return _finding_rows(qy if qy is not None else Finding.select().order_by(Finding.no))


def audit_tables(start, end, rt=None, dep=None):
    rq = Round.select().where(Round.conducted_on.between(start, end)).order_by(Round.conducted_on)
    if rt:
        rq = rq.where(Round.round_type == rt)
    if dep:
        rq = rq.where(Round.department == dep)
    rounds = list(rq)
    rids = [r.id for r in rounds]
    fq = Finding.select().where(Finding.round.in_(rids or [0])).order_by(Finding.no)
    fids = [x.id for x in fq]
    return {
        "rounds": _round_rows(rounds), "answers": _answer_rows(rids), "findings": _finding_rows(fq),
        "reports": _report_rows(fids), "plans": export_plans(start, end),
    }


def export_audit_log(start, end):
    header = ["日時", "ユーザー", "操作", "対象", "対象ID", "内容", "IPアドレス"]
    qy = AuditLog.select().where(AuditLog.at.between(dt.datetime.combine(start, dt.time()),
                                                     dt.datetime.combine(end, dt.time.max))).order_by(AuditLog.id)
    return header, [[a.at.strftime("%Y-%m-%d %H:%M:%S"), a.user_name, a.action, a.target_type, a.target_id, a.detail, a.ip]
                    for a in qy]
