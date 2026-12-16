# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 門王（monou.jp）and MedRound contributors
"""写真の保存（形式チェック付き）"""
import datetime as dt

from .. import config
from ..models import Photo, new_uuid

SIGNATURES = [
    (b"\xff\xd8\xff", "image/jpeg", ".jpg"),
    (b"\x89PNG\r\n\x1a\n", "image/png", ".png"),
    (b"RIFF", "image/webp", ".webp"),  # RIFF....WEBP
    (b"GIF8", "image/gif", ".gif"),
]


def sniff(data: bytes):
    for sig, mime, ext in SIGNATURES:
        if data.startswith(sig):
            if mime == "image/webp" and data[8:12] != b"WEBP":
                continue
            return mime, ext
    return None, None


def save_bytes(data: bytes, user=None, **links):
    if not data:
        return None
    if len(data) > config.MAX_UPLOAD_MB * 1024 * 1024:
        raise ValueError(f"写真のサイズが上限（{config.MAX_UPLOAD_MB:g}MB）を超えています")
    mime, ext = sniff(data)
    if not mime:
        raise ValueError("画像ファイル（JPEG/PNG/WebP/GIF）のみ添付できます")
    uid = new_uuid()
    sub = dt.date.today().strftime("%Y%m")
    d = config.UPLOAD_DIR / sub
    d.mkdir(parents=True, exist_ok=True)
    rel = f"{sub}/{uid}{ext}"
    (config.UPLOAD_DIR / rel).write_bytes(data)
    return Photo.create(uuid=uid, filename=rel, mime=mime, size=len(data), uploaded_by=user, **links)


def save_upload(upload, user=None, **links):
    """bottle の FileUpload を保存"""
    if upload is None or not getattr(upload, "filename", ""):
        return None
    data = upload.file.read()
    return save_bytes(data, user=user, **links)


def delete_photo(p: Photo):
    try:
        (config.UPLOAD_DIR / p.filename).unlink(missing_ok=True)
    except OSError:
        pass
    p.delete_instance()
