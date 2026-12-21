"""Replication code for
"Two Roads to a Thirty-Year High: Supply News, Policy Expectations, and Japan's 2026 Bond Selloff"
by Hidetoshi Itoh.

Usage:
    python3 replicate.py DATA_DIR OUTPUT_DIR

DATA_DIR must contain the public files listed in README.md. The script writes every table
as a CSV file, the four figures as SVG files, and `check_report.txt`, which compares each
number computed here with the number printed in the paper. It exits with status 1 if any
number does not match. Python standard library only.
"""
import csv
import glob
import itertools
import math
import os
import sys
from datetime import date, datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from xlsread import excel_date, read_xls  # noqa: E402
import figures  # noqa: E402

D = date
BASE_START, BASE_END = D(2025, 1, 1), D(2026, 5, 29)  # baseline period
FIRST_OBS = D(2025, 1, 6)  # first Tokyo day used (first full week of 2025)
FULL = ["jp2", "us10", "us2", "brent"]  # regressors of the main specification
MATURITIES = (10, 20, 30, 40)

# ---------------------------------------------------------------------------
# Data
# ---------------------------------------------------------------------------
ERA = {"S": 1925, "H": 1988, "R": 2018}  # Showa, Heisei, Reiwa


def load_mof_yields(path):
    """MOF constant-maturity JGB yields (percent). Dates are Japanese era dates such as R8.7.9."""
    rows = []
    with open(path, encoding="cp932", newline="") as f:
        r = csv.reader(f)
        next(r)  # title line
        head = next(r)
        col = {h: i for i, h in enumerate(head)}  # column headers are "1年", "2年", ... ("年" = year)
        for line in r:
            if not line or not line[0]:
                continue
            era, rest = line[0][0], line[0][1:]
            y, m, d = rest.split(".")
            rec = {"date": D(ERA[era] + int(y), int(m), int(d))}
            for n in (1, 2, 10, 20, 30, 40):
                v = line[col["%d年" % n]]
                rec[n] = None if v in ("-", "") else float(v)
            rows.append(rec)
    return rows


def load_treasury(paths):
    """U.S. Treasury par yields: {date: (2-year, 10-year)} in percent."""
    us = {}
    for p in paths:
        with open(p, encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                d = datetime.strptime(r["Date"], "%m/%d/%Y").date()
                try:
                    us[d] = (float(r["2 Yr"]), float(r["10 Yr"]))
                except ValueError:
                    pass
    return us


def load_brent(path):
    """EIA Europe Brent spot price, sheet "Data 1": {date: dollars per barrel}."""
    sheets, dm = read_xls(path)
    cells = sheets["Data 1"]
    out = {}
    for (r, c), v in cells.items():
        if c == 0 and r >= 3 and isinstance(v, float) and isinstance(cells.get((r, 1)), float):
            out[excel_date(v, dm)] = cells[(r, 1)]
    return out


# Sheet names in the MOF auction file ("債" = bond) and the column headers used.
AUCTION_SHEETS = {"2年債": 2, "5年債": 5, "10年債": 10, "20年債": 20, "30年債": 30, "40年債": 40}
H_DATE, H_ISSUE, H_BIDS, H_ALLOT, H_AVGP, H_MINP = "入札日", "回号", "応募額", "落札・割当額", "平均価格", "最低価格"


def load_auctions(path):
    """Return (long-bond auctions Jan 2024–Oct 2026 with bid-to-cover and tail, {date: [maturities]} of all auctions)."""
    sheets, dm = read_xls(path)
    long_rows, by_date = [], {}
    for sheet, mat in AUCTION_SHEETS.items():
        cells = sheets[sheet]
        hdr = {cells.get((2, c)): c for c in range(20) if cells.get((2, c))}
        last = max(r for r, c in cells)
        for r in range(5, last + 1):
            v = cells.get((r, hdr[H_DATE]))
            if not isinstance(v, float):
                continue
            d = excel_date(v, dm)
            by_date.setdefault(d, []).append(mat)
            if mat < 10 or not (D(2024, 1, 1) <= d <= D(2026, 10, 31)):
                continue

            def num(h):
                x = cells.get((r, hdr[h])) if h in hdr else None
                return x if isinstance(x, float) else None

            bids, allot, avgp, minp = num(H_BIDS), num(H_ALLOT), num(H_AVGP), num(H_MINP)
            long_rows.append({
                "maturity": mat, "issue": int(num(H_ISSUE)) if num(H_ISSUE) else None, "date": d,
                # rounded as in the published auction table: 3 decimals for the ratio, 0.01 yen for the tail
                "btc": round(bids / allot, 3) if bids and allot else None,
                "tail": round(avgp - minp, 2) if avgp is not None and minp is not None else None,
            })
    long_rows.sort(key=lambda x: (x["date"], x["maturity"]))
    return long_rows, by_date


def last_before(dates, d):
    """Last date in the sorted list strictly before d."""
    lo, hi = 0, len(dates)
    while lo < hi:
        mid = (lo + hi) // 2
        if dates[mid] < d:
            lo = mid + 1
        else:
            hi = mid
    return dates[lo - 1] if lo > 0 else None


def build_observations(jp, us, br):
    """One record per Tokyo trading day: JGB changes (bp), U.S. changes over the previous U.S. session (bp),
    Brent log change (percent), and same-calendar-day U.S. changes for the robustness check."""
    usd, brd = sorted(us), sorted(br)
    obs = []
    for i in range(1, len(jp)):
        p, c = jp[i - 1], jp[i]
        if c["date"] < FIRST_OBS:
            continue
        u1, u0 = last_before(usd, c["date"]), last_before(usd, p["date"])
        b1, b0 = last_before(brd, c["date"]), last_before(brd, p["date"])
        if None in (u1, u0, b1, b0) or any(c[n] is None or p[n] is None for n in (2, 10, 30)):
            continue
        o = {"date": c["date"],
             "us2": (us[u1][0] - us[u0][0]) * 100, "us10": (us[u1][1] - us[u0][1]) * 100,
             "brent": (math.log(br[b1]) - math.log(br[b0])) * 100}
        for n in (1, 2, 10, 20, 30, 40):
            o["jp%d" % n] = (c[n] - p[n]) * 100 if c[n] is not None and p[n] is not None else None
        s1, s0 = last_before(usd, c["date"] + timedelta(days=1)), u1  # same-day: U.S. close on or before t
        same = s1 is not None and s0 is not None and s1 != s0
        o["us2_same"] = (us[s1][0] - us[s0][0]) * 100 if same else 0.0
        o["us10_same"] = (us[s1][1] - us[s0][1]) * 100 if same else 0.0
        obs.append(o)
    return obs


# ---------------------------------------------------------------------------
# Statistics
# ---------------------------------------------------------------------------
def ols(X, y):
    """OLS with an intercept already in X. Returns (beta, standard errors, residual s.d., R2)."""
    k = len(X[0])
    xtx = [[sum(r[i] * r[j] for r in X) for j in range(k)] for i in range(k)]
    xty = [sum(r[i] * v for r, v in zip(X, y)) for i in range(k)]
    # Gauss-Jordan inverse of X'X
    m = [xtx[i][:] + [1.0 if i == j else 0.0 for j in range(k)] for i in range(k)]
    for col in range(k):
        piv = max(range(col, k), key=lambda r: abs(m[r][col]))
        m[col], m[piv] = m[piv], m[col]
        pv = m[col][col]
        m[col] = [a / pv for a in m[col]]
        for r in range(k):
            if r != col:
                f = m[r][col]
                m[r] = [a - f * b for a, b in zip(m[r], m[col])]
    inv = [row[k:] for row in m]
    beta = [sum(inv[i][j] * xty[j] for j in range(k)) for i in range(k)]
    res = [v - sum(b * x for b, x in zip(beta, r)) for r, v in zip(X, y)]
    s2 = sum(e * e for e in res) / (len(y) - k)
    ybar = sum(y) / len(y)
    r2 = 1 - sum(e * e for e in res) / sum((v - ybar) ** 2 for v in y)
    return beta, [math.sqrt(s2 * inv[i][i]) for i in range(k)], math.sqrt(s2), r2


def sd(v):
    m = sum(v) / len(v)
    return math.sqrt(sum((x - m) ** 2 for x in v) / (len(v) - 1))


class Model:
    def __init__(self, sample, xs, dep):
        rows = [o for o in sample if o.get(dep) is not None and all(o.get(x) is not None for x in xs)]
        self.xs, self.dep, self.n = xs, dep, len(rows)
        self.beta, self.se, self.s, self.r2 = ols([[1.0] + [o[x] for x in xs] for o in rows], [o[dep] for o in rows])

    def fitted(self, o, constant=True):
        return (self.beta[0] if constant else 0.0) + sum(b * o[x] for b, x in zip(self.beta[1:], self.xs))

    def resid(self, o, constant=True):
        return o[self.dep] - self.fitted(o, constant)


# ---------------------------------------------------------------------------
# Analysis
# ---------------------------------------------------------------------------
def analyse(data_dir):
    jp = load_mof_yields(os.path.join(data_dir, "jgbcm_all.csv"))
    us = load_treasury(sorted(glob.glob(os.path.join(data_dir, "daily-treasury-par-yield-curve-rates_*.csv"))))
    br = load_brent(os.path.join(data_dir, "RBRTEd.xls"))
    auctions, auction_dates = load_auctions(os.path.join(data_dir, "jgb_historical_data.xls"))
    obs = build_observations(jp, us, br)
    byd = {o["date"]: o for o in obs}
    pos = {o["date"]: i for i, o in enumerate(obs)}
    base = [o for o in obs if BASE_START <= o["date"] <= BASE_END]
    R, T = {}, {}  # numbers for the check; tables for output

    # --- Table 3: baseline regressions ---
    M = {n: Model(base, FULL, "jp%d" % n) for n in MATURITIES}
    M2only = {n: Model(base, ["jp2"], "jp%d" % n) for n in MATURITIES}
    T["table3_baseline_regressions"] = []
    for n in MATURITIES:
        m = M[n]
        R["T3 n %dy" % n] = m.n
        for name, b, s in zip(["const"] + FULL, m.beta, m.se):
            R["T3 %s %dy" % (name, n)] = b
            R["T3 se %s %dy" % (name, n)] = s
        R["T3 R2 %dy" % n], R["T3 R2 2y-only %dy" % n], R["T3 sd %dy" % n] = m.r2, M2only[n].r2, m.s
        T["table3_baseline_regressions"].append(dict(
            maturity=n, n=m.n, **{"%s" % k: "%.3f (%.3f)" % (b, s) for k, b, s in zip(["const"] + FULL, m.beta, m.se)},
            r2="%.3f" % m.r2, r2_2y_only="%.3f" % M2only[n].r2, resid_sd="%.2f" % m.s))

    for o in obs:
        for n in (10, 30):
            o["e%d" % n] = M[n].resid(o)

    def roll_sd(d, n, w=60):
        i = pos[d]
        return sd([obs[j]["e%d" % n] for j in range(i - w, i)])

    # --- Table 4: event days ---
    EVENTS = [D(2026, 6, 16), D(2026, 6, 25), D(2026, 6, 29), D(2026, 6, 30), D(2026, 7, 1), D(2026, 7, 2),
              D(2026, 7, 7), D(2026, 7, 10), D(2026, 7, 14), D(2026, 7, 17), D(2026, 7, 21)]
    T["table4_event_days"] = []
    for d in EVENTS:
        o, row = byd[d], {"date": d.isoformat(), "d2y": "%+.1f" % byd[d]["jp2"]}
        R["T4 %s d2y" % d] = o["jp2"]
        for n in (10, 30):
            e = o["e%d" % n]
            vals = {"actual": o["jp%d" % n], "unexpl": e, "z": e / M[n].s, "z60": e / roll_sd(d, n)}
            for k, v in vals.items():
                R["T4 %s %dy %s" % (d, n, k)] = v
                row["%dy_%s" % (n, k)] = ("%+.2f" if k.startswith("z") else "%+.1f") % v
        T["table4_event_days"].append(row)

    # --- Table 5: classification of every trading day, 1 June – 31 July 2026 (Appendix A) ---
    AUTONOMY = {D(2026, 6, 29), D(2026, 7, 1), D(2026, 7, 7), D(2026, 7, 10), D(2026, 7, 17), D(2026, 7, 21)}
    DEMAND_REMARKS = {D(2026, 7, 10), D(2026, 7, 14)}
    SPENDING = {D(2026, 6, 25)}  # roadmap presented at 18:00 on 24 June
    BOJ_POLICY = {D(2026, 6, 9), D(2026, 6, 16), D(2026, 6, 17), D(2026, 7, 23), D(2026, 7, 31)}
    ORDER = ["BoJ autonomy only", "Supply only", "Both", "BoJ policy", "Spending", "2- or 5-year auction only", "No identifiable news"]
    cats = {k: [] for k in ORDER}
    for o in obs:
        d = o["date"]
        if not D(2026, 6, 1) <= d <= D(2026, 7, 31):
            continue
        mats = auction_dates.get(d, [])
        supply = any(m >= 10 for m in mats) or d in DEMAND_REMARKS
        aut = d in AUTONOMY
        if aut and supply:
            k = "Both"
        elif aut:
            k = "BoJ autonomy only"
        elif supply:
            k = "Supply only"
        elif d in BOJ_POLICY:
            k = "BoJ policy"
        elif d in SPENDING:
            k = "Spending"
        elif mats:
            k = "2- or 5-year auction only"
        else:
            k = "No identifiable news"
        cats[k].append(o)
    T["table5_news_types"] = []
    R["T5 total days"] = sum(len(v) for v in cats.values())
    for k in ORDER:
        v = cats[k]
        big = sorted(o["date"].isoformat() for o in v if abs(o["e10"]) / M[10].s > 2 or abs(o["e30"]) / M[30].s > 2)
        R["T5 %s days" % k] = len(v)
        if v:
            R["T5 %s 10y" % k] = sum(abs(o["e10"]) for o in v) / len(v)
            R["T5 %s 30y" % k] = sum(abs(o["e30"]) for o in v) / len(v)
        R["T5 %s big" % k] = ", ".join(big) or "none"
        T["table5_news_types"].append({"type": k, "days": len(v),
                                       "mean_abs_10y": "%.1f" % R["T5 %s 10y" % k] if v else "",
                                       "mean_abs_30y": "%.1f" % R["T5 %s 30y" % k] if v else "",
                                       "days_beyond_2": R["T5 %s big" % k],
                                       "dates": ", ".join(o["date"].isoformat() for o in v)})

    # --- Table 6: cumulative windows ---
    def window(a, b, n, constant=True):
        days = [o for o in obs if a < o["date"] <= b]
        act = sum(o["jp%d" % n] for o in days)
        un = sum(M[n].resid(o, constant) for o in days)
        return len(days), act, un, un / (M[n].s * math.sqrt(len(days))), sum(o["jp2"] for o in days)

    T["table6_windows"] = []
    for a, b in ((D(2026, 6, 29), D(2026, 7, 2)), (D(2026, 6, 30), D(2026, 7, 2)), (D(2026, 7, 9), D(2026, 7, 14))):
        row = {"from_close": a.isoformat(), "to_close": b.isoformat()}
        for n in (10, 30):
            k, act, un, z, d2 = window(a, b, n)
            for key, v in (("days", k), ("d2y", d2), ("%dy actual" % n, act), ("%dy unexpl" % n, un), ("%dy z" % n, z)):
                R["T6 %s %s" % (a, key)] = v
                row[key.replace(" ", "_")] = v if key == "days" else ("%+.2f" % v if key.endswith("z") else "%+.1f" % v)
        T["table6_windows"].append(row)

    # --- Auction panel (Table 7, Figure 3) ---
    R["auctions in file, 10-40y, 2024-01 to 2026-10"] = len(auctions)
    panel = []
    for mat in MATURITIES:
        a = [x for x in auctions if x["maturity"] == mat]
        for i, x in enumerate(a):
            o = byd.get(x["date"])
            if x["date"] < FIRST_OBS or i < 6 or o is None or o.get("jp%d" % mat) is None:
                continue
            past = a[i - 6:i]
            btc_s = x["btc"] - sum(p["btc"] for p in past) / 6
            tail_s = (x["tail"] - sum(p["tail"] for p in past) / 6) if x["tail"] is not None and all(p["tail"] is not None for p in past) else None
            e = M[mat].resid(o)
            panel.append({"maturity": mat, "issue": x["issue"], "date": x["date"], "btc": x["btc"], "tail": x["tail"],
                          "btc_s": btc_s, "tail_s": tail_s, "z": e / M[mat].s, "baseline": x["date"] <= BASE_END})
    # The published panel rounded the surprises to 3 decimals and z to 2 before standardising and
    # estimating; the same rounding is applied here so that Table 7 is reproduced to the last digit.
    for p in panel:
        p["btc_s_r"] = round(p["btc_s"], 3)
        p["tail_s_r"] = None if p["tail_s"] is None else round(p["tail_s"], 3)
        p["z_r"] = round(p["z"], 2)

    def standardise(rows, key, out, rnd=None):
        for mat in MATURITIES:
            sub = [x for x in rows if x["maturity"] == mat]
            v = [x[key] for x in sub if x[key] is not None]
            if len(v) < 3:
                continue
            m, s = sum(v) / len(v), sd(v)
            for x in sub:
                x[out] = None if x[key] is None else ((x[key] - m) / s if rnd is None else round((x[key] - m) / s, rnd))

    standardise(panel, "btc_s_r", "zb", 3)
    standardise(panel, "tail_s_r", "zt", 3)

    def panel_ols(rows, xs, y="z_r"):
        S = [x for x in rows if all(x.get(k) is not None for k in xs)]
        b, s, _, r2 = ols([[1.0] + [x[k] for k in xs] for x in S], [x[y] for x in S])
        return b, s, r2, len(S)

    T["table7_auction_panel"] = []
    base_panel = [x for x in panel if x["baseline"]]
    R["panel baseline auctions"], R["panel event auctions"] = len(base_panel), len(panel) - len(base_panel)
    for label, rows in (("Baseline", base_panel), ("Full period to Oct 2026", panel)):
        b, s, r2, n = panel_ols(rows, ["zb"])
        R["T7 %s 4mat n" % label], R["T7 %s 4mat btc" % label], R["T7 %s 4mat t" % label], R["T7 %s 4mat R2" % label] = n, b[1], b[1] / s[1], r2
        if label == "Baseline":
            R["fig3 intercept"], R["fig3 slope"], R["fig3 t"] = b[0], b[1], b[1] / s[1]
        T["table7_auction_panel"].append({"sample": label + ", four maturities", "auctions": n, "btc": "%.3f (t = %.2f)" % (b[1], b[1] / s[1]), "tail": "", "r2": "%.3f" % r2})
        b, s, r2, n = panel_ols(rows, ["zb", "zt"])
        for k, v in (("n", n), ("btc", b[1]), ("btc t", b[1] / s[1]), ("tail", b[2]), ("tail t", b[2] / s[2]), ("R2", r2)):
            R["T7 %s 10-30 %s" % (label, k)] = v
        T["table7_auction_panel"].append({"sample": label + ", 10-30 years", "auctions": n, "btc": "%.3f (t = %.2f)" % (b[1], b[1] / s[1]),
                                          "tail": "%.3f (t = %.2f)" % (b[2], b[2] / s[2]), "r2": "%.3f" % r2})
    bb, _, _, _ = panel_ols(base_panel, ["zb", "zt"])
    for x in panel:
        x["pred_z"] = None if x["baseline"] or x.get("zt") is None else bb[0] + bb[1] * x["zb"] + bb[2] * x["zt"]
    pk = {(x["date"], x["maturity"]): x for x in panel}
    for d, mat in ((D(2026, 7, 2), 10), (D(2026, 7, 14), 20), (D(2026, 6, 2), 10), (D(2026, 7, 7), 30),
                   (D(2025, 5, 20), 20), (D(2026, 1, 20), 20)):
        x = pk[(d, mat)]
        R["auction %s %dy predicted z" % (d, mat)] = x["pred_z"]
        R["auction %s %dy z" % (d, mat)] = x["z"]
        R["auction %s %dy btc" % (d, mat)] = x["btc"]
        R["auction %s %dy tail" % (d, mat)] = x["tail"]
        R["auction %s %dy btc prior-six mean" % (d, mat)] = x["btc"] - x["btc_s"]
        R["auction %s %dy tail prior-six mean" % (d, mat)] = x["tail"] - x["tail_s"]
        R["auction %s %dy btc surprise std" % (d, mat)], R["auction %s %dy tail surprise std" % (d, mat)] = x["zb"], x["zt"]
    summer = [x for x in panel if D(2026, 6, 1) <= x["date"] <= D(2026, 8, 31)]
    R["strongest summer auction by btc"] = max(summer, key=lambda x: x["btc"])["date"].isoformat()
    for mat in MATURITIES:
        ad = {x["date"] for x in base_panel if x["maturity"] == mat}
        za, zn = [], []
        for o in base:
            if o.get("jp%d" % mat) is None:
                continue
            (za if o["date"] in ad else zn).append(abs(M[mat].resid(o) / M[mat].s))
        R["mean abs z auction days %dy" % mat] = sum(za) / len(za)
        R["mean abs z other days %dy" % mat] = sum(zn) / len(zn)
    T["auction_panel"] = [{"date": x["date"].isoformat(), "maturity": x["maturity"], "issue": x["issue"], "bid_to_cover": x["btc"],
                           "tail_yen": x["tail"], "btc_surprise_std": x["zb"], "tail_surprise_std": x.get("zt"),
                           "z": x["z_r"], "baseline": x["baseline"],
                           "predicted_z": "" if x["pred_z"] is None else round(x["pred_z"], 2)} for x in sorted(panel, key=lambda x: (x["date"], x["maturity"]))]

    # --- Section 6.5: interaction with prior losses (unrounded inputs) ---
    jidx = {r["date"]: i for i, r in enumerate(jp)}
    for x in panel:
        i = jidx[x["date"]]
        for w in (10, 20, 60):
            a, b = jp[i - 1][x["maturity"]], jp[i - 1 - w][x["maturity"]]
            x["L%d" % w] = None if a is None or b is None else (a - b) * 100
    for key in ["btc_s", "tail_s", "L10", "L20", "L60"]:
        standardise(panel, key, "s_" + key)
    for x in panel:
        for w in (10, 20, 60):
            x["bxL%d" % w] = None if x.get("s_L%d" % w) is None else x["s_btc_s"] * x["s_L%d" % w]
            x["txL%d" % w] = None if x.get("s_L%d" % w) is None or x.get("s_tail_s") is None else x["s_tail_s"] * x["s_L%d" % w]
    for w in (10, 20, 60):
        b, s, _, _ = panel_ols(base_panel, ["s_btc_s", "s_L%d" % w, "bxL%d" % w], y="z")
        R["loss L%d interaction" % w], R["loss L%d interaction t" % w] = b[3], b[3] / s[3]
    x2 = pk[(D(2026, 7, 2), 10)]
    R["loss 2 Jul L20 bp"] = x2["L20"]
    R["loss baseline auctions with larger prior rise than 2 Jul"] = sum(1 for x in base_panel if x["s_L20"] > x2["s_L20"])

    # --- Table 8 and Section 6.6: the second leg ---
    m2 = Model(base, ["us2", "us10", "brent"], "jp2")
    leg2 = [o for o in obs if D(2026, 7, 14) < o["date"] <= D(2026, 9, 30)]
    dom = sorted(({"date": o["date"], "r": m2.resid(o, constant=False)} for o in leg2), key=lambda x: -x["r"])
    T["table8_second_leg_2y"] = [{"date": x["date"].isoformat(), "unexplained_2y": "%+.1f" % x["r"], "z": "%.2f" % (x["r"] / m2.s)} for x in dom[:10]]
    for k, x in enumerate(dom[:5]):
        R["T8 rank %d date" % (k + 1)] = x["date"].isoformat()
        R["T8 rank %d resid" % (k + 1)] = x["r"]
        R["T8 rank %d z" % (k + 1)] = x["r"] / m2.s
    tot2 = sum(o["jp2"] for o in leg2)
    us_part = sum(m2.fitted(o, constant=False) for o in leg2)
    R["leg2 2y total"], R["leg2 2y US and oil"] = tot2, us_part
    R["leg2 2y resid no const"] = tot2 - us_part
    R["leg2 2y resid no const z"] = (tot2 - us_part) / (m2.s * math.sqrt(len(leg2)))
    R["leg2 2y on BoJ days"] = sum(o["jp2"] for o in leg2 if o["date"] in {D(2026, 7, 31), D(2026, 8, 3), D(2026, 9, 18), D(2026, 9, 24)})
    k, act, un, z, _ = window(D(2026, 7, 14), D(2026, 9, 30), 10)
    R["leg2 10y actual"], R["leg2 10y unexpl"], R["leg2 10y z"] = act, un, z
    _, _, un, z, _ = window(D(2026, 7, 14), D(2026, 9, 30), 10, constant=False)
    R["leg2 10y unexpl no const"], R["leg2 10y z no const"] = un, z
    R["11 Sep 2y resid"] = m2.resid(byd[D(2026, 9, 11)], constant=False)

    # --- Section 6.3: pairs of baseline days; permutation test; 9 June ---
    sup = [D(2026, 7, 2), D(2026, 7, 14)]
    aut4 = [D(2026, 6, 29), D(2026, 7, 1), D(2026, 7, 17), D(2026, 7, 21)]
    for n in (10, 30):
        sm = sum(abs(byd[d]["e%d" % n]) for d in sup) / 2
        a = [abs(o["e%d" % n]) for o in base]
        N = len(a)
        R["pairs share %dy pct" % n] = 100 * sum(1 for i in range(N) for j in range(i + 1, N) if (a[i] + a[j]) / 2 >= sm - 1e-12) / (N * (N - 1) / 2)
        rec = [abs(o["e%d" % n]) for o in obs if D(2026, 3, 1) <= o["date"] <= BASE_END]
        R["pairs pre-June days"] = len(rec)
        R["pairs pre-June reaching %dy" % n] = sum(1 for i in range(len(rec)) for j in range(i + 1, len(rec)) if (rec[i] + rec[j]) / 2 >= sm - 1e-12)
        for label, group in (("6 days", aut4), ("7 days, 7 Jul as autonomy", aut4 + [D(2026, 7, 7)])):
            days = sup + group
            e = {d: abs(byd[d]["e%d" % n]) for d in days}
            obs_diff = sum(e[d] for d in sup) / 2 - sum(e[d] for d in group) / len(group)
            hits = total = 0
            for pick in itertools.combinations(days, 2):
                rest = [d for d in days if d not in pick]
                total += 1
                hits += sum(e[d] for d in pick) / 2 - sum(e[d] for d in rest) / len(rest) >= obs_diff - 1e-12
            R["permutation p %dy %s" % (n, label)] = hits / total
    R["9 Jun 10y resid"], R["9 Jun 10y z"] = byd[D(2026, 6, 9)]["e10"], byd[D(2026, 6, 9)]["e10"] / M[10].s

    # --- Section 6.7 and Figure 4: last trading day of June ---
    june = []
    for y in range(2000, 2027):
        last = max((r for r in jp if r["date"].year == y and r["date"].month == 6 and r[30] is not None), key=lambda r: r["date"])
        prev = jp[jidx[last["date"]] - 1]
        june.append((y, last["date"], (last[30] - prev[30]) * 100))
    hist = [v for y, _, v in june if y < 2026]
    R["june-end 30y mean 2000-2025"], R["june-end 30y sd 2000-2025"] = sum(hist) / len(hist), sd(hist)
    R["june-end 30y 2026"] = june[-1][2]
    R["june-end 2026 is largest"] = june[-1][2] == max(v for _, _, v in june)
    R["2 Jun 10y resid"], R["2 Jun 10y z"] = byd[D(2026, 6, 2)]["e10"], byd[D(2026, 6, 2)]["e10"] / M[10].s

    # --- Section 7: robustness ---
    for name, a, b in (("2025H1", D(2025, 1, 1), D(2025, 6, 30)), ("2025H2", D(2025, 7, 1), D(2025, 12, 31)),
                       ("2026 Jan-Feb", D(2026, 1, 1), D(2026, 2, 28)), ("2026 Mar-May", D(2026, 3, 1), BASE_END),
                       ("2026 Jun 1-26", D(2026, 6, 1), D(2026, 6, 26))):
        w = [o for o in obs if a <= o["date"] <= b]
        R["vol 10y %s" % name] = sd([o["e10"] for o in w])
        R["vol 30y %s" % name] = sd([o["e30"] for o in w])
    for d, n in ((D(2026, 7, 2), 10), (D(2026, 7, 14), 10), (D(2026, 7, 10), 10), (D(2026, 7, 14), 30)):
        R["June-sd z %s %dy" % (d, n)] = byd[d]["e%d" % n] / R["vol %dy 2026 Jun 1-26" % n]
    R["max abs z60 autonomy days"] = max(abs(R["T4 %s %dy z60" % (d, n)]) for d in aut4 for n in (10, 30))
    MS = {n: Model(base, FULL + ["us10_same", "us2_same"], "jp%d" % n) for n in (10, 30)}
    for d, n in ((D(2026, 6, 30), 10), (D(2026, 7, 10), 10), (D(2026, 7, 14), 30)):
        e = MS[n].resid(byd[d])
        R["same-day %s %dy" % (d, n)], R["same-day %s %dy z" % (d, n)] = e, e / MS[n].s
    M1 = {n: Model(base, ["jp1", "us10", "us2", "brent"], "jp%d" % n) for n in (10, 30)}
    R["1y proxy R2 10y"], R["1y proxy coef 10y"] = M1[10].r2, M1[10].beta[1]
    flips = [(d.isoformat(), n) for d in EVENTS for n in (10, 30) if (M1[n].resid(byd[d]) > 0) != (byd[d]["e%d" % n] > 0)]
    R["1y proxy sign changes"] = "; ".join("%s %dy" % f for f in flips)
    R["1y proxy 1 Jul 10y"] = M1[10].resid(byd[D(2026, 7, 1)])
    for lab, MM in (("2y", M), ("1y", M1)):
        for n in (10, 30):
            R["%s proxy supply mean %dy" % (lab, n)] = sum(abs(MM[n].resid(byd[d])) for d in sup) / 2
            R["%s proxy autonomy mean %dy" % (lab, n)] = sum(abs(MM[n].resid(byd[d])) for d in aut4) / 4
    for d in (D(2026, 6, 30), D(2026, 7, 10), D(2026, 7, 14)):
        e = M1[10].resid(byd[d])
        R["1y proxy %s 10y" % d], R["1y proxy %s 10y z" % d] = e, e / M1[10].s
    T["robustness_two_day_windows"] = []
    for d in EVENTS:
        nxt = obs[pos[d] + 1]
        row = {"event_day": d.isoformat(), "next_day": nxt["date"].isoformat()}
        for n in (10, 30):
            w2 = byd[d]["e%d" % n] + nxt["e%d" % n]
            R["2-day %s %dy" % (d, n)], R["2-day %s %dy z" % (d, n)] = w2, w2 / (M[n].s * math.sqrt(2))
            row["%dy" % n], row["%dy_z" % n] = "%+.1f" % w2, "%+.2f" % (w2 / (M[n].s * math.sqrt(2)))
        T["robustness_two_day_windows"].append(row)

    # --- Section 6.7: 15 June, a day without identifiable domestic news ---
    R["15 Jun 10y resid"], R["15 Jun 10y z"] = byd[D(2026, 6, 15)]["e10"], byd[D(2026, 6, 15)]["e10"] / M[10].s
    b12, b15 = br[D(2026, 6, 12)], br[D(2026, 6, 15)]
    R["Brent spot 15 Jun"], R["Brent change, spot 12-15 Jun pct"] = b15, (b15 / b12 - 1) * 100
    nn = [o for o in cats["No identifiable news"] if o["date"] != D(2026, 6, 15)]
    for n in (10, 30):
        R["T5 No identifiable news excl 15 Jun %dy" % n] = sum(abs(o["e%d" % n]) for o in nn) / len(nn)

    # --- Section 7 and Table 9: fiscal and issuance news in the baseline period ---
    T9 = ((D(2025, 5, 20), "Weak 20-year auction"), (D(2025, 5, 27), "MOF questionnaire on issuance becomes known"),
          (D(2025, 6, 23), "Superlong issuance cuts proposed (20 Jun, after the close)"),
          (D(2026, 1, 19), "Weekend reports of a temporary zero consumption tax on food (17 Jan)"),
          (D(2026, 1, 20), "Dissolution and food consumption-tax pledge (19 Jan, 18:00); 20-year auction"),
          (D(2026, 1, 21), "Finance minister calls for calm; no additional bond issuance (interview published 20 Jan, 23:12)"), (D(2026, 6, 25), "Investment roadmap (24 Jun, after the close); 20-year auction"))
    T["table9_baseline_news"] = []
    for d, news in T9:
        row = {"date": d.isoformat(), "news": news}
        for n in MATURITIES:
            e = M[n].resid(byd[d])
            R["T9 %s %dy unexpl" % (d, n)], R["T9 %s %dy z" % (d, n)] = e, e / M[n].s
            row["%dy" % n], row["%dy_z" % n] = "%+.1f" % e, "%+.2f" % (e / M[n].s)
        T["table9_baseline_news"].append(row)
    for n in MATURITIES:
        rk = sorted((o for o in base if o.get("jp%d" % n) is not None), key=lambda o: -abs(M[n].resid(o)))
        R["baseline largest %dy" % n], R["baseline second %dy" % n] = rk[0]["date"].isoformat(), rk[1]["date"].isoformat()
    drop = {D(2025, 5, 20), D(2025, 5, 27), D(2026, 1, 20), D(2026, 1, 21)}
    for n in MATURITIES:
        R["sd without 4 news days %dy" % n] = Model([o for o in base if o["date"] not in drop], FULL, "jp%d" % n).s

    # --- Other numbers in the text ---
    for a, b, lab in ((D(2026, 6, 1), D(2026, 7, 31), "first"), (D(2026, 8, 1), D(2026, 11, 30), "second")):
        w = [r for r in jp if a <= r["date"] <= b and r[10] is not None]
        top = max(w, key=lambda r: r[10])
        higher = max((r for r in jp if r["date"] < top["date"] and r[10] is not None and r[10] > top[10]), key=lambda r: r["date"])
        R["peak %s date" % lab], R["peak %s level" % lab], R["peak %s last higher" % lab] = top["date"].isoformat(), top[10], higher["date"].isoformat()
    # Brent between 12 June and 9 July (Table 2, hypothesis H2): EIA spot prices on the two calendar dates.
    # For information, the log change over the Tokyo window (12 Jun close, 9 Jul close], i.e. the sum of
    # the daily regressors (spot prices of 11 Jun and 8 Jul), is -19.4%; see README.
    R["Brent log change, Tokyo window 12 Jun-9 Jul (info)"] = sum(o["brent"] for o in obs if D(2026, 6, 12) < o["date"] <= D(2026, 7, 9))
    b12, b09 = br[D(2026, 6, 12)], br[D(2026, 7, 9)]
    R["Brent spot 12 Jun"], R["Brent spot 9 Jul"] = b12, b09
    R["Brent change, spot 12 Jun-9 Jul pct"] = (b09 / b12 - 1) * 100
    window_days = [o for o in obs if D(2026, 6, 1) <= o["date"] <= D(2026, 10, 30)]
    for n in (10, 30):
        R["fig2 cum %dy" % n] = sum(o["e%d" % n] for o in window_days)
        R["fig2 cum %dy no const" % n] = sum(M[n].resid(o, constant=False) for o in window_days)

    ctx = {"jp": jp, "obs": obs, "M": M, "panel": panel, "june": june, "R": R}
    return R, T, ctx


# ---------------------------------------------------------------------------
# Numbers printed in the paper (draft v0.6) and the check
# ---------------------------------------------------------------------------
def expected():
    E = {}
    t3 = {10: (1.097, .055, .197, .036, -.054, .034, -.004, .036, .202, .105, .632, .580, 1.92),
          20: (.495, .090, .371, .060, -.137, .056, -.005, .059, .375, .172, .248, .127, 3.15),
          30: (.172, .103, .415, .068, -.178, .065, -.005, .068, .432, .198, .145, .026, 3.61),
          40: (.100, .111, .410, .074, -.171, .070, -.002, .073, .337, .213, .119, .014, 3.89)}
    for n, v in t3.items():
        E["T3 n %dy" % n] = (339, 0)
        for k, (name, val) in enumerate(zip(["jp2", "se jp2", "us10", "se us10", "us2", "se us2", "brent", "se brent", "const", "se const"], v[:10])):
            E["T3 %s %dy" % (name, n)] = (val, 3)
        E["T3 R2 %dy" % n], E["T3 R2 2y-only %dy" % n], E["T3 sd %dy" % n] = (v[10], 3), (v[11], 3), (v[12], 2)
    t4 = {"2026-06-16": (0.5, 6.6, 5.9, 3.08, 2.18, 2.2, 1.7, .48, .46), "2026-06-25": (-1.1, -3.7, -1.2, -.63, -.44, -2.7, -.1, -.03, -.03),
          "2026-06-29": (.2, 3.3, 3.1, 1.64, 1.14, 2.6, 2.6, .72, .76), "2026-06-30": (-2.9, 4.6, 7.7, 4.03, 2.78, 8.8, 9.4, 2.61, 2.77),
          "2026-07-01": (1.8, 2.1, -1.0, -.55, -.36, 1.0, -1.5, -.42, -.43), "2026-07-02": (-.5, 6.7, 6.4, 3.33, 2.19, 5.4, 3.9, 1.09, 1.12),
          "2026-07-07": (.6, 1.1, .4, .20, .13, -2.5, -2.8, -.77, -.79), "2026-07-10": (-1.0, -10.5, -9.5, -4.94, -3.12, -7.5, -7.8, -2.17, -2.26),
          "2026-07-14": (-1.6, -7.3, -6.6, -3.44, -2.03, -13.5, -15.2, -4.22, -4.41), "2026-07-17": (-.4, -.4, -.4, -.21, -.12, 3.2, 2.5, .70, .63),
          "2026-07-21": (.5, 1.6, .6, .29, .16, 1.1, .3, .07, .07)}
    for d, v in t4.items():
        E["T4 %s d2y" % d] = (v[0], 1)
        for n, off in ((10, 1), (30, 5)):
            for k, key in enumerate(["actual", "unexpl", "z", "z60"]):
                E["T4 %s %dy %s" % (d, n, key)] = (v[off + k], 2 if key.startswith("z") else 1)
    for k, (n, a, b, big) in {"BoJ autonomy only": (4, 1.3, 1.7, "none"), "Supply only": (6, 3.9, 4.4, "2026-06-02, 2026-07-02, 2026-07-14"),
                              "Both": (2, 4.9, 5.3, "2026-07-10"), "BoJ policy": (5, 3.5, 2.4, "2026-06-09, 2026-06-16"),
                              "2- or 5-year auction only": (4, 2.9, 3.4, "2026-06-30"),
                              "No identifiable news": (23, 1.7, 2.1, "2026-06-03, 2026-06-15, 2026-07-06")}.items():
        E["T5 %s days" % k], E["T5 %s 10y" % k], E["T5 %s 30y" % k], E["T5 %s big" % k] = (n, 0), (a, 1), (b, 1), big
    E["T5 Spending days"], E["T5 total days"] = (0, 0), (44, 0)
    for a, v in {"2026-06-29": (3, -1.6, 13.4, 13.1, 3.94, 15.2, 11.8, 1.89), "2026-06-30": (2, 1.3, 8.8, 5.4, 1.97, 6.4, 2.4, .47),
                 "2026-07-09": (3, -.9, -15.3, -15.8, -4.74, -22.6, -25.3, -4.05)}.items():
        for key, val, dec in (("days", v[0], 0), ("d2y", v[1], 1), ("10y actual", v[2], 1), ("10y unexpl", v[3], 1), ("10y z", v[4], 2),
                              ("30y actual", v[5], 1), ("30y unexpl", v[6], 1), ("30y z", v[7], 2)):
            E["T6 %s %s" % (a, key)] = (val, dec)
    E.update({"T7 Baseline 4mat n": (60, 0), "T7 Baseline 4mat btc": (-.790, 3), "T7 Baseline 4mat t": (-4.50, 2), "T7 Baseline 4mat R2": (.259, 3),
              "T7 Baseline 10-30 n": (51, 0), "T7 Baseline 10-30 btc": (-.312, 3), "T7 Baseline 10-30 btc t": (-1.18, 2),
              "T7 Baseline 10-30 tail": (.583, 3), "T7 Baseline 10-30 tail t": (2.49, 2), "T7 Baseline 10-30 R2": (.301, 3),
              "T7 Full period to Oct 2026 4mat n": (77, 0), "T7 Full period to Oct 2026 4mat btc": (-.829, 3),
              "T7 Full period to Oct 2026 4mat t": (-5.12, 2), "T7 Full period to Oct 2026 4mat R2": (.259, 3),
              "T7 Full period to Oct 2026 10-30 n": (66, 0), "T7 Full period to Oct 2026 10-30 btc": (-.534, 3),
              "T7 Full period to Oct 2026 10-30 btc t": (-2.20, 2), "T7 Full period to Oct 2026 10-30 tail": (.440, 3),
              "T7 Full period to Oct 2026 10-30 tail t": (1.81, 2), "T7 Full period to Oct 2026 10-30 R2": (.271, 3),
              "fig3 slope": (-.79, 2), "fig3 t": (-4.5, 1)})
    for k, (d, r, z) in enumerate([("2026-09-01", 5.8, 3.07), ("2026-08-03", 4.7, 2.47), ("2026-09-02", 4.5, 2.35),
                                   ("2026-07-23", 4.2, 2.22), ("2026-09-28", 4.0, 2.11)]):
        E["T8 rank %d date" % (k + 1)], E["T8 rank %d resid" % (k + 1)], E["T8 rank %d z" % (k + 1)] = d, (r, 1), (z, 2)
    E.update({"leg2 2y total": (51.7, 1), "leg2 2y US and oil": (9, 0), "leg2 2y resid no const": (42.7, 1), "leg2 2y resid no const z": (3.14, 2),
              "leg2 2y on BoJ days": (10.9, 1), "leg2 10y actual": (34.4, 1), "leg2 10y unexpl": (-41.7, 1), "leg2 10y z": (-3.03, 2),
              "leg2 10y unexpl no const": (-31.4, 1), "leg2 10y z no const": (-2.28, 2), "11 Sep 2y resid": (.2, 1),
              "pairs share 10y pct": (.02, 2), "pairs share 30y pct": (.94, 2), "pairs pre-June days": (60, 0),
              "pairs pre-June reaching 10y": (0, 0), "pairs pre-June reaching 30y": (0, 0),
              "permutation p 10y 6 days": (1 / 15, 3), "permutation p 30y 6 days": (1 / 15, 3),
              "permutation p 10y 7 days, 7 Jul as autonomy": (.048, 3),
              "9 Jun 10y resid": (-5.1, 1), "9 Jun 10y z": (-2.66, 2),
              "mean abs z auction days 10y": (.91, 2), "mean abs z auction days 20y": (1.34, 2),
              "mean abs z auction days 30y": (1.01, 2), "mean abs z auction days 40y": (.95, 2),
              "auction 2026-07-02 10y predicted z": (.53, 2), "auction 2026-07-14 20y predicted z": (-.62, 2),
              "auction 2026-07-02 10y z": (3.33, 2), "auction 2026-07-14 20y z": (-5.55, 2), "auction 2026-06-02 10y predicted z": (-.42, 2),
              "auction 2026-07-02 10y btc": (3.13, 2), "auction 2026-07-14 20y btc": (4.52, 2), "auction 2026-07-07 30y btc": (4.55, 2),
              "strongest summer auction by btc": "2026-07-07",
              "loss L20 interaction": (-.007, 3), "loss L20 interaction t": (-.04, 2), "loss 2 Jul L20 bp": (6.6, 1),
              "loss baseline auctions with larger prior rise than 2 Jul": (43, 0),
              "june-end 30y mean 2000-2025": (.1, 1), "june-end 30y sd 2000-2025": (2.9, 1), "june-end 30y 2026": (8.8, 1),
              "june-end 2026 is largest": True, "2 Jun 10y resid": (-8.5, 1), "2 Jun 10y z": (-4.42, 2),
              "vol 10y 2026 Jan-Feb": (3.1, 1), "vol 10y 2026 Mar-May": (2.3, 1), "vol 10y 2026 Jun 1-26": (3.3, 1),
              "June-sd z 2026-07-02 10y": (1.94, 2), "June-sd z 2026-07-14 10y": (-2.00, 2), "June-sd z 2026-07-10 10y": (-2.87, 2),
              "June-sd z 2026-07-14 30y": (-5.36, 2),
              "same-day 2026-06-30 10y": (7.0, 1), "same-day 2026-06-30 10y z": (3.76, 2), "same-day 2026-07-10 10y": (-9.4, 1),
              "same-day 2026-07-10 10y z": (-5.07, 2), "same-day 2026-07-14 30y": (-15.5, 1), "same-day 2026-07-14 30y z": (-4.38, 2),
              "1y proxy R2 10y": (.49, 2), "1y proxy coef 10y": (1.26, 2), "1y proxy sign changes": "2026-07-01 10y", "1y proxy 1 Jul 10y": (.8, 1),
              "1y proxy supply mean 10y": (7.2, 1), "1y proxy supply mean 30y": (9.7, 1), "1y proxy autonomy mean 10y": (1.4, 1),
              "1y proxy autonomy mean 30y": (1.6, 1), "2y proxy supply mean 10y": (6.5, 1), "2y proxy supply mean 30y": (9.6, 1),
              "2y proxy autonomy mean 10y": (1.3, 1), "2y proxy autonomy mean 30y": (1.7, 1),
              "1y proxy 2026-06-30 10y": (5.5, 1), "1y proxy 2026-06-30 10y z": (2.42, 2), "1y proxy 2026-07-10 10y": (-10.5, 1),
              "1y proxy 2026-07-10 10y z": (-4.65, 2), "1y proxy 2026-07-14 10y": (-9.0, 1), "1y proxy 2026-07-14 10y z": (-3.99, 2),
              "2-day 2026-07-17 10y": (.2, 1), "2-day 2026-07-21 10y": (.5, 1), "2-day 2026-07-14 10y": (-8.2, 1), "2-day 2026-07-14 10y z": (-3.00, 2),
              "2-day 2026-07-14 30y": (-13.9, 1), "2-day 2026-07-14 30y z": (-2.73, 2), "2-day 2026-07-02 10y": (5.4, 1),
              "2-day 2026-07-02 10y z": (1.98, 2), "2-day 2026-07-10 10y": (-9.2, 1), "2-day 2026-07-10 10y z": (-3.38, 2),
              "2-day 2026-06-29 10y": (10.9, 1), "2-day 2026-06-29 10y z": (4.00, 2), "2-day 2026-07-01 10y": (5.4, 1),
              "2-day 2026-06-16 10y": (3.9, 1), "2-day 2026-06-16 10y z": (1.45, 2),
              "peak first date": "2026-07-09", "peak first level": (2.866, 3), "peak first last higher": "1997-05-28",
              "peak second date": "2026-10-07", "peak second level": (3.111, 3), "peak second last higher": "1996-08-27",
              "Brent spot 12 Jun": (88.64, 2), "Brent spot 9 Jul": (74.46, 2), "Brent change, spot 12 Jun-9 Jul pct": (-16, 0),
              "auction 2026-06-02 10y tail": (.05, 2), "auction 2026-06-02 10y btc prior-six mean": (3.28, 2),
              "auction 2026-06-02 10y tail prior-six mean": (.10, 2), "auction 2026-06-02 10y z": (-4.42, 2), "fig2 cum 10y": (-64.9, 1), "fig2 cum 30y": (-59.2, 1),
              "fig2 cum 10y no const": (-43.9, 1), "fig2 cum 30y no const": (-14.3, 1),
              "auctions in file, 10-40y, 2024-01 to 2026-10": (119, 0), "panel baseline auctions": (60, 0), "panel event auctions": (17, 0)})
    # Added in v0.4: Section 6.7 (15 June) and Section 7, Table 9
    E.update({"15 Jun 10y resid": (-5.1, 1), "15 Jun 10y z": (-2.66, 2), "Brent change, spot 12-15 Jun pct": (-4.8, 1),
              "T5 No identifiable news excl 15 Jun 10y": (1.6, 1), "T5 No identifiable news excl 15 Jun 30y": (2.0, 1),
              "auction 2025-05-20 20y btc": (2.50, 2), "auction 2025-05-20 20y tail": (1.14, 2),
              "baseline largest 10y": "2026-01-21", "baseline largest 20y": "2025-05-27", "baseline second 20y": "2026-01-20",
              "baseline largest 30y": "2026-01-20", "baseline second 30y": "2025-05-27",
              "baseline largest 40y": "2025-05-27", "baseline second 40y": "2026-01-20",
              "sd without 4 news days 10y": (1.81, 2), "sd without 4 news days 30y": (3.19, 2)})
    t9 = {"2025-05-20": ((1.7, .86), (10.6, 3.36), (9.8, 2.71), (9.2, 2.36)),
          "2025-05-27": ((-5.7, -2.97), (-15.3, -4.87), (-16.3, -4.52), (-18.2, -4.69)),
          "2025-06-23": ((-.2, -.12), (-2.8, -.90), (-.3, -.09), (1.6, .40)),
          "2026-01-19": ((4.2, 2.21), (4.4, 1.40), (6.8, 1.88), (7.4, 1.89)),
          "2026-01-20": ((7.3, 3.79), (15.2, 4.84), (20.0, 5.56), (17.8, 4.57)),
          "2026-01-21": ((-8.0, -4.14), (-10.7, -3.40), (-14.8, -4.10), (-14.1, -3.62)),
          "2026-06-25": ((-1.2, -.63), (.2, .06), (-.1, -.03), (-2.6, -.67))}
    for d, v in t9.items():
        for n, (e, z) in zip(MATURITIES, v):
            E["T9 %s %dy unexpl" % (d, n)], E["T9 %s %dy z" % (d, n)] = (e, 1), (z, 2)
    return E


def check(R, E):
    lines, bad = [], 0
    for k, exp in E.items():
        got = R.get(k)
        if isinstance(exp, tuple):
            val, dec = exp
            ok = got is not None and abs(got - val) <= 0.5 * 10 ** (-dec) + 1e-9
            shown = "None" if got is None else ("%.*f" % (dec + 2, got))
            lines.append("%s  %-55s paper %s  computed %s" % ("OK " if ok else "BAD", k, "%.*f" % (dec, val), shown))
        else:
            ok = got == exp
            lines.append("%s  %-55s paper %s  computed %s" % ("OK " if ok else "BAD", k, exp, got))
        bad += not ok
    # Text statements checked as conditions
    conds = [("Volatility 2025 between 1.5 and 1.6 (10y, both halves)", all(1.45 <= R["vol 10y %s" % h] < 1.65 for h in ("2025H1", "2025H2"))),
             ("Other-day mean abs z between 0.67 and 0.73", all(0.665 <= R["mean abs z other days %dy" % n] < 0.735 for n in MATURITIES)),
             ("Autonomy-day z60 below 1.2 in absolute value", R["max abs z60 autonomy days"] < 1.2),
             ("Prior-loss interaction positive (wrong sign) with 10 and 60 days", R["loss L10 interaction"] > 0 and R["loss L60 interaction"] > 0),
             ("Six and nine times the prediction", round(R["auction 2026-07-02 10y z"] / R["auction 2026-07-02 10y predicted z"]) == 6
              and round(R["auction 2026-07-14 20y z"] / R["auction 2026-07-14 20y predicted z"]) == 9),
             ("2 Jun auction: each surprise about half a standard deviation",
              0.4 <= abs(R["auction 2026-06-02 10y btc surprise std"]) <= 0.6 and 0.4 <= abs(R["auction 2026-06-02 10y tail surprise std"]) <= 0.6),
             ("20 Jan 2026 20y auction near average: both surprises within one standard deviation",
              abs(R["auction 2026-01-20 20y btc surprise std"]) < 1 and abs(R["auction 2026-01-20 20y tail surprise std"]) < 1),
             ("Autonomy days: no 10y residual above 3.1 bp; largest z 1.64",
              max(abs(R["T4 %s 10y unexpl" % d]) for d in ("2026-06-29", "2026-07-01", "2026-07-17", "2026-07-21")) < 3.15
              and abs(max(abs(R["T4 %s 10y z" % d]) for d in ("2026-06-29", "2026-07-01", "2026-07-17", "2026-07-21")) - 1.64) < 0.005)]
    for name, ok in conds:
        lines.append("%s  %s" % ("OK " if ok else "BAD", name))
        bad += not ok
    info = ["INFO %-55s %.2f" % (k, R[k]) for k in sorted(R) if k.endswith("(info)")]
    return lines, bad, info


def write_csv(path, rows):
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    data_dir, out = sys.argv[1], sys.argv[2]
    os.makedirs(os.path.join(out, "figures"), exist_ok=True)
    R, T, ctx = analyse(data_dir)
    for name, rows in T.items():
        write_csv(os.path.join(out, name + ".csv"), rows)
    figures.make_all(ctx, os.path.join(out, "figures"))
    lines, bad, info = check(R, expected())
    with open(os.path.join(out, "check_report.txt"), "w", encoding="utf-8") as f:
        f.write("Comparison of computed numbers with the numbers printed in the paper\n")
        f.write("%d checks, %d mismatches\n\n" % (len(lines), bad))
        f.write("\n".join(lines) + "\n")
        f.write("\nFor information (not compared with the paper)\n" + "\n".join(info) + "\n")
    with open(os.path.join(out, "all_numbers.csv"), "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["key", "value"])
        for k in sorted(R):
            w.writerow([k, R[k]])
    print("%d checks, %d mismatches. Tables, figures and check_report.txt written to %s" % (len(lines), bad, out))
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
