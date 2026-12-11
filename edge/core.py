"""TradingCore: one deterministic implementation of signal -> risk -> simulated execution
-> exits, shared by the backtester and the paper engine (spec §2.1: same rules in both).

Drive it one 5-minute slot at a time with `on_slot(bars_by_symbol)` after `start_session`.
It never talks to a broker. All fills are simulated.
"""
from __future__ import annotations

import math
import re
from collections import Counter, defaultdict, deque
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, time, timedelta

import numpy as np

from . import costs as C
from .config import Config, hm
from .data import BARS_PER_SESSION, IST, Bar
from .indicators import SymbolState
from .strategies import STRATEGY_FUNCS, Signal
from .universe import BY_SYMBOL, INDEX_SYMBOL


@dataclass
class Position:
    id: int
    symbol: str
    strategy: str
    direction: int
    qty: int
    entry: float
    stop: float
    init_stop: float
    target: float
    entry_ts: str
    entry_bar: int
    r_ps: float              # R per share at fill
    cost_est: float
    cost_to_r: float
    score: float
    sector: str
    gap_class: str
    regime: str
    entry_mode: str = "NEXT_OPEN"
    status: str = "PENDING"  # PENDING -> OPEN -> CLOSED
    signal_ts: str = ""
    entry_slip: float = 0.0
    mfe: float = 0.0
    mae: float = 0.0
    bars_held: int = 0
    breakeven: bool = False
    partial_qty: int = 0
    partial_pnl: float = 0.0
    trail: float | None = None
    pending_exit: str | None = None
    exit: float | None = None
    exit_ts: str | None = None
    exit_reason: str | None = None
    pnl: float = 0.0
    charges: float = 0.0
    r_mult: float = 0.0
    last: float = 0.0
    quote: dict = field(default_factory=dict)
    note: str = ""

    @property
    def open_qty(self):
        return self.qty - self.partial_qty

    def unrealized(self, px: float) -> float:
        return self.direction * (px - self.entry) * self.open_qty + self.partial_pnl

    def to_dict(self):
        d = asdict(self)
        d["open_qty"] = self.open_qty
        d["risk_rs"] = self.r_ps * self.qty
        return d


@dataclass
class Account:
    equity: float
    session_start: float
    week_start: float
    month_start: float
    peak: float
    loss_streak: int = 0
    month_locked: bool = False
    week_locked: bool = False
    week_key: tuple = ()
    month_key: tuple = ()


class TradingCore:
    def __init__(self, cfg: Config, symbols: list[str], mode: str = "backtest", quote_fn=None):
        self.cfg = cfg
        self.mode = mode
        self.symbols = symbols
        self.state = {s: SymbolState(s) for s in symbols}
        self.idx = SymbolState(INDEX_SYMBOL)
        r = cfg.risk
        self.acct = Account(r.starting_equity, r.starting_equity, r.starting_equity, r.starting_equity, r.starting_equity)
        self.positions: list[Position] = []
        self.closed: list[Position] = []
        self.signals: deque = deque(maxlen=400)
        self.signal_outbox: list = []   # drained by the engine into the signals table
        self.events: deque = deque(maxlen=400)
        self.outbox: list[dict] = []   # drained by the paper engine
        self.risk_events: list[dict] = []
        self.equity_curve: list[tuple[str, float]] = []
        self.daily_stats: list[dict] = []
        self.candidates: list[dict] = []
        self.kill = {"tripped": False, "reason": "", "ts": None, "flatten": False}
        self.entry_block: dict[str, str] = {}   # reason -> detail (non-kill blocks: reconciliation, loss streak...)
        self.cooldown_until: dict[str, int] = {}  # symbol -> global bar counter
        self.trades_today = 0
        self.day: date | None = None
        self.k = -1
        self.gbar = 0
        self.next_id = 1
        self.regime = "unknown"
        self.event_day = False
        self.session_peak_pnl = 0.0
        self.quote_fn = quote_fn or (lambda sym, px: {"bid": px, "ask": px, "ltp": px, "spread_pct": BY_SYMBOL[sym].spread_bps / 100 if sym in BY_SYMBOL else 0.02})
        self.last_px: dict[str, float] = {}
        self.suppressed = defaultdict(int)
        self.trading_enabled = True
        self.min_warm_sessions = 20
        self.diag: Counter = Counter()   # why-no-trades counters for the current session
        self.strategy_disabled: dict[str, str] = {}
        self.events_calendar: dict = {}   # date iso -> {"market": [..], "symbols": {sym: type}}

    # ------------------------------------------------------------------ helpers
    def log(self, level: str, msg: str, **kw):
        ts = self._now_iso()
        e = {"ts": ts, "level": level, "msg": msg, **kw}
        self.events.append(e)
        self.outbox.append(e)

    def _now_iso(self):
        if self.day is None:
            return ""
        st = self.state[self.symbols[0]]
        if st.bars:
            return (st.bars[-1].ts + timedelta(minutes=5)).isoformat()
        return datetime.combine(self.day, time(9, 15), IST).isoformat()

    def open_positions(self):
        return [p for p in self.positions if p.status == "OPEN"]

    def pending(self):
        return [p for p in self.positions if p.status == "PENDING"]

    def active(self):
        return [p for p in self.positions if p.status in ("OPEN", "PENDING")]

    def day_pnl(self) -> float:
        realized = sum(p.pnl for p in self.closed if p.exit_ts and p.exit_ts[:10] == str(self.day))
        unreal = sum(p.unrealized(self.last_px.get(p.symbol, p.entry)) for p in self.open_positions())
        return realized + unreal

    def equity_now(self) -> float:
        unreal = sum(p.unrealized(self.last_px.get(p.symbol, p.entry)) for p in self.open_positions())
        return self.acct.equity + unreal

    def risk_fraction(self) -> float:
        r = self.cfg.risk.risk_per_trade_pct / 100
        dd = (self.acct.peak - self.acct.equity) / self.acct.peak * 100
        if dd >= self.cfg.risk.dd_derisk_pct:
            r *= 0.5
        if self.event_day:
            r *= self.cfg.risk.event_day_risk_mult
        return r

    def trip_kill(self, reason: str, flatten: bool = False):
        if not self.kill["tripped"]:
            self.kill = {"tripped": True, "reason": reason, "ts": self._now_iso(), "flatten": flatten}
            self.log("critical", f"KILL SWITCH: {reason}", kind="kill")
            for p in self.pending():
                p.status = "CANCELLED"
                p.exit_reason = "cancelled: kill switch"
            self.positions = [p for p in self.positions if p.status in ("OPEN", "PENDING")]
        if flatten:
            self.flatten_all("kill switch flatten")

    def reset_kill(self, typed: str) -> bool:
        if typed.strip().upper() != "RESET":
            return False
        self.log("warning", f"Kill switch manually reset (was: {self.kill['reason']})", kind="kill_reset")
        self.kill = {"tripped": False, "reason": "", "ts": None, "flatten": False}
        return True

    # ------------------------------------------------------------------ session
    def start_session(self, d: date):
        if self.day is not None:
            self.end_session()
        self.day = d
        self.k = -1
        self.diag = Counter()
        self.trades_today = 0
        self.session_peak_pnl = 0.0
        self.entry_block.pop("loss_streak", None)
        self.entry_block.pop("giveback", None)
        a = self.acct
        a.session_start = a.equity
        wk, mk = tuple(d.isocalendar()[:2]), (d.year, d.month)
        if wk != a.week_key:
            a.week_key, a.week_start, a.week_locked = wk, a.equity, False
        if mk != a.month_key:
            a.month_key, a.month_start = mk, a.equity
        if a.week_locked:
            self.entry_block["weekly_loss"] = "weekly loss limit hit; locked for rest of week"
        else:
            self.entry_block.pop("weekly_loss", None)
        if a.month_locked:
            self.entry_block["monthly_loss"] = "monthly loss limit hit; locked until written review"
        if a.loss_streak >= self.cfg.risk.loss_streak_sessions:
            self.entry_block["loss_streak"] = f"{a.loss_streak} consecutive losing sessions"
            a.loss_streak = 0  # pause applies to this session
        ev = self.events_calendar.get(d.isoformat(), {})
        self.event_day = bool(ev.get("market"))
        f = self.cfg.filters
        for st in self.state.values():
            st.start_session(f.gap_extreme_atr, f.gap_normal_pct)
        self.idx.start_session(f.gap_extreme_atr, f.gap_normal_pct)
        self.regime = "unknown"

    def end_session(self):
        if self.day is None:
            return
        self.flatten_all("session end safety")
        dp = sum(p.pnl for p in self.closed if p.exit_ts and p.exit_ts[:10] == str(self.day))
        n = sum(1 for p in self.closed if p.exit_ts and p.exit_ts[:10] == str(self.day))
        if n:
            self.acct.loss_streak = self.acct.loss_streak + 1 if dp < 0 else 0
        self.daily_stats.append({"day": str(self.day), "pnl": dp, "trades": n, "equity": self.acct.equity,
                                 "regime": self.regime, "diag": dict(self.diag.most_common(12))})
        for st in self.state.values():
            st.end_session()
        self.idx.end_session()
        self.day = None

    # ------------------------------------------------------------------ main loop
    def on_slot(self, bars: dict[str, Bar], index_bar: Bar | None = None) -> None:
        """Process one completed 5-minute slot across the universe."""
        self.k += 1
        self.gbar += 1
        k = self.k
        cfg = self.cfg
        if index_bar is not None:
            self.idx.update(index_bar)
        slot_start = next(iter(bars.values())).ts.astimezone(IST).time() if bars else None
        flat_time = hm(cfg.session.flat_by)

        # 1. fills at this bar's open: flat-by-close, pending exits, pending entries
        for p in list(self.active()):
            b = bars.get(p.symbol)
            if b is None:
                continue
            if p.status == "OPEN" and slot_start and slot_start >= flat_time:
                self._exit(p, b.o, b.ts, "flat-by-close 15:15", market=True, window=True)
            elif p.status == "OPEN" and p.pending_exit:
                self._exit(p, b.o, b.ts, p.pending_exit, market=True)
            elif p.status == "PENDING":
                if slot_start and slot_start >= hm(cfg.session.entry_cutoff):
                    p.status, p.exit_reason = "CANCELLED", "cancelled: past entry cutoff"
                    continue
                self._fill_entry(p, b)

        # 2. intrabar exits for open positions
        for p in list(self.open_positions()):
            b = bars.get(p.symbol)
            if b is not None:
                self._manage_bar(p, b, k)

        # 3. indicators on the completed bar
        for s, b in bars.items():
            if s in self.state:
                self.state[s].update(b, cfg.filters.ema_fast, cfg.filters.ema_slow)
                self.last_px[s] = b.c
        self.positions = [p for p in self.positions if p.status in ("OPEN", "PENDING")]

        # 4. regime (logged; gating only if ABL-08 enabled)
        if k == 2 or (k > 2 and k % 6 == 0):
            self._update_regime()

        # 5. mark to market & loss limits
        self._risk_monitor()

        # 6. time stops -> exit at next bar open
        ex = cfg.exits
        if ex.time_stop_enabled:
            for p in self.open_positions():
                if p.bars_held >= ex.time_stop_bars and p.mfe < ex.time_stop_min_r and not p.pending_exit:
                    p.pending_exit = "time stop"

        # 7. signals -> score -> risk -> pending entries
        if self.trading_enabled:
            self.diag["_slots_scanned"] += 1
            self._scan(bars, k)
        else:
            self.diag["_slots_not_trading"] += 1

        eq = self.equity_now()
        if bars and self.trading_enabled:
            self.equity_curve.append(((next(iter(bars.values())).ts + timedelta(minutes=5)).isoformat(), eq))
        self.acct.peak = max(self.acct.peak, self.acct.equity)

    # ------------------------------------------------------------------ pieces
    def _update_regime(self):
        ist = self.idx
        if len(ist.bars) < 3:
            return
        rng = max(b.h for b in ist.bars) - min(b.l for b in ist.bars)
        datr = ist.daily_atr() or rng
        moved = abs(ist.bars[-1].c - ist.bars[0].o)
        if rng > 0.9 * datr and len(ist.bars) <= 12:
            self.regime = "high_vol"
        elif moved > 0.5 * rng and len(ist.bars) >= 6:
            self.regime = "trend"
        else:
            self.regime = "range"

    def _risk_monitor(self):
        r = self.cfg.risk
        a = self.acct
        dp = self.day_pnl()
        self.session_peak_pnl = max(self.session_peak_pnl, dp)
        if dp <= -r.daily_loss_pct / 100 * a.session_start:
            self.trip_kill(f"Daily loss limit {r.daily_loss_pct}% hit (₹{dp:,.0f})")
        eq = self.equity_now()
        if eq - a.week_start <= -r.weekly_loss_pct / 100 * a.week_start and not a.week_locked:
            a.week_locked = True
            self.trip_kill(f"Weekly loss limit {r.weekly_loss_pct}% hit")
        if eq - a.month_start <= -r.monthly_loss_pct / 100 * a.month_start and not a.month_locked:
            a.month_locked = True
            self.entry_block["monthly_loss"] = "monthly loss limit hit; locked until written review"
            self.log("critical", "Monthly loss limit hit: trading locked until written review", kind="risk")
        if r.giveback_enabled and self.session_peak_pnl > 0 and dp < self.session_peak_pnl * (1 - r.giveback_pct / 100):
            if "giveback" not in self.entry_block:
                self.entry_block["giveback"] = f"gave back {r.giveback_pct}% of intraday peak profit"
                self.log("warning", self.entry_block["giveback"], kind="risk")

    def _participation(self, st: SymbolState, k: int, qty: int) -> float:
        med = st.slot_median_volume(min(k + 1, BARS_PER_SESSION - 1))
        return qty / med if med > 0 else 1.0

    def _scan(self, bars, k):
        cfg = self.cfg
        idx_above = None
        if self.idx.bars:
            idx_above = self.idx.bars[-1].c > self.idx.vwaps[-1]
        sigs: list[Signal] = []
        for s in self.symbols:
            st = self.state[s]
            if s not in bars or len(st.bars) != k + 1:
                self.diag["skip: no bar for this slot"] += 1
                continue
            if not st.warm(self.min_warm_sessions):
                self.diag["skip: indicators not warmed up (needs 20 sessions of history)"] += 1
                continue
            for fn in STRATEGY_FUNCS:
                sig = fn(cfg, st, k, idx_above)
                if sig is not None:
                    sigs.append(sig)
        cands = []
        for sig in sigs:
            plan = self._plan(sig)
            cands.append(plan)
        # z-scores for ranking (expected net-R formula, §8)
        if cands:
            rv = np.array([c["rvol"] if not math.isnan(c["rvol"]) else 0 for c in cands])
            ta = np.array([c["trend"] for c in cands])
            zr = (rv - rv.mean()) / (rv.std() or 1)
            zt = (ta - ta.mean()) / (ta.std() or 1)
            w = cfg.score
            for c, a, b in zip(cands, zr, zt):
                c["z_rvol"], c["z_trend"] = float(a), float(b)
                c["score"] = float(w.w_rvol * a + w.w_trend * b + w.w_net_r * c["exp_net_r"]
                                   - w.w_cost * c["cost_to_r"] - w.w_spread * c["spread_pen"])
        cands.sort(key=lambda c: -c["score"])
        self.candidates = (cands + [c for c in self.candidates if c["bar"] >= k - 6 and c not in cands])[:60]
        self.diag["_setups_seen"] += len(cands)
        for c in cands:
            if c["status"] != "qualified":
                for f in c["failed"]:
                    self.diag[f"filter: {c['strategy']} · {f}"] += 1
                self._record_signal(c)
                continue
            ok, reason = self._risk_check(c)
            if ok:
                c["status"] = "accepted"
                self.diag["_accepted"] += 1
                self._create_pending(c)
            else:
                c["status"] = "rejected"
                c["reason"] = reason
                self.diag["risk: " + re.sub(r"\s*\(.*$", "", re.sub(r"[-\d.]+(?=\s*>)", "", reason)).replace("  ", " ").strip()] += 1
            self._record_signal(c)

    def _record_signal(self, c):
        rec = {k: v for k, v in c.items() if k not in ("sig",)}
        self.signals.append(rec)
        self.signal_outbox.append(rec)

    def _plan(self, sig: Signal) -> dict:
        """Size the trade and estimate friction (§9, §9.1)."""
        cfg = self.cfg
        st = self.state[sig.symbol]
        k = sig.bar_index
        failed = [n for n, ok in sig.checks.items() if not ok]
        q = self.quote_fn(sig.symbol, sig.entry)
        spread_pct = q.get("spread_pct", 0.02)
        atr = st.atrs[k]
        r_ps = sig.r_per_share
        eq = self.acct.session_start
        rf = self.risk_fraction()
        slip_e = C.entry_slippage(cfg.costs, sig.entry, spread_pct, atr, 0.002, sig.entry_type)
        qty = int((eq * rf) / max(r_ps + slip_e, 1e-9))
        for _ in range(2):
            part = self._participation(st, k, max(qty, 1))
            slip_e = C.entry_slippage(cfg.costs, sig.entry, spread_pct, atr, part, sig.entry_type)
            qty = int((eq * rf) / max(r_ps + slip_e, 1e-9))
        caps = []
        med = st.slot_median_volume(min(k + 1, BARS_PER_SESSION - 1))
        liq_cap = int(med * cfg.risk.participation_pct / 100) if med else qty
        if qty > liq_cap:
            qty, caps = liq_cap, caps + ["liquidity 1%"]
        notional_cap = int(eq * cfg.risk.max_notional_pct / 100 / sig.entry)
        if qty > notional_cap:
            qty, caps = notional_cap, caps + ["notional 40%"]
        part = self._participation(st, k, max(qty, 1))
        slip_x = C.exit_slippage(cfg.costs, sig.entry, spread_pct, atr, part, window=False)
        qty = max(qty, 0)
        val = sig.entry * qty
        chg = C.charges(cfg.costs, val, val)
        friction = chg + (slip_e + slip_x) * qty
        r_rs = r_ps * qty
        cost_to_r = friction / r_rs if r_rs > 0 else 9.99
        exp_net_r = cfg.exits.target_r * 0.38 - 0.62 - cost_to_r  # naive prior until calibrated
        spread_pen = (spread_pct / 100 * sig.entry) / max(r_ps, 1e-9)
        ins = BY_SYMBOL.get(sig.symbol)
        status = "qualified" if not failed else "filtered"
        return {
            "id": f"{sig.symbol}-{sig.strategy}-{sig.ts}",
            "bar": k, "ts": sig.ts, "symbol": sig.symbol, "strategy": sig.strategy, "direction": sig.direction,
            "entry": round(sig.entry, 2), "stop": round(sig.stop, 2), "target": round(sig.target, 2),
            "r_ps": r_ps, "qty": qty, "risk_rs": r_rs, "charges": chg, "slip_entry": slip_e, "slip_exit": slip_x,
            "cost_to_r": cost_to_r, "exp_net_r": exp_net_r, "spread_pen": spread_pen, "rvol": float(sig.rvol) if sig.rvol == sig.rvol else float("nan"),
            "trend": sig.trend_align, "atr5": atr, "checks": sig.checks, "failed": failed, "caps": caps,
            "status": status, "reason": ("failed: " + ", ".join(failed)) if failed else "", "note": sig.note,
            "entry_type": sig.entry_type, "sector": ins.sector if ins else "", "gap_class": st.gap_class,
            "regime": self.regime, "quote": q, "score": 0.0, "sig": sig,
        }

    def _risk_check(self, c) -> tuple[bool, str]:
        """Hard gates (§9). Returns (approved, reason). Strategy cannot override."""
        cfg, r = self.cfg, self.cfg.risk
        sym, d = c["symbol"], c["direction"]
        st = self.state[sym]
        ins = BY_SYMBOL.get(sym)
        if self.kill["tripped"]:
            return False, f"kill switch: {self.kill['reason']}"
        if self.entry_block:
            return False, "entries blocked: " + "; ".join(self.entry_block.values())
        if c["strategy"] in self.strategy_disabled:
            return False, f"strategy disabled: {self.strategy_disabled[c['strategy']]}"
        if cfg.filters.regime_gating and self.regime == "high_vol":
            return False, "regime gate: high volatility"
        fill_time = (datetime.fromisoformat(c["ts"]) + timedelta(minutes=5)).astimezone(IST).time()
        if fill_time >= hm(cfg.session.entry_cutoff):
            return False, "after entry cutoff"
        if d < 0 and not cfg.filters.allow_shorts:
            return False, "shorts disabled"
        if d < 0 and ins and not ins.fno:
            return False, "not in F&O short-eligible universe"
        ev = self.events_calendar.get(self.day.isoformat(), {}) if self.day else {}
        if sym in ev.get("symbols", {}):
            return False, f"event block: {ev['symbols'][sym]}"
        if any(p.symbol == sym for p in self.active()):
            self.suppressed[sym] += 1
            return False, "suppressed: conflict (active position/pending on symbol)"
        if self.cooldown_until.get(sym, -1) > self.gbar:
            return False, f"post-stop cooldown ({self.cooldown_until[sym] - self.gbar} bars left)"
        # price band proximity (mock bands: ±10% of prev close)
        if st.prev_day_close:
            band = 0.10 * st.prev_day_close
            px = c["entry"]
            if min(abs(px - (st.prev_day_close + band)), abs(px - (st.prev_day_close - band))) <= r.band_proximity_pct / 100 * px:
                return False, "within 1% of price band"
        atr = c["atr5"]
        rps = c["r_ps"]
        if rps < r.stop_min_atr * atr:
            return False, f"stop too tight ({rps / atr:.2f}× ATR < {r.stop_min_atr})"
        if rps > r.stop_max_atr * atr:
            return False, f"stop too wide ({rps / atr:.2f}× ATR > {r.stop_max_atr})"
        if rps > r.stop_max_pct / 100 * c["entry"]:
            return False, f"stop > {r.stop_max_pct}% of price"
        if rps < r.stop_min_ticks * r.tick_size:
            return False, f"stop < {r.stop_min_ticks} ticks"
        q = c["quote"]
        if q.get("spread_pct", 0) > r.max_spread_pct:
            return False, "spread > 0.10% of price"
        if c["spread_pen"] > r.max_spread_r:
            return False, "spread > 0.20R"
        if c["qty"] < 1:
            return False, "quantity < 1 after caps"
        if c["cost_to_r"] > r.cost_to_r_max:
            return False, f"Cost-to-R {c['cost_to_r']:.2f} > {r.cost_to_r_max}"
        act = self.active()
        if len(act) >= r.max_positions:
            return False, f"max {r.max_positions} open/pending positions"
        if self.trades_today + len(self.pending()) >= r.max_trades_day:
            return False, f"max {r.max_trades_day} trades/day"
        if sum(1 for p in act if p.sector == c["sector"]) >= r.max_per_sector:
            return False, f"sector cap ({c['sector']})"
        if sum(1 for p in act if p.direction == d) >= r.max_same_direction:
            return False, "same-direction cap"
        eq = self.acct.session_start
        agg = sum(p.r_ps * p.open_qty for p in act)
        datr = st.daily_atr() or 0
        beta = ins.beta if ins else 1.0
        gap_allow = sum(r.gap_allowance_atr * (self.state[p.symbol].daily_atr() or 0) * (BY_SYMBOL[p.symbol].beta if p.symbol in BY_SYMBOL else 1) * p.open_qty for p in act)
        new_gap = r.gap_allowance_atr * datr * beta * c["qty"]
        total = agg + gap_allow + c["risk_rs"] + new_gap
        c["agg_risk_pct"] = total / eq * 100
        if total > r.max_aggregate_risk_pct / 100 * eq * 1.0001:
            return False, f"aggregate risk cap {r.max_aggregate_risk_pct}% (incl. gap allowance: {total / eq * 100:.2f}%)"
        gross = sum(p.entry * p.open_qty for p in act) + c["entry"] * c["qty"]
        if gross > r.max_gross_pct / 100 * eq:
            return False, "gross exposure cap 120%"
        return True, ""

    def _create_pending(self, c):
        ins = BY_SYMBOL.get(c["symbol"])
        p = Position(self.next_id, c["symbol"], c["strategy"], c["direction"], c["qty"], c["entry"], c["stop"],
                     c["stop"], c["target"], "", -1, c["r_ps"], c["charges"] + (c["slip_entry"] + c["slip_exit"]) * c["qty"],
                     c["cost_to_r"], c["score"], ins.sector if ins else "", c["gap_class"], c["regime"],
                     signal_ts=c["ts"], quote=c["quote"], note=c["note"])
        self.next_id += 1
        self.positions.append(p)
        self.log("info", f"Accepted {c['strategy']} {'LONG' if c['direction'] > 0 else 'SHORT'} {c['symbol']} qty {c['qty']} "
                         f"stop {c['stop']:.2f} tgt {c['target']:.2f} C/R {c['cost_to_r']:.2f}", kind="accept")

    def _fill_entry(self, p: Position, b: Bar):
        cfg = self.cfg
        st = self.state[p.symbol]
        q = self.quote_fn(p.symbol, b.o)
        slip = C.entry_slippage(cfg.costs, b.o, q.get("spread_pct", 0.02), st.atr5 or 0, self._participation(st, len(st.bars), p.qty),
                                "breakout" if p.strategy != "VWAP_PULLBACK" else "pullback")
        fill = b.o + p.direction * slip
        # stop must still be on the correct side of the fill
        if (p.direction > 0 and fill <= p.stop) or (p.direction < 0 and fill >= p.stop):
            p.status, p.exit_reason = "CANCELLED", "cancelled: gapped through stop"
            self.log("warning", f"{p.symbol} pending entry cancelled: opened beyond stop", kind="cancel")
            return
        p.entry, p.entry_slip = fill, slip
        p.r_ps = abs(fill - p.stop)
        p.target = fill + p.direction * self.cfg.exits.target_r * p.r_ps
        p.entry_ts = b.ts.isoformat()
        p.entry_bar = len(st.bars)
        p.status = "OPEN"
        p.last = b.o
        p.quote = q
        self.trades_today += 1
        self.log("success", f"FILLED {'BUY' if p.direction > 0 else 'SELL'} {p.qty} {p.symbol} @ {fill:.2f} ({p.strategy})", kind="fill")

    def _manage_bar(self, p: Position, b: Bar, k: int):
        ex = self.cfg.exits
        d = p.direction
        R = p.r_ps if p.r_ps > 0 else 1e-9
        fav = (b.h - p.entry) * d if d > 0 else (p.entry - b.l)
        adv = (p.entry - b.l) if d > 0 else (b.h - p.entry)
        p.bars_held += 1
        st = self.state[p.symbol]
        window = self._in_window(b.ts)
        stop_hit = (b.l <= p.stop) if d > 0 else (b.h >= p.stop)
        tgt_hit = (b.h >= p.target) if d > 0 else (b.l <= p.target)
        # conservative: stop first when both inside the same bar
        if stop_hit:
            q = self.quote_fn(p.symbol, p.stop)
            slip = C.exit_slippage(self.cfg.costs, p.stop, q.get("spread_pct", 0.02), st.atr5 or 0,
                                   self._participation(st, len(st.bars), p.open_qty), window or self.regime == "high_vol")
            px = min(p.stop - slip, b.o) if d > 0 else max(p.stop + slip, b.o)
            p.mae = max(p.mae, adv / R)
            p.mfe = max(p.mfe, min(fav, abs(p.target - p.entry)) / R) if not tgt_hit else p.mfe
            reason = "breakeven stop" if p.breakeven and abs(p.stop - p.entry) < 1e-6 else ("trailing stop" if p.trail else "stop loss")
            self._exit(p, px, b.ts, reason, market=False)
            if reason == "stop loss":
                self.cooldown_until[p.symbol] = self.gbar + self.cfg.risk.cooldown_bars
            return
        p.mfe = max(p.mfe, fav / R)
        p.mae = max(p.mae, adv / R)
        if ex.mode == "PARTIAL_TRAIL" and p.partial_qty == 0:
            lvl = p.entry + d * ex.partial_at_r * R
            if (b.h >= lvl) if d > 0 else (b.l <= lvl):
                pq = int(p.qty * ex.partial_frac)
                if pq > 0:
                    p.partial_qty = pq
                    p.partial_pnl = d * (lvl - p.entry) * pq
                    p.stop = p.entry
                    p.breakeven = True
                    p.target = p.entry + d * 99 * R
                    self.log("info", f"{p.symbol} partial exit {pq} @ {lvl:.2f}; trailing rest", kind="partial")
        if tgt_hit and ex.mode != "PARTIAL_TRAIL":
            self._exit(p, p.target, b.ts, "target", market=False, limit=True)
            return
        if ex.mode in ("BREAKEVEN", "PARTIAL_TRAIL") and not p.breakeven and p.mfe >= ex.breakeven_at_r:
            p.stop, p.breakeven = p.entry, True
        if ex.mode == "PARTIAL_TRAIL" and p.partial_qty:
            tr = b.c - d * ex.trail_atr * (st.atr5 or 0) if d > 0 else b.c + ex.trail_atr * (st.atr5 or 0)
            if d > 0:
                p.stop = max(p.stop, tr)
            else:
                p.stop = min(p.stop, tr)
            p.trail = p.stop
        p.last = b.c

    def _in_window(self, ts: datetime) -> bool:
        t = ts.astimezone(IST).time()
        return time(9, 30) <= t < time(9, 45) or t >= hm(self.cfg.session.flat_by)

    def _exit(self, p: Position, px: float, ts: datetime, reason: str, market: bool, window: bool = False, limit: bool = False):
        cfg = self.cfg
        st = self.state[p.symbol]
        if market:
            q = self.quote_fn(p.symbol, px)
            slip = C.exit_slippage(cfg.costs, px, q.get("spread_pct", 0.02), st.atr5 or 0,
                                   self._participation(st, len(st.bars), p.open_qty), window or self._in_window(ts))
            px = px - p.direction * slip
        d = p.direction
        gross = d * (px - p.entry) * p.open_qty + p.partial_pnl
        buy_val = (p.entry if d > 0 else px) * p.qty
        sell_val = (px if d > 0 else p.entry) * p.qty
        chg = C.charges(cfg.costs, buy_val, sell_val)
        p.exit, p.exit_ts, p.exit_reason = px, ts.isoformat(), reason
        p.charges = chg
        p.pnl = gross - chg
        risk_rs = p.r_ps * p.qty
        p.r_mult = p.pnl / risk_rs if risk_rs > 0 else 0.0
        p.status = "CLOSED"
        p.pending_exit = None
        self.acct.equity += p.pnl
        self.closed.append(p)
        self.log("success" if p.pnl >= 0 else "warning",
                 f"EXIT {p.symbol} {reason} @ {px:.2f}  {p.r_mult:+.2f}R  ₹{p.pnl:,.0f}", kind="exit")

    def flatten_all(self, reason: str):
        for p in list(self.positions):
            if p.status == "OPEN":
                px = self.last_px.get(p.symbol, p.entry)
                st = self.state[p.symbol]
                ts = st.bars[-1].ts + timedelta(minutes=5) if st.bars else datetime.now(IST)
                self._exit(p, px, ts, reason, market=True, window=True)
            elif p.status == "PENDING":
                p.status, p.exit_reason = "CANCELLED", f"cancelled: {reason}"
        self.positions = [p for p in self.positions if p.status in ("OPEN", "PENDING")]
