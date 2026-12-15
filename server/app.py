"""Web UI + API server (FastAPI). Reads engine state from SQLite and sends commands
through the `commands` table. Research jobs (backtest, walk-forward, ablations) run in a
separate worker process so the dashboard stays responsive.

    uvicorn server.app:app --port 8765
"""
from __future__ import annotations

import asyncio
import os
import signal
import threading
import csv
import io
import json
import time
import uuid
from concurrent.futures import ProcessPoolExecutor
from datetime import date
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from edge import db
from edge.backtest import ABLATIONS, WF_GRID
from edge import kite
from edge.broker import LiveOrderGateway
from edge.config import Config
from edge.health import strategy_health
from edge.universe import UNIVERSE

ROOT = Path(__file__).resolve().parent.parent
UI = ROOT / "ui"
app = FastAPI(title="IntraDay Edge", docs_url="/api/docs")
con = db.connect()
pool: ProcessPoolExecutor | None = None

PRESETS = {
    "tuned": {"label": "Tuned defaults (starting points to test †)", "patch": {}},
    "spec_v63": {"label": "V6.3 spec values (strict: very few trades)",
                 "patch": {"risk": {"stop_max_atr": 1.0, "max_aggregate_risk_pct": 0.75, "cost_to_r_max": 0.20}}},
    "orb_long": {"label": "ORB breakout only, long only (best on real data so far †)",
                 "patch": {"orb_retest": {"enabled": False}, "vwap": {"enabled": False}, "filters": {"allow_shorts": False}}},
    "research_wide": {"label": "Research: wider stops (2× ATR)", "patch": {"risk": {"stop_max_atr": 2.0}}},
    "conservative": {"label": "Conservative: long-only, 0.15% risk",
                     "patch": {"risk": {"risk_per_trade_pct": 0.15, "max_positions": 2}, "filters": {"allow_shorts": False}}},
}


def _pool():
    global pool
    if pool is None:
        pool = ProcessPoolExecutor(max_workers=1)
    return pool


def active_config() -> Config:
    d = db.get_state(con, "active_config")
    return Config.from_dict(d) if d else Config()


def _deep_merge(base: dict, patch: dict) -> dict:
    for k, v in patch.items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            _deep_merge(base[k], v)
        else:
            base[k] = v
    return base


# ------------------------------------------------------------------ engine state
@app.get("/api/state")
def get_state():
    snap = db.get_state(con, "engine") or {}
    hb = db.get_state(con, "heartbeat")
    age = db.state_age(con, "heartbeat")
    snap["heartbeat_age"] = age
    snap["engine_up"] = age is not None and age < active_config().engine.heartbeat_alert_s
    return snap


@app.get("/api/stream")
async def stream(request: Request):
    async def gen():
        last = None
        while True:
            if await request.is_disconnected():
                break
            s = get_state()
            payload = json.dumps(s, default=db._default)
            if payload != last:
                yield f"data: {payload}\n\n"
                last = payload
            else:
                yield ": keepalive\n\n"
            await asyncio.sleep(0.7)
    return StreamingResponse(gen(), media_type="text/event-stream")


@app.get("/api/charts/{symbol}")
def chart(symbol: str):
    charts = db.get_state(con, "charts", {})
    if symbol not in charts:
        raise HTTPException(404, "no bars yet")
    data = charts[symbol]
    snap = db.get_state(con, "engine") or {}
    marks = [p for p in snap.get("positions", []) + snap.get("closed_today", []) if p["symbol"] == symbol]
    data["trades"] = marks
    return data


@app.get("/api/symbols")
def symbols():
    return [{"symbol": i.symbol, "name": i.name, "sector": i.sector, "fno": i.fno, "index": i.index, "beta": i.beta} for i in UNIVERSE]


@app.post("/api/command")
async def command(req: Request):
    body = await req.json()
    cmd = body.get("cmd")
    allowed = {"start", "pause", "kill", "reset_kill", "confirm_reconcile", "set_speed", "close_position",
               "override", "reload_config", "reset_paper", "set_feed", "kite_reconnect"}
    if cmd not in allowed:
        raise HTTPException(400, "unknown command")
    cid = db.send_command(con, cmd, body.get("args") or {})
    for _ in range(40):  # wait up to ~4s for the engine to pick it up
        r = con.execute("SELECT status,result FROM commands WHERE id=?", (cid,)).fetchone()
        if r and r["status"] != "new":
            if r["status"] == "error":
                raise HTTPException(409, r["result"])
            return {"ok": True, "result": r["result"]}
        await asyncio.sleep(0.1)
    raise HTTPException(503, "Engine did not respond. Is the engine process running?")


@app.get("/api/events")
def events(limit: int = 200, level: str | None = None):
    q = "SELECT * FROM events" + (" WHERE level=?" if level else "") + " ORDER BY id DESC LIMIT ?"
    rows = con.execute(q, ((level, limit) if level else (limit,))).fetchall()
    return [dict(r) for r in rows]


@app.get("/api/kill_events")
def kill_events():
    return [dict(r) for r in con.execute("SELECT * FROM kill_events ORDER BY id DESC LIMIT 100")]


# ------------------------------------------------------------------ journal
def _trades(ledger: str, run_id: str | None = None):
    q = "SELECT json FROM trades WHERE ledger=?" + (" AND run_id=?" if run_id else "") + " ORDER BY exit_ts"
    return [json.loads(r["json"]) for r in con.execute(q, (ledger, run_id) if run_id else (ledger,))]


@app.get("/api/trades")
def trades(ledger: str = "paper", run_id: str | None = None):
    return _trades(ledger, run_id)


@app.get("/api/trades.csv")
def trades_csv(ledger: str = "paper"):
    """Tax-ready turnover / P&L export for CA review (§12)."""
    rows = _trades(ledger)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["trade_date", "symbol", "strategy", "side", "qty", "buy_value", "sell_value", "turnover",
                "gross_pnl", "charges", "net_pnl", "r_multiple", "entry_time", "exit_time", "exit_reason", "ledger"])
    for t in rows:
        d = t["direction"]
        buy = (t["entry"] if d > 0 else t["exit"]) * t["qty"]
        sell = (t["exit"] if d > 0 else t["entry"]) * t["qty"]
        w.writerow([t["exit_ts"][:10], t["symbol"], t["strategy"], "LONG" if d > 0 else "SHORT", t["qty"],
                    f"{buy:.2f}", f"{sell:.2f}", f"{buy + sell:.2f}", f"{t['pnl'] + t['charges']:.2f}",
                    f"{t['charges']:.2f}", f"{t['pnl']:.2f}", f"{t['r_mult']:.3f}", t["entry_ts"], t["exit_ts"],
                    t["exit_reason"], ledger])
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": f"attachment; filename=intraday_edge_{ledger}_pnl.csv"})


@app.get("/api/health")
def health(ledger: str = "paper"):
    return strategy_health(_trades(ledger))


@app.get("/api/report/eod")
def eod(day: str | None = None):
    from edge.backtest import breakdown, metrics
    rows = _trades((db.get_state(con, "engine") or {}).get("ledger", "replay"))
    if not rows:
        return {"day": day, "trades": []}
    day = day or rows[-1]["exit_ts"][:10]
    tr = [t for t in rows if t["exit_ts"][:10] == day]
    sig = db.get_state(con, "engine") or {}
    rej = {}
    for c in sig.get("candidates", []):
        if c["status"] in ("rejected", "filtered"):
            k = (c.get("reason") or c["status"]).split("(")[0].strip()
            rej[k] = rej.get(k, 0) + 1
    return {"day": day, "metrics": metrics(tr, active_config().risk.starting_equity, n_boot=500),
            "by_strategy": breakdown(tr, lambda t: t["strategy"]), "trades": tr,
            "slippage_vs_model": [{"symbol": t["symbol"], "entry_slip": t.get("entry_slip", 0)} for t in tr],
            "rejections": rej, "days": sorted({t["exit_ts"][:10] for t in rows})}


# ------------------------------------------------------------------ config
@app.get("/api/config")
def get_config():
    cfg = active_config()
    v = cfg.version()
    r = con.execute("SELECT frozen, signed_off_by, ts FROM configs WHERE version=?", (v,)).fetchone()
    return {"config": cfg.to_dict(), "version": v, "frozen": bool(r and r["frozen"]),
            "signed_off_by": r["signed_off_by"] if r else None, "presets": {k: v["label"] for k, v in PRESETS.items()}}


@app.put("/api/config")
async def put_config(req: Request):
    body = await req.json()
    base = active_config().to_dict()
    if "preset" in body:
        base = _deep_merge(Config().to_dict(), PRESETS[body["preset"]]["patch"])
    if "patch" in body:
        _deep_merge(base, body["patch"])
    cfg = Config.from_dict(base)
    if cfg.risk.cost_to_r_max > 0.25:
        raise HTTPException(400, "Cost-to-R gate is never relaxed above 0.25 (§11.3)")
    if cfg.live.enabled:
        raise HTTPException(400, "Live order placement cannot be enabled in this build (Phase P7 not implemented)")
    db.put_state(con, "active_config", cfg.to_dict())
    con.execute("INSERT OR IGNORE INTO configs(version,ts,json) VALUES(?,?,?)", (cfg.version(), time.time(), json.dumps(cfg.to_dict())))
    db.log_event(con, "", "info", "config", f"Config changed → {cfg.version()}")
    return get_config()


@app.post("/api/config/freeze")
async def freeze(req: Request):
    body = await req.json()
    who = (body.get("signed_off_by") or "").strip()
    if not who:
        raise HTTPException(400, "Sign-off name required")
    cfg = active_config()
    db.put_state(con, "active_config", cfg.to_dict())
    con.execute("INSERT OR IGNORE INTO configs(version,ts,json) VALUES(?,?,?)", (cfg.version(), time.time(), json.dumps(cfg.to_dict())))
    con.execute("UPDATE configs SET frozen=1, signed_off_by=?, note=? WHERE version=?", (who, body.get("note", ""), cfg.version()))
    db.log_event(con, "", "info", "config", f"Config {cfg.version()} frozen and signed off by {who}")
    return get_config()


@app.get("/api/configs")
def configs():
    return [dict(r) | {"json": None} for r in con.execute("SELECT version,ts,frozen,signed_off_by,note FROM configs ORDER BY ts DESC")]


# ------------------------------------------------------------------ research jobs
def _job(kind: str, run_id: str, cfg_dict: dict, opts: dict):
    """Runs in a worker process."""
    from edge import db as _db
    from edge.backtest import default_market, full_report, run_ablations, walk_forward
    from edge.config import Config as _C
    c = _db.connect()
    cfg = _C.from_dict(cfg_dict)

    def prog(i, n):
        c.execute("UPDATE runs SET progress=? WHERE id=?", (i / n, run_id))
    try:
        market = default_market(opts.get("days", 140), seed=opts.get("seed", 7))
        holdout_days = 30
        if kind == "backtest":
            prog(0.1, 1)
            rep = full_report(cfg, market)
            seg = opts.get("segment", "research")
            cutoff = str(market.days[-holdout_days])
            if seg == "research":
                rep["trades"] = [t for t in rep["trades"] if t["exit_ts"][:10] < cutoff]
            else:
                rep["trades"] = [t for t in rep["trades"] if t["exit_ts"][:10] >= cutoff]
            from edge.backtest import breakdown, metrics, pass_criteria, tod_bucket
            rep["metrics"] = metrics(rep["trades"], cfg.risk.starting_equity)
            for key, fn in [("by_strategy", lambda t: t["strategy"]), ("by_direction", lambda t: "LONG" if t["direction"] > 0 else "SHORT"),
                            ("by_gap", lambda t: t["gap_class"]), ("by_tod", tod_bucket), ("by_exit", lambda t: t["exit_reason"]),
                            ("by_regime", lambda t: t["regime"])]:
                rep[key] = breakdown(rep["trades"], fn)
            eq, run = [], cfg.risk.starting_equity
            for t in rep["trades"]:
                run += t["pnl"]
                eq.append({"t": t["exit_ts"], "v": run})
            rep["equity"] = eq
            rep["pass_criteria"] = pass_criteria(rep["metrics"], rep.get("stress_2x"))
            rep["segment"] = seg
            rep["holdout_from"] = cutoff
            c.execute("DELETE FROM trades WHERE ledger='backtest' AND run_id=?", (run_id,))
            for t in rep["trades"]:
                _db.insert_trade(c, "backtest", run_id, t)
            summary = {"trades": rep["metrics"]["trades"], "expectancy_r": rep["metrics"].get("expectancy_r", 0),
                       "pf": rep["metrics"].get("profit_factor", 0), "segment": seg}
        elif kind == "ablation":
            rep = {"rows": run_ablations(cfg, market, progress=prog)}
            summary = {"rows": len(rep["rows"])}
        elif kind == "walkforward":
            rep = walk_forward(cfg, market, progress=prog)
            summary = {"pbo": rep["pbo"], "oos_exp": rep["oos_metrics"].get("expectancy_r", 0), "folds": len(rep["folds"])}
        else:
            raise ValueError(kind)
        rep.pop("trades", None) if kind == "backtest" and len(rep.get("trades", [])) > 3000 else None
        c.execute("UPDATE runs SET status='done', progress=1, summary=?, result=? WHERE id=?",
                  (json.dumps(summary, default=_db._default), json.dumps(rep, default=_db._default), run_id))
    except Exception as e:  # noqa: BLE001
        import traceback
        c.execute("UPDATE runs SET status='error', summary=? WHERE id=?", (json.dumps({"error": str(e), "tb": traceback.format_exc()}), run_id))


@app.post("/api/research/run")
async def research_run(req: Request):
    body = await req.json()
    kind = body.get("kind", "backtest")
    if kind not in ("backtest", "ablation", "walkforward"):
        raise HTTPException(400, "kind must be backtest, ablation or walkforward")
    cfg = active_config()
    rlid = body.get("research_log_id")
    if not rlid:
        raise HTTPException(400, "Pre-register first: every run needs a Research Log entry (§11.1)")
    rl = con.execute("SELECT * FROM research_log WHERE id=?", (rlid,)).fetchone()
    if not rl:
        raise HTTPException(404, "research log entry not found")
    seg = body.get("segment", "research")
    flag = None
    if seg == "holdout":
        frozen = con.execute("SELECT frozen FROM configs WHERE version=?", (cfg.version(),)).fetchone()
        if not (frozen and frozen["frozen"]):
            raise HTTPException(409, "Holdout is locked until the configuration is frozen and signed off")
        views = rl["holdout_views"] or 0
        con.execute("UPDATE research_log SET holdout_views=? WHERE id=?", (views + 1, rlid))
        if views >= 1:
            flag = "Second look at the holdout: report flagged; a new Research Log entry is required"
    run_id = uuid.uuid4().hex[:10]
    con.execute("INSERT INTO runs(id,ts,kind,status,progress,config_version,summary) VALUES(?,?,?,?,?,?,?)",
                (run_id, time.time(), kind, "running", 0, cfg.version(), json.dumps({"segment": seg, "flag": flag})))
    con.execute("UPDATE research_log SET run_id=?, status='run' WHERE id=?", (run_id, rlid))
    _pool().submit(_job, kind, run_id, cfg.to_dict(), {"segment": seg})
    return {"run_id": run_id, "flag": flag}


@app.get("/api/runs")
def runs():
    return [dict(r) | {"summary": json.loads(r["summary"] or "{}"), "result": None}
            for r in con.execute("SELECT id,ts,kind,status,progress,config_version,summary FROM runs ORDER BY ts DESC LIMIT 50")]


@app.get("/api/runs/{run_id}")
def run(run_id: str):
    r = con.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone()
    if not r:
        raise HTTPException(404)
    d = dict(r)
    d["summary"] = json.loads(d["summary"] or "{}")
    d["result"] = json.loads(d["result"]) if d["result"] else None
    if d["result"] and d["kind"] == "backtest":
        d["result"]["trades"] = _trades("backtest", run_id)
    return d


@app.get("/api/research/log")
def research_log():
    return [dict(r) for r in con.execute("SELECT * FROM research_log ORDER BY id DESC")]


@app.post("/api/research/log")
async def add_research_log(req: Request):
    b = await req.json()
    if not (b.get("hypothesis") or "").strip():
        raise HTTPException(400, "Hypothesis required")
    cur = con.execute("INSERT INTO research_log(ts,title,hypothesis,grid,pass_criteria,config_version,status) VALUES(?,?,?,?,?,?,?)",
                      (time.time(), b.get("title", ""), b["hypothesis"], b.get("grid", ""),
                       b.get("pass_criteria", "OOS exp > +0.10R; CI low > 0; PF > 1.2; DD ≤ 10%; ≥300 trades; 2× cost ≥ 0"),
                       active_config().version(), "registered"))
    return {"id": cur.lastrowid}


@app.get("/api/research/meta")
def research_meta():
    return {"ablations": [{"id": a, "desc": d} for a, d, _ in ABLATIONS], "wf_grid": WF_GRID,
            "trial_count": con.execute("SELECT COUNT(*) FROM runs").fetchone()[0]}


# ------------------------------------------------------------------ Kite Connect (market data only)
def _local_only(req: Request):
    host = req.client.host if req.client else ""
    if host not in ("127.0.0.1", "::1", "localhost", "testclient"):
        raise HTTPException(403, "Kite credentials can only be managed from this computer")


def redirect_url(req: Request) -> str:
    port = req.url.port or 8765
    return f"http://127.0.0.1:{port}/api/kite/callback"


@app.get("/api/kite/status")
def kite_status(req: Request = None):
    s = kite.load_secrets()
    fresh = kite.token_fresh(s)
    snap = db.get_state(con, "engine") or {}
    detail = ("API key not set" if not s.get("api_key") else "API secret not set" if not s.get("api_secret") and not fresh
              else "Not logged in today" if not s.get("access_token") else "Login expired (resets 06:00 IST)" if not fresh else "ok")
    try:
        import websockets  # noqa: F401
        ws_lib = True
    except ImportError:
        ws_lib = False
    return {
        "api_key": kite.mask(s.get("api_key")), "has_secret": bool(s.get("api_secret")),
        "logged_in": fresh, "user_id": s.get("user_id") if fresh else None, "user_name": s.get("user_name") if fresh else None,
        "token_issued_at": s.get("token_issued_at"), "detail": detail,
        "from_env": [k for k in ("KITE_API_KEY", "KITE_API_SECRET", "KITE_ACCESS_TOKEN") if __import__("os").environ.get(k)],
        "secrets_file": str(kite._secrets_file()), "redirect_url": redirect_url(req) if req else "http://127.0.0.1:8765/api/kite/callback",
        "feed": snap.get("feed_mode", "mock"), "live": snap.get("live"), "websockets_installed": ws_lib,
    }


@app.post("/api/kite/credentials")
async def kite_credentials(req: Request):
    _local_only(req)
    b = await req.json()
    key, secret = (b.get("api_key") or "").strip(), (b.get("api_secret") or "").strip()
    if not key and not secret:
        raise HTTPException(400, "Enter the API key and/or API secret")
    if key and not key.isalnum():
        raise HTTPException(400, "The API key should be letters and digits only")
    cur = kite.load_secrets()
    if key and key != cur.get("api_key"):
        kite.clear_token()  # a token belongs to one API key
    kite.save_secrets(api_key=key or None, api_secret=secret or None)
    return {"ok": True, "api_key": kite.mask(key or cur.get("api_key")), "has_secret": bool(secret or cur.get("api_secret"))}


@app.get("/api/kite/login")
def kite_login(req: Request):
    _local_only(req)
    s = kite.load_secrets()
    if not s.get("api_key"):
        raise HTTPException(400, "Save your Kite API key first")
    return RedirectResponse(kite.KiteREST(s["api_key"]).login_url(), status_code=302)


def _callback_page(ok: bool, msg: str) -> HTMLResponse:
    color = "#16a34a" if ok else "#dc2626"
    import html as _h
    return HTMLResponse(f"""<!doctype html><meta charset="utf-8"><title>Kite login</title>
<body style="font-family:-apple-system,system-ui,sans-serif;background:#0b0f17;color:#e6e9ef;display:grid;place-items:center;height:100vh;margin:0">
<div style="max-width:440px;text-align:center"><div style="font-size:40px;color:{color}">{'✓' if ok else '✕'}</div>
<h2 style="margin:8px 0">{'Kite connected' if ok else 'Kite login failed'}</h2><p style="color:#9aa3b2">{_h.escape(msg)}</p>
<p><a href="/#data" style="color:#7c9cff">Back to IntraDay Edge</a></p></div>
{'<script>setTimeout(()=>location.href="/#data",1500)</script>' if ok else ''}</body>""", status_code=200 if ok else 400)


@app.get("/api/kite/callback")
def kite_callback(req: Request, request_token: str | None = None, status: str | None = None, action: str | None = None):
    _local_only(req)
    if status and status != "success" or not request_token:
        return _callback_page(False, "Zerodha did not return a login token. Try Log in to Kite again.")
    s = kite.load_secrets()
    if not s.get("api_key") or not s.get("api_secret"):
        return _callback_page(False, "Save your API key and API secret on the Market Data page first.")
    try:
        rest = kite.KiteREST(s["api_key"])
        d = rest.generate_session(request_token, s["api_secret"])
    except Exception as e:  # noqa: BLE001
        return _callback_page(False, str(e))
    from datetime import datetime
    kite.save_secrets(access_token=d["access_token"], token_issued_at=datetime.now(kite.IST).isoformat(),
                      token_date=str(datetime.now(kite.IST).date()), user_id=d.get("user_id"), user_name=d.get("user_name"))
    db.log_event(con, datetime.now(kite.IST).isoformat(), "success", "feed", f"Kite login OK for {d.get('user_id')} (token valid until 06:00 IST)")
    snap = db.get_state(con, "engine") or {}
    if snap.get("feed_mode") == "kite":
        db.send_command(con, "kite_reconnect", {})
    return _callback_page(True, f"Logged in as {d.get('user_name') or d.get('user_id')}. The token stays on this Mac and expires at 06:00 IST.")


@app.post("/api/kite/logout")
def kite_logout(req: Request):
    _local_only(req)
    kite.clear_token()
    return {"ok": True}


# ------------------------------------------------------------------ quit
@app.post("/api/shutdown")
def shutdown(req: Request):
    """Quit the whole app (engine + web UI) from the browser. Local requests only."""
    _local_only(req)
    snap = db.get_state(con, "engine") or {}
    hb = db.get_state(con, "heartbeat") or {}
    from datetime import datetime
    db.log_event(con, datetime.now(kite.IST).isoformat(), "warning", "engine",
                 f"Quit from the app ({len(snap.get('positions', []))} open paper position(s))")
    pid = hb.get("pid")
    if pid and pid != os.getpid():
        try:
            os.kill(int(pid), signal.SIGTERM)
        except (ProcessLookupError, PermissionError):
            pass
    threading.Timer(0.6, lambda: os.kill(os.getpid(), signal.SIGTERM)).start()
    return {"ok": True}


# ------------------------------------------------------------------ live (P7) status
@app.get("/api/live")
def live_status():
    cfg = active_config()
    paper = _trades("paper")
    sessions = len({t["exit_ts"][:10] for t in paper})
    gw = LiveOrderGateway(cfg)
    st = kite_status()
    kite_ok, kite_msg = st["logged_in"], ("logged in for today" if st["logged_in"] else st["detail"])
    gates = [
        {"gate": "Research → Paper: §11.1 criteria on OOS + holdout", "pass": False, "detail": "Not yet evidenced on real data"},
        {"gate": "≥ 60 paper sessions", "pass": sessions >= 60, "detail": f"{sessions} sessions"},
        {"gate": "≥ 100 paper trades per strategy/direction", "pass": False, "detail": f"{len(paper)} paper trades in total"},
        {"gate": "Observed slippage within 25% of model", "pass": False, "detail": "Needs ≥ 30 live-quote fills"},
        {"gate": "Zero unresolved kill-switch / reconciliation errors", "pass": False, "detail": "Review kill-switch log"},
        {"gate": "SEBI retail-algo controls (static IP, algo-ID, 2FA, < 10 OPS)", "pass": False, "detail": "Phase P7 scope"},
        {"gate": "Broker compliance sign-off", "pass": False, "detail": "Phase P7 scope"},
    ]
    return {"gateway": gw.status(), "gates": gates, "kite": {"ok": kite_ok, "detail": kite_msg}}


# ------------------------------------------------------------------ static UI
app.mount("/static", StaticFiles(directory=UI), name="static")


@app.get("/")
def index():
    return FileResponse(UI / "index.html")
