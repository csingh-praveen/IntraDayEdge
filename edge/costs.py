"""Cost & slippage model (spec §9.1). Charges follow a dated, versioned CostSchedule
(Zerodha equity intraday). Check current rates before relying on them."""
from __future__ import annotations

import math

from .config import CostCfg


def charges(cfg: CostCfg, buy_value: float, sell_value: float) -> float:
    """Round-trip statutory + brokerage charges in ₹ for one intraday trade."""
    brk = min(cfg.brokerage_cap, buy_value * cfg.brokerage_pct / 100) + \
        min(cfg.brokerage_cap, sell_value * cfg.brokerage_pct / 100)
    turnover = buy_value + sell_value
    stt = sell_value * cfg.stt_sell_pct / 100
    txn = turnover * cfg.exch_txn_pct / 100
    sebi = turnover * cfg.sebi_per_crore / 1e7
    stamp = buy_value * cfg.stamp_buy_pct / 100
    gst = (brk + txn + sebi) * cfg.gst_pct / 100
    return (brk + stt + txn + sebi + stamp + gst) * cfg.cost_multiplier


def breakdown(cfg: CostCfg, buy_value: float, sell_value: float) -> dict:
    brk = min(cfg.brokerage_cap, buy_value * cfg.brokerage_pct / 100) + \
        min(cfg.brokerage_cap, sell_value * cfg.brokerage_pct / 100)
    turnover = buy_value + sell_value
    stt = sell_value * cfg.stt_sell_pct / 100
    txn = turnover * cfg.exch_txn_pct / 100
    sebi = turnover * cfg.sebi_per_crore / 1e7
    stamp = buy_value * cfg.stamp_buy_pct / 100
    gst = (brk + txn + sebi) * cfg.gst_pct / 100
    return {"brokerage": brk, "stt": stt, "exchange": txn, "sebi": sebi, "stamp": stamp, "gst": gst,
            "total": brk + stt + txn + sebi + stamp + gst}


def entry_slippage(cfg: CostCfg, price: float, spread_pct: float, atr5: float,
                   participation: float, entry_type: str) -> float:
    """Per-share entry slippage: 0.5×spread + k×ATR5×sqrt(participation), × entry-type multiplier."""
    base = 0.5 * price * spread_pct / 100 + cfg.slip_k * atr5 * math.sqrt(max(participation, 0.0))
    mult = cfg.breakout_mult if entry_type == "breakout" else cfg.pullback_mult
    return base * mult * cfg.cost_multiplier


def exit_slippage(cfg: CostCfg, price: float, spread_pct: float, atr5: float,
                  participation: float, window: bool) -> float:
    base = 0.5 * price * spread_pct / 100 + cfg.slip_k * atr5 * math.sqrt(max(participation, 0.0))
    return base * (cfg.window_exit_mult if window else 1.0) * cfg.cost_multiplier
