# IntraDay Edge · V6.3

![tests](https://github.com/csingh-praveen/IntraDayEdge/actions/workflows/tests.yml/badge.svg)

![Command Center](docs/screenshots/dashboard-dark.png)

Automated intraday research and **paper-trading** platform for NSE cash equities, built from
*INTRADAY EDGE V6.3 Functional Requirements Specification*. It scans the universe every 5 minutes,
generates ORB Breakout-Close, ORB Retest and VWAP Pullback signals, runs every V6.3 risk gate,
simulates fills and exits, and shows it all in a modern web dashboard.

> **Paper mode only.** No code path sends a real order. Live trading (Phase P7) is locked behind a
> config switch, an environment variable *and* the §11.2 promotion gates, and is not implemented.
> The built-in market is synthetic, so results on it say nothing about a real edge.

---

## Run it on your MacBook (Intel or Apple Silicon)

1. **Python 3.11 or newer.** In Terminal run `python3 --version`. If it's missing or older, install
   it from [python.org](https://www.python.org/downloads/macos/) (universal installer works on Intel)
   or with Homebrew: `brew install python@3.12`.
2. **Get the code**, either way:
   ```bash
   git clone https://github.com/csingh-praveen/IntraDayEdge.git
   cd IntraDayEdge
   ```
   or download the ZIP from GitHub (green **Code** button → *Download ZIP*) and unzip it.
3. **Start it**: double-click **`Start IntraDay Edge.command`** in Finder, or run `bash run.sh` in
   Terminal from the folder. The first start creates a private Python environment (`.venv`) and
   installs the dependencies, about a minute. Your browser opens **http://localhost:8765**.
   **Stop it** any of these ways: click **Quit app** (bottom of the sidebar), double-click
   **`Stop IntraDay Edge.command`**, press `Ctrl+C` in the launcher window, or close that window.
   Double-clicking Start while it is already running just opens the browser.
   *If macOS says the `.command` file is from an unidentified developer (ZIP downloads only),
   right-click it → Open → Open, once, or use `bash run.sh`.*
4. **First session**
   - Open **Strategy & Risk** → *Freeze & sign off* (paper trading only runs a frozen config), or
     add a logged override on the **Pre-Market Checklist**.
   - Press **Start paper trading** on the Command Center. Use the speed slider to replay faster
     (0.05 s per 5-minute bar replays a whole session in about 4 seconds).
   - Press **KILL** (or the `K` key) at any time to block entries and flatten everything.

Your paper ledger, configs and research runs are kept in `data/edge.db` on your Mac (not in git).
If the folder is inside Google Drive, iCloud, Dropbox or OneDrive, `run.sh` keeps the Python
environment, database and logs in `~/Library/Application Support/IntraDayEdge` instead, so the
cloud sync never touches them (override with `EDGE_HOME`).
To update later: `git pull`, then start again; `run.sh` reinstalls dependencies only when
`requirements.txt` changes.

`run.sh` starts two processes: the trading **engine** (`python -m edge.engine`) and the **web UI**
(`uvicorn server.app:app`). On macOS it wraps the engine in `caffeinate` so the Mac doesn't sleep.

### Keyboard
| Key | Action |
|---|---|
| `⌘K` | Command palette: jump to any page, symbol chart or action |
| `K` | Kill switch |
| `1`–`9` | Jump to a page |

## What's inside

| Screen | What it does |
|---|---|
| Command Center | Equity and P&L in ₹ and R, session timeline (OR → cutoff → flat), loss-limit gauges, caps, open positions on a stop→target ladder, top candidates, activity feed |
| Scanner | Every candidate at every bar with expected net-R score, Cost-to-R, decision and reason; click for filter checks and score components |
| Charts | 5-min candles with VWAP, EMA 20/50, opening range and paper trade markers |
| Positions | Open and pending positions (pending counts toward the cap), MFE/MAE, manual close |
| Journal & Analytics | Separate paper and backtest ledgers, R histogram, MFE vs MAE, tax-ready P&L CSV |
| Strategy Health | Rolling 50-trade expectancy and CUSUM per strategy, auto-disable status |
| Research Lab | Pre-registered research log, backtest with 2× cost stress and bootstrap CI, walk-forward with PBO and deflated Sharpe, ABL-01…10 ablation matrix, locked holdout |
| Pre-Market Checklist | Token, stream, NTP, calendar, surveillance, corporate actions, frozen config, sleep prevention; startup reconciliation gate; manual-flatten runbook |
| Strategy & Risk | Every V6.3 parameter, presets, versioning, freeze & sign-off |
| Logs & Diagnostics | Event log and kill-switch audit |
| Go Live (P7) | Promotion gates and gateway status. Locked |

### Architecture (§4.1)
```
edge/engine.py   engine process: replay/WebSocket bars → TradingCore → SQLite (heartbeat every 0.5 s)
edge/core.py     one implementation of signals → risk → simulated fills → exits, shared by backtest and paper
edge/strategies.py  ORB_BREAKOUT_CLOSE, ORB_RETEST, VWAP_PULLBACK
edge/indicators.py  VWAP (session reset, no auction prints), EMA 20/50, ATR, time-of-day RVOL
edge/costs.py    Zerodha intraday charges + slippage model with breakout and window multipliers
edge/backtest.py backtest, metrics, bootstrap CI, 2× stress, walk-forward, PBO, DSR, ablations
edge/broker.py   tick→bar builder, locked live order gateway
edge/kite.py     Kite Connect REST + WebSocket client (market data only), local secrets file
edge/live.py     live feed: history warm-up, tick→bar, mid-day back-fill, live spreads
server/app.py    FastAPI: state stream, commands, research jobs (separate worker process)
ui/              no-build web UI (vanilla JS + TradingView lightweight-charts)
```
The UI never changes positions. It writes commands to a table that the engine processes.

## Tests
```bash
source .venv/bin/activate && pytest -q
```
GitHub Actions runs the tests and an engine + UI smoke test on Ubuntu, an Intel Mac
(`macos-15-intel`) and an Apple Silicon Mac, on Python 3.11–3.13, for every push.
Covers indicator resets, ORB breakout-close vs retest determinism, Cost-to-R math, window
slippage, stop band, pending-order cap, cooldown, short eligibility, kill switch and typed reset,
daily loss trip, session cutoffs, no same-bar fills, determinism, CUSUM, DSR and the live lock.

## Default values
Three risk gates are looser than spec V6.3 (stop max 1.5× ATR, aggregate risk 1.25%, Cost-to-R 0.25), because the spec values blocked almost every trade. They are starting points to test; the exact V6.3 values are the "V6.3 spec values" preset. See [docs/TUNING.md](docs/TUNING.md).

## Live market data (Zerodha Kite Connect)
Paper trading can run on the real NSE session with live Kite data. Orders are still simulated:
the app has no order endpoints and live order placement stays locked (Phase P7).

1. On https://developers.kite.trade create an app on the **Connect** plan (₹500/month; the free
   Personal plan has no market data). Set its Redirect URL to `http://127.0.0.1:8765/api/kite/callback`.
2. In the app open **Market Data**, paste the API key and API secret, and click *Save on this Mac*.
   They go to a private file (chmod 600) in `~/Library/Application Support/IntraDayEdge/secrets/`
   (or `<repo>/secrets/` outside cloud folders), never to SQLite, logs or git. Environment
   variables `KITE_API_KEY`, `KITE_API_SECRET`, `KITE_ACCESS_TOKEN` override the file.
3. Every trading day click **Log in to Kite** (tokens expire at 06:00 IST).
4. Switch the feed to **Kite live**. The engine warms indicators on ~45 days of 5-minute history,
   back-fills today's earlier bars, then builds bars from WebSocket ticks (closing auction excluded).

Mock-replay trades and live-data paper trades are kept in separate ledgers (`replay` and `paper`).
Optional push alerts: `EDGE_TELEGRAM_TOKEN`, `EDGE_TELEGRAM_CHAT`.

## Known gaps in this first version
- CSV import of your own historical data is not wired in yet; research runs still use the synthetic market.
- Point-in-time index membership, surveillance lists, event calendar and corporate actions use sample data.
- PBO is computed from walk-forward folds (not full CSCV); the random-entry benchmark and India VIX regime input are not built yet.
- Telegram alerts are coded but untested.
