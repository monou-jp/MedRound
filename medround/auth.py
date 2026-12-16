# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 門王（monou.jp）and MedRound contributors
"""認証・セッション・CSRF・権限・監査ログ"""
import datetime as dt
import functools
import hashlib
import hmac
import json
import secrets

from bottle import HTTPError, HTTPResponse, redirect, request, response

from . import config
from .models import AuditLog, Session, User, UserTeam, now

COOKIE = "mr_session"

ROLES = {
    "admin": "管理者",
    "lead": "ラウンド責任者",
    "rounder": "ラウンド実施者",
    "dept": "部署責任者",
    "viewer": "閲覧者（委員会・管理職）",
}

ROLE_DESC = {
    "admin": "全機能。ユーザー・マスタ・設定・バックアップ・監査ログ",
    "lead": "チェックリスト作成・改訂、計画、ラウンド実施、指摘の承認、全体閲覧・帳票",
    "rounder": "ラウンド実施、指摘作成、所属チームの指摘の承認、全体閲覧・帳票",
    "dept": "自部署のラウンド結果の閲覧、指摘への改善報告",
    "viewer": "全体の閲覧・分析・帳票出力（入力不可）",
}

PERMS = {
    "view_all": {"admin", "lead", "rounder", "viewer"},
    "round.do": {"admin", "lead", "rounder"},
    "checklist.edit": {"admin", "lead"},
    "plan.edit": {"admin", "lead"},
    "finding.create": {"admin", "lead", "rounder"},
    "finding.review": {"admin", "lead", "rounder"},
    "finding.report": {"admin", "lead", "dept"},
    "report.view": {"admin", "lead", "rounder", "viewer"},
    "master.edit": {"admin"},
    "user.manage": {"admin"},
    "audit.view": {"admin"},
    "backup": {"admin"},
    "csv.import": {"admin", "lead"},
}


# ------------------------------------------------------------------ パスワード
def hash_password(pw: str) -> str:
    salt = secrets.token_hex(16)
    it = 240000
    h = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt.encode(), it).hex()
    return f"pbkdf2_sha256${it}${salt}${h}"


def verify_password(pw: str, stored: str) -> bool:
    try:
        algo, it, salt, h = stored.split("$")
        calc = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt.encode(), int(it)).hex()
        return hmac.compare_digest(calc, h)
    except Exception:
        return False


def password_problem(pw: str):
    if len(pw) < 8:
        return "パスワードは8文字以上にしてください"
    if pw.isdigit() or pw.isalpha():
        return "パスワードは英字と数字（または記号）を組み合わせてください"
    return None


# ------------------------------------------------------------------ セッション
def client_ip():
    """クライアント IP。X-Forwarded-For は偽装できるため MEDROUND_TRUST_PROXY=1 のときだけ採用する"""
    if config.TRUST_PROXY:
        fwd = request.environ.get("HTTP_X_FORWARDED_FOR", "")
        if fwd:
            # 最後のプロキシが付けた値（右端）が信頼できる
            return fwd.split(",")[-1].strip()[:64]
    return request.environ.get("REMOTE_ADDR", "")[:64]


def is_local_request() -> bool:
    """サーバ自身（ループバック）からの直接アクセスか"""
    if request.environ.get("HTTP_X_FORWARDED_FOR"):
        return False
    return request.environ.get("REMOTE_ADDR", "") in ("127.0.0.1", "::1", "::ffff:127.0.0.1")


def create_session(user: User) -> Session:
    s = Session.create(token=secrets.token_urlsafe(32), user=user, csrf=secrets.token_urlsafe(24),
                       expires_at=now() + dt.timedelta(hours=config.SESSION_HOURS), ip=client_ip())
    response.set_cookie(COOKIE, s.token, path="/", httponly=True, samesite="lax",
                        secure=config.COOKIE_SECURE, max_age=int(config.SESSION_HOURS * 3600))
    return s


def destroy_other_sessions(user):
    """パスワード変更時など、現在のセッション以外を無効にする"""
    cur = request.environ.get("mr.session")
    qy = Session.delete().where(Session.user == user)
    if cur is not None:
        qy = qy.where(Session.token != cur.token)
    qy.execute()


def destroy_session():
    tok = request.get_cookie(COOKIE)
    if tok:
        Session.delete().where(Session.token == tok).execute()
    response.delete_cookie(COOKIE, path="/")


def load_session():
    request.environ["mr.user"] = None
    request.environ["mr.session"] = None
    tok = request.get_cookie(COOKIE)
    if not tok:
        return
    s = Session.get_or_none(Session.token == tok)
    if not s:
        return
    if s.expires_at < now():
        s.delete_instance()
        return
    u = s.user
    if not u.active:
        return
    # スライディング延長（残り半分を切ったら延長）
    if s.expires_at - now() < dt.timedelta(hours=config.SESSION_HOURS / 2):
        s.expires_at = now() + dt.timedelta(hours=config.SESSION_HOURS)
        s.save()
        response.set_cookie(COOKIE, s.token, path="/", httponly=True, samesite="lax",
                            secure=config.COOKIE_SECURE, max_age=int(config.SESSION_HOURS * 3600))
    request.environ["mr.user"] = u
    request.environ["mr.session"] = s


def current_user():
    return request.environ.get("mr.user")


def csrf_token():
    s = request.environ.get("mr.session")
    return s.csrf if s else ""


def check_csrf():
    s = request.environ.get("mr.session")
    if s is None:
        return
    tok = request.headers.get("X-CSRF-Token") or request.forms.get("_csrf") or ""
    if not hmac.compare_digest(tok, s.csrf):
        raise HTTPError(403, "CSRFトークンが一致しません。画面を再読み込みしてやり直してください。")


# ------------------------------------------------------------------ 権限
def can(user, perm) -> bool:
    return bool(user) and user.role in PERMS.get(perm, set())


def in_team(user, round_type) -> bool:
    if not user:
        return False
    return UserTeam.select().where(UserTeam.user == user, UserTeam.round_type == round_type).exists()


def can_review_finding(user, finding) -> bool:
    if not user:
        return False
    if user.role in ("admin", "lead"):
        return True
    if user.role == "rounder":
        return in_team(user, finding.round_type_id) or (finding.created_by_id == user.id)
    return False


def can_report_finding(user, finding) -> bool:
    if not user:
        return False
    if user.role in ("admin", "lead"):
        return True
    return user.role == "dept" and user.department_id and user.department_id == finding.department_id


def can_view_department(user, department_id) -> bool:
    from . import settings
    if not user:
        return False
    if can(user, "view_all"):
        return True
    if settings.get_bool("dept_can_view_all_rounds"):
        return True
    return user.department_id is not None and user.department_id == department_id


def _is_api():
    return request.path.startswith("/api/")


def _deny_unauth():
    if _is_api():
        raise HTTPResponse(json.dumps({"error": "login_required"}), status=401,
                           headers={"Content-Type": "application/json"})
    redirect("/login?next=" + request.fullpath)


def login_required(fn):
    @functools.wraps(fn)
    def wrapper(*a, **kw):
        u = current_user()
        if not u:
            _deny_unauth()
        if u.must_change_pw and request.path not in ("/account/password", "/logout"):
            redirect("/account/password")
        if request.method == "POST":
            check_csrf()
        return fn(*a, **kw)
    return wrapper


def require(perm):
    def deco(fn):
        @functools.wraps(fn)
        @login_required
        def wrapper(*a, **kw):
            if not can(current_user(), perm):
                raise HTTPError(403, "この操作を行う権限がありません")
            return fn(*a, **kw)
        return wrapper
    return deco


# ------------------------------------------------------------------ 監査ログ
def audit(action, target_type="", target_id="", detail="", user=None):
    u = user if user is not None else current_user()
    try:
        ip = client_ip()
    except Exception:
        ip = ""
    if isinstance(detail, (dict, list)):
        detail = json.dumps(detail, ensure_ascii=False)
    AuditLog.create(user=u, user_name=(u.name if u else ""), action=action, target_type=target_type,
                    target_id=str(target_id or ""), detail=str(detail)[:4000], ip=ip)
