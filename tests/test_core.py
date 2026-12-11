"""Unit / integration tests for the safety-critical rules (spec §13.2)."""
from datetime import date, datetime, timedelta

import numpy as np
import pytest

from edge import costs as C
from edge.backtest import deflated_sharpe, metrics, run_backtest, walk_forward
from edge.broker import LiveOrderGateway, LiveTradingDisabled, TickBarBuilder
from edge.config import Config
from edge.core import TradingCore
from edge.data import IST, Bar, MockMarket, trading_days, validate_bar
from edge.health import cusum
from edge.indicators import SymbolState
from edge.strategies import orb_breakout_close, orb_retest


@pytest.fixture(scope="module")
def market():
    return MockMarket(trading_days(date(2026, 12, 11), 60), seed=3)


def _bar(ts, o, h, l, c, v=1000):
    return Bar(ts, o, h, l, c, v)


def _session_ts(d, k):
    return datetime(d.year, d.month, d.day, 9, 15, tzinfo=IST) + timedelta(minutes=5 * k)


# ------------------------------------------------------------------ data & indicators
def test_validate_bar_rejects_bad_bounds_and_auction_prints():
    d = date(2026, 12, 10)
    good = _bar(_session_ts(d, 0), 100, 101, 99, 100.5)
    assert validate_bar(good, None) == []
    assert "ohlc_bounds" in validate_bar(_bar(_session_ts(d, 1), 100, 99, 98, 100), good)
    cas = _bar(datetime(2026, 12, 10, 15, 30, tzinfo=IST), 100, 101, 99, 100)
    assert "outside_session" in validate_bar(cas, None)


def test_vwap_resets_each_session_and_or_frozen_after_three_bars():
    st = SymbolState("X")
    d1, d2 = date(2026, 12, 9), date(2026, 12, 10)
    st.start_session(2.0, 1.0)
    for k in range(5):
        st.update(_bar(_session_ts(d1, k), 100 + k, 101 + k, 99 + k, 100.5 + k))
    assert st.or_high == 103 and st.or_low == 99
    st.start_session(2.0, 1.0)
    st.update(_bar(_session_ts(d2, 0), 200, 202, 198, 201, 500))
    assert st.vwaps[0] == pytest.approx((202 + 198 + 201) / 3)
    assert st.or_high is None  # range never traded while forming


def test_tick_builder_drops_closing_auction_ticks():
    out = []
    tb = TickBarBuilder(lambda s, b: out.append(b))
    t0 = datetime(2026, 12, 10, 15, 25, 10, tzinfo=IST)
    tb.on_tick("A", t0, 100, 1000)
    tb.on_tick("A", t0 + timedelta(seconds=30), 101, 1500)
    tb.on_tick("A", datetime(2026, 12, 10, 15, 31, tzinfo=IST), 120, 9000)  # CAS print ignored
    tb.flush_due(datetime(2026, 12, 10, 15, 30, 1, tzinfo=IST))
    assert len(out) == 1 and out[0].h == 101 and out[0].v == 500


# ------------------------------------------------------------------ strategies
def _orb_state(break_close):
    st = SymbolState("X")
    st.start_session(2.0, 1.0)
    d = date(2026, 12, 10)
    for i in range(16):
        st.daily.append((100, 103, 97, 100, 1e6))  # daily ATR ≈ 6
    for k, (o, h, l, c) in enumerate([(100, 101, 99, 100.5), (100.5, 101.5, 99.5, 101), (101, 101.8, 100, 101.2),
                                       (101.2, 101.9, 100.9, 101.5)]):
        st.update(_bar(_session_ts(d, k), o, h, l, c, 1000))
    st.update(_bar(_session_ts(d, 4), 101.5, break_close + 0.2, 101.4, break_close, 5000))
    return st


def test_orb_breakout_close_requires_close_beyond_range():
    cfg = Config()
    st = _orb_state(break_close=102.4)
    sig = orb_breakout_close(cfg, st, 4, True)
    assert sig is not None and sig.direction == 1 and sig.stop < st.or_high
    st2 = _orb_state(break_close=101.7)  # wick above, close inside
    assert orb_breakout_close(cfg, st2, 4, True) is None


def test_orb_retest_is_independent_and_deterministic():
    cfg = Config()
    st = _orb_state(break_close=102.4)
    orb_breakout_close(cfg, st, 4, True)
    d = date(2026, 12, 10)
    st.update(_bar(_session_ts(d, 5), 102.3, 102.6, 101.85, 102.5, 3000))  # revisits 101.8 boundary, closes up
    a = orb_retest(cfg, st, 5, True)
    assert a is not None and a.strategy == "ORB_RETEST"
    assert orb_retest(cfg, st, 5, True) is None  # one retest per direction per session


# ------------------------------------------------------------------ costs & risk
def test_charges_and_cost_to_r_math():
    cfg = Config().costs
    chg = C.charges(cfg, 400000, 401000)
    b = C.breakdown(cfg, 400000, 401000)
    assert b["brokerage"] == 40  # ₹20 cap per order
    assert chg == pytest.approx(b["total"])
    cfg.cost_multiplier = 2.0
    assert C.charges(cfg, 400000, 401000) == pytest.approx(2 * b["total"])


def test_window_exit_slippage_multiplier():
    cfg = Config().costs
    base = C.exit_slippage(cfg, 1000, 0.02, 3, 0.01, window=False)
    win = C.exit_slippage(cfg, 1000, 0.02, 3, 0.01, window=True)
    assert win == pytest.approx(base * cfg.window_exit_mult)
    assert C.entry_slippage(cfg, 1000, 0.02, 3, 0.01, "breakout") == pytest.approx(
        C.entry_slippage(cfg, 1000, 0.02, 3, 0.01, "pullback") * cfg.breakout_mult)


def _core_with_candidate(market, **over):
    cfg = Config()
    core = TradingCore(cfg, ["RELIANCE", "HDFCBANK", "ICICIBANK", "SBIN"], quote_fn=market.quote)
    core.day = market.days[-1]
    st = core.state["RELIANCE"]
    for i in range(16):
        st.daily.append((1300, 1320, 1280, 1300, 1e7))
    c = {"symbol": "RELIANCE", "direction": 1, "strategy": "ORB_RETEST", "ts": _session_ts(core.day, 10).isoformat(),
         "entry": 1300.0, "stop": 1297.0, "target": 1306.0, "r_ps": 3.0, "qty": 600, "risk_rs": 1800.0, "atr5": 4.0,
         "cost_to_r": 0.12, "spread_pen": 0.02, "quote": {"spread_pct": 0.02}, "sector": "NIFTY ENERGY",
         "charges": 100, "slip_entry": 0.1, "slip_exit": 0.1, "gap_class": "normal", "score": 1, "note": "", "regime": "range"}
    c.update(over)
    return core, c


def test_cost_to_r_gate_rejects(market):
    core, c = _core_with_candidate(market, cost_to_r=Config().risk.cost_to_r_max + 0.01)
    ok, why = core._risk_check(c)
    assert not ok and "Cost-to-R" in why


def test_stop_width_band(market):
    core, c = _core_with_candidate(market, r_ps=0.5)
    assert "too tight" in core._risk_check(c)[1]
    core, c = _core_with_candidate(market)
    c["r_ps"] = c["atr5"] * (core.cfg.risk.stop_max_atr + 0.1)
    assert "too wide" in core._risk_check(c)[1]


def test_pending_entries_count_toward_position_cap(market):
    core, c = _core_with_candidate(market)
    core.cfg.risk.gap_allowance_atr = 0.0
    for sym in ("HDFCBANK", "ICICIBANK", "SBIN"):
        core._create_pending(dict(c, symbol=sym, sector=f"S-{sym}", direction=1 if sym != "SBIN" else -1))
    assert len(core.pending()) == 3
    ok, why = core._risk_check(c)
    assert not ok and "open/pending" in why


def test_post_stop_cooldown_blocks_reentry(market):
    core, c = _core_with_candidate(market)
    core.cooldown_until["RELIANCE"] = core.gbar + 6
    ok, why = core._risk_check(c)
    assert not ok and "cooldown" in why


def test_short_needs_fno_eligibility(market):
    core, c = _core_with_candidate(market, symbol="JSWENERGY", direction=-1)
    core.state["JSWENERGY"] = core.state["RELIANCE"]
    assert "F&O" in core._risk_check(c)[1]


def test_kill_switch_blocks_and_requires_typed_reset(market):
    core, c = _core_with_candidate(market)
    core.trip_kill("test")
    assert "kill switch" in core._risk_check(c)[1]
    assert not core.reset_kill("yes")
    assert core.reset_kill("RESET") and not core.kill["tripped"]


def test_daily_loss_limit_trips_kill(market):
    core, _ = _core_with_candidate(market)
    core.acct.session_start = 1_000_000
    core.closed.append(type("P", (), {"pnl": -10_500, "exit_ts": str(core.day) + "T10:00"})())
    core._risk_monitor()
    assert core.kill["tripped"] and "Daily loss" in core.kill["reason"]


# ------------------------------------------------------------------ end-to-end
def test_backtest_respects_session_rules(market):
    cfg = Config()
    cfg.risk.stop_max_atr = 2.0
    core = run_backtest(cfg, market, warmup=22)
    assert core.closed, "expected some trades on the sample market"
    for t in core.closed:
        assert t.entry_ts[11:16] < "14:30"
        assert t.exit_ts[11:16] <= "15:15"
        assert t.entry_ts > t.signal_ts  # filled after the signal bar: no same-bar fills
    by_day = {}
    for t in core.closed:
        by_day.setdefault(t.entry_ts[:10], 0)
        by_day[t.entry_ts[:10]] += 1
    assert max(by_day.values()) <= cfg.risk.max_trades_day


def test_backtest_is_deterministic(market):
    cfg = Config()
    cfg.risk.stop_max_atr = 2.0
    a = [round(p.pnl, 6) for p in run_backtest(cfg, market).closed]
    b = [round(p.pnl, 6) for p in run_backtest(cfg, market).closed]
    assert a == b


def test_metrics_and_dsr():
    trades = [{"r_mult": r, "pnl": r * 1000, "exit_ts": f"2026-01-{1 + i % 28:02d}", "cost_to_r": 0.1, "mfe": 1, "mae": 0.5}
              for i, r in enumerate([1.9, -1, -1, 1.9, -1, 0.3, -0.4, 1.9, -1, 1.9] * 5)]
    m = metrics(trades, 1e6, n_boot=500)
    assert m["trades"] == 50 and m["ci_low"] < m["expectancy_r"] < m["ci_high"]
    d = deflated_sharpe(np.array([t["r_mult"] for t in trades]), 9)
    assert 0 <= d["dsr"] <= 1


def test_cusum_breaches_on_persistent_losses():
    assert cusum([-1.0] * 10)["breached"]
    assert not cusum([0.5, -1, 1.9, -1, 1.9] * 4)["breached"]


def test_live_gateway_refuses():
    gw = LiveOrderGateway(Config())
    with pytest.raises(LiveTradingDisabled):
        gw.place_order("RELIANCE", 1)


def test_config_version_stable_across_int_float_roundtrip():
    d = Config().to_dict()
    d["risk"]["starting_equity"] = 1000000          # browser sends ints for whole numbers
    d["exits"]["target_r"] = 2
    assert Config.from_dict(d).version() == Config().version()
