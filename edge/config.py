"""Configuration: V6.3 Appendix A defaults. Values marked † in the spec are starting
values to test, not proven optima. Everything here is configurable and versioned."""
from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field, fields, is_dataclass
from datetime import time

STRATEGIES = ("ORB_BREAKOUT_CLOSE", "ORB_RETEST", "VWAP_PULLBACK")


@dataclass
class SessionCfg:
    open: str = "09:15"
    or_end: str = "09:30"
    entry_cutoff: str = "14:30"
    flat_by: str = "15:15"
    close: str = "15:30"          # [V6.3] continuous session close (post Dec 7, 2026)
    cas_end: str = "15:40"        # closing auction session, excluded from bars/VWAP
    bar_minutes: int = 5


@dataclass
class OrbCfg:
    enabled: bool = True
    or_width_min_atr: float = 0.30
    or_width_max_atr: float = 1.20
    rvol_min: float = 1.5
    stop_buffer_atr: float = 0.10
    retest_tol_atr: float = 0.15   # A2 only
    retest_expiry_bars: int = 6    # A2 only


@dataclass
class VwapCfg:
    enabled: bool = True
    impulse_atr: float = 1.5
    pullback_min_bars: int = 3
    pullback_max_bars: int = 8
    vol_contraction: float = 0.75
    stop_buffer_atr: float = 0.10
    rvol_min: float = 0.0          # no RVOL gate by default for pullbacks


@dataclass
class FilterCfg:
    use_vwap: bool = True          # ABL-02
    use_ema: bool = True           # ABL-03
    use_index_align: bool = True   # ABL-04
    use_or_width: bool = True      # ABL-05
    block_extreme_gap: bool = True # ABL-06
    use_tod_rvol: bool = True      # ABL-01 (False -> prior-20-bar RVOL)
    regime_gating: bool = False    # ABL-08 (logged only by default)
    ema_fast: int = 20
    ema_slow: int = 50
    gap_normal_pct: float = 1.0
    gap_extreme_atr: float = 2.0
    allow_shorts: bool = True      # backtest/paper only, F&O-eligible universe


@dataclass
class ExitCfg:
    target_r: float = 2.0
    mode: str = "FIXED"            # FIXED | BREAKEVEN | PARTIAL_TRAIL | REGIME (ABL-10)
    breakeven_at_r: float = 1.0
    partial_at_r: float = 1.5
    partial_frac: float = 0.5
    trail_atr: float = 1.5
    time_stop_enabled: bool = True # ABL-07
    time_stop_bars: int = 8
    time_stop_min_r: float = 0.5


@dataclass
class RiskCfg:
    starting_equity: float = 1_000_000.0
    risk_per_trade_pct: float = 0.25
    daily_loss_pct: float = 1.0
    weekly_loss_pct: float = 2.5
    monthly_loss_pct: float = 5.0
    dd_derisk_pct: float = 5.0
    loss_streak_sessions: int = 3
    giveback_enabled: bool = False
    giveback_pct: float = 50.0
    max_positions: int = 3
    max_trades_day: int = 5
    max_aggregate_risk_pct: float = 1.25   # † tuned (spec V6.3: 0.75) - room for ~2-3 positions incl. gap allowance
    gap_allowance_atr: float = 0.25
    max_notional_pct: float = 40.0
    max_gross_pct: float = 120.0
    max_per_sector: int = 2
    max_same_direction: int = 2
    cooldown_bars: int = 6         # ABL-09
    participation_pct: float = 1.0
    max_spread_pct: float = 0.10
    max_spread_r: float = 0.20
    stop_min_atr: float = 0.25
    stop_max_atr: float = 1.5             # † tuned (spec V6.3: 1.0) - VWAP pullback stops sit beyond the swing
    stop_max_pct: float = 1.5
    stop_min_ticks: int = 5
    tick_size: float = 0.05
    cost_to_r_max: float = 0.25           # † tuned (spec V6.3: 0.20)
    band_proximity_pct: float = 1.0
    event_day_risk_mult: float = 0.5


@dataclass
class CostCfg:
    brokerage_pct: float = 0.03    # Zerodha intraday: min(₹20, 0.03%) per executed order
    brokerage_cap: float = 20.0
    stt_sell_pct: float = 0.025
    exch_txn_pct: float = 0.00297
    sebi_per_crore: float = 10.0
    stamp_buy_pct: float = 0.003
    gst_pct: float = 18.0
    slip_k: float = 0.10
    breakout_mult: float = 1.5
    pullback_mult: float = 1.0
    window_exit_mult: float = 1.35
    cost_multiplier: float = 1.0   # 2.0 for the mandatory stress test
    schedule_version: str = "ZERODHA-INTRADAY-2026-12"


@dataclass
class ScoreCfg:
    w_rvol: float = 1.0
    w_trend: float = 0.5
    w_net_r: float = 1.5
    w_cost: float = 2.0
    w_spread: float = 1.0


@dataclass
class EngineCfg:
    heartbeat_s: float = 5.0
    heartbeat_alert_s: float = 30.0
    stale_block_s: float = 30.0
    stale_flatten_s: float = 120.0
    error_burst_per_min: int = 5
    replay_seconds_per_bar: float = 2.0   # mock feed speed
    feed: str = "mock"                    # mock | kite


@dataclass
class LiveCfg:
    """Phase P7. Off by default and not implemented in this build. Turning this on
    alone does nothing: the env var EDGE_ALLOW_LIVE=1 and every §11.2 gate must also pass."""
    enabled: bool = False
    long_only: bool = True
    initial_size_frac: float = 0.25


@dataclass
class Config:
    session: SessionCfg = field(default_factory=SessionCfg)
    orb_breakout: OrbCfg = field(default_factory=OrbCfg)
    orb_retest: OrbCfg = field(default_factory=OrbCfg)
    vwap: VwapCfg = field(default_factory=VwapCfg)
    filters: FilterCfg = field(default_factory=FilterCfg)
    exits: ExitCfg = field(default_factory=ExitCfg)
    risk: RiskCfg = field(default_factory=RiskCfg)
    costs: CostCfg = field(default_factory=CostCfg)
    score: ScoreCfg = field(default_factory=ScoreCfg)
    engine: EngineCfg = field(default_factory=EngineCfg)
    live: LiveCfg = field(default_factory=LiveCfg)

    def to_dict(self) -> dict:
        return asdict(self)

    def version(self) -> str:
        blob = json.dumps(self.to_dict(), sort_keys=True).encode()
        return hashlib.sha1(blob).hexdigest()[:10]

    @classmethod
    def from_dict(cls, d: dict | None) -> "Config":
        return _load(cls, d or {})

    def copy(self) -> "Config":
        return Config.from_dict(self.to_dict())


def _load(cls, d):
    """Build a config from a dict, coercing values to each field's default type so that
    1000000 and 1000000.0 (e.g. from the browser) give the same config version."""
    kwargs = {}
    base = cls()
    for f in fields(cls):
        if f.name not in d:
            continue
        v = d[f.name]
        default = getattr(base, f.name)
        if is_dataclass(default):
            kwargs[f.name] = _load(type(default), v or {})
        elif isinstance(default, bool):
            kwargs[f.name] = bool(v)
        elif isinstance(default, float) and isinstance(v, (int, float)):
            kwargs[f.name] = float(v)
        elif isinstance(default, int) and isinstance(v, (int, float)):
            kwargs[f.name] = int(round(v))
        else:
            kwargs[f.name] = v
    return cls(**kwargs)


def hm(s: str) -> time:
    h, m = s.split(":")
    return time(int(h), int(m))
