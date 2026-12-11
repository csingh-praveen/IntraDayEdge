"""Market data: bar schema, validation and a deterministic mock feed.

The mock feed generates realistic-looking 5-minute NSE sessions (09:15-15:30 IST,
75 bars) with a U-shaped intraday volume curve, NIFTY beta, opening gaps and trend /
range / high-volatility day types, so the whole platform runs without Kite keys.
It is synthetic data: results on it say nothing about a real edge.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import numpy as np

from .universe import INDEX_SYMBOL, UNIVERSE, Instrument

IST = ZoneInfo("Asia/Kolkata")
BARS_PER_SESSION = 75  # 09:15 .. 15:25 bar starts; continuous session ends 15:30


@dataclass
class Bar:
    ts: datetime          # bar start, tz-aware IST
    o: float
    h: float
    l: float
    c: float
    v: float
    source: str = "mock"
    quality: str = "OK"


@dataclass
class Session:
    day: date
    symbol: str
    bars: list[Bar] = field(default_factory=list)


def slot_times(d: date) -> list[datetime]:
    start = datetime.combine(d, time(9, 15), IST)
    return [start + timedelta(minutes=5 * i) for i in range(BARS_PER_SESSION)]


def validate_bar(b: Bar, prev: Bar | None) -> list[str]:
    """DATA-03/04: OHLC bounds, non-negative volume, monotonic timestamps, session bounds."""
    errs = []
    if not (b.l <= min(b.o, b.c) and b.h >= max(b.o, b.c) and b.l > 0):
        errs.append("ohlc_bounds")
    if b.v < 0:
        errs.append("neg_volume")
    if prev is not None and b.ts <= prev.ts:
        errs.append("non_monotonic")
    t = b.ts.astimezone(IST).time()
    if t < time(9, 15) or t >= time(15, 30):
        errs.append("outside_session")   # excludes 15:30-15:40 CAS prints
    return errs


def trading_days(end: date, n: int) -> list[date]:
    out, d = [], end
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d)
        d -= timedelta(days=1)
    return list(reversed(out))


_U = np.array([2.6, 1.7, 1.4] + [1.0] * 30 + [0.75] * 24 + [0.9] * 12 + [1.3, 1.5, 1.7, 1.9, 2.2, 2.6])[:BARS_PER_SESSION]
_U = _U / _U.mean()
_VC = np.sqrt(_U) * np.array([1.9, 1.6, 1.4] + [1.0] * (BARS_PER_SESSION - 3))
_VC = _VC / np.sqrt((_VC ** 2).mean())   # intraday volatility curve (high at the open)


class MockMarket:
    """Deterministic synthetic market for a list of trading days."""

    def __init__(self, days: list[date], seed: int = 7, universe: list[Instrument] | None = None):
        self.days = days
        self.universe = universe or UNIVERSE
        self.rng = np.random.default_rng(seed)
        self.sessions: dict[str, list[Session]] = {}
        self.day_type: dict[date, str] = {}
        self._generate()

    # -- generation -----------------------------------------------------------------
    def _path(self, open_px, drift_bar, sigma_bar, vol_base, rng, shock=None):
        n = BARS_PER_SESSION
        rets = rng.normal(drift_bar, sigma_bar, n)
        if shock is not None:
            rets += shock
        closes = open_px * np.exp(np.cumsum(rets))
        opens = np.concatenate([[open_px], closes[:-1]])
        wick = np.abs(rng.normal(0, sigma_bar * 0.6, (2, n))) * opens
        highs = np.maximum(opens, closes) + wick[0]
        lows = np.minimum(opens, closes) - wick[1]
        vol = vol_base * _U * rng.lognormal(0, 0.35, n)
        return opens, highs, lows, closes, vol

    def _generate(self):
        rng = self.rng
        n = BARS_PER_SESSION
        idx_px = 24500.0
        last = {i.symbol: i.price for i in self.universe}
        idx_sessions: list[Session] = []
        per_sym = {i.symbol: [] for i in self.universe}
        for d in self.days:
            dt = rng.choice(["trend_up", "trend_down", "range", "high_vol"], p=[0.28, 0.22, 0.38, 0.12])
            self.day_type[d] = str(dt)
            sig_d = 0.009 if dt == "high_vol" else 0.0065
            drift_d = {"trend_up": 0.006, "trend_down": -0.006}.get(dt, 0.0)
            gap = rng.normal(0, 0.004) + (rng.choice([0, 1], p=[0.93, 0.07]) * rng.normal(0, 0.015))
            sig_bar = sig_d / math.sqrt(n)
            drift_bar = drift_d / n
            rets_idx = drift_bar + rng.normal(0, sig_bar, n) * _VC
            o = idx_px * (1 + gap)
            closes = o * np.exp(np.cumsum(rets_idx))
            opens = np.concatenate([[o], closes[:-1]])
            w = np.abs(rng.normal(0, sig_bar * 0.5, (2, n))) * opens
            s = Session(d, INDEX_SYMBOL)
            for k, ts in enumerate(slot_times(d)):
                s.bars.append(Bar(ts, opens[k], max(opens[k], closes[k]) + w[0, k],
                                  min(opens[k], closes[k]) - w[1, k], closes[k], 0.0))
            idx_sessions.append(s)
            idx_px = closes[-1]

            for ins in self.universe:
                sig_s = ins.daily_vol / 100 / math.sqrt(n)
                idio = np.sqrt(max(sig_s**2 - (ins.beta * sig_bar) ** 2, (0.4 * sig_s) ** 2))
                # occasional stock-specific momentum day (news / sector rotation)
                mom = rng.choice([0, 1, -1], p=[0.82, 0.10, 0.08])
                mom_drift = mom * ins.daily_vol / 100 * rng.uniform(1.0, 2.2) / (n - 3)
                shock = np.zeros(n)
                if mom:
                    shock[3:] += mom_drift
                    # pullback pockets inside the move: small counter-moves
                    for p in rng.integers(8, 50, 2):
                        shock[p:p + 4] -= mom_drift * 1.8
                sgap = gap * ins.beta + rng.normal(0, ins.daily_vol / 100 * 0.25)
                op = last[ins.symbol] * (1 + sgap)
                rets = ins.beta * (rets_idx - drift_bar) + ins.beta * drift_bar + rng.normal(0, idio, n) * _VC + shock
                closes = op * np.exp(np.cumsum(rets))
                opens = np.concatenate([[op], closes[:-1]])
                wick = np.abs(rng.normal(0, sig_s * 0.55, (2, n))) * opens
                vol_mult = 1.0 + (1.2 if mom else 0.0) * np.linspace(1.4, 0.4, n)
                vols = ins.adv_shares / n * _U * vol_mult * rng.lognormal(0, 0.35, n)
                if mom:
                    for p in range(3, n):
                        if shock[p] * mom < 0:
                            vols[p] *= 0.55   # contracting volume on pullbacks
                ss = Session(d, ins.symbol)
                tick = 0.05
                for k, ts in enumerate(slot_times(d)):
                    oo, cc = round(opens[k] / tick) * tick, round(closes[k] / tick) * tick
                    hh = round((max(opens[k], closes[k]) + wick[0, k]) / tick) * tick
                    ll = round((min(opens[k], closes[k]) - wick[1, k]) / tick) * tick
                    ss.bars.append(Bar(ts, oo, max(hh, oo, cc), min(ll, oo, cc), cc, float(int(vols[k]))))
                per_sym[ins.symbol].append(ss)
                last[ins.symbol] = closes[-1]
        self.sessions = per_sym
        self.sessions[INDEX_SYMBOL] = idx_sessions

    # -- access ---------------------------------------------------------------------
    def session(self, symbol: str, d: date) -> Session | None:
        for s in self.sessions.get(symbol, []):
            if s.day == d:
                return s
        return None

    def quote(self, symbol: str, price: float) -> dict:
        """Mock top-of-book (DATA-11)."""
        from .universe import BY_SYMBOL
        bps = BY_SYMBOL[symbol].spread_bps if symbol in BY_SYMBOL else 1.0
        half = price * bps / 2 / 1e4
        return {"bid": round(price - half, 2), "ask": round(price + half, 2), "ltp": round(price, 2),
                "bid_qty": 1500, "ask_qty": 1400, "spread_pct": bps / 100}
