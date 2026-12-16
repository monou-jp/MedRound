# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 門王（monou.jp）and MedRound contributors
"""バックアップと復元

バックアップ = 1つの zip（DB スナップショット + 写真フォルダ + manifest.json）
- DB は SQLite のオンラインバックアップ API でコピーするので、稼働中でも整合性が保たれる
- 復元前には自動で「復元前バックアップ」を作る
"""
import datetime as dt
import json
import shutil
import sqlite3
import tempfile
import zipfile
from pathlib import Path

from .. import config
from ..models import db, init_db


def _snapshot_db(dst: Path):
    src = sqlite3.connect(str(config.DB_PATH))
    out = sqlite3.connect(str(dst))
    with out:
        src.backup(out)
    out.close()
    src.close()


def create(kind="manual", note=""):
    config.ensure_dirs()
    stamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    name = f"medround_{kind}_{stamp}.zip"
    path = config.BACKUP_DIR / name
    with tempfile.TemporaryDirectory() as td:
        snap = Path(td) / "medround.sqlite3"
        _snapshot_db(snap)
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
            z.write(snap, "medround.sqlite3")
            n = 0
            if config.UPLOAD_DIR.exists():
                for p in config.UPLOAD_DIR.rglob("*"):
                    if p.is_file():
                        z.write(p, "uploads/" + p.relative_to(config.UPLOAD_DIR).as_posix())
                        n += 1
            z.writestr("manifest.json", json.dumps({
                "app": config.APP_NAME, "version": config.APP_VERSION, "created_at": dt.datetime.now().isoformat(),
                "kind": kind, "note": note, "photos": n}, ensure_ascii=False, indent=1))
    return path


def list_backups():
    config.ensure_dirs()
    out = []
    for p in sorted(config.BACKUP_DIR.glob("medround_*.zip"), reverse=True):
        st = p.stat()
        out.append({"name": p.name, "size": st.st_size, "mtime": dt.datetime.fromtimestamp(st.st_mtime),
                    "kind": p.name.split("_")[1] if "_" in p.name else ""})
    return out


def prune(keep: int, kind="auto"):
    files = sorted(config.BACKUP_DIR.glob(f"medround_{kind}_*.zip"), reverse=True)
    for p in files[keep:]:
        p.unlink(missing_ok=True)


def safe_path(name: str) -> Path:
    p = (config.BACKUP_DIR / Path(name).name).resolve()
    if p.parent != config.BACKUP_DIR.resolve() or not p.name.endswith(".zip"):
        raise ValueError("不正なファイル名です")
    return p


def validate(zip_path: Path):
    with zipfile.ZipFile(zip_path) as z:
        names = z.namelist()
        if "medround.sqlite3" not in names or "manifest.json" not in names:
            raise ValueError("MedRound のバックアップファイルではありません")
        for n in names:
            if n.startswith("/") or ".." in Path(n).parts:
                raise ValueError("不正なパスを含むファイルです")
        man = json.loads(z.read("manifest.json"))
        with tempfile.TemporaryDirectory() as td:
            z.extract("medround.sqlite3", td)
            con = sqlite3.connect(str(Path(td) / "medround.sqlite3"))
            ok = con.execute("PRAGMA integrity_check").fetchone()[0]
            tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            con.close()
            if ok != "ok" or "round" not in tables:
                raise ValueError("データベースが破損しているか、形式が違います")
    return man


def restore(zip_path: Path):
    man = validate(zip_path)
    pre = create("prerestore", note=f"{zip_path.name} の復元前")
    db.close()
    with tempfile.TemporaryDirectory() as td:
        with zipfile.ZipFile(zip_path) as z:
            z.extractall(td)
        for suffix in ("", "-wal", "-shm"):
            Path(str(config.DB_PATH) + suffix).unlink(missing_ok=True)
        shutil.copy2(Path(td) / "medround.sqlite3", config.DB_PATH)
        if config.UPLOAD_DIR.exists():
            shutil.rmtree(config.UPLOAD_DIR)
        src_up = Path(td) / "uploads"
        if src_up.exists():
            shutil.copytree(src_up, config.UPLOAD_DIR)
        else:
            config.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    init_db(config.DB_PATH)
    from .. import settings
    settings.clear_cache()
    return man, pre
