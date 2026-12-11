"""Strategy A1 ORB_BREAKOUT_CLOSE, A2 ORB_RETEST and B VWAP_PULLBACK (spec §5).

Each function looks at completed bars up to and including index k and returns a
Signal proposal or None, plus a list of filter results for the scanner rationale.
Entry is assumed at the next bar open; strategies never size or approve trades.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from .config import Config
from .indicators import SymbolState


@dataclass
class Signal:
    symbol: str
    strategy: str
    direction: int            # +1 long, -1 short
    bar_index: int
    ts: str
    entry: float              # reference (signal close); fill is next open
    stop: float
    target: float
    entry_type: str           # breakout | pullback
    rvol: float
    trend_align: float
    checks: dict = field(default_factory=dict)
    note: str = ""

    @property
    def r_per_share(self) -> float:
        return abs(self.entry - self.stop)


def _isnan(x):
    return x is None or (isinstance(x, float) and math.isnan(x))


def common_filters(cfg: Config, st: SymbolState, k: int, d: int, idx_above_vwap: bool | None, rvol_min: float,
                   use_or_width: bool) -> dict:
    f = cfg.filters
    b = st.bars[k]
    checks: dict[str, bool] = {}
    rv = st.rvols[k] if f.use_tod_rvol else st.rvol20[k]
    checks["rvol"] = (not _isnan(rv)) and rv > rvol_min
    if f.use_vwap:
        checks["vwap"] = (b.c > st.vwaps[k]) if d > 0 else (b.c < st.vwaps[k])
    if f.use_ema:
        checks["ema"] = (st.emaf[k] > st.emas[k]) if d > 0 else (st.emaf[k] < st.emas[k])
    if f.use_index_align and idx_above_vwap is not None:
        checks["index"] = idx_above_vwap if d > 0 else (not idx_above_vwap)
    if use_or_width:
        datr = st.daily_atr()
        if datr and st.or_high is not None:
            w = (st.or_high - st.or_low) / datr
            checks["or_width"] = f.use_or_width is False or (cfg.orb_breakout.or_width_min_atr <= w <= cfg.orb_breakout.or_width_max_atr)
    return checks


def trend_alignment(st: SymbolState, k: int, d: int) -> float:
    a = st.atrs[k] or 1e-9
    return d * ((st.bars[k].c - st.vwaps[k]) / a + (st.emaf[k] - st.emas[k]) / a)


def orb_breakout_close(cfg: Config, st: SymbolState, k: int, idx_above_vwap) -> Signal | None:
    c = cfg.orb_breakout
    if not c.enabled or k < 3 or st.or_high is None or not st.or_valid:
        return None
    b, prev = st.bars[k], st.bars[k - 1]
    d = 0
    if b.c > st.or_high and prev.c <= st.or_high and 1 not in st.breakout_seen:
        d = 1
    elif b.c < st.or_low and prev.c >= st.or_low and -1 not in st.breakout_seen:
        d = -1
    if d == 0:
        return None
    if d not in st.breakout_seen:
        st.breakout_seen[d] = k  # arms ORB_RETEST
    atr = st.atrs[k]
    stop = st.or_high - c.stop_buffer_atr * atr if d > 0 else st.or_low + c.stop_buffer_atr * atr
    if cfg.filters.use_or_width and st.daily_atr():
        w = (st.or_high - st.or_low) / st.daily_atr()
    else:
        w = float("nan")
    checks = common_filters(cfg, st, k, d, idx_above_vwap, c.rvol_min, False)
    if cfg.filters.use_or_width and not _isnan(w):
        checks["or_width"] = c.or_width_min_atr <= w <= c.or_width_max_atr
    if cfg.filters.block_extreme_gap:
        checks["gap"] = st.gap_class != "extreme"
    risk = abs(b.c - stop)
    target = b.c + d * cfg.exits.target_r * risk
    return Signal(st.symbol, "ORB_BREAKOUT_CLOSE", d, k, b.ts.isoformat(), b.c, stop, target, "breakout",
                  st.rvols[k], trend_alignment(st, k, d), checks,
                  f"close {'>' if d > 0 else '<'} OR {'high' if d > 0 else 'low'} {st.or_high if d > 0 else st.or_low:.2f}")


def orb_retest(cfg: Config, st: SymbolState, k: int, idx_above_vwap) -> Signal | None:
    c = cfg.orb_retest
    if not c.enabled or st.or_high is None or not st.or_valid:
        return None
    b = st.bars[k]
    atr = st.atrs[k]
    for d, bk in list(st.breakout_seen.items()):
        if bk >= k or d in st.retest_used:
            continue
        if k - bk > c.retest_expiry_bars:
            continue
        lvl = st.or_high if d > 0 else st.or_low
        tol = c.retest_tol_atr * atr
        touched = (b.l <= lvl + tol) if d > 0 else (b.h >= lvl - tol)
        closes_back = (b.c > lvl and b.c > b.o) if d > 0 else (b.c < lvl and b.c < b.o)
        if not (touched and closes_back):
            continue
        st.retest_used.add(d)
        swing = min(b.l, lvl) if d > 0 else max(b.h, lvl)
        stop = swing - c.stop_buffer_atr * atr if d > 0 else swing + c.stop_buffer_atr * atr
        rv_breakout = st.rvols[bk]
        checks = common_filters(cfg, st, k, d, idx_above_vwap, -1.0, False)
        checks["rvol"] = (not _isnan(rv_breakout)) and rv_breakout > c.rvol_min
        if cfg.filters.use_or_width and st.daily_atr():
            w = (st.or_high - st.or_low) / st.daily_atr()
            checks["or_width"] = c.or_width_min_atr <= w <= c.or_width_max_atr
        if cfg.filters.block_extreme_gap:
            checks["gap"] = st.gap_class != "extreme"
        risk = abs(b.c - stop)
        return Signal(st.symbol, "ORB_RETEST", d, k, b.ts.isoformat(), b.c, stop, b.c + d * cfg.exits.target_r * risk,
                      "breakout", rv_breakout, trend_alignment(st, k, d), checks,
                      f"retest of {lvl:.2f} {k - bk} bars after breakout")
    return None


def vwap_pullback(cfg: Config, st: SymbolState, k: int, idx_above_vwap) -> Signal | None:
    c = cfg.vwap
    if not c.enabled or k < 6:
        return None
    bars = st.bars
    b = bars[k]
    atr = st.atrs[k]
    d = 1 if st.emaf[k] > st.emas[k] and b.c > st.vwaps[k] else (-1 if st.emaf[k] < st.emas[k] and b.c < st.vwaps[k] else 0)
    if d == 0:
        return None
    # confirmation trigger: close in trend direction clearing prior bar's extreme
    if d > 0 and not (b.c > b.o and b.c > bars[k - 1].h):
        return None
    if d < 0 and not (b.c < b.o and b.c < bars[k - 1].l):
        return None
    for pb in range(c.pullback_min_bars, c.pullback_max_bars + 1):
        H = k - pb - 1
        if H < 2:
            break
        pbars = bars[H + 1:k]
        if d > 0:
            if any(x.h > bars[H].h for x in pbars):
                continue
            lo = max(0, H - 12)
            origin = lo + int(np.argmin([x.l for x in bars[lo:H + 1]]))
            if bars[H].h < max(x.h for x in bars[origin:H + 1]):
                continue
            impulse = bars[H].h - bars[origin].l
            pb_ext = min(x.l for x in pbars)
            if pb_ext <= bars[origin].l:
                continue
            zone_top = max(st.emaf[k - 1], st.vwaps[k - 1]) + 0.10 * atr
            in_zone = pb_ext <= zone_top
        else:
            if any(x.l < bars[H].l for x in pbars):
                continue
            lo = max(0, H - 12)
            origin = lo + int(np.argmax([x.h for x in bars[lo:H + 1]]))
            if bars[H].l > min(x.l for x in bars[origin:H + 1]):
                continue
            impulse = bars[origin].h - bars[H].l
            pb_ext = max(x.h for x in pbars)
            if pb_ext >= bars[origin].h:
                continue
            zone_bot = min(st.emaf[k - 1], st.vwaps[k - 1]) - 0.10 * atr
            in_zone = pb_ext >= zone_bot
        if origin >= H:
            continue
        imp_vol = np.mean([x.v for x in bars[origin + 1:H + 1]])
        pb_vol = np.mean([x.v for x in pbars])
        checks = {
            "impulse": impulse >= c.impulse_atr * atr,
            "zone": bool(in_zone),
            "vol_contraction": pb_vol <= c.vol_contraction * imp_vol,
        }
        if not checks["impulse"]:
            continue
        f = common_filters(cfg, st, k, d, idx_above_vwap, c.rvol_min, False)
        f.pop("rvol", None) if c.rvol_min <= 0 else None
        checks.update(f)
        stop = pb_ext - c.stop_buffer_atr * atr if d > 0 else pb_ext + c.stop_buffer_atr * atr
        risk = abs(b.c - stop)
        return Signal(st.symbol, "VWAP_PULLBACK", d, k, b.ts.isoformat(), b.c, stop, b.c + d * cfg.exits.target_r * risk,
                      "pullback", st.rvols[k], trend_alignment(st, k, d), checks,
                      f"impulse {impulse / atr:.1f}×ATR, {pb}-bar pullback, vol ratio {pb_vol / max(imp_vol, 1):.2f}")
    return None


STRATEGY_FUNCS = [orb_breakout_close, orb_retest, vwap_pullback]
