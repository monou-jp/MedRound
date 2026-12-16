# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 門王（monou.jp）and MedRound contributors
"""bottle アプリ本体・テンプレート描画・共通ヘルパー"""
import base64
import datetime as dt
import hashlib
import hmac
import json
from urllib.parse import quote

import bottle
from bottle import request, response
from jinja2 import Environment, FileSystemLoader, select_autoescape

from . import auth, config, settings
from .models import Notification

app = bottle.Bottle()
bottle.BaseRequest.MEMFILE_MAX = int(config.MAX_UPLOAD_MB * 1024 * 1024 * 4)

env = Environment(loader=FileSystemLoader(str(config.BASE_DIR / "templates")),
                  autoescape=select_autoescape(["html", "xml"]), trim_blocks=True, lstrip_blocks=True)

WEEKDAYS = "月火水木金土日"


def fmt_date(d, with_wd=False):
    if not d:
        return ""
    if isinstance(d, str):
        return d
    s = d.strftime("%Y/%m/%d")
    if with_wd:
        s += f"({WEEKDAYS[d.weekday()]})"
    return s


def fmt_dt(d):
    if not d:
        return ""
    return d.strftime("%Y/%m/%d %H:%M")


def fmt_pct(v, digits=1):
    if v is None:
        return "-"
    return f"{v:.{digits}f}%"


env.filters["d"] = fmt_date
env.filters["dt"] = fmt_dt
env.filters["pct"] = fmt_pct
env.filters["urlq"] = lambda s: quote(str(s or ""))
env.globals["ROLES"] = auth.ROLES
env.globals["APP_NAME"] = config.APP_NAME
env.globals["APP_VERSION"] = config.APP_VERSION
env.globals["SOURCE_URL"] = config.SOURCE_URL


# ------------------------------------------------------------------ フラッシュ
def _sign(data: str) -> str:
    return hmac.new(config.secret_key().encode(), data.encode(), hashlib.sha256).hexdigest()[:32]


def flash(msg, kind="ok"):
    items = request.environ.setdefault("mr.flash_out", [])
    items.append([kind, msg])
    raw = base64.urlsafe_b64encode(json.dumps(items, ensure_ascii=False).encode()).decode()
    response.set_cookie("mr_flash", raw + "." + _sign(raw), path="/", httponly=True, samesite="lax")


def pop_flash():
    v = request.get_cookie("mr_flash")
    if not v or "." not in v:
        return []
    raw, sig = v.rsplit(".", 1)
    response.delete_cookie("mr_flash", path="/")
    if not hmac.compare_digest(_sign(raw), sig):
        return []
    try:
        return json.loads(base64.urlsafe_b64decode(raw.encode()).decode())
    except Exception:
        return []


# ------------------------------------------------------------------ 描画
def render(tpl, **ctx):
    u = auth.current_user()
    unread = 0
    if u:
        unread = Notification.select().where(Notification.user == u, Notification.read_at.is_null()).count()
    base = {
        "user": u, "csrf": auth.csrf_token(), "can": lambda p: auth.can(u, p),
        "hospital_name": settings.get("hospital_name"), "demo_mode": config.DEMO_MODE,
        "flashes": pop_flash(), "unread": unread, "path": request.path, "today": dt.date.today(),
        "now": dt.datetime.now(),
        "S": settings,
    }
    base.update(ctx)
    return env.get_template(tpl).render(**base)


def safe_local_path(url, default="/"):
    """オープンリダイレクト対策：同一サイト内のパス（/ で始まり // やバックスラッシュを含まない）だけを許可する"""
    from urllib.parse import urlsplit
    if not url:
        return default
    url = str(url).strip()
    if any(c in url for c in ("\\", "\r", "\n", "\t")):
        return default
    parts = urlsplit(url)
    if parts.scheme or parts.netloc:
        # Referer など完全な URL の場合は自サイトのものに限りパス部分だけを使う
        if parts.netloc != request.urlparts.netloc:
            return default
        url = parts.path + (("?" + parts.query) if parts.query else "")
    if not url.startswith("/") or url.startswith("//"):
        return default
    return url


def back(url, msg=None, kind="ok"):
    if msg:
        flash(msg, kind)
    bottle.redirect(url)


# ------------------------------------------------------------------ 入力ヘルパー
def f(name, default=""):
    v = request.forms.getunicode(name)
    if v is None:
        return default
    return v.strip()


def flist(name):
    return [v.strip() for v in request.forms.getall(name) if v is not None]


def q(name, default=""):
    v = request.query.getunicode(name)
    return default if v is None else v.strip()


def parse_date(s, default=None):
    if not s:
        return default
    s = str(s).strip().replace("/", "-").replace(".", "-")
    try:
        return dt.date.fromisoformat(s)
    except ValueError:
        try:
            y, m, d = [int(x) for x in s.split("-")[:3]]
            return dt.date(y, m, d)
        except Exception:
            return default


def to_int(s, default=None):
    try:
        return int(str(s).strip())
    except (TypeError, ValueError):
        return default


def to_float(s, default=None):
    try:
        if s is None or str(s).strip() == "":
            return default
        return float(str(s).strip())
    except (TypeError, ValueError):
        return default


def fiscal_year_of(d: dt.date) -> int:
    sm = settings.get_int("fiscal_start_month", 4)
    return d.year if d.month >= sm else d.year - 1


def fiscal_range(fy: int):
    sm = settings.get_int("fiscal_start_month", 4)
    start = dt.date(fy, sm, 1)
    end_y, end_m = (fy + 1, sm) if sm > 1 else (fy + 1, 1)
    end = dt.date(end_y, end_m, 1) - dt.timedelta(days=1) if sm > 1 else dt.date(fy, 12, 31)
    return start, end


def month_range(y, m):
    start = dt.date(y, m, 1)
    nxt = dt.date(y + (m == 12), m % 12 + 1, 1)
    return start, nxt - dt.timedelta(days=1)


def base_url():
    b = (settings.get("base_url") or "").strip().rstrip("/")
    if b:
        return b
    parts = request.urlparts
    return f"{parts.scheme}://{parts.netloc}"


class Pager:
    def __init__(self, query, per=50):
        self.page = max(1, to_int(q("page", "1"), 1))
        self.per = per
        self.total = query.count()
        self.pages = max(1, (self.total + per - 1) // per)
        self.items = list(query.paginate(self.page, per))

    def url(self, page):
        params = dict(request.query.decode())
        params["page"] = page
        return request.path + "?" + "&".join(f"{k}={quote(str(v))}" for k, v in params.items())
