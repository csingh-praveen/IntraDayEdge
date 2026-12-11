"""Backtest, metrics, 2× cost stress, bootstrap CI, breakdowns and ablations (spec §10, §11)."""
from __future__ import annotations

import math
from collections import defaultdict
from datetime import date

import numpy as np

from .config import Config
from .core import TradingCore
from .data import MockMarket, trading_days
from .universe import INDEX_SYMBOL, UNIVERSE

WARMUP = 22


def run_backtest(cfg: Config, market: MockMarket, symbols: list[str] | None = None, warmup: int = WARMUP) -> TradingCore:
    symbols = symbols or [i.symbol for i in UNIVERSE]
    core = TradingCore(cfg, symbols, mode="backtest", quote_fn=market.quote)
    for di, d in enumerate(market.days):
        core.trading_enabled = di >= warmup
        core.start_session(d)
        sess = {s: market.session(s, d) for s in symbols}
        idx = market.session(INDEX_SYMBOL, d)
        for k in range(len(idx.bars)):
            bars = {s: ss.bars[k] for s, ss in sess.items() if ss and k < len(ss.bars)}
            core.on_slot(bars, idx.bars[k])
    core.end_session()
    return core


def metrics(trades: list, starting_equity: float, n_boot: int = 10000, seed: int = 1) -> dict:
    rs = np.array([t["r_mult"] for t in trades], dtype=float)
    pnl = np.array([t["pnl"] for t in trades], dtype=float)
    n = len(rs)
    out = {"trades": n}
    if n == 0:
        return out | {"expectancy_r": 0, "win_rate": 0, "profit_factor": 0, "net_pnl": 0, "max_dd_pct": 0,
                      "ci_low": 0, "ci_high": 0, "avg_win_r": 0, "avg_loss_r": 0, "sharpe": 0, "avg_cost_to_r": 0}
    wins, losses = pnl[pnl > 0], pnl[pnl <= 0]
    eq = starting_equity + np.cumsum(pnl)
    peak = np.maximum.accumulate(np.concatenate([[starting_equity], eq]))[1:]
    dd = ((peak - eq) / peak).max() * 100
    rng = np.random.default_rng(seed)
    boots = rs[rng.integers(0, n, (n_boot, n))].mean(axis=1) if n > 1 else np.array([rs.mean()])
    by_day = defaultdict(float)
    for t in trades:
        by_day[t["exit_ts"][:10]] += t["pnl"]
    dr = np.array(list(by_day.values())) / starting_equity
    sharpe = float(dr.mean() / dr.std() * math.sqrt(250)) if len(dr) > 1 and dr.std() > 0 else 0.0
    return out | {
        "expectancy_r": float(rs.mean()),
        "win_rate": float((rs > 0).mean() * 100),
        "profit_factor": float(wins.sum() / -losses.sum()) if losses.sum() < 0 else float("inf"),
        "net_pnl": float(pnl.sum()),
        "max_dd_pct": float(dd),
        "ci_low": float(np.percentile(boots, 2.5)),
        "ci_high": float(np.percentile(boots, 97.5)),
        "avg_win_r": float(rs[rs > 0].mean()) if (rs > 0).any() else 0.0,
        "avg_loss_r": float(rs[rs <= 0].mean()) if (rs <= 0).any() else 0.0,
        "sharpe": sharpe,
        "avg_cost_to_r": float(np.mean([t["cost_to_r"] for t in trades])),
        "avg_mfe_r": float(np.mean([t["mfe"] for t in trades])),
        "avg_mae_r": float(np.mean([t["mae"] for t in trades])),
        "sessions": len(by_day),
    }


def breakdown(trades: list, key) -> dict:
    groups = defaultdict(list)
    for t in trades:
        groups[key(t)].append(t)
    return {g: {"trades": len(v), "expectancy_r": float(np.mean([x["r_mult"] for x in v])),
                "win_rate": float(np.mean([x["r_mult"] > 0 for x in v]) * 100),
                "net_pnl": float(sum(x["pnl"] for x in v))} for g, v in sorted(groups.items())}


def tod_bucket(t):
    h = t["entry_ts"][11:16]
    if h < "10:30":
        return "09:30-10:30"
    if h < "12:00":
        return "10:30-12:00"
    if h < "13:30":
        return "12:00-13:30"
    return "13:30-14:30"


def full_report(cfg: Config, market: MockMarket, stress: bool = True) -> dict:
    core = run_backtest(cfg, market)
    trades = [p.to_dict() for p in core.closed]
    eq0 = cfg.risk.starting_equity
    rep = {
        "config_version": cfg.version(),
        "days": [str(market.days[0]), str(market.days[-1])],
        "warmup_days": WARMUP,
        "metrics": metrics(trades, eq0),
        "by_strategy": breakdown(trades, lambda t: t["strategy"]),
        "by_direction": breakdown(trades, lambda t: "LONG" if t["direction"] > 0 else "SHORT"),
        "by_gap": breakdown(trades, lambda t: t["gap_class"]),
        "by_tod": breakdown(trades, tod_bucket),
        "by_exit": breakdown(trades, lambda t: t["exit_reason"]),
        "by_regime": breakdown(trades, lambda t: t["regime"]),
        "equity": [{"t": d["day"], "v": d["equity"]} for d in core.daily_stats],
        "trades": trades,
        "rejections": _rejections(core),
    }
    if stress:
        c2 = cfg.copy()
        c2.costs.cost_multiplier = 2.0
        core2 = run_backtest(c2, market)
        rep["stress_2x"] = metrics([p.to_dict() for p in core2.closed], eq0, n_boot=2000)
    m = rep["metrics"]
    rep["pass_criteria"] = pass_criteria(m, rep.get("stress_2x"))
    return rep


def _rejections(core: TradingCore) -> dict:
    out = defaultdict(int)
    for s in core.signals:
        if s["status"] in ("rejected", "filtered"):
            r = s["reason"].split("(")[0].split(":")[0].strip() or s["status"]
            out[r] += 1
    return dict(sorted(out.items(), key=lambda x: -x[1]))


def pass_criteria(m: dict, stress: dict | None) -> list[dict]:
    """§11.1 mandatory pass criteria (subset computable from a single backtest)."""
    if not m.get("trades"):
        return []
    rows = [
        ("OOS expectancy > +0.10R after costs", m["expectancy_r"] > 0.10, f"{m['expectancy_r']:+.3f}R"),
        ("Bootstrap 95% CI lower bound > 0", m["ci_low"] > 0, f"{m['ci_low']:+.3f}R"),
        ("Profit factor > 1.20", m["profit_factor"] > 1.2, f"{m['profit_factor']:.2f}"),
        ("Max drawdown ≤ 10%", m["max_dd_pct"] <= 10, f"{m['max_dd_pct']:.1f}%"),
        ("≥ 300 trades for statistical validity", m["trades"] >= 300, f"{m['trades']}"),
    ]
    if stress:
        rows.append(("2× cost stress expectancy ≥ 0", stress.get("expectancy_r", -1) >= 0, f"{stress.get('expectancy_r', 0):+.3f}R"))
    return [{"rule": a, "pass": bool(b), "value": c} for a, b, c in rows]


ABLATIONS = [
    ("BASE", "Frozen baseline", lambda c: None),
    ("ABL-01", "Prior-20-bar RVOL instead of time-of-day", lambda c: setattr(c.filters, "use_tod_rvol", False)),
    ("ABL-02", "Disable VWAP alignment", lambda c: setattr(c.filters, "use_vwap", False)),
    ("ABL-03", "Disable EMA 20/50 trend filter", lambda c: setattr(c.filters, "use_ema", False)),
    ("ABL-04", "Disable NIFTY 50 alignment", lambda c: setattr(c.filters, "use_index_align", False)),
    ("ABL-05", "Disable OR width band", lambda c: setattr(c.filters, "use_or_width", False)),
    ("ABL-06", "Allow extreme gap days", lambda c: setattr(c.filters, "block_extreme_gap", False)),
    ("ABL-07", "Disable 8-bar time stop", lambda c: setattr(c.exits, "time_stop_enabled", False)),
    ("ABL-08", "Gate by regime (block high-vol)", lambda c: setattr(c.filters, "regime_gating", True)),
    ("ABL-09", "No post-stop cooldown", lambda c: setattr(c.risk, "cooldown_bars", 0)),
    ("ABL-10", "50% partial @1.5R + 1.5×ATR trail", lambda c: setattr(c.exits, "mode", "PARTIAL_TRAIL")),
]


def run_ablations(cfg: Config, market: MockMarket, progress=None) -> list[dict]:
    rows = []
    for i, (aid, desc, fn) in enumerate(ABLATIONS):
        c = cfg.copy()
        fn(c)
        core = run_backtest(c, market)
        tr = [p.to_dict() for p in core.closed]
        m = metrics(tr, cfg.risk.starting_equity, n_boot=1000)
        c2 = c.copy()
        c2.costs.cost_multiplier = 2.0
        m2 = metrics([p.to_dict() for p in run_backtest(c2, market).closed], cfg.risk.starting_equity, n_boot=200)
        rows.append({"id": aid, "desc": desc, "trades": m["trades"], "expectancy_r": m.get("expectancy_r", 0),
                     "profit_factor": m.get("profit_factor", 0), "max_dd_pct": m.get("max_dd_pct", 0),
                     "sharpe": m.get("sharpe", 0), "stress_exp_r": m2.get("expectancy_r", 0)})
        if progress:
            progress(i + 1, len(ABLATIONS))
    base = rows[0]
    for r in rows[1:]:
        delta = r["expectancy_r"] - base["expectancy_r"]
        r["delta_r"] = delta
        # rule retained when removing it degrades OOS expectancy
        r["verdict"] = "keep rule" if delta < 0 else ("variant better: review" if delta > 0.02 else "no clear effect")
        if r["id"] in ("ABL-08", "ABL-10"):
            r["verdict"] = "adopt candidate" if delta > 0.02 and r["stress_exp_r"] > base["stress_exp_r"] else "keep baseline"
    return rows


def default_market(n_days: int = 140, seed: int = 7, end: date | None = None) -> MockMarket:
    end = end or date.today()
    return MockMarket(trading_days(end, n_days), seed=seed)


# ---------------------------------------------------------------------------------- walk-forward
WF_GRID = [{"target_r": t, "time_stop_bars": b} for t in (1.8, 2.0, 2.5) for b in (6, 8, 10)]


def _apply(cfg: Config, params: dict) -> Config:
    c = cfg.copy()
    c.exits.target_r = params["target_r"]
    c.exits.time_stop_bars = params["time_stop_bars"]
    return c


def deflated_sharpe(returns: np.ndarray, n_trials: int) -> dict:
    """Bailey & López de Prado deflated Sharpe ratio (per-trade returns in R)."""
    from math import erf, sqrt, log, e
    n = len(returns)
    if n < 10 or returns.std() == 0:
        return {"sr": 0.0, "dsr": 0.0, "sr0": 0.0}
    sr = returns.mean() / returns.std()
    g3 = float(((returns - returns.mean()) ** 3).mean() / returns.std() ** 3)
    g4 = float(((returns - returns.mean()) ** 4).mean() / returns.std() ** 4)
    emc = 0.5772156649
    N = max(n_trials, 2)
    from statistics import NormalDist
    nd = NormalDist()
    var_sr = 1.0 / n  # variance across trials approximated by sampling variance
    sr0 = sqrt(var_sr) * ((1 - emc) * nd.inv_cdf(1 - 1 / N) + emc * nd.inv_cdf(1 - 1 / (N * e)))
    z = (sr - sr0) * sqrt(n - 1) / sqrt(max(1e-12, 1 - g3 * sr + (g4 - 1) / 4 * sr ** 2))
    return {"sr": float(sr), "dsr": float(nd.cdf(z)), "sr0": float(sr0)}


def walk_forward(cfg: Config, market: MockMarket, is_days: int = 40, oos_days: int = 15, holdout_days: int = 30,
                 progress=None) -> dict:
    days = market.days[WARMUP:len(market.days) - holdout_days]
    variant_trades = []
    for i, params in enumerate(WF_GRID):
        core = run_backtest(_apply(cfg, params), market)
        variant_trades.append([p.to_dict() for p in core.closed if p.exit_ts[:10] <= str(days[-1])])
        if progress:
            progress(i + 1, len(WF_GRID) + 1)
    folds = []
    start = 0
    while start + is_days + oos_days <= len(days):
        is_rng = (str(days[start]), str(days[start + is_days - 1]))
        oos_rng = (str(days[start + is_days]), str(days[start + is_days + oos_days - 1]))
        perf_is, perf_oos = [], []
        for tr in variant_trades:
            a = [t["r_mult"] for t in tr if is_rng[0] <= t["exit_ts"][:10] <= is_rng[1]]
            b = [t["r_mult"] for t in tr if oos_rng[0] <= t["exit_ts"][:10] <= oos_rng[1]]
            perf_is.append(float(np.mean(a)) if a else -9)
            perf_oos.append(float(np.mean(b)) if b else 0.0)
        best = int(np.argmax(perf_is))
        oos_rank = sum(1 for x in perf_oos if x < perf_oos[best]) / max(1, len(perf_oos) - 1)
        chosen = [t for t in variant_trades[best] if oos_rng[0] <= t["exit_ts"][:10] <= oos_rng[1]]
        folds.append({"is": is_rng, "oos": oos_rng, "best": WF_GRID[best], "is_exp": perf_is[best],
                      "oos_exp": perf_oos[best], "oos_trades": len(chosen), "oos_rank": oos_rank,
                      "trades": chosen})
        start += oos_days
    oos_all = [t for f in folds for t in f["trades"]]
    m = metrics(oos_all, cfg.risk.starting_equity, n_boot=2000)
    pbo = float(np.mean([f["oos_rank"] < 0.5 for f in folds])) if folds else None
    dsr = deflated_sharpe(np.array([t["r_mult"] for t in oos_all]), len(WF_GRID))
    # sensitivity grid: full-period expectancy per variant
    heat = [{"target_r": p["target_r"], "time_stop_bars": p["time_stop_bars"],
             "exp": float(np.mean([t["r_mult"] for t in tr])) if tr else 0.0, "n": len(tr)}
            for p, tr in zip(WF_GRID, variant_trades)]
    prof_windows = float(np.mean([f["oos_exp"] > 0 for f in folds]) * 100) if folds else 0
    for f in folds:
        f.pop("trades")
    if progress:
        progress(len(WF_GRID) + 1, len(WF_GRID) + 1)
    return {"folds": folds, "oos_metrics": m, "pbo": pbo, "dsr": dsr, "trial_count": len(WF_GRID),
            "heatmap": heat, "profitable_windows_pct": prof_windows,
            "research_range": [str(days[0]), str(days[-1])], "holdout_locked_from": str(market.days[-holdout_days])}
