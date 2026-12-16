# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 門王（monou.jp）and MedRound contributors
"""QRコード生成（segno：純Python・依存なし）"""
from markupsafe import Markup

try:
    import segno
except ImportError:  # pragma: no cover
    segno = None


def svg(text, scale=4):
    if segno is None:
        return Markup('<div class="qr-missing">segno 未インストール</div>')
    q = segno.make(text, error="m")
    return Markup(q.svg_inline(scale=scale, border=2, dark="#000", light="#fff"))


def svg_bytes(text, scale=8):
    import io
    q = segno.make(text, error="m")
    buf = io.BytesIO()
    q.save(buf, kind="svg", scale=scale, border=2)
    return buf.getvalue()


def location_url(base, loc):
    return f"{base}/s/{loc.qr_token}"
