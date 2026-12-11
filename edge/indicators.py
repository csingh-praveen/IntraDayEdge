"""Per-symbol indicator state, computed from completed bars only (no look-ahead).

VWAP resets each session at 09:15 and never sees closing-auction prints.
EMA 20/50 and 5-min ATR carry across normal sessions, restart after a corporate action.
Time-of-day RVOL = bar volume / mean volume of the same slot over prior 20 sessions.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field

import numpy as np

from .data import BARS_PER_SESSION, Bar


@dataclass
class SymbolState:
    symbol: str
    # carried across sessions
    ema_fast: float | None = None
    ema_slow: float | None = None
    ema_n: int = 0
    atr5: float | None = None
    prev_close5: float | None = None
    slot_hist: list[deque] = field(default_factory=lambda: [deque(maxlen=20) for _ in range(BARS_PER_SESSION)])
    daily: deque = field(default_factory=lambda: deque(maxlen=15))  # (o,h,l,c,vol)
    recent_vols: deque = field(default_factory=lambda: deque(maxlen=20))
    # per session
    bars: list[Bar] = field(default_factory=list)
    vwaps: list[float] = field(default_factory=list)
    emaf: list[float] = field(default_factory=list)
    emas: list[float] = field(default_factory=list)
    atrs: list[float] = field(default_factory=list)
    rvols: list[float] = field(default_factory=list)
    rvol20: list[float] = field(default_factory=list)
    cum_pv: float = 0.0
    cum_v: float = 0.0
    or_high: float | None = None
    or_low: float | None = None
    or_valid: bool = True
    gap_pct: float = 0.0
    gap_class: str = "normal"
    prev_day_close: float | None = None
    # setups
    breakout_seen: dict = field(default_factory=dict)   # dir -> bar index of close-confirmed breakout
    retest_used: set = field(default_factory=set)

    # ---------------------------------------------------------------------------
    def daily_atr(self) -> float | None:
        d = list(self.daily)
        if len(d) < 2:
            return None
        trs = []
        for i in range(1, len(d)):
            _, h, l, _, _ = d[i]
            pc = d[i - 1][3]
            trs.append(max(h - l, abs(h - pc), abs(l - pc)))
        trs = trs[-14:]
        return float(np.mean(trs))

    def warm(self, min_sessions: int = 20) -> bool:
        return len(self.daily) >= min(min_sessions, 15) and len(self.slot_hist[10]) >= min_sessions \
            and self.ema_n >= 50

    def corporate_action_reset(self):
        self.ema_fast = self.ema_slow = self.atr5 = None
        self.ema_n = 0

    def start_session(self, gap_extreme_atr: float, gap_normal_pct: float):
        if self.bars:
            self.end_session()
        self.bars, self.vwaps, self.emaf, self.emas, self.atrs = [], [], [], [], []
        self.rvols, self.rvol20 = [], []
        self.cum_pv = self.cum_v = 0.0
        self.or_high = self.or_low = None
        self.or_valid = True
        self.breakout_seen, self.retest_used = {}, set()
        self._gap_params = (gap_extreme_atr, gap_normal_pct)

    def end_session(self):
        if not self.bars:
            return
        o = self.bars[0].o
        h = max(b.h for b in self.bars)
        l = min(b.l for b in self.bars)
        c = self.bars[-1].c
        v = sum(b.v for b in self.bars)
        for i, b in enumerate(self.bars):
            self.slot_hist[i].append(b.v)
        self.daily.append((o, h, l, c, v))
        self.prev_day_close = c
        self.bars = []

    def update(self, bar: Bar, ema_fast_n: int = 20, ema_slow_n: int = 50):
        k = len(self.bars)
        if k == 0:
            pc = self.daily[-1][3] if self.daily else None
            if pc:
                self.gap_pct = (bar.o - pc) / pc * 100
                datr = self.daily_atr()
                ext, normal = getattr(self, "_gap_params", (2.0, 1.0))
                if datr and abs(bar.o - pc) > ext * datr:
                    self.gap_class = "extreme"
                elif abs(self.gap_pct) >= normal:
                    self.gap_class = "gap"
                else:
                    self.gap_class = "normal"
        self.bars.append(bar)
        tp = (bar.h + bar.l + bar.c) / 3
        self.cum_pv += tp * bar.v
        self.cum_v += bar.v
        self.vwaps.append(self.cum_pv / self.cum_v if self.cum_v > 0 else tp)
        af, as_ = 2 / (ema_fast_n + 1), 2 / (ema_slow_n + 1)
        self.ema_fast = bar.c if self.ema_fast is None else self.ema_fast + af * (bar.c - self.ema_fast)
        self.ema_slow = bar.c if self.ema_slow is None else self.ema_slow + as_ * (bar.c - self.ema_slow)
        self.ema_n += 1
        self.emaf.append(self.ema_fast)
        self.emas.append(self.ema_slow)
        tr = bar.h - bar.l if self.prev_close5 is None else max(bar.h - bar.l, abs(bar.h - self.prev_close5), abs(bar.l - self.prev_close5))
        self.atr5 = tr if self.atr5 is None else (self.atr5 * 13 + tr) / 14
        self.prev_close5 = bar.c
        self.atrs.append(self.atr5)
        hist = self.slot_hist[k] if k < len(self.slot_hist) else []
        self.rvols.append(bar.v / np.mean(hist) if len(hist) and np.mean(hist) > 0 else float("nan"))
        self.rvol20.append(bar.v / np.mean(self.recent_vols) if len(self.recent_vols) and np.mean(self.recent_vols) > 0 else float("nan"))
        self.recent_vols.append(bar.v)
        if k == 2:  # 09:25 bar completed -> OR frozen at 09:30
            first3 = self.bars[:3]
            if any(b.quality != "OK" for b in first3) or len(first3) < 3:
                self.or_valid = False
            self.or_high = max(b.h for b in first3)
            self.or_low = min(b.l for b in first3)

    def slot_median_volume(self, k: int) -> float:
        hist = self.slot_hist[k] if k < len(self.slot_hist) else []
        return float(np.median(hist)) if len(hist) else 0.0
