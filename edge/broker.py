"""Broker / feed adapters.

* TickBarBuilder: aggregates WebSocket ticks into 5-minute IST bars (DATA-08). Ticks at or
  after 15:30 (closing auction / post-close) are dropped.
* KiteFeed: skeleton for Zerodha Kite Connect live data. Credentials come only from the
  environment (KITE_API_KEY, KITE_ACCESS_TOKEN); never from the UI, SQLite or logs.
  Not exercised in this build: the app runs on the mock feed until you connect Kite.
* LiveOrderGateway: Phase P7. Deliberately not implemented. Every call refuses unless the
  config switch, the EDGE_ALLOW_LIVE=1 environment variable AND all §11.2 promotion gates
  pass, and even then it raises, because P7 needs its own spec, SEBI retail-algo controls
  (static IP, algo-ID tagging, daily 2FA, <10 orders/s) and broker sign-off.
"""
from __future__ import annotations

import os
from datetime import datetime, time, timedelta

from .data import IST, Bar


class TickBarBuilder:
    def __init__(self, on_bar):
        self.on_bar = on_bar
        self.cur: dict[str, Bar] = {}
        self.last_cum_vol: dict[str, float] = {}

    @staticmethod
    def bucket(ts: datetime) -> datetime:
        ts = ts.astimezone(IST)
        return ts.replace(minute=ts.minute - ts.minute % 5, second=0, microsecond=0)

    def on_tick(self, symbol: str, ts: datetime, ltp: float, cum_volume: float):
        t = ts.astimezone(IST).time()
        if t < time(9, 15) or t >= time(15, 30):
            return  # pre-open handled separately; CAS / post-close excluded
        b0 = self.bucket(ts)
        dv = max(0.0, cum_volume - self.last_cum_vol.get(symbol, cum_volume))
        self.last_cum_vol[symbol] = cum_volume
        bar = self.cur.get(symbol)
        if bar is not None and bar.ts != b0:
            self.on_bar(symbol, bar)
            bar = None
        if bar is None:
            self.cur[symbol] = Bar(b0, ltp, ltp, ltp, ltp, dv, source="kite_ws")
        else:
            bar.h, bar.l, bar.c, bar.v = max(bar.h, ltp), min(bar.l, ltp), ltp, bar.v + dv

    def flush_due(self, now: datetime):
        """Emit bars whose 5-minute window has closed (called by the scheduler)."""
        for s, bar in list(self.cur.items()):
            if now >= bar.ts + timedelta(minutes=5):
                self.on_bar(s, bar)
                del self.cur[s]


class KiteFeed:
    def __init__(self):
        self.api_key = os.environ.get("KITE_API_KEY")
        self.access_token = os.environ.get("KITE_ACCESS_TOKEN")

    def available(self) -> tuple[bool, str]:
        if not (self.api_key and self.access_token):
            return False, "KITE_API_KEY / KITE_ACCESS_TOKEN not set"
        try:
            import kiteconnect  # noqa: F401
        except ImportError:
            return False, "kiteconnect package not installed"
        return True, "credentials present"


class LiveTradingDisabled(RuntimeError):
    pass


class LiveOrderGateway:
    def __init__(self, cfg, gates_passed: bool = False):
        self.cfg = cfg
        self.gates_passed = gates_passed

    def status(self) -> dict:
        return {
            "config_switch": bool(self.cfg.live.enabled),
            "env_allow": os.environ.get("EDGE_ALLOW_LIVE") == "1",
            "promotion_gates": self.gates_passed,
            "implemented": False,
        }

    def place_order(self, *a, **kw):
        s = self.status()
        if not (s["config_switch"] and s["env_allow"] and s["promotion_gates"]):
            raise LiveTradingDisabled("Live order placement is off. Paper mode only.")
        raise LiveTradingDisabled("Phase P7 live execution is not implemented in this build.")
