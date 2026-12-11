# Default-value changes from spec V6.3 (addendum)

Decided by Praveen on 2026-12-11: loosen the three risk gates that, together, blocked almost every
trade on the V6.3 values. The new values are **starting points to test (†)**, not proven optima.
They have to earn their place in walk-forward and paper results like any other parameter.
The exact V6.3 values stay available as the **"V6.3 spec values"** preset (Strategy & Risk → Load preset).

| Setting | V6.3 spec | New default † | Why |
|---|---|---|---|
| Stop max (× 5-min ATR) | 1.0 | **1.5** | A structural VWAP-pullback stop (beyond the pullback swing plus buffer) is usually 1–1.5× ATR, so 1.0 rejected most pullbacks before any other check. |
| Aggregate open risk incl. gap allowance (% equity) | 0.75 | **1.25** | Each position's gap allowance (0.25 × daily ATR × beta) is about 1R at typical stops, so one position used ~0.5% and a second never fit. 1.25% allows 2–3 positions, still well inside the 1% daily loss limit plus a gap shock. |
| Cost-to-R gate | 0.20 | **0.25** | Intraday friction (charges + slippage) is ~0.08–0.10% of price, so 0.20 needed stops of ~0.5% of price or wider. 0.25 is the spec's hard ceiling (§11.3) and the app still refuses anything above it. |

Unchanged: 0.25% risk per trade, 1% / 2.5% / 5% loss limits, 3 positions, 5 trades a day,
40% notional per trade, 120% gross, sector and direction caps, cooldown, the stop minimums and the 1.5%-of-price stop cap.

## Effect on the synthetic test market (100 sessions, 3 seeds)
| Seed | V6.3 trades | Tuned trades |
|---|---|---|
| 7 | 3 | 224 |
| 11 | 2 | 203 |
| 23 | 4 | 189 |

That is roughly 2–3 trades per session instead of one every few weeks. The synthetic market has no
real edge, so these runs say nothing about profitability. They only show that trades now reach the risk engine.

## How to judge them
- Use ABL / walk-forward on real Kite history: compare the "V6.3 spec values" preset against the tuned defaults on the same folds.
- Keep the tuned values only if out-of-sample expectancy after costs stays positive and the §11.1 criteria still pass.
- Changing any of them creates a new config version that has to be frozen again before paper trading.
