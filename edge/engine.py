"""Paper-trading engine process (spec §4.1). Runs separately from the web UI:

    python -m edge.engine

It replays a deterministic mock market (or, later, Kite WebSocket bars) through the
same TradingCore the backtester uses, writes all state to SQLite, emits a heartbeat,
and only changes state in response to rows in the `commands` table. It never calls a
broker order endpoint.
"""
from __future__ import annotations

import json
import os
import signal
import socket
import struct
import sys
import time
import traceback
from collections import deque
from datetime import date, datetime, timedelta

from . import db, notify
from .backtest import WARMUP
from .config import Config
from .core import TradingCore
from .data import IST, MockMarket, trading_days
from .universe import BY_SYMBOL, INDEX_SYMBOL, UNIVERSE

REPLAY_DAYS = 40


def ntp_offset(host="pool.ntp.org", timeout=1.0) -> float | None:
    """SNTP query; returns local clock offset in seconds, or None if unreachable."""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.settimeout(timeout)
        t0 = time.time()
        s.sendto(b"\x1b" + 47 * b"\0", (host, 123))
        data, _ = s.recvfrom(48)
        t1 = time.time()
        secs, frac = struct.unpack("!II", data[40:48])
        server = secs - 2208988800 + frac / 2**32
        return server - (t0 + t1) / 2
    except Exception:
        return None


class Engine:
    def __init__(self, con=None):
        self.con = con or db.connect()
        self.cfg = self._active_config()
        self.status = "STOPPED"
        self.errors = deque(maxlen=50)
        self.overrides: dict[str, str] = {}
        self.ntp = None
        self.ntp_checked = 0.0
        self.last_bar_wall = time.time()
        self.speed = self.cfg.engine.replay_seconds_per_bar
        self.started_wall = time.time()
        self.reconcile_required = []
        self._build()

    # ------------------------------------------------------------------ setup
    def _active_config(self) -> Config:
        d = db.get_state(self.con, "active_config")
        return Config.from_dict(d) if d else Config()

    @property
    def ledger(self) -> str:
        return "paper" if self.feed == "kite" else "replay"

    def _build(self):
        self.feed = db.get_state(self.con, "feed", "mock")
        self.live = None
        if self.feed == "kite":
            return self._build_live()
        today = date.today()
        days = trading_days(today, WARMUP + REPLAY_DAYS)
        seed = int(os.environ.get("EDGE_SEED", "11"))
        self.market = MockMarket(days, seed=seed)
        syms = [i.symbol for i in UNIVERSE]
        self.core = TradingCore(self.cfg, syms, mode="paper", quote_fn=self.market.quote)
        # warm up indicators silently on history (no trading)
        self.core.trading_enabled = False
        cur = db.get_state(self.con, "replay_cursor") or {}
        resume = int(cur.get("day_i", WARMUP)) if cur.get("seed") == seed else WARMUP
        resume = max(WARMUP, min(resume, len(days) - 1))
        for d in days[:resume]:
            self._play_day_instant(d)
        self.core.end_session()
        self.core.daily_stats = self.core.daily_stats[:WARMUP] + cur.get("daily_stats", [])[: resume - WARMUP]
        if resume > WARMUP and cur.get("acct"):
            for k, v in cur["acct"].items():
                setattr(self.core.acct, k, tuple(v) if k.endswith("_key") else v)
            self.log("info", "engine", f"Resumed replay at day {resume - WARMUP + 1} with paper equity ₹{self.core.acct.equity:,.0f}")
        self.seed = seed
        # a session interrupted mid-day is replayed from 09:15: drop its partial paper trades
        self.con.execute("DELETE FROM trades WHERE ledger='replay' AND exit_ts >= ?", (str(days[resume]),))
        self.core.outbox = []
        self.core.trading_enabled = True
        self.synced_closed = len(self.core.closed)
        self.day_i = resume
        self.k = -1
        self.session_open = False
        self._reconcile_gate()

    def _reconcile_gate(self):
        prev = db.get_state(self.con, "open_positions", [])
        if prev:
            self.reconcile_required = prev
            self.core.entry_block["reconcile"] = "startup reconciliation pending"
            self.log("critical", "reconcile", f"Startup reconciliation gate: {len(prev)} persisted position(s) need confirmation")

    # ------------------------------------------------------------------ live (Kite)
    def _build_live(self):
        from .live import LiveFeed
        syms = [i.symbol for i in UNIVERSE]
        self.live_logs: list = []
        self.live = LiveFeed(syms, log=lambda lvl, msg: self.live_logs.append((lvl, msg)))
        self.core = TradingCore(self.cfg, syms, mode="paper", quote_fn=self.live.quote)
        self.core.trading_enabled = False
        self.synced_closed = 0
        self.session_open = False
        self.session_done: str | None = None
        self.k = -1
        self.day_i = 0
        self.market = None
        ok, why = LiveFeed.credentials_ready()
        if not ok:
            self.live.status, self.live.error = "error", why
            self.log("warning", "feed", f"Kite live feed not started: {why}")
            return

        def factory(symbols):
            return TradingCore(self.cfg, symbols, mode="paper", quote_fn=self.live.quote)

        def ready(core):
            acct = db.get_state(self.con, "live_account")
            if acct:
                for k, v in acct.items():
                    setattr(core.acct, k, tuple(v) if k.endswith("_key") else v)
            core.trading_enabled = False
            self._pending_core = core

        self._pending_core = None
        self.live.prepare(factory, ready)

    def live_step(self):
        """Drive the core from the wall clock: one call per engine loop."""
        if getattr(self, "_pending_core", None) is not None:
            self.core, self._pending_core = self._pending_core, None
            self.synced_closed = 0
            self._reconcile_gate()
        for lvl, msg in self.live_logs[:]:
            self.log(lvl, "feed", msg)
            self.live_logs.remove((lvl, msg))
        if not self.live or self.live.status != "ready":
            return
        self.live.watchdog()
        from .live import SESSION_OPEN, slot_start
        now = datetime.now(IST)
        today = now.date()
        c = self.core
        if not self.session_open:
            if now.weekday() < 5 and now.time() >= datetime.strptime("09:10", "%H:%M").time() \
                    and now.time() < datetime.strptime("15:30", "%H:%M").time() and self.session_done != str(today):
                c.start_session(today)
                self.session_open, self.k = True, -1
                self.caught_up = 0
                self.log("info", "session", f"Live session {today} opened")
            else:
                return
        for _ in range(80):  # catch up quickly after a mid-day start
            ts = slot_start(today, self.k + 1)
            grace = 6 if self.live.live_from and ts < self.live.live_from else 2
            if now < ts + timedelta(minutes=5, seconds=grace):
                break
            bars, idx = self.live.bars_for_slot(ts)
            # bars that closed more than a minute ago (engine started mid-session) only update
            # indicators: no paper trades are taken on the past
            catch_up = (now - (ts + timedelta(minutes=5))).total_seconds() > 60
            c.trading_enabled = self.status == "RUNNING" and not catch_up
            if catch_up:
                self.caught_up = getattr(self, "caught_up", 0) + 1
            elif getattr(self, "caught_up", 0) and not getattr(self, "catchup_logged", None) == str(today):
                self.catchup_logged = str(today)
                end = (ts).strftime("%H:%M")
                self.log("warning", "session", f"Started mid-session: {self.caught_up} earlier bars (09:15–{end}) were loaded for "
                         f"indicators only. Opening-range setups need the engine running from 09:15; trading starts now.")
            c.on_slot(bars, idx)
            self.k += 1
            self.last_bar_wall = time.time()
            if self.k >= 74:
                c.end_session()
                self.session_open, self.session_done = False, str(today)
                from dataclasses import asdict
                db.put_state(self.con, "live_account", asdict(c.acct))
                ds = c.daily_stats[-1] if c.daily_stats else {}
                self.log("info", "eod", f"Live session {today} closed · P&L ₹{ds.get('pnl', 0):,.0f} · {ds.get('trades', 0)} trades")
                break
            now = datetime.now(IST)
        self.write_charts()

    def _play_day_instant(self, d):
        self.core.start_session(d)
        sess = {s: self.market.session(s, d) for s in self.core.symbols}
        idx = self.market.session(INDEX_SYMBOL, d)
        for k in range(len(idx.bars)):
            self.core.on_slot({s: ss.bars[k] for s, ss in sess.items()}, idx.bars[k])

    # ------------------------------------------------------------------ utils
    def log(self, level, kind, msg):
        db.log_event(self.con, self.core._now_iso() or datetime.now(IST).isoformat(), level, kind, msg)
        if level == "critical":
            notify.push(msg)

    def checklist(self) -> list[dict]:
        saved = self._active_config()
        frozen = self.con.execute("SELECT frozen FROM configs WHERE version=?", (saved.version(),)).fetchone()
        if time.time() - self.ntp_checked > 300:
            self.ntp = ntp_offset()
            self.ntp_checked = time.time()
        if self.feed == "kite":
            from .live import LiveFeed
            ok, why = LiveFeed.credentials_ready()
            info = self.live.info() if self.live else {}
            kite_items = [
                ("kite_token", "Kite access token valid", "pass" if ok else "fail", "logged in for today" if ok else why),
                ("ws_stream", "Market data stream (Kite WebSocket)",
                 "pass" if info.get("ws_connected") else ("warn" if info.get("status") == "warming" else "fail"),
                 {"warming": "loading history and connecting…", "ready": f"connected · {info.get('symbols', 0)} stocks"}.get(info.get("status"), info.get("error") or "not connected")
                 if not info.get("ws_connected") else f"connected · {info.get('symbols', 0)} stocks · {info.get('ticks', 0)} ticks"),
            ]
        else:
            kite_items = [
                ("kite_token", "Kite access token valid", "pass", "Mock feed in use: no broker token needed"),
                ("ws_stream", "Market data stream", "pass", "Mock replay stream connected"),
            ]
        items = kite_items + [
            ("ntp", "Clock synced to NTP (< 1 s)",
             "warn" if self.ntp is None else ("pass" if abs(self.ntp) < 1 else ("warn" if abs(self.ntp) < 3 else "fail")),
             "NTP unreachable from this machine" if self.ntp is None else f"offset {self.ntp * 1000:.0f} ms"),
            ("calendar", "Exchange calendar & event flags", "pass", "NSE session 09:15–15:30 IST, CAS 15:30–15:40 excluded"),
            ("surveillance", "Surveillance & price-band snapshot", "pass", "ASM/GSM/T2T snapshot loaded (sample)"),
            ("corp_actions", "Corporate-action resets applied", "pass", "No actions for today (sample)"),
            ("frozen_config", "Frozen, signed-off strategy config", "pass" if frozen and frozen["frozen"] else "fail",
             f"config {saved.version()}" + (" frozen" if frozen and frozen["frozen"] else " is not frozen: use Freeze & sign off")
             + ("" if saved.version() == self.cfg.version() else " · engine loads it on Start")),
            ("sleep", "OS sleep prevention (caffeinate)", "pass" if os.environ.get("EDGE_CAFFEINATED") == "1" else "warn",
             "caffeinate active" if os.environ.get("EDGE_CAFFEINATED") == "1" else "run via ./run.sh on macOS to keep awake"),
        ]
        out = []
        for iid, label, status, detail in items:
            if status == "fail" and iid in self.overrides:
                status, detail = "override", f"{detail} (manual override: {self.overrides[iid]})"
            out.append({"id": iid, "label": label, "status": status, "detail": detail})
        return out

    def can_start(self) -> tuple[bool, str]:
        fails = [c["label"] for c in self.checklist() if c["status"] == "fail"]
        return (not fails, "; ".join(fails))

    # ------------------------------------------------------------------ commands
    def handle_commands(self):
        for row in db.take_commands(self.con):
            cmd, args = row["cmd"], json.loads(row["args"] or "{}")
            try:
                res = self._dispatch(cmd, args)
                db.finish_command(self.con, row["id"], "done", res or "")
            except Exception as e:  # noqa: BLE001
                db.finish_command(self.con, row["id"], "error", str(e))
                self.errors.append(time.time())

    def _dispatch(self, cmd, a):
        c = self.core
        if cmd == "start":
            if not c.active() and self._active_config().version() != self.cfg.version():
                self.cfg = self._active_config()
                c.cfg = self.cfg
                self.log("info", "config", f"Config {self.cfg.version()} loaded")
            ok, why = self.can_start()
            if not ok:
                raise RuntimeError(f"Pre-market checklist failing: {why}")
            self.status = "RUNNING"
            self.last_bar_wall = time.time()
            self.log("info", "engine", "Paper trading started")
            return "started"
        if cmd == "pause":
            self.status = "PAUSED"
            self.log("info", "engine", "Paper trading paused (positions still managed when resumed)")
            return "paused"
        if cmd == "kill":
            c.trip_kill("Manual kill button", flatten=True)
            return "killed"
        if cmd == "reset_kill":
            if not c.kill["tripped"]:
                return "not tripped"
            reason = c.kill["reason"]
            if not c.reset_kill(a.get("typed", "")):
                raise RuntimeError("Type RESET to confirm")
            self._kill_event("reset", reason, a.get("typed"))
            return "reset"
        if cmd == "confirm_reconcile":
            n = len(self.reconcile_required)
            self.reconcile_required = []
            c.entry_block.pop("reconcile", None)
            db.put_state(self.con, "open_positions", [])
            self.log("warning", "reconcile", f"Operator confirmed reconciliation of {n} persisted position(s): treated as flat at broker")
            return "reconciled"
        if cmd == "set_speed":
            self.speed = max(0.05, float(a.get("seconds", 2)))
            return f"speed {self.speed}s/bar"
        if cmd == "close_position":
            pid = int(a["id"])
            for p in c.open_positions():
                if p.id == pid:
                    p.pending_exit = "manual close"
                    return "will exit at next bar open"
            for p in c.pending():
                if p.id == pid:
                    p.status, p.exit_reason = "CANCELLED", "cancelled: manual"
                    c.positions = [x for x in c.positions if x.status in ("OPEN", "PENDING")]
                    return "cancelled"
            raise RuntimeError("position not found")
        if cmd == "override":
            self.overrides[a["item"]] = a.get("note", "operator override")
            self.log("warning", "checklist", f"Manual override of checklist item {a['item']}: {a.get('note', '')}")
            return "overridden"
        if cmd == "reload_config":
            if self.status == "RUNNING" and c.active():
                raise RuntimeError("Close positions or pause before reloading config")
            self.cfg = self._active_config()
            c.cfg = self.cfg
            self.log("info", "config", f"Config {self.cfg.version()} loaded")
            return "reloaded"
        if cmd == "set_feed":
            feed = a.get("feed")
            if feed not in ("mock", "kite"):
                raise RuntimeError("feed must be mock or kite")
            if c.active():
                raise RuntimeError("Close open positions before switching the data feed")
            if self.live:
                self.live.stop()
            db.put_state(self.con, "feed", feed)
            self.status = "STOPPED"
            self._build()
            self.log("info", "feed", f"Data feed switched to {'Kite live' if feed == 'kite' else 'mock replay'}")
            return f"feed {feed}"
        if cmd == "kite_reconnect":
            if self.feed != "kite":
                return "mock feed in use"
            if self.live and self.live.status == "ready" and self.session_open:
                # e.g. a fresh daily login mid-session: swap the stream, keep today's session and indicators
                self.live.restart_stream()
                self.log("info", "feed", "Kite stream restarted with the new login; today's session and positions kept")
                return "stream restarted"
            if c.active():
                raise RuntimeError("Close open positions before reconnecting")
            if self.live:
                self.live.stop()
            self.status = "STOPPED"
            self._build()
            return "reconnecting"
        if cmd == "reset_paper":
            self.con.execute("DELETE FROM trades WHERE ledger=?", (self.ledger,))
            self.con.execute("DELETE FROM events")
            db.put_state(self.con, "open_positions", [])
            db.put_state(self.con, "replay_cursor", {})
            self.cfg = self._active_config()
            self.status = "STOPPED"
            self.reconcile_required = []
            self._build()
            return "paper ledger reset"
        raise RuntimeError(f"unknown command {cmd}")

    def _kill_event(self, action, reason, typed=None):
        self.con.execute("INSERT INTO kill_events(ts,wall,action,reason,typed_reset) VALUES(?,?,?,?,?)",
                         (self.core._now_iso(), time.time(), action, reason, typed))
        if action == "trip":
            notify.push(f"KILL SWITCH: {reason}")

    # ------------------------------------------------------------------ loop
    def step(self):
        """Advance the replay by one 5-minute slot."""
        c = self.core
        if self.day_i >= len(self.market.days):
            self.status = "FINISHED"
            return
        d = self.market.days[self.day_i]
        if not self.session_open:
            c.start_session(d)
            self.session_open = True
            self.k = -1
            self.log("info", "session", f"Session {d} opened · regime pending · events: {'major' if c.event_day else 'none'}")
        self.k += 1
        idx = self.market.session(INDEX_SYMBOL, d)
        bars = {}
        for s in c.symbols:
            try:
                bars[s] = self.market.session(s, d).bars[self.k]
            except Exception:  # single-symbol data errors are isolated
                self.errors.append(time.time())
        c.on_slot(bars, idx.bars[self.k])
        self.last_bar_wall = time.time()
        if self.k >= len(idx.bars) - 1:
            self.write_charts()
            self.prev_charts = db.get_state(self.con, "charts", {})
            c.end_session()
            self.session_open = False
            self.day_i += 1
            ds = c.daily_stats[-1] if c.daily_stats else {}
            self.log("info", "eod", f"Session {d} closed · P&L ₹{ds.get('pnl', 0):,.0f} · {ds.get('trades', 0)} trades")
            db.put_state(self.con, f"eod:{d}", ds)
            from dataclasses import asdict
            db.put_state(self.con, "replay_cursor", {"day_i": self.day_i, "seed": self.seed, "acct": asdict(c.acct),
                                                    "daily_stats": c.daily_stats[WARMUP:]})
        self.write_charts()

    def sync(self):
        c = self.core
        for t in c.closed[self.synced_closed:]:
            db.insert_trade(self.con, self.ledger, self.ledger, t.to_dict())
        self.synced_closed = len(c.closed)
        sigs, c.signal_outbox = c.signal_outbox, []
        for g in sigs:
            keep = {k: g.get(k) for k in ("ts", "symbol", "strategy", "direction", "entry", "stop", "qty", "cost_to_r",
                                          "failed", "caps", "status", "reason", "regime", "rvol")}
            self.con.execute("INSERT INTO signals(ts,ledger,symbol,strategy,status,reason,json) VALUES(?,?,?,?,?,?,?)",
                             (g.get("ts"), self.ledger, g.get("symbol"), g.get("strategy"), g.get("status"), g.get("reason"),
                              json.dumps(keep, default=db._default)))
        out, c.outbox = c.outbox, []
        for e in out:
            if self.core.trading_enabled:
                db.log_event(self.con, e["ts"], e["level"], e.get("kind", ""), e["msg"])
            if e.get("kind") == "kill":
                self._kill_event("trip", c.kill["reason"])

    def snapshot(self) -> dict:
        c = self.core
        now_sim = c._now_iso()
        acct = c.acct
        r = self.cfg.risk
        eq = c.equity_now()
        dp = c.day_pnl() if c.day else 0.0
        week = eq - acct.week_start
        month = eq - acct.month_start
        today = str(c.day) if c.day else (str(self.market.days[self.day_i - 1]) if self.day_i and self.market else "")
        closed_today = [p.to_dict() for p in c.closed if p.exit_ts and p.exit_ts[:10] == today]
        burst = sum(1 for t in self.errors if time.time() - t < 60)
        stale = time.time() - self.last_bar_wall
        cands = []
        for x in c.candidates[:40]:
            cands.append({k: v for k, v in x.items() if k not in ("sig",)})
        return {
            "status": self.status, "feed": "KITE LIVE" if self.feed == "kite" else "MOCK REPLAY", "feed_mode": self.feed,
            "ledger": self.ledger, "live": self.live.info() if self.live else None, "mode": "PAPER",
            "sim_time": now_sim, "day": today, "slot": self.k, "speed": self.speed,
            "config_version": self.cfg.version(), "regime": c.regime, "event_day": c.event_day,
            "equity": eq, "realized_equity": acct.equity, "starting_equity": r.starting_equity,
            "day_pnl": dp, "week_pnl": week, "month_pnl": month, "peak": acct.peak,
            "limits": {
                "daily": {"used": max(0, -dp), "limit": r.daily_loss_pct / 100 * acct.session_start},
                "weekly": {"used": max(0, -week), "limit": r.weekly_loss_pct / 100 * acct.week_start},
                "monthly": {"used": max(0, -month), "limit": r.monthly_loss_pct / 100 * acct.month_start},
                "positions": {"used": len(c.active()), "limit": r.max_positions},
                "trades": {"used": c.trades_today, "limit": r.max_trades_day},
                "agg_risk": {"used": sum(p.r_ps * p.open_qty for p in c.active()), "limit": r.max_aggregate_risk_pct / 100 * acct.session_start},
            },
            "risk_fraction_pct": c.risk_fraction() * 100,
            "drawdown_pct": (acct.peak - acct.equity) / acct.peak * 100,
            "kill": c.kill, "entry_block": c.entry_block,
            "positions": [dict(p.to_dict(), ltp=c.last_px.get(p.symbol, p.entry),
                               upnl=p.unrealized(c.last_px.get(p.symbol, p.entry))) for p in c.active()],
            "closed_today": closed_today,
            "candidates": cands,
            "data": {"stale_s": (self.live.stale_seconds() if self.live else stale) if self.status == "RUNNING" else 0,
                     "symbols": len(c.symbols), "failed_symbols": len(self.live.missing) if self.live else 0,
                     "last_bar": now_sim, "source": self.feed},
            "errors_per_min": burst,
            "checklist": self.checklist(),
            "reconcile": self.reconcile_required,
            "equity_curve": c.equity_curve[-900:][::3],
            "daily_stats": c.daily_stats[WARMUP:][-60:],
            "strategy_disabled": c.strategy_disabled,
            "diag": dict(c.diag), "caught_up_bars": getattr(self, "caught_up", 0) if self.feed == "kite" else 0,
            "push_configured": notify.configured(),
            "progress": {"day_index": self.day_i - WARMUP + 1, "days": REPLAY_DAYS} if self.feed == "mock" else None,
        }

    def write_charts(self):
        c = self.core
        out = {}
        prev = getattr(self, "prev_charts", {}) or {}
        for s in c.symbols + [INDEX_SYMBOL]:
            st = c.state[s] if s in c.state else c.idx
            bars = st.bars
            if not bars:
                continue
            out[s] = {
                "t": [int(b.ts.timestamp()) for b in bars],
                "o": [b.o for b in bars], "h": [b.h for b in bars], "l": [b.l for b in bars], "c": [b.c for b in bars],
                "v": [b.v for b in bars], "vwap": st.vwaps, "ema20": st.emaf, "ema50": st.emas,
                "or_high": st.or_high, "or_low": st.or_low, "gap_class": st.gap_class,
                "rvol": [None if x != x else x for x in st.rvols],
            }
            p = prev.get(s)
            if p and p["t"] and p["t"][-1] < out[s]["t"][0]:
                for key in ("t", "o", "h", "l", "c", "v", "vwap", "ema20", "ema50", "rvol"):
                    out[s][key] = p[key][-75:] + out[s][key]
                out[s]["session_start"] = int(bars[0].ts.timestamp())
        db.put_state(self.con, "charts", out)

    def guards(self):
        """Engine-side kill-switch triggers that are not P&L based (§9.2)."""
        c = self.core
        if self.status != "RUNNING":
            return
        if self.live:
            if not self.session_open:
                return
            stale = self.live.stale_seconds()
            block_s, flat_s = self.cfg.engine.stale_block_s, self.cfg.engine.stale_flatten_s
        else:
            stale = time.time() - self.last_bar_wall
            block_s = max(self.cfg.engine.stale_block_s, self.speed * 10)
            flat_s = max(self.cfg.engine.stale_flatten_s, self.speed * 40)
        if stale > block_s and not c.kill["tripped"]:
            c.trip_kill(f"Market data stale > {block_s:.0f}s", flatten=False)
        if stale > flat_s:
            c.flatten_all("stale feed flatten")
        if sum(1 for t in self.errors if time.time() - t < 60) > self.cfg.engine.error_burst_per_min and not c.kill["tripped"]:
            c.trip_kill("Error burst > 5/min")
        if self.ntp is not None and abs(self.ntp) > 3 and "clock" not in c.entry_block:
            c.entry_block["clock"] = f"NTP drift {self.ntp:.1f}s > 3s"
            self.log("critical", "clock", c.entry_block["clock"])

    def run(self):
        hb_every = 0.5
        next_bar = time.time()
        stop = {"flag": False}
        signal.signal(signal.SIGTERM, lambda *_: stop.update(flag=True))
        self.log("info", "engine", f"Engine started (pid {os.getpid()}) · feed {'KITE LIVE' if self.feed == 'kite' else 'MOCK REPLAY'} · config {self.cfg.version()}")
        self.write_charts()
        while not stop["flag"]:
            t0 = time.time()
            try:
                self.handle_commands()
                if self.feed == "kite":
                    self.live_step()
                else:
                    n = 0
                    while self.status == "RUNNING" and time.time() >= next_bar and n < 25:
                        self.step()
                        n += 1
                        next_bar = max(next_bar + self.speed, time.time() - self.speed * 2)
                self.guards()
                self.sync()
                snap = self.snapshot()
                db.put_state(self.con, "engine", snap)
                db.put_state(self.con, "open_positions", [p.to_dict() for p in self.core.open_positions()])
                db.put_state(self.con, "heartbeat", {"pid": os.getpid(), "wall": time.time()})
            except Exception:  # noqa: BLE001
                self.errors.append(time.time())
                traceback.print_exc()
                self.core.entry_block["db"] = "engine error: entries blocked until reviewed"
            period = hb_every if self.feed == "kite" else min(hb_every, self.speed)
            time.sleep(max(0.03, period - (time.time() - t0)))
        self.log("warning", "engine", "Engine stopped")


def main():
    eng = Engine()
    eng.run()


if __name__ == "__main__":
    main()
