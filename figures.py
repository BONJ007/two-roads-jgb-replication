"""Figures 1-4 of the paper as SVG files (standard library only). Called by replicate.py.

Colours: blue #257de0, orange #f47230, aqua #00b894 on white; lines are labelled directly.
"""
import os
from datetime import date

BLUE, ORANGE, AQUA = "#257de0", "#f47230", "#00b894"
INK, INK2, GRID, AXIS, BAND = "#191919", "#666666", "#e7e7e7", "#c2c2c2", "#f3f3f3"
FONT = "Helvetica, Arial, sans-serif"
W, H = 900, 500
L, R, T, B = 70, 150, 50, 60  # margins; the right margin holds the direct labels


def esc(s):
    s = s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    out = []
    for i, ch in enumerate(s):  # a hyphen before a digit becomes a true minus sign (U+2212)
        out.append("−" if ch == "-" and i + 1 < len(s) and s[i + 1].isdigit() and (i == 0 or not s[i - 1].isalnum()) else ch)
    return "".join(out)


class SVG:
    def __init__(self, w=W, h=H):
        self.w, self.h, self.parts = w, h, []

    def add(self, s):
        self.parts.append(s)

    def text(self, x, y, s, size=13, color=INK2, anchor="start", weight="normal"):
        self.add('<text x="%.1f" y="%.1f" font-family="%s" font-size="%d" fill="%s" text-anchor="%s" font-weight="%s">%s</text>' % (
            x, y, FONT, size, color, anchor, weight, esc(s)))

    def line(self, x1, y1, x2, y2, color=GRID, width=1, dash=None):
        d = ' stroke-dasharray="%s"' % dash if dash else ""
        self.add('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="%s"%s/>' % (x1, y1, x2, y2, color, width, d))

    def poly(self, pts, color, width=2):
        self.add('<polyline points="%s" fill="none" stroke="%s" stroke-width="%s" stroke-linejoin="round" stroke-linecap="round"/>' % (
            " ".join("%.1f,%.1f" % p for p in pts), color, width))

    def dot(self, x, y, color, r=4.5):
        self.add('<circle cx="%.1f" cy="%.1f" r="%.1f" fill="%s" stroke="#ffffff" stroke-width="2"/>' % (x, y, r, color))

    def rect(self, x, y, w, h, color):
        self.add('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="%s"/>' % (x, y, w, h, color))

    def save(self, path):
        with open(path, "w", encoding="utf-8") as f:
            f.write('<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d">\n' % (self.w, self.h, self.w, self.h))
            f.write('<rect width="100%" height="100%" fill="#ffffff"/>\n')
            f.write("\n".join(self.parts))
            f.write("\n</svg>\n")


def scale(v0, v1, p0, p1):
    return lambda v: p0 + (v - v0) / (v1 - v0) * (p1 - p0)


def date_axis(s, days, X, y_bottom):
    """A tick at the first trading day of each month."""
    seen = set()
    for i, d in enumerate(days):
        if d.month not in seen:
            seen.add(d.month)
            x = X(i)
            s.line(x, y_bottom, x, y_bottom + 5, AXIS)
            s.text(x, y_bottom + 22, d.strftime("%b %Y") if d.month == 6 else d.strftime("%b"), 12, INK2, "middle")


def bands(s, days, X, top, bottom):
    idx = {d: i for i, d in enumerate(days)}
    for a, b, lab in ((date(2026, 6, 29), date(2026, 7, 14), "First leg"), (date(2026, 7, 14), date(2026, 9, 30), "Second leg")):
        x0, x1 = X(idx[a]), X(idx[b])
        if lab == "Second leg":
            x0 += 3  # white gap between the two bands
        s.rect(x0, top, x1 - x0, bottom - top, BAND)
        s.text((x0 + x1) / 2, bottom - 10, lab, 12, INK2, "middle")


def yaxis(s, ticks, Y, fmt, x0, x1):
    for t in ticks:
        y = Y(t)
        s.line(x0, y, x1, y, GRID)
        s.text(x0 - 8, y + 4, fmt(t), 12, INK2, "end")


def fig1(jp, out):
    rows = [r for r in jp if date(2026, 6, 1) <= r["date"] <= date(2026, 10, 30)]
    days = [r["date"] for r in rows]
    lv = {r["date"]: r for r in rows}
    s = SVG()
    X = scale(0, len(days) - 1, L, W - R)
    Y = scale(1.0, 4.2, H - B, T)
    bands(s, days, X, T, H - B)
    yaxis(s, [1.0, 1.5, 2.0, 2.5, 3.0, 3.5, 4.0], Y, lambda t: "%.1f%%" % t, L, W - R)
    s.line(L, H - B, W - R, H - B, AXIS)
    date_axis(s, days, X, H - B)
    for n, col, name in ((30, AQUA, "30-year"), (10, ORANGE, "10-year"), (2, BLUE, "2-year")):
        pts = [(X(i), Y(lv[d][n])) for i, d in enumerate(days) if lv[d][n] is not None]
        s.poly(pts, col)
        s.dot(pts[-1][0], pts[-1][1], col)
        s.text(pts[-1][0] + 10, pts[-1][1] + 4, "%s  %.2f%%" % (name, lv[days[-1]][n]), 13, INK)
    for d, lab in ((date(2026, 7, 9), "2.866%, 9 Jul (highest since May 1997)"), (date(2026, 10, 7), "3.111%, 7 Oct (highest since Aug 1996)")):
        x, y = X(days.index(d)), Y(lv[d][10])
        s.dot(x, y, ORANGE, 5)
        s.text(x, y - 14, lab, 12, INK, "middle" if d.month == 10 else "start")
    s.text(L, 28, "Figure 1. JGB yields, June–October 2026 (daily close, MOF constant-maturity series)", 15, INK, weight="bold")
    s.save(os.path.join(out, "fig1_yields.svg"))


def fig2(obs, M, out):
    ob = [o for o in obs if date(2026, 6, 1) <= o["date"] <= date(2026, 10, 30)]
    days = [o["date"] for o in ob]
    cum = {}
    for n in (10, 30):
        c, v = 0.0, []
        for o in ob:
            c += M[n].resid(o)
            v.append(c)
        cum[n] = v
    s = SVG(W, 525)
    X = scale(0, len(days) - 1, L, W - R)
    Y = scale(-75, 25, H - B, T)
    bands(s, days, X, T, H - B)
    yaxis(s, [-60, -40, -20, 0, 20], Y, lambda t: "%+d" % t if t else "0", L, W - R)
    s.line(L, Y(0), W - R, Y(0), AXIS)
    s.line(L, H - B, W - R, H - B, AXIS)
    date_axis(s, days, X, H - B)
    for n, col, name in ((30, AQUA, "30-year"), (10, ORANGE, "10-year")):
        pts = [(X(i), Y(v)) for i, v in enumerate(cum[n])]
        s.poly(pts, col)
        s.dot(pts[-1][0], pts[-1][1], col)
        s.text(pts[-1][0] + 10, pts[-1][1] + 4, "%s  %+.0f bp" % (name, cum[n][-1]), 13, INK)
    s.text(L - 50, T - 8, "bp", 12, INK2)
    s.text(L, 28, "Figure 2. Cumulative unexplained change since 29 May 2026 (basis points)", 15, INK, weight="bold")
    s.text(L, 500, "Residual from a baseline regression (Jan 2025–May 2026) on the 2-year JGB yield and the previous session's U.S. 2- and 10-year", 11, INK2)
    s.text(L, 514, "yields and Brent, including the regression constant (%.2f bp a day at 10 years, %.2f bp at 30 years)." % (M[10].beta[0], M[30].beta[0]), 11, INK2)
    s.save(os.path.join(out, "fig2_cumulative.svg"))


def fig3(panel, a0, a1, t1, out):
    rows = [x for x in panel if x.get("zb") is not None]
    s = SVG(W, 540)
    X = scale(-3.0, 3.0, L, W - R)
    Y = scale(-6.5, 5.5, 540 - B, T + 20)
    for t in (-6, -4, -2, 0, 2, 4):
        s.line(L, Y(t), W - R, Y(t), GRID if t else AXIS)
        s.text(L - 8, Y(t) + 4, "%+d" % t if t else "0", 12, INK2, "end")
    for t in (-3, -2, -1, 0, 1, 2, 3):
        s.line(X(t), 540 - B, X(t), 540 - B + 5, AXIS)
        s.text(X(t), 540 - B + 22, "%+d" % t if t else "0", 12, INK2, "middle")
    s.line(L, 540 - B, W - R, 540 - B, AXIS)
    s.line(X(-3), Y(a0 + a1 * -3), X(3), Y(a0 + a1 * 3), INK2, 1.5)  # baseline fit, bid-to-cover only
    s.text(X(-2.95), Y(a0 + a1 * -2.95) - 8, "Baseline fit: slope %.2f (t = %.1f)" % (a1, t1), 12, INK2)
    for x in rows:
        if x["baseline"]:
            s.dot(X(x["zb"]), Y(x["z_r"]), BLUE, 4.5)
    for x in rows:
        if not x["baseline"]:
            s.dot(X(x["zb"]), Y(x["z_r"]), ORANGE, 5)
    lab = {(date(2026, 7, 2), 10): ("2 Jul, 10-year", 10, -8), (date(2026, 7, 14), 20): ("14 Jul, 20-year", 10, 4),
           (date(2026, 7, 7), 30): ("7 Jul, 30-year", 4, 22), (date(2026, 6, 2), 10): ("2 Jun, 10-year", 10, 4)}
    for x in rows:
        k = (x["date"], x["maturity"])
        if not x["baseline"] and k in lab:
            t, dx, dy = lab[k]
            s.text(X(x["zb"]) + dx, Y(x["z_r"]) + dy, t, 12, INK, "end" if dy > 20 else "start")
    lx, ly = W - R + 15, T + 40
    s.dot(lx, ly, BLUE, 4.5)
    s.text(lx + 12, ly + 4, "Jan 2025–May 2026", 12, INK)
    s.dot(lx, ly + 22, ORANGE, 5)
    s.text(lx + 12, ly + 26, "Jun–Oct 2026", 12, INK)
    s.text(L, 28, "Figure 3. Auction surprises and same-maturity unexplained moves, 10- to 40-year JGBs", 15, INK, weight="bold")
    s.text((L + W - R) / 2, 540 - 14, "Bid-to-cover surprise (standardised within maturity; negative = weaker than the previous six auctions)", 12, INK2, "middle")
    s.text(L - 50, T + 10, "z", 12, INK2)
    s.save(os.path.join(out, "fig3_auctions.svg"))


def fig4(june, out):
    years = [y for y, _, _ in june]
    s = SVG()
    X = scale(-0.5, len(years) - 0.5, L, W - R)
    Y = scale(-8, 10, H - B, T)
    for t in (-8, -4, 0, 4, 8):
        s.line(L, Y(t), W - R, Y(t), GRID if t else AXIS)
        s.text(L - 8, Y(t) + 4, "%+d" % t if t else "0", 12, INK2, "end")
    bw = min(20, (W - R - L) / len(years) - 2)
    for i, (y, _, v) in enumerate(june):
        col = ORANGE if y == 2026 else BLUE
        x = X(i) - bw / 2
        y0, y1 = Y(0), Y(v)
        r_ = min(4, abs(y1 - y0))  # 4px rounded data end, square at the baseline
        sgn = 1 if v >= 0 else -1
        s.add('<path d="M%.1f,%.1f L%.1f,%.1f Q%.1f,%.1f %.1f,%.1f L%.1f,%.1f Q%.1f,%.1f %.1f,%.1f L%.1f,%.1f Z" fill="%s"/>' % (
            x, y0, x, y1 + sgn * r_, x, y1, x + r_, y1, x + bw - r_, y1, x + bw, y1, x + bw, y1 + sgn * r_, x + bw, y0, col))
        if (y % 5 == 0 and y != 2025) or y == 2026:
            s.text(X(i), H - B + 22, str(y), 12, INK2, "middle")
    hist = [v for y, _, v in june if y < 2026]
    mean = sum(hist) / len(hist)
    s.line(L, Y(mean), W - R, Y(mean), INK2, 1.5, "6 4")
    s.text(W - R + 8, Y(mean) + 4, "2000–2025 mean %+.1f bp" % mean, 12, INK2)
    v26 = june[-1][2]
    s.text(X(len(years) - 1) - 14, Y(v26) + 4, "2026: %+.1f bp" % v26, 13, INK, "end")
    s.line(L, H - B, W - R, H - B, AXIS)
    s.text(L - 50, T - 8, "bp", 12, INK2)
    s.text(L, 28, "Figure 4. Change in the 30-year JGB yield on the last trading day of June, 2000–2026", 15, INK, weight="bold")
    s.save(os.path.join(out, "fig4_june_end.svg"))


def make_all(ctx, out):
    R = ctx["R"]
    fig1(ctx["jp"], out)
    fig2(ctx["obs"], ctx["M"], out)
    fig3(ctx["panel"], R["fig3 intercept"], R["fig3 slope"], R["fig3 t"], out)
    fig4(ctx["june"], out)
