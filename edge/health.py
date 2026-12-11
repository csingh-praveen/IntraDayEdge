"""Strategy health monitor (§11.2): rolling 50-trade expectancy and a one-sided CUSUM."""
from __future__ import annotations

import numpy as np


def cusum(rs: list[float], target: float = 0.10, slack: float = 0.25, h: float = 4.0) -> dict:
    s, path, breach_at = 0.0, [], None
    for i, r in enumerate(rs):
        s = min(0.0, s + (r - target + slack))
        path.append(s)
        if s <= -h and breach_at is None:
            breach_at = i
    return {"path": path, "value": s, "threshold": -h, "breached": breach_at is not None, "breach_at": breach_at}


def strategy_health(trades: list[dict], window: int = 50, disable_below: float = -0.10) -> dict:
    out = {}
    for strat in ("ORB_BREAKOUT_CLOSE", "ORB_RETEST", "VWAP_PULLBACK"):
        rs = [t["r_mult"] for t in trades if t["strategy"] == strat]
        roll = [float(np.mean(rs[max(0, i - window + 1):i + 1])) for i in range(len(rs))]
        cs = cusum(rs)
        last = roll[-1] if roll else None
        status = "insufficient data"
        if len(rs) >= 10:
            status = "healthy"
        if len(rs) >= window and last is not None and last < disable_below:
            status = "auto-disable: rolling expectancy"
        if cs["breached"]:
            status = "auto-disable: CUSUM breach"
        out[strat] = {"n": len(rs), "rolling": roll, "rolling_last": last, "cusum": cs["path"],
                      "cusum_value": cs["value"], "cusum_threshold": cs["threshold"], "status": status,
                      "expectancy": float(np.mean(rs)) if rs else None}
    return out
