"""Kite live-data path, tested offline with fakes (no network, no credentials)."""
import os
import stat
import struct
import time
from datetime import date, datetime, timedelta

import pytest

from edge import kite
from edge.config import Config
from edge.core import TradingCore
from edge.data import IST, Bar
from edge.live import LiveFeed, slot_start
from edge.universe import INDEX_SYMBOL


# ------------------------------------------------------------------ binary parser
def _full_packet(token, ltp, vol, ts, bid, ask):
    head = struct.pack(">iiiiiiiiiii", token, int(ltp * 100), 10, int(ltp * 100), vol, 500, 600,
                       int(ltp * 100), int(ltp * 101), int(ltp * 99), int(ltp * 100))
    mid = struct.pack(">IiiiI", ts, 0, 0, 0, ts)  # last trade ts, oi..., exchange ts
    depth = b"".join(struct.pack(">iiHxx", 100, int(p * 100), 3) for p in [bid] * 5 + [ask] * 5)
    pkt = head + mid + depth
    assert len(pkt) == 184
    return pkt


def _frame(*pkts):
    return struct.pack(">H", len(pkts)) + b"".join(struct.pack(">H", len(p)) + p for p in pkts)


def test_parse_binary_full_and_index_packets():
    ts = int(datetime(2026, 12, 11, 10, 2, 30, tzinfo=IST).timestamp())
    full = _full_packet(738561, 2500.5, 123456, ts, 2500.4, 2500.6)
    idx = struct.pack(">iiiiiiI", kite.NIFTY50_TOKEN, 2400050, 2410000, 2390000, 2395000, 2399000, 0)[:28] + struct.pack(">I", ts)
    ticks = kite.parse_binary(_frame(full, idx))
    assert len(ticks) == 2
    t = ticks[0]
    assert t["token"] == 738561 and t["ltp"] == pytest.approx(2500.5) and t["volume"] == 123456
    assert t["exchange_ts"] == ts and t["bids"][0][1] == pytest.approx(2500.4) and t["asks"][0][1] == pytest.approx(2500.6)
    i = ticks[1]
    assert i["index"] and i["token"] == kite.NIFTY50_TOKEN and i["ltp"] == pytest.approx(24000.5) and i["exchange_ts"] == ts
    assert kite.parse_binary(b"\x00") == []  # heartbeat


# ------------------------------------------------------------------ secrets
def test_secrets_file_private_and_token_expiry(tmp_path, monkeypatch):
    monkeypatch.setenv("EDGE_SECRETS", str(tmp_path / "secrets"))
    for v in ("KITE_API_KEY", "KITE_API_SECRET", "KITE_ACCESS_TOKEN"):
        monkeypatch.delenv(v, raising=False)
    kite.save_secrets(api_key="abc123xyz", api_secret="s3cret")
    f = tmp_path / "secrets" / "kite.json"
    assert stat.S_IMODE(os.stat(f).st_mode) == 0o600
    assert stat.S_IMODE(os.stat(f.parent).st_mode) == 0o700
    ok, why = LiveFeed.credentials_ready()
    assert not ok and "logged in" in why.lower()
    kite.save_secrets(access_token="tok", token_issued_at=datetime.now(IST).isoformat(), user_id="AB1234")
    assert LiveFeed.credentials_ready()[0]
    # issued yesterday 08:00 -> expired at today's 06:00
    y = (datetime.now(IST) - timedelta(days=1)).replace(hour=8)
    assert not kite.token_fresh({"access_token": "t", "token_issued_at": y.isoformat()}) or datetime.now(IST).hour < 6
    kite.clear_token()
    s = kite.load_secrets()
    assert "access_token" not in s and "user_id" not in s and s["api_key"] == "abc123xyz"
    assert kite.mask("abc123xyz") == "abc•••xyz"


def test_checksum_matches_kite_formula(monkeypatch):
    seen = {}
    rest = kite.KiteREST("key")
    monkeypatch.setattr(rest, "_req", lambda m, p, data=None, **k: seen.update(data) or {"access_token": "AT"})
    rest.generate_session("req", "sec")
    import hashlib
    assert seen["checksum"] == hashlib.sha256(b"keyreqsec").hexdigest() and rest.access_token == "AT"


def test_resolve_tokens_handles_renames():
    inst = [{"tradingsymbol": "ETERNAL", "segment": "NSE", "instrument_type": "EQ", "instrument_token": "1"},
            {"tradingsymbol": "RELIANCE", "segment": "NSE", "instrument_type": "EQ", "instrument_token": "2"}]
    tok, names, missing = kite.resolve_tokens(inst, ["ZOMATO", "RELIANCE", "NOPE"])
    assert tok == {"ZOMATO": 1, "RELIANCE": 2} and names["ZOMATO"] == "ETERNAL" and missing == ["NOPE"]


# ------------------------------------------------------------------ LiveFeed with fakes
class FakeRest:
    def __init__(self, syms):
        self.syms = syms

    def profile(self):
        return {"user_id": "AB1234", "user_name": "Test"}

    def instruments(self, exchange="NSE"):
        return [{"tradingsymbol": s, "segment": "NSE", "instrument_type": "EQ", "instrument_token": str(100 + i)}
                for i, s in enumerate(self.syms)]

    def historical(self, token, interval, start, end):
        out, d = [], start.date()
        while d <= end.date():
            if d.weekday() < 5:
                for k in range(75):
                    ts = slot_start(d, k)
                    if start <= ts and ts + timedelta(minutes=5) <= end + timedelta(seconds=1):
                        p = 1000 + token + k * 0.1
                        out.append(Bar(ts, p, p + 1, p - 1, p + 0.5, 1000 + k))
            d += timedelta(days=1)
        return out


class FakeTicker:
    def __init__(self, *a):
        self.connected = False

    def start(self):
        self.connected = True

    def stop(self):
        self.connected = False


def test_live_feed_warms_up_and_builds_bars(tmp_path, monkeypatch):
    monkeypatch.setenv("EDGE_SECRETS", str(tmp_path))
    kite.save_secrets(api_key="k", access_token="t", token_issued_at=datetime.now(IST).isoformat())
    syms = ["RELIANCE", "TCS"]
    logs = []
    feed = LiveFeed(syms, rest=FakeRest(syms), ticker_factory=lambda *a: FakeTicker(), log=lambda l, m: logs.append(m))
    got = {}
    feed.prepare(lambda s: TradingCore(Config(), s, mode="paper", quote_fn=feed.quote), lambda c: got.update(core=c))
    for _ in range(200):
        if "core" in got or feed.status == "error":
            break
        time.sleep(0.05)
    assert feed.status == "ready", feed.error
    core = got["core"]
    assert set(core.symbols) == set(syms) and not core.trading_enabled
    assert len(core.state["RELIANCE"].daily) == 15 and len(core.state["RELIANCE"].slot_hist[0]) == 20  # history warmed
    # ticks inside one slot -> one bar with OHLC and volume from cumulative-volume deltas
    d = date.today()
    t0 = slot_start(d, 10)
    feed.live_from = t0
    tok = feed.tokens["RELIANCE"]
    for sec, px, vol in [(5, 100.0, 1000), (60, 102.0, 1500), (200, 99.0, 1800), (290, 101.0, 2000)]:
        feed.on_ticks([{"token": tok, "ltp": px, "volume": vol, "exchange_ts": (t0 + timedelta(seconds=sec)).timestamp(),
                        "bids": [(10, 100.9, 1)], "asks": [(10, 101.1, 1)]}])
    bars, idx = feed.bars_for_slot(t0)
    b = bars["RELIANCE"]
    assert (b.o, b.h, b.l, b.c, b.v) == (100.0, 102.0, 99.0, 101.0, 1000)
    # TCS and the index had no ticks in this window: flat bars at the last close keep slots aligned
    assert bars["TCS"].source == "filled" and bars["TCS"].v == 0 and bars["TCS"].o == bars["TCS"].c
    assert idx is not None and idx.source == "filled"
    q = feed.quote("RELIANCE", 101.0)
    assert q["source"] == "live" and q["spread_pct"] == pytest.approx(0.2 / 101.0 * 100)
    # ticks in the closing auction are ignored
    feed.on_ticks([{"token": tok, "ltp": 500.0, "volume": 9000,
                    "exchange_ts": datetime.combine(d, datetime.min.time(), IST).replace(hour=15, minute=31).timestamp()}])
    assert "RELIANCE" not in feed.builder.cur or feed.builder.cur["RELIANCE"].c != 500.0
    feed.stop()


def test_engine_live_mode_without_login_stays_safe(tmp_path, monkeypatch):
    monkeypatch.setenv("EDGE_SECRETS", str(tmp_path / "s"))
    for v in ("KITE_API_KEY", "KITE_API_SECRET", "KITE_ACCESS_TOKEN"):
        monkeypatch.delenv(v, raising=False)
    from edge import db
    from edge.engine import Engine
    con = db.connect(tmp_path / "e.db")
    db.put_state(con, "feed", "kite")
    eng = Engine(con)
    assert eng.feed == "kite" and eng.ledger == "paper" and eng.live.status == "error"
    eng.live_step()
    snap = eng.snapshot()
    assert snap["feed"] == "KITE LIVE" and snap["progress"] is None
    cl = {c["id"]: c for c in eng.checklist()}
    assert cl["kite_token"]["status"] == "fail"
    with pytest.raises(RuntimeError):
        eng._dispatch("start", {})
    eng._dispatch("set_feed", {"feed": "mock"})
    assert eng.feed == "mock" and eng.ledger == "replay" and eng.market is not None


def test_ledger_migration_moves_old_mock_trades(tmp_path):
    import sqlite3
    from edge import db
    p = tmp_path / "m.db"
    con = db.connect(p)
    con.execute("DELETE FROM state WHERE key='schema_ledgers'")
    con.execute("INSERT INTO trades(ledger,run_id,symbol,strategy,direction,entry_ts,exit_ts,qty,entry,exit,pnl,r_mult,cost_to_r,exit_reason,json)"
                " VALUES('paper','paper','X','S',1,'a','b',1,1,1,0,0,0,'r','{}')")
    con.close()
    con = db.connect(p)
    assert con.execute("SELECT ledger FROM trades").fetchone()[0] == "replay"
    con.execute("UPDATE trades SET ledger='paper'")
    con = db.connect(p)  # runs once only: later live-data paper trades are left alone
    assert con.execute("SELECT ledger FROM trades").fetchone()[0] == "paper"


def test_ticker_reconnects_when_kite_goes_silent():
    """A half-open connection (no frames, no heartbeat) must be dropped and redialled quickly."""
    import asyncio
    import threading
    import websockets
    conns = []
    ready = threading.Event()
    box = {}

    async def handler(ws):
        conns.append(1)
        await ws.recv()  # subscribe
        await ws.recv()  # mode
        ts = int(time.time())
        await ws.send(_frame(_full_packet(5, 10.0, 100, ts, 9.9, 10.1)))
        await asyncio.sleep(30)  # then silence

    async def serve():
        async with websockets.serve(handler, "127.0.0.1", 0) as srv:
            box["port"] = srv.sockets[0].getsockname()[1]
            ready.set()
            await asyncio.sleep(12)

    th = threading.Thread(target=lambda: asyncio.run(serve()), daemon=True)
    th.start()
    assert ready.wait(5)
    got, logs = [], []
    t = kite.KiteTicker("k", "t", [5], got.extend, url=f"ws://127.0.0.1:{box['port']}", log=lambda l, m: logs.append(m), silence_s=1.0)
    t.start()
    deadline = time.time() + 8
    while time.time() < deadline and len(conns) < 2:
        time.sleep(0.1)
    t.stop()
    assert len(conns) >= 2, logs
    assert got and got[0]["token"] == 5
    assert any("disconnected" in m for m in logs)


def test_restart_stream_keeps_session(tmp_path, monkeypatch):
    monkeypatch.setenv("EDGE_SECRETS", str(tmp_path))
    kite.save_secrets(api_key="k", access_token="t1", token_issued_at=datetime.now(IST).isoformat())
    made = []

    class T(FakeTicker):
        def __init__(self, *a):
            super().__init__(*a)
            self.tok = a[1]
            self.started = False
            made.append(self)

        def start(self):
            self.started = self.connected = True

        def alive(self):
            return self.started

    feed = LiveFeed(["RELIANCE"], rest=FakeRest(["RELIANCE"]), ticker_factory=lambda *a: T(*a))
    feed.tokens = {"RELIANCE": 100}
    feed.status = "ready"
    feed.ticker = T("k", "t1", [100], None)
    feed.ticker.start()
    kite.save_secrets(access_token="t2")
    feed.restart_stream()
    assert made[-1].tok == "t2" and made[-1].started and made[-2].connected is False
    # watchdog: a dead stream thread is restarted
    made[-1].started = False
    n = len(made)
    feed.watchdog()
    assert len(made) == n + 1
