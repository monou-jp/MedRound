# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 門王（monou.jp）and MedRound contributors
"""アプリケーションの組み立て"""
import bottle
from bottle import request

from . import auth, config
from .models import User, db, init_db
from .web import app, render

_initialized = {"done": False}


def setup_app():
    if _initialized["done"]:
        return app
    config.ensure_dirs()
    init_db(config.DB_PATH)
    from .routes import admin, checklists, core, findings, masters, plans, reports, rounds  # noqa: F401
    _initialized["done"] = True
    return app


CSP = ("default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
       "img-src 'self' data: blob:; media-src 'self' blob:; connect-src 'self'; worker-src 'self'; "
       "object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'self'")

OPEN_PATHS =("/static/", "/setup", "/health", "/sw.js")


@app.hook("before_request")
def _before():
    db.connect(reuse_if_open=True)
    request.environ["PATH_INFO"] = request.environ["PATH_INFO"].rstrip("/") or "/"
    auth.load_session()
    p = request.path
    if not p.startswith(OPEN_PATHS) and not User.select().exists():
        bottle.redirect("/setup")


@app.hook("after_request")
def _after():
    bottle.response.set_header("X-Content-Type-Options", "nosniff")
    bottle.response.set_header("X-Frame-Options", "SAMEORIGIN")
    bottle.response.set_header("Referrer-Policy", "same-origin")
    # 外部リソースは一切使わないため自オリジンに限定する（インラインのスクリプト・スタイルは既存画面で使用）
    bottle.response.set_header("Content-Security-Policy", CSP)
    bottle.response.set_header("Permissions-Policy", "camera=(self), microphone=(), geolocation=()")
    if not request.path.startswith("/static/"):
        bottle.response.set_header("Cache-Control", bottle.response.headers.get("Cache-Control") or "no-store")
    if not db.is_closed():
        db.close()


def _error_page(err):
    if request.path.startswith("/api/"):
        bottle.response.content_type = "application/json"
        import json
        return json.dumps({"error": err.body or err.status_line}, ensure_ascii=False)
    try:
        return render("error.html", err=err)
    except Exception:
        return f"<h1>{err.status_code}</h1><p>{bottle.html_escape(str(err.body))}</p>"


for code in (400, 403, 404, 405, 413, 500):
    app.error(code)(_error_page)
