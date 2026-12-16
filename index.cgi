#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 門王（monou.jp）and MedRound contributors
"""MedRound CGI エントリポイント

レンタルサーバ等の CGI 環境で Bottle アプリケーションを実行します。
"""
import os
import sys
from pathlib import Path

# アプリケーションのルートディレクトリを sys.path に追加
BASE_DIR = Path(__file__).resolve().parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

# デモモード初期設定等のため設定とモデルを読み込み
from medround import config
from medround.app import setup_app

app = setup_app()

if config.DEMO_MODE:
    from medround.models import User
    if not User.select().exists():
        from medround.services import demo
        demo.seed()

import bottle

if __name__ == "__main__":
    bottle.run(app=app, server="cgi")
