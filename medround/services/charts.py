# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (c) 2026 門王（monou.jp）and MedRound contributors
"""サーバ側で SVG グラフを生成（外部ライブラリ・CDN 不要、印刷にもそのまま載る）"""
from markupsafe import Markup, escape

PALETTE = ["#2f6f8f", "#d9822b", "#3a9a5b", "#b8476a", "#7a5cc2", "#8c7a3f", "#3f8c8c", "#c2553a"]


def line_chart(labels, series, target=None, height=220, ymax=100, unit="%"):
    """series: [(name, [values or None])]"""
    w = 640
    pl, pr, pt = 40, 26, 12
    # 凡例の折り返し位置を先に計算
    legend, lx, ly = [], pl, 0
    for name, _ in series:
        lw = 22 + len(name) * 11
        if lx + lw > w - pr and lx > pl:
            lx, ly = pl, ly + 16
        legend.append((lx, ly, name))
        lx += lw
    h = height + ly
    pb = 46 + ly
    iw, ih = w - pl - pr, h - pt - pb
    n = max(1, len(labels))
    step = iw / max(1, n - 1) if n > 1 else 0

    def x(i):
        return pl + (i * step if n > 1 else iw / 2)

    def y(v):
        return pt + ih - (v / ymax) * ih

    out = [f'<svg viewBox="0 0 {w} {h}" class="chart" role="img" xmlns="http://www.w3.org/2000/svg">']
    for g in range(0, 101, 25):
        gv = ymax * g / 100
        out.append(f'<line x1="{pl}" x2="{w - pr}" y1="{y(gv):.1f}" y2="{y(gv):.1f}" class="grid"/>')
        out.append(f'<text x="{pl - 6}" y="{y(gv) + 4:.1f}" class="ax" text-anchor="end">{gv:g}</text>')
    if target is not None:
        out.append(f'<line x1="{pl}" x2="{w - pr}" y1="{y(target):.1f}" y2="{y(target):.1f}" class="target"/>')
        out.append(f'<text x="{pl + 4}" y="{y(target) + 12:.1f}" class="ax tgt">目標 {target}{unit}</text>')
    for i, lb in enumerate(labels):
        out.append(f'<text x="{x(i):.1f}" y="{h - pb + 16}" class="ax" text-anchor="middle">{escape(lb)}</text>')
    for si, (name, vals) in enumerate(series):
        col = PALETTE[si % len(PALETTE)]
        pts = [(x(i), y(v)) for i, v in enumerate(vals) if v is not None]
        segs, cur = [], []
        for i, v in enumerate(vals):
            if v is None:
                if cur:
                    segs.append(cur)
                cur = []
            else:
                cur.append(f"{x(i):.1f},{y(v):.1f}")
        if cur:
            segs.append(cur)
        for sgm in segs:
            out.append(f'<polyline points="{" ".join(sgm)}" fill="none" stroke="{col}" stroke-width="2.2"/>')
        for (px, py), v in zip(pts, [v for v in vals if v is not None]):
            out.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="3.2" fill="{col}"><title>{escape(name)}: {v:.1f}{unit}</title></circle>')
    # 凡例
    base_y = h - 16 - (legend[-1][1] if legend else 0)
    for si, (lx, ly, name) in enumerate(legend):
        col = PALETTE[si % len(PALETTE)]
        out.append(f'<rect x="{lx}" y="{base_y + ly}" width="10" height="10" fill="{col}"/>')
        out.append(f'<text x="{lx + 14}" y="{base_y + ly + 9}" class="lg">{escape(name)}</text>')
    out.append("</svg>")
    return Markup("".join(out))


def hbar_chart(rows, target=None, unit="%", maxv=100):
    """rows: [(label, value or None, sublabel)]"""
    w = 640
    bh, gap, pl = 18, 8, 150
    h = max(40, len(rows) * (bh + gap) + 24)
    iw = w - pl - 60
    out = [f'<svg viewBox="0 0 {w} {h}" class="chart" role="img" xmlns="http://www.w3.org/2000/svg">']
    for i, (label, v, sub) in enumerate(rows):
        yy = 8 + i * (bh + gap)
        lab = label if len(label) <= 11 else label[:10] + "…"
        out.append(f'<text x="{pl - 8}" y="{yy + 13}" class="ax" text-anchor="end">{escape(lab)}<title>{escape(label)}</title></text>')
        out.append(f'<rect x="{pl}" y="{yy}" width="{iw}" height="{bh}" class="track"/>')
        if v is not None:
            bw = max(1, iw * min(v, maxv) / maxv)
            cls = "bar" if target is None or v >= target else "bar low"
            out.append(f'<rect x="{pl}" y="{yy}" width="{bw:.1f}" height="{bh}" class="{cls}"/>')
            out.append(f'<text x="{pl + iw + 6}" y="{yy + 13}" class="val">{v:.1f}{unit}</text>')
        else:
            out.append(f'<text x="{pl + iw + 6}" y="{yy + 13}" class="val">-</text>')
    if target is not None:
        tx = pl + iw * target / maxv
        out.append(f'<line x1="{tx:.1f}" x2="{tx:.1f}" y1="2" y2="{h - 14}" class="target"/>')
    out.append("</svg>")
    return Markup("".join(out))
