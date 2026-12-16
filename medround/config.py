# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 門王（monou.jp）and MedRound contributors
"""MedRound 設定（環境変数で上書き可能）"""
import os
import secrets
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = Path(os.environ.get("MEDROUND_DATA_DIR", BASE_DIR.parent / "data")).resolve()
DB_PATH = DATA_DIR / "medround.sqlite3"
UPLOAD_DIR = DATA_DIR / "uploads"
BACKUP_DIR = Path(os.environ.get("MEDROUND_BACKUP_DIR", DATA_DIR / "backups")).resolve()

HOST = os.environ.get("MEDROUND_HOST", "localhost")
PORT = int(os.environ.get("MEDROUND_PORT", "8080"))

# デモモード：公開デモサイト用。ダミーデータを投入し、一定時間ごとに初期化する
# 有効にするとログイン画面にワンクリックログインが出るため、本番運用では絶対に有効にしないこと
DEMO_MODE = os.environ.get("MEDROUND_DEMO", "0") == "1"
DEMO_RESET_HOURS = float(os.environ.get("MEDROUND_DEMO_RESET_HOURS", "6"))

# HTTPS 終端（リバースプロキシ）配下なら 1 にすると Cookie に Secure を付ける
COOKIE_SECURE = os.environ.get("MEDROUND_COOKIE_SECURE", "0") == "1"

# リバースプロキシ（nginx 等）配下で X-Forwarded-For を信頼してクライアント IP を記録する場合のみ 1
TRUST_PROXY = os.environ.get("MEDROUND_TRUST_PROXY", "0") == "1"

# AGPL-3.0 第13条：ネットワーク越しに利用させる場合、利用者に対応するソースコードを提供する必要がある。
# 改変して運用する場合は、改変後のソースを公開している URL に変更すること
SOURCE_URL = os.environ.get("MEDROUND_SOURCE_URL", "https://github.com/monou-jp/MedRound")

SESSION_HOURS = float(os.environ.get("MEDROUND_SESSION_HOURS", "12"))
MAX_UPLOAD_MB = float(os.environ.get("MEDROUND_MAX_UPLOAD_MB", "15"))
LOGIN_MAX_FAIL = int(os.environ.get("MEDROUND_LOGIN_MAX_FAIL", "5"))
LOGIN_LOCK_MINUTES = int(os.environ.get("MEDROUND_LOGIN_LOCK_MINUTES", "15"))

APP_NAME = "MedRound"
APP_VERSION = "1.0.0"


def ensure_dirs():
    for d in (DATA_DIR, UPLOAD_DIR, BACKUP_DIR):
        d.mkdir(parents=True, exist_ok=True)


def _write_private(p: Path, text: str):
    """所有者のみ読み書きできる権限でファイルを作成する"""
    fd = os.open(str(p), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fh:
        fh.write(text)


_secret_cache = {}


def secret_key() -> str:
    if "key" in _secret_cache:
        return _secret_cache["key"]
    ensure_dirs()
    p = DATA_DIR / "secret.key"
    if not p.exists():
        _write_private(p, secrets.token_hex(32))
    _secret_cache["key"] = p.read_text().strip()
    return _secret_cache["key"]


SETUP_TOKEN_FILE = DATA_DIR / "setup_token.txt"


def setup_token() -> str:
    """初期設定画面の保護用トークン（院内 LAN の別端末から初期設定するときに入力する）

    環境変数 MEDROUND_SETUP_TOKEN があればそれを使い、なければ data/setup_token.txt に生成する。
    """
    env = os.environ.get("MEDROUND_SETUP_TOKEN", "").strip()
    if env:
        return env
    ensure_dirs()
    if not SETUP_TOKEN_FILE.exists():
        _write_private(SETUP_TOKEN_FILE, secrets.token_urlsafe(12))
    return SETUP_TOKEN_FILE.read_text().strip()


def clear_setup_token():
    try:
        SETUP_TOKEN_FILE.unlink()
    except OSError:
        pass
