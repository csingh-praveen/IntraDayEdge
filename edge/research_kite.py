"""Strategy study on REAL Kite 5-minute history (runs on your Mac, data stays there).

    python -m edge.research_kite            # fetch/cached history, run all variants, write a report

* Downloads ~200 calendar days of 5-minute candles for the universe + NIFTY 50 using your
  Kite login (cached in <EDGE_HOME>/cache, never committed or shared).
* Replays them through the same TradingCore the paper engine uses, for the frozen config and
  a set of rule/parameter variants.
* Guards against curve-fitting: variants are ranked on the first 60% of sessions (in-sample)
  and judged on the last 40% (out-of-sample), plus a 2x cost stress.
* Also summarises the live paper sessions recorded in the signals table.
Writes <EDGE_HOME>/research/kite_study_<date>.md and .json.
"""
from __future__ import annotations

import json
import os
import pickle
import sys
import time
from collections import Counter, defaultdict
from datetime import date, datetime, time as dtime, timedelta
from pathlib import Path

from . import db
from .backtest import WARMUP, breakdown, metrics
from .config import Config
from .core import TradingCore
from .data import IST, Bar, Session
from .kite import NIFTY50_TOKEN, KiteREST, load_secrets, resolve_tokens, secrets_dir, token_fresh
from .universe import BY_SYMBOL, INDEX_SYMBOL, UNIVERSE

SLOTS = 75
OPEN = dtime(9, 15)


def home() -> Path:
    return secrets_dir().parent


# ------------------------------------------------------------------ data
def fetch_history(cal_days: int = 200, refresh: bool = False) -> dict[str, list[Bar]]:
    cache = home() / "cache" / f"kite_5m_{date.today()}.pkl"
    if cache.exists() and not refresh:
        return pickle.loads(cache.read_bytes())
    s = load_secrets()
    if not token_fresh(s):
        raise SystemExit("Kite login needed: open the app's Market Data page and log in, then run again.")
    rest = KiteREST(s["api_key"], s["access_token"])
    syms = [u.symbol for u in UNIVERSE]
    tokens, names, missing = resolve_tokens(rest.instruments("NSE"), syms)
    tokens[INDEX_SYMBOL] = NIFTY50_TOKEN
    end = datetime.now(IST).replace(second=0, microsecond=0)
    out: dict[str, list[Bar]] = {}
    for sym, tok in tokens.items():
        bars: list[Bar] = []
        start = end - timedelta(days=cal_days)
        while start < end:  # Kite allows ~100 days of 5-minute data per request
            stop = min(start + timedelta(days=90), end)
            bars += rest.historical(tok, "5minute", start, stop)
            start = stop + timedelta(seconds=1)
        out[sym] = sorted({b.ts: b for b in bars if OPEN <= b.ts.time() < dtime(15, 30)}.values(), key=lambda b: b.ts)
        print(f"  {sym:12s} {len(out[sym]):6d} bars", flush=True)
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_bytes(pickle.dumps(out))
    if missing:
        print("  not found on NSE:", ", ".join(missing))
    return out


class HistMarket:
    """Real bars in the MockMarket interface; every session has all 75 slots (gaps carry the last close)."""

    def __init__(self, data: dict[str, list[Bar]]):
        by = defaultdict(lambda: defaultdict(dict))
        for sym, bars in data.items():
            for b in bars:
                by[sym][b.ts.date()][b.ts] = b
        idx_days = [d for d, m in by[INDEX_SYMBOL].items() if len(m) >= 60]
        self.days = sorted(d for d in idx_days if d.weekday() < 5)
        self.sessions: dict[str, dict[date, Session]] = {}
        for sym in data:
            last = None
            self.sessions[sym] = {}
            for d in self.days:
                m = by[sym].get(d, {})
                lst = []
                for k in range(SLOTS):
                    ts = datetime.combine(d, OPEN, IST) + timedelta(minutes=5 * k)
                    b = m.get(ts)
                    if b is None:
                        c = last.c if last else (next(iter(m.values())).o if m else None)
                        if c is None:
                            continue
                        b = Bar(ts, c, c, c, c, 0.0, source="filled")
                    lst.append(b)
                    last = b
                if len(lst) == SLOTS:
                    self.sessions[sym][d] = Session(d, sym, lst)

    def session(self, symbol: str, d: date):
        return self.sessions.get(symbol, {}).get(d)

    def quote(self, symbol: str, price: float) -> dict:
        bps = BY_SYMBOL[symbol].spread_bps if symbol in BY_SYMBOL else 1.0
        half = price * bps / 2 / 1e4
        return {"bid": price - half, "ask": price + half, "ltp": price, "spread_pct": bps / 100}


def run(cfg: Config, mkt: HistMarket) -> TradingCore:
    """Like the paper engine, but an operator resets the kill switch and monthly/weekly locks each
    morning, so one bad week does not hide how a rule performs afterwards. Hits are counted."""
    syms = [s for s in (u.symbol for u in UNIVERSE) if s in mkt.sessions]
    core = TradingCore(cfg, syms, mode="backtest", quote_fn=mkt.quote)
    core.limit_hits = Counter()
    for di, d in enumerate(mkt.days):
        core.trading_enabled = di >= WARMUP
        if core.kill["tripped"]:
            core.limit_hits[core.kill["reason"].split(" (")[0][:40]] += 1
            core.reset_kill("RESET")
        if core.acct.month_locked or core.acct.week_locked:
            core.limit_hits["monthly/weekly loss lock"] += 1
            core.acct.month_locked = core.acct.week_locked = False
            core.acct.month_start = core.acct.week_start = core.acct.equity
        core.start_session(d)
        sess = {s: mkt.session(s, d) for s in syms}
        idx = mkt.session(INDEX_SYMBOL, d)
        if idx is None:
            continue
        for k in range(SLOTS):
            core.on_slot({s: ss.bars[k] for s, ss in sess.items() if ss}, idx.bars[k])
    core.end_session()
    return core


# ------------------------------------------------------------------ variants
def _patch(base: dict, patch: dict) -> Config:
    d = json.loads(json.dumps(base))
    for sec, kv in patch.items():
        d[sec].update(kv)
    return Config.from_dict(d)


VARIANTS = {
    "current": ("Your frozen config", {}),
    "v63": ("Strict V6.3 limits", {"risk": {"stop_max_atr": 1.0, "max_aggregate_risk_pct": 0.75, "cost_to_r_max": 0.20}}),
    "rvol12": ("ORB volume rule RVOL > 1.2 (from 1.5)", {"orb_breakout": {"rvol_min": 1.2}, "orb_retest": {"rvol_min": 1.2}}),
    "rvol10": ("ORB volume rule RVOL > 1.0", {"orb_breakout": {"rvol_min": 1.0}, "orb_retest": {"rvol_min": 1.0}}),
    "stop20": ("Widest stop 2.0x ATR (from 1.5)", {"risk": {"stop_max_atr": 2.0}}),
    "part2": ("Size cap 2% of slot volume (from 1%)", {"risk": {"participation_pct": 2.0}}),
    "noidx": ("No NIFTY-direction filter", {"filters": {"use_index_align": False}}),
    "longonly": ("Long only", {"filters": {"allow_shorts": False}}),
    "vc09": ("VWAP pullback volume <= 0.9x impulse (from 0.75)", {"vwap": {"vol_contraction": 0.9}}),
    "t15": ("Target 1.5R (from 2R)", {"exits": {"target_r": 1.5}}),
    "t25": ("Target 2.5R", {"exits": {"target_r": 2.5}}),
    "be": ("Move stop to breakeven at +1R", {"exits": {"mode": "BREAKEVEN"}}),
    "trail": ("Partial at 1.5R + trail", {"exits": {"mode": "PARTIAL_TRAIL"}}),
    "notime": ("No 8-bar time stop", {"exits": {"time_stop_enabled": False}}),
    "orbonly": ("ORB strategies only", {"vwap": {"enabled": False}}),
    "vwaponly": ("VWAP pullback only", {"orb_breakout": {"enabled": False}, "orb_retest": {"enabled": False}}),
}
COMBOS = {
    "comboA": ("RVOL 1.2 + stop 2.0x", ["rvol12", "stop20"]),
    "comboB": ("RVOL 1.2 + stop 2.0x + long only", ["rvol12", "stop20", "longonly"]),
    "comboC": ("RVOL 1.2 + stop 2.0x + size 2%", ["rvol12", "stop20", "part2"]),
    "orblong": ("ORB breakout only, long only", ["_orbbo", "longonly"]),
    "comboD": ("RVOL 1.2 + stop 2.0x + breakeven at 1R", ["rvol12", "stop20", "be"]),
}


VARIANTS["_orbbo"] = ("(internal)", {"orb_retest": {"enabled": False}, "vwap": {"enabled": False}})


def _merge(*patches):
    out: dict = {}
    for p in patches:
        for sec, kv in p.items():
            out.setdefault(sec, {}).update(kv)
    return out


def _summ(trades, eq0):
    m = metrics(trades, eq0, n_boot=2000)
    keep = ("trades", "expectancy_r", "win_rate", "profit_factor", "net_pnl", "max_dd_pct", "ci_low", "sharpe", "avg_cost_to_r", "sessions")
    return {k: m.get(k, 0) for k in keep}


def study(cal_days: int = 200) -> dict:
    con = db.connect()
    active = db.get_state(con, "active_config")
    base = Config.from_dict(active).to_dict() if active else Config().to_dict()
    print("Fetching Kite history…", flush=True)
    mkt = HistMarket(fetch_history(cal_days))
    tdays = mkt.days[WARMUP:]
    if len(tdays) < 30:
        raise SystemExit(f"Only {len(tdays)} tradable sessions of history; need 30+")
    split = tdays[int(len(tdays) * 0.6)]
    eq0 = base["risk"]["starting_equity"]
    variants = dict(VARIANTS)
    variants.pop("_orbbo", None)
    for k, (label, parts) in COMBOS.items():
        variants[k] = (label, _merge(*[VARIANTS[p][1] for p in parts]))
    res = {}
    for key, (label, patch) in variants.items():
        t0 = time.time()
        cfg = _patch(base, patch)
        core = run(cfg, mkt)
        trades = [p.to_dict() for p in core.closed]
        # 2x cost stress on the SAME trades: pay each trade's friction a second time (in R and rupees)
        stress = [dict(t, r_mult=t["r_mult"] - t["cost_to_r"], pnl=t["pnl"] - t["cost_to_r"] * abs(t.get("r_ps", 0) * t.get("qty", 0)))
                  for t in trades]
        ins = [t for t in trades if t["exit_ts"][:10] < str(split)]
        oos = [t for t in trades if t["exit_ts"][:10] >= str(split)]
        diag = Counter()
        for ds in core.daily_stats:
            diag.update(ds.get("diag", {}))
        worst = min((ds["pnl"] for ds in core.daily_stats[WARMUP:]), default=0)
        res[key] = {"label": label, "patch": patch, "all": _summ(trades, eq0), "is": _summ(ins, eq0), "oos": _summ(oos, eq0),
                    "stress_2x": _summ([t for t in stress if t["exit_ts"][:10] >= str(split)], eq0),
                    "worst_day_pct": worst / eq0 * 100, "limit_hits": dict(core.limit_hits),
                    "by_strategy": {k: {"trades": v["trades"], "expectancy_r": v["expectancy_r"]} for k, v in breakdown(trades, lambda t: t["strategy"]).items()},
                    "by_side": {k: {"trades": v["trades"], "expectancy_r": v["expectancy_r"]} for k, v in breakdown(trades, lambda t: "LONG" if t["direction"] > 0 else "SHORT").items()},
                    "top_blocks": [(k, n) for k, n in diag.most_common(8) if not k.startswith("_")][:6]}
        print(f"  {key:9s} trades {len(trades):4d}  OOS exp {res[key]['oos']['expectancy_r']:+.3f}R  ({time.time() - t0:.0f}s)", flush=True)
    out = {"generated": datetime.now(IST).isoformat(), "config_version": Config.from_dict(base).version(),
           "history": [str(mkt.days[0]), str(mkt.days[-1])], "sessions": len(tdays), "split": str(split),
           "results": res, "live": live_review(con)}
    d = home() / "research"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"kite_study_{date.today()}.json").write_text(json.dumps(out, indent=1, default=str))
    (d / f"kite_study_{date.today()}.md").write_text(report_md(out))
    print(f"Report: {d / f'kite_study_{date.today()}.md'}")
    return out


def live_review(con) -> dict:
    rows = con.execute("SELECT ts, strategy, status, reason, json FROM signals WHERE ledger='paper'").fetchall()
    days = defaultdict(lambda: {"setups": 0, "accepted": 0, "blocks": Counter()})
    for r in rows:
        dd = days[(r["ts"] or "")[:10]]
        dd["setups"] += 1
        if r["status"] == "accepted":
            dd["accepted"] += 1
        elif r["status"] == "rejected":
            dd["blocks"]["risk: " + (r["reason"] or "").split("(")[0].strip()] += 1
        else:
            for f in json.loads(r["json"]).get("failed") or []:
                dd["blocks"][f"{r['strategy']} · {f}"] += 1
    trades = con.execute("SELECT COUNT(*) FROM trades WHERE ledger='paper'").fetchone()[0]
    return {"paper_trades": trades, "days": {k: {"setups": v["setups"], "accepted": v["accepted"], "blocks": v["blocks"].most_common(8)} for k, v in sorted(days.items())}}


def report_md(o: dict) -> str:
    R = o["results"]
    L = [f"# Strategy study on real Kite data ({o['generated'][:10]})", "",
         f"History {o['history'][0]} → {o['history'][1]} · {o['sessions']} tradable sessions · in-sample before {o['split']}, out-of-sample after · config {o['config_version']}", "",
         "| Variant | Trades | IS exp R | OOS trades | OOS exp R | OOS PF | OOS win% | OOS max DD % | Worst day % | Loss-limit hits | OOS exp R at 2x costs |", "|---|---|---|---|---|---|---|---|---|---|---|"]
    for k, r in sorted(R.items(), key=lambda kv: -kv[1]["oos"]["expectancy_r"]):
        o_ = r["oos"]
        L.append(f"| {r['label']} | {r['all']['trades']} | {r['is']['expectancy_r']:+.3f} | {o_['trades']} | {o_['expectancy_r']:+.3f} | {o_['profit_factor']:.2f} | {o_['win_rate']:.0f} | {o_['max_dd_pct']:.2f} | {r['worst_day_pct']:.2f} | {sum(r['limit_hits'].values())} | "
                 + f"{r['stress_2x']['expectancy_r']:+.3f}" + " |")
    L += ["", "## What blocked trades (frozen config, all sessions)"] + [f"- {k}: {n}" for k, n in R["current"]["top_blocks"]]
    L += ["", "## Live paper sessions"] + [f"- {d}: {v['setups']} setups, {v['accepted']} accepted; top blocks: " + ", ".join(f"{k} {n}" for k, n in v["blocks"][:5]) for d, v in o["live"]["days"].items()]
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    study(int(sys.argv[1]) if len(sys.argv) > 1 else 200)
