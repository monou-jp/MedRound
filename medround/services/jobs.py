# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 門王（monou.jp）and MedRound contributors
"""定期処理：リマインド、版の状態更新、自動バックアップ、デモの定期リセット

サーバ起動中はバックグラウンドで30分ごとに実行。
サーバを常時起動しない運用では `python manage.py daily` をタスクスケジューラ/cron から呼ぶ。
"""
import datetime as dt
import threading
import time
import traceback

from .. import config, settings
from ..models import ChecklistVersion, Finding, Plan, Session, db, now
from . import notify


def reminders():
    today = dt.date.today()
    days = settings.get_int("remind_days_before", 3)
    n = 0
    soon = today + dt.timedelta(days=days)
    for p in Plan.select().where(Plan.status == "planned", Plan.planned_date.between(today, soon)):
        users = [p.leader] + [pm.user for pm in p.members]
        n += len(notify.notify([u for u in users if u],
                               f"【予定】{p.planned_date:%m/%d} {p.round_type.name}（{p.target_label}）",
                               link=f"/rounds/start?plan={p.id}", kind="remind", dedupe_key=f"plan-soon:{p.id}"))
    for p in Plan.select().where(Plan.status == "planned", Plan.planned_date < today,
                                 Plan.planned_date >= today - dt.timedelta(days=60)):
        users = [p.leader] + [pm.user for pm in p.members] + notify.team_reviewers(p.round_type_id)
        n += len(notify.notify([u for u in users if u],
                               f"【実施漏れ】{p.planned_date:%m/%d}予定の{p.round_type.name}（{p.target_label}）が未実施です",
                               link=f"/rounds/start?plan={p.id}", kind="missed", dedupe_key=f"plan-missed:{p.id}"))
    week = today.isocalendar()[1]
    for x in Finding.select().where(Finding.status.in_(["open", "returned"]), Finding.due_date.is_null(False)):
        if today <= x.due_date <= soon:
            n += len(notify.notify(notify.dept_managers(x.department_id),
                                   f"【期限間近】{x.no} {x.title}（期限 {x.due_date:%m/%d}）",
                                   link=f"/findings/{x.id}", kind="remind", dedupe_key=f"f-soon:{x.id}"))
        elif x.due_date < today:
            to = notify.dept_managers(x.department_id) + ([x.created_by] if x.created_by else [])
            n += len(notify.notify(to, f"【期限超過】{x.no} {x.title}（期限 {x.due_date:%m/%d}）",
                                   link=f"/findings/{x.id}", kind="overdue",
                                   dedupe_key=f"f-over:{x.id}:{today.year}w{week}"))  # 週1回まで
    return n


def refresh_versions():
    today = dt.date.today()
    (ChecklistVersion.update(status="retired")
     .where(ChecklistVersion.status == "published", ChecklistVersion.valid_to < today).execute())


def auto_backup():
    from . import backup
    if not settings.get_bool("auto_backup") or config.DEMO_MODE:
        return None
    today = dt.date.today().strftime("%Y%m%d")
    if any(b["name"].startswith(f"medround_auto_{today}") for b in backup.list_backups()):
        return None
    p = backup.create("auto")
    backup.prune(settings.get_int("backup_keep", 14), "auto")
    return p


def cleanup_sessions():
    Session.delete().where(Session.expires_at < now()).execute()


_state = {"last_demo_reset": time.time()}


def run_all():
    db.connect(reuse_if_open=True)
    try:
        refresh_versions()
        reminders()
        cleanup_sessions()
        auto_backup()
        if config.DEMO_MODE and time.time() - _state["last_demo_reset"] >= config.DEMO_RESET_HOURS * 3600:
            from . import demo
            demo.reset()
            _state["last_demo_reset"] = time.time()
    finally:
        if not db.is_closed():
            db.close()


def start_background(interval_sec=1800):
    def loop():
        time.sleep(5)
        while True:
            try:
                run_all()
            except Exception:
                traceback.print_exc()
            time.sleep(interval_sec if not config.DEMO_MODE else min(interval_sec, 600))
    t = threading.Thread(target=loop, name="medround-jobs", daemon=True)
    t.start()
    return t
