"""Live market data for the paper engine (DATA-08): Kite WebSocket ticks -> 5-minute bars.

Lifecycle
1. prepare(): resolve instrument tokens, warm indicators on ~45 days of 5-minute history,
   then start the WebSocket. Runs in a background thread so the engine heartbeat continues.
2. During the session the engine asks for each completed slot with bars_for_slot(). Slots
   that were already over before the live stream started (mid-day start) are fetched from
   the historical API instead, so no bar is built from partial ticks.
3. Ticks at or after 15:30 (closing auction / post-close) are ignored by TickBarBuilder.
Quotes for spread checks come from the live top of book (full mode depth).
"""
from __future__ import annotations

import threading
import time
from collections import defaultdict
from datetime import date, datetime, time as dtime, timedelta

from .broker import TickBarBuilder
from .data import IST, Bar
from .kite import NIFTY50_TOKEN, KiteREST, KiteTicker, load_secrets, resolve_tokens, token_fresh
from .universe import BY_SYMBOL, INDEX_SYMBOL

SESSION_OPEN = dtime(9, 15)
SESSION_CLOSE = dtime(15, 30)


def slot_start(d: date, k: int) -> datetime:
    return datetime.combine(d, SESSION_OPEN, IST) + timedelta(minutes=5 * k)


class LiveFeed:
    def __init__(self, symbols: list[str], rest: KiteREST | None = None, ticker_factory=None, log=None):
        self.symbols = symbols
        self.rest = rest
        self.ticker_factory = ticker_factory or (lambda key, tok, tokens, cb: KiteTicker(key, tok, tokens, cb, log=self.log))
        self.log = log or (lambda level, msg: None)
        self.status = "idle"         # idle | warming | ready | error
        self.error = ""
        self.tokens: dict[str, int] = {}
        self.names: dict[str, str] = {}
        self.missing: list[str] = []
        self.by_token: dict[int, str] = {}
        self.ticker = None
        self.lock = threading.Lock()
        self.completed: dict[datetime, dict[str, Bar]] = defaultdict(dict)
        self.book: dict[str, tuple[float, float]] = {}
        self.last_tick_wall = 0.0
        self.live_from: datetime | None = None
        self.builder = TickBarBuilder(self._on_bar)
        self.hist_cache: dict[datetime, dict[str, Bar]] = {}
        self.ticks = 0
        self.last_close: dict[str, float] = {}
        self.filled = 0

    # ------------------------------------------------------------------ setup
    @staticmethod
    def credentials_ready() -> tuple[bool, str]:
        s = load_secrets()
        if not s.get("api_key"):
            return False, "Kite API key not set"
        if not s.get("access_token"):
            return False, "Not logged in to Kite today"
        if not token_fresh(s):
            return False, "Kite login expired (tokens reset at 06:00 IST): log in again"
        return True, "ok"

    def prepare(self, core_factory, on_ready):
        """Background: tokens + warm-up on a fresh core, then start ticks. on_ready(core) swaps it in."""
        def run():
            try:
                self.status = "warming"
                s = load_secrets()
                if self.rest is None:
                    self.rest = KiteREST(s["api_key"], s["access_token"])
                prof = self.rest.profile()
                self.log("info", f"Kite session OK for {prof.get('user_name') or prof.get('user_id')}")
                inst = self.rest.instruments("NSE")
                self.tokens, self.names, self.missing = resolve_tokens(inst, self.symbols)
                if self.missing:
                    self.log("warning", f"Not found on NSE, skipped: {', '.join(self.missing)}")
                self.tokens[INDEX_SYMBOL] = NIFTY50_TOKEN
                self.by_token = {t: s for s, t in self.tokens.items()}
                core = core_factory([s for s in self.symbols if s in self.tokens])
                self.warmup(core)
                # stream starts at the next 5-minute boundary; earlier slots come from history
                now = datetime.now(IST)
                self.live_from = TickBarBuilder.bucket(now) + timedelta(minutes=5)
                self.ticker = self.ticker_factory(s["api_key"], s["access_token"], list(self.tokens.values()), self.on_ticks)
                self.ticker.start()
                self.status = "ready"
                on_ready(core)
                self.log("success", f"Live Kite feed ready: {len(self.tokens) - 1} stocks + NIFTY 50")
            except Exception as e:  # noqa: BLE001
                self.status, self.error = "error", str(e)
                self.log("critical", f"Live feed failed: {e}")
        threading.Thread(target=run, daemon=True, name="live-prepare").start()

    def warmup(self, core, days: int = 45):
        """Play ~45 calendar days of history (excluding today) through the core with trading off."""
        end = datetime.combine(date.today(), dtime(0, 0), IST) - timedelta(seconds=1)
        start = end - timedelta(days=days)
        by_day: dict[date, dict[str, list[Bar]]] = defaultdict(dict)
        for sym, tok in self.tokens.items():
            try:
                bars = self.rest.historical(tok, "5minute", start, end)
            except Exception as e:  # noqa: BLE001
                self.log("warning", f"History failed for {sym}: {e}")
                continue
            for b in bars:
                if SESSION_OPEN <= b.ts.time() < SESSION_CLOSE:
                    by_day[b.ts.date()].setdefault(sym, []).append(b)
        core.trading_enabled = False
        for d in sorted(by_day):
            core.start_session(d)
            day = by_day[d]
            idx = {b.ts: b for b in day.get(INDEX_SYMBOL, [])}
            for k in range(75):
                ts = slot_start(d, k)
                bars = {s: b for s, lst in day.items() if s != INDEX_SYMBOL for b in lst if b.ts == ts}
                if bars or ts in idx:
                    core.on_slot(bars, idx.get(ts))
        for sym, lst in (by_day[max(by_day)] if by_day else {}).items():
            if lst:
                self.last_close[sym] = lst[-1].c
        core.end_session()
        core.outbox = []
        core.equity_curve = []
        core.daily_stats = []
        self.log("info", f"Warmed indicators on {len(by_day)} sessions of Kite history")

    # ------------------------------------------------------------------ ticks
    def on_ticks(self, ticks: list[dict]):
        now = datetime.now(IST)
        with self.lock:
            self.last_tick_wall = time.time()
            for t in ticks:
                sym = self.by_token.get(t["token"])
                if not sym:
                    continue
                self.ticks += 1
                ts = datetime.fromtimestamp(t["exchange_ts"], IST) if t.get("exchange_ts") else now
                self.builder.on_tick(sym, ts, t["ltp"], t.get("volume", 0) or 0)
                if t.get("bids") and t.get("asks") and t["bids"][0][1] > 0 and t["asks"][0][1] > 0:
                    self.book[sym] = (t["bids"][0][1], t["asks"][0][1])

    def _on_bar(self, sym: str, bar: Bar):
        self.completed[bar.ts][sym] = bar

    def quote(self, sym: str, px: float) -> dict:
        bid, ask = self.book.get(sym, (None, None))
        if bid and ask and ask > bid:
            mid = (bid + ask) / 2
            return {"bid": bid, "ask": ask, "ltp": px, "spread_pct": (ask - bid) / mid * 100, "source": "live"}
        bps = BY_SYMBOL[sym].spread_bps if sym in BY_SYMBOL else 1.0
        return {"bid": px, "ask": px, "ltp": px, "spread_pct": bps / 100, "source": "model"}

    # ------------------------------------------------------------------ bars
    def _history_slots(self, d: date, upto: datetime):
        """Fetch today's completed bars up to `upto` for every symbol (mid-day start)."""
        start = datetime.combine(d, SESSION_OPEN, IST)
        for sym, tok in self.tokens.items():
            try:
                for b in self.rest.historical(tok, "5minute", start, upto):
                    if b.ts + timedelta(minutes=5) <= upto:
                        self.hist_cache.setdefault(b.ts, {})[sym] = b
            except Exception as e:  # noqa: BLE001
                self.log("warning", f"Backfill failed for {sym}: {e}")

    def bars_for_slot(self, ts: datetime) -> tuple[dict[str, Bar], Bar | None]:
        if self.live_from is not None and ts < self.live_from:
            if ts not in self.hist_cache:
                self._history_slots(ts.date(), datetime.now(IST))
            got = dict(self.hist_cache.get(ts, {}))
        else:
            with self.lock:
                self.builder.flush_due(ts + timedelta(minutes=5))
                got = dict(self.completed.pop(ts, {}))
        idx = got.pop(INDEX_SYMBOL, None)
        # A stock with no trades in a 5-minute window still needs a bar, or the strategy engine
        # loses its slot alignment for that stock for the rest of the day: carry the last close.
        for sym in self.tokens:
            if sym == INDEX_SYMBOL:
                continue
            if sym in got:
                self.last_close[sym] = got[sym].c
            elif sym in self.last_close:
                c = self.last_close[sym]
                got[sym] = Bar(ts, c, c, c, c, 0.0, source="filled")
                self.filled += 1
        if idx is not None:
            self.last_close[INDEX_SYMBOL] = idx.c
        elif INDEX_SYMBOL in self.last_close:
            c = self.last_close[INDEX_SYMBOL]
            idx = Bar(ts, c, c, c, c, 0.0, source="filled")
        return got, idx

    def stale_seconds(self) -> float:
        now = datetime.now(IST)
        if now.weekday() >= 5 or not (SESSION_OPEN <= now.time() < SESSION_CLOSE) or not self.last_tick_wall:
            return 0.0
        return time.time() - self.last_tick_wall

    def info(self) -> dict:
        t = self.ticker
        return {"status": self.status, "error": self.error, "symbols": len(self.tokens) - (1 if INDEX_SYMBOL in self.tokens else 0),
                "missing": self.missing, "ws_connected": bool(t and t.connected), "ws_error": getattr(t, "last_error", ""),
                "reconnects": getattr(t, "reconnects", 0), "last_tick_age": (time.time() - self.last_tick_wall) if self.last_tick_wall else None,
                "ticks": self.ticks, "tick_errors": getattr(t, "tick_errors", 0), "filled_bars": self.filled, "live_from": self.live_from.isoformat() if self.live_from else None,
                "renamed": {k: v for k, v in self.names.items() if k != v}}

    def watchdog(self) -> None:
        """Called from the engine loop: restart the stream if its thread died or it went silent."""
        t = self.ticker
        if self.status != "ready" or t is None:
            return
        alive = getattr(t, "alive", lambda: True)()
        silent = getattr(t, "last_msg", 0) and time.time() - t.last_msg > 20
        if not alive or (silent and not t.connected):
            self.log("warning", f"Kite stream {'thread stopped' if not alive else 'silent'}: restarting it ({getattr(t, 'last_error', '')})")
            self.restart_stream()

    def restart_stream(self, access_token: str | None = None) -> None:
        """New WebSocket (e.g. after a re-login) without touching the session or indicators.
        Bars for the slot that is forming now come from history, since ticks were missed."""
        s = load_secrets()
        if access_token or s.get("access_token"):
            tok = access_token or s["access_token"]
            self.rest = KiteREST(s["api_key"], tok) if not isinstance(self.rest, KiteREST) or self.rest.access_token != tok else self.rest
        else:
            tok = s.get("access_token")
        old = self.ticker
        if old:
            old.stop()
        now = datetime.now(IST)
        with self.lock:
            self.builder = TickBarBuilder(self._on_bar)
            self.live_from = max(self.live_from or now, TickBarBuilder.bucket(now) + timedelta(minutes=5))
        self.ticker = self.ticker_factory(s["api_key"], tok, list(self.tokens.values()), self.on_ticks)
        self.ticker.start()

    def stop(self):
        if self.ticker:
            self.ticker.stop()
