"""SQLite persistence (spec §13.1). WAL mode so the engine writes while the UI reads.
The UI never mutates positions: it only inserts rows into `commands`."""
from __future__ import annotations

import json
import os
import sqlite3
import time
from pathlib import Path

DB_PATH = Path(os.environ.get("EDGE_DB", Path(__file__).resolve().parent.parent / "data" / "edge.db"))

SCHEMA = """
CREATE TABLE IF NOT EXISTS state (key TEXT PRIMARY KEY, json TEXT NOT NULL, updated REAL NOT NULL);
CREATE TABLE IF NOT EXISTS commands (id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, cmd TEXT, args TEXT,
    status TEXT DEFAULT 'new', result TEXT);
CREATE TABLE IF NOT EXISTS trades (id INTEGER PRIMARY KEY AUTOINCREMENT, ledger TEXT, run_id TEXT, symbol TEXT,
    strategy TEXT, direction INTEGER, entry_ts TEXT, exit_ts TEXT, qty INTEGER, entry REAL, exit REAL,
    pnl REAL, r_mult REAL, cost_to_r REAL, exit_reason TEXT, json TEXT);
CREATE INDEX IF NOT EXISTS ix_trades_ledger ON trades(ledger, exit_ts);
CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, wall REAL, level TEXT, kind TEXT, msg TEXT);
CREATE TABLE IF NOT EXISTS kill_events (id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, wall REAL, action TEXT,
    reason TEXT, typed_reset TEXT);
CREATE TABLE IF NOT EXISTS configs (version TEXT PRIMARY KEY, ts REAL, json TEXT, frozen INTEGER DEFAULT 0,
    signed_off_by TEXT, note TEXT);
CREATE TABLE IF NOT EXISTS research_log (id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, title TEXT, hypothesis TEXT,
    grid TEXT, pass_criteria TEXT, config_version TEXT, run_id TEXT, holdout_views INTEGER DEFAULT 0, status TEXT);
CREATE TABLE IF NOT EXISTS runs (id TEXT PRIMARY KEY, ts REAL, kind TEXT, status TEXT, progress REAL,
    config_version TEXT, summary TEXT, result TEXT);
CREATE TABLE IF NOT EXISTS signals (id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, ledger TEXT, symbol TEXT,
    strategy TEXT, status TEXT, reason TEXT, json TEXT);
"""


def connect(path: Path | str | None = None) -> sqlite3.Connection:
    p = Path(path or DB_PATH)
    p.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(p, timeout=10, check_same_thread=False, isolation_level=None)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA synchronous=NORMAL")
    con.executescript(SCHEMA)
    _migrate(con)
    return con


def _migrate(con) -> None:
    # v2: mock-replay trades move from the "paper" ledger to "replay"; "paper" is now live-data paper trading
    if get_state(con, "schema_ledgers") != 2:
        con.execute("UPDATE trades SET ledger='replay', run_id='replay' WHERE ledger='paper'")
        put_state(con, "schema_ledgers", 2)


def put_state(con, key: str, value) -> None:
    con.execute("INSERT INTO state(key,json,updated) VALUES(?,?,?) ON CONFLICT(key) DO UPDATE SET json=excluded.json, updated=excluded.updated",
                (key, json.dumps(value, default=_default), time.time()))


def get_state(con, key: str, default=None):
    r = con.execute("SELECT json, updated FROM state WHERE key=?", (key,)).fetchone()
    if not r:
        return default
    return json.loads(r["json"])


def state_age(con, key: str) -> float | None:
    r = con.execute("SELECT updated FROM state WHERE key=?", (key,)).fetchone()
    return None if not r else time.time() - r["updated"]


def send_command(con, cmd: str, args: dict | None = None) -> int:
    cur = con.execute("INSERT INTO commands(ts,cmd,args) VALUES(?,?,?)", (time.time(), cmd, json.dumps(args or {})))
    return cur.lastrowid


def take_commands(con) -> list[sqlite3.Row]:
    rows = con.execute("SELECT * FROM commands WHERE status='new' ORDER BY id").fetchall()
    return rows


def finish_command(con, cid: int, status: str, result: str = ""):
    con.execute("UPDATE commands SET status=?, result=? WHERE id=?", (status, result, cid))


def insert_trade(con, ledger: str, run_id: str, t: dict):
    con.execute("""INSERT INTO trades(ledger,run_id,symbol,strategy,direction,entry_ts,exit_ts,qty,entry,exit,pnl,r_mult,
                   cost_to_r,exit_reason,json) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (ledger, run_id, t["symbol"], t["strategy"], t["direction"], t["entry_ts"], t["exit_ts"], t["qty"],
                 t["entry"], t["exit"], t["pnl"], t["r_mult"], t["cost_to_r"], t["exit_reason"], json.dumps(t, default=_default)))


def log_event(con, ts: str, level: str, kind: str, msg: str):
    con.execute("INSERT INTO events(ts,wall,level,kind,msg) VALUES(?,?,?,?,?)", (ts, time.time(), level, kind, msg))


def _default(o):
    if isinstance(o, float) and o != o:
        return None
    if hasattr(o, "isoformat"):
        return o.isoformat()
    if isinstance(o, set):
        return list(o)
    try:
        import numpy as np
        if isinstance(o, np.generic):
            return o.item()
    except Exception:
        pass
    return str(o)
