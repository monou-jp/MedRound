# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 門王（monou.jp）and MedRound contributors
"""院内通知（画面内通知＋任意で院内SMTPメール）"""
import smtplib
import threading
from email.mime.text import MIMEText
from email.utils import formatdate

from peewee import IntegrityError

from .. import settings
from ..models import Notification, User, UserTeam


def notify(users, message, link="", kind="info", dedupe_key=None, mail=True):
    sent = []
    seen = set()
    for u in users:
        if u is None or u.id in seen or not u.active:
            continue
        seen.add(u.id)
        key = f"{dedupe_key}:{u.id}" if dedupe_key else None
        try:
            Notification.create(user=u, kind=kind, message=message, link=link, dedupe_key=key)
        except IntegrityError:
            continue  # 同じリマインドを二重に出さない
        sent.append(u)
    if mail and sent and settings.get_bool("smtp_enabled"):
        addrs = [u.email for u in sent if u.email]
        if addrs:
            threading.Thread(target=_send_mail, args=(addrs, message, link), daemon=True).start()
    return sent


def _send_mail(addrs, message, link):
    try:
        host = settings.get("smtp_host")
        if not host:
            return
        base = (settings.get("base_url") or "").rstrip("/")
        body = message + ("\n\n" + base + link if base and link else "")
        body += "\n\n※このメールは MedRound（院内ラウンド記録システム）から自動送信されています。"
        msg = MIMEText(body, "plain", "utf-8")
        subject = " ".join(message.splitlines())  # 改行を含めない（ヘッダインジェクション対策）
        msg["Subject"] = "[MedRound] " + subject[:60]
        msg["From"] = settings.get("smtp_from") or "medround@localhost"
        msg["To"] = ", ".join(addrs)
        msg["Date"] = formatdate(localtime=True)
        with smtplib.SMTP(host, settings.get_int("smtp_port", 25), timeout=15) as s:
            if settings.get_bool("smtp_starttls"):
                s.starttls()
            if settings.get("smtp_user"):
                s.login(settings.get("smtp_user"), settings.get("smtp_password"))
            s.sendmail(msg["From"], addrs, msg.as_string())
    except Exception as e:  # メール失敗で業務を止めない
        print("[MedRound] mail error:", e)


def dept_managers(department_id):
    if not department_id:
        return []
    return list(User.select().where(User.department == department_id, User.role == "dept", User.active == True))  # noqa: E712


def team_reviewers(round_type_id):
    q = (User.select().join(UserTeam).where(UserTeam.round_type == round_type_id, User.active == True,  # noqa: E712
                                           User.role.in_(["lead", "rounder"])))
    users = list(q)
    if not users:
        users = list(User.select().where(User.role.in_(["lead", "admin"]), User.active == True))  # noqa: E712
    return users
