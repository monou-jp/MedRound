#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 門王（monou.jp）and MedRound contributors
"""MedRound 管理コマンド

  python manage.py run                 サーバ起動（既定 localhost:8080。院内LANに公開するときは MEDROUND_HOST=0.0.0.0）
  python manage.py demo                デモ用ダミーデータを投入（既存データは消えます）
  python manage.py backup              バックアップを作成（data/backups/）
  python manage.py restore FILE.zip    バックアップから復元
  python manage.py daily               定期処理（リマインド・自動バックアップ等）を1回実行
  python manage.py create-admin        管理者ユーザーを作成
  python manage.py reset-password ID   パスワードを再設定
  python manage.py setup-token         初期設定画面で入力するセットアップトークンを表示
"""
import getpass
import sys
from pathlib import Path

from medround import config


def _init():
    from medround.app import setup_app
    return setup_app()


def cmd_run():
    app = _init()
    from medround.services import jobs
    jobs.start_background()
    if config.DEMO_MODE:
        from medround.models import User
        if not User.select().exists():
            from medround.services import demo
            demo.seed()
    print(f"{config.APP_NAME} {config.APP_VERSION}  http://{config.HOST}:{config.PORT}/  data={config.DATA_DIR}"
          + ("  [DEMO MODE]" if config.DEMO_MODE else ""), flush=True)
    from medround.models import User
    if not User.select().exists():
        print("初期設定がまだです。ブラウザで上記 URL を開いて初期設定してください。", flush=True)
        print(f"  サーバ以外の端末から初期設定する場合のセットアップトークン: {config.setup_token()}", flush=True)
    try:
        from waitress import serve
        serve(app, host=config.HOST, port=config.PORT, threads=8, max_request_body_size=200 * 1024 * 1024)
    except ImportError:
        from socketserver import ThreadingMixIn
        from wsgiref.simple_server import WSGIServer, make_server

        class TServer(ThreadingMixIn, WSGIServer):
            daemon_threads = True
        print("（waitress が無いため標準の WSGI サーバで起動します）")
        make_server(config.HOST, config.PORT, app, server_class=TServer).serve_forever()


def cmd_demo():
    _init()
    if "--yes" not in sys.argv and input("既存データをすべて削除してデモデータを投入します。よろしいですか？ [y/N] ").lower() != "y":
        return
    from medround.services import demo
    demo.seed()
    print("デモデータを投入しました。ログイン: admin / demo1234 ほか（README 参照）")


def cmd_backup():
    _init()
    from medround.services import backup
    print(backup.create("manual", note="CLI"))


def cmd_restore():
    if len(sys.argv) < 3:
        sys.exit("使い方: python manage.py restore ファイル.zip")
    _init()
    from medround.services import backup
    p = Path(sys.argv[2])
    man, pre = backup.restore(p)
    print(f"復元しました: {man.get('created_at')}  （復元前バックアップ: {pre}）")


def cmd_daily():
    _init()
    from medround.services import jobs
    jobs.run_all()
    print("done")


def cmd_create_admin():
    _init()
    from medround import auth
    from medround.models import User
    lid = input("ログインID: ").strip()
    name = input("氏名: ").strip()
    if not lid or not name:
        sys.exit("ログインIDと氏名は必須です")
    if User.select().where(User.login_id == lid).exists():
        sys.exit("そのログインIDは既に使われています")
    pw = getpass.getpass("パスワード: ")
    prob = auth.password_problem(pw)
    if prob:
        sys.exit(prob)
    if pw != getpass.getpass("パスワード（確認）: "):
        sys.exit("確認用パスワードが一致しません")
    User.create(login_id=lid, name=name, role="admin", password_hash=auth.hash_password(pw))
    print("作成しました")


def cmd_reset_password():
    if len(sys.argv) < 3:
        sys.exit("使い方: python manage.py reset-password ログインID")
    _init()
    from medround import auth
    from medround.models import User
    u = User.get_or_none(User.login_id == sys.argv[2])
    if not u:
        sys.exit("ユーザーが見つかりません")
    pw = getpass.getpass("新しいパスワード: ")
    prob = auth.password_problem(pw)
    if prob:
        sys.exit(prob)
    u.password_hash = auth.hash_password(pw)
    u.failed_count, u.locked_until, u.active = 0, None, True
    u.save()
    print("再設定しました")


def cmd_setup_token():
    _init()
    from medround.models import User
    if User.select().exists():
        print("初期設定は完了しています（トークンは不要です）")
        return
    print(config.setup_token())


COMMANDS = {"run": cmd_run, "demo": cmd_demo, "backup": cmd_backup, "restore": cmd_restore, "daily": cmd_daily,
            "create-admin": cmd_create_admin, "reset-password": cmd_reset_password,
            "setup-token": cmd_setup_token}

if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[1] not in COMMANDS:
        print(__doc__)
        sys.exit(1)
    COMMANDS[sys.argv[1]]()
