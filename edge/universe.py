"""Sample research universe (a NIFTY 50 / Next 50 subset). Sector maps to an NSE sectoral
index. fno = F&O-eligible (short-eligible universe, spec §6). Prices are illustrative
seeds for the mock feed only."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Instrument:
    symbol: str
    name: str
    sector: str
    price: float
    beta: float
    daily_vol: float      # daily return stdev, %
    adv_shares: float     # average daily volume (shares)
    spread_bps: float     # typical quoted spread
    fno: bool = True
    index: str = "NIFTY 50"


UNIVERSE: list[Instrument] = [
    Instrument("RELIANCE", "Reliance Industries", "NIFTY ENERGY", 1310, 1.05, 1.3, 9e6, 2.0),
    Instrument("HDFCBANK", "HDFC Bank", "NIFTY BANK", 1745, 0.95, 1.2, 1.1e7, 1.8),
    Instrument("ICICIBANK", "ICICI Bank", "NIFTY BANK", 1360, 1.05, 1.3, 1.2e7, 1.9),
    Instrument("SBIN", "State Bank of India", "NIFTY BANK", 845, 1.20, 1.6, 1.4e7, 2.2),
    Instrument("AXISBANK", "Axis Bank", "NIFTY BANK", 1180, 1.15, 1.5, 7e6, 2.4),
    Instrument("INFY", "Infosys", "NIFTY IT", 1885, 0.85, 1.4, 6e6, 2.0),
    Instrument("TCS", "Tata Consultancy Services", "NIFTY IT", 4120, 0.75, 1.2, 2.5e6, 1.8),
    Instrument("HCLTECH", "HCL Technologies", "NIFTY IT", 1790, 0.80, 1.4, 3.5e6, 2.3),
    Instrument("LT", "Larsen & Toubro", "NIFTY INFRA", 3640, 1.10, 1.4, 2.2e6, 2.2),
    Instrument("BHARTIARTL", "Bharti Airtel", "NIFTY MEDIA & TELECOM", 1625, 0.80, 1.3, 5e6, 2.0),
    Instrument("ITC", "ITC", "NIFTY FMCG", 478, 0.65, 1.1, 1.3e7, 2.4),
    Instrument("HINDUNILVR", "Hindustan Unilever", "NIFTY FMCG", 2480, 0.60, 1.1, 1.6e6, 2.2),
    Instrument("MARUTI", "Maruti Suzuki", "NIFTY AUTO", 12450, 0.90, 1.4, 5e5, 2.6),
    Instrument("TATAMOTORS", "Tata Motors", "NIFTY AUTO", 785, 1.35, 2.0, 1.2e7, 2.6),
    Instrument("M&M", "Mahindra & Mahindra", "NIFTY AUTO", 2960, 1.10, 1.6, 2.5e6, 2.4),
    Instrument("SUNPHARMA", "Sun Pharmaceutical", "NIFTY PHARMA", 1810, 0.70, 1.3, 2.8e6, 2.4),
    Instrument("TATASTEEL", "Tata Steel", "NIFTY METAL", 152, 1.40, 2.0, 3.5e7, 3.2),
    Instrument("HINDALCO", "Hindalco", "NIFTY METAL", 668, 1.35, 1.9, 7e6, 2.8),
    Instrument("BAJFINANCE", "Bajaj Finance", "NIFTY FIN SERVICE", 7240, 1.25, 1.8, 1.2e6, 2.4),
    Instrument("ADANIPORTS", "Adani Ports", "NIFTY INFRA", 1395, 1.40, 2.2, 3.5e6, 2.8),
    Instrument("TRENT", "Trent", "NIFTY CONSUMPTION", 5480, 1.20, 2.1, 9e5, 3.0, index="NIFTY 50"),
    Instrument("DMART", "Avenue Supermarts", "NIFTY CONSUMPTION", 3920, 0.70, 1.5, 6e5, 3.2, index="NIFTY NEXT 50"),
    Instrument("HAL", "Hindustan Aeronautics", "NIFTY PSE", 4310, 1.30, 2.3, 1.8e6, 3.0, index="NIFTY NEXT 50"),
    Instrument("ZOMATO", "Eternal (Zomato)", "NIFTY CONSUMPTION", 262, 1.45, 2.6, 4e7, 3.8, index="NIFTY 50"),
    Instrument("VEDL", "Vedanta", "NIFTY METAL", 455, 1.40, 2.3, 1.2e7, 3.4, index="NIFTY NEXT 50"),
    Instrument("IRCTC", "IRCTC", "NIFTY PSE", 742, 1.00, 1.7, 2.5e6, 3.6, fno=True, index="NIFTY NEXT 50"),
    Instrument("NAUKRI", "Info Edge", "NIFTY IT", 1480, 1.15, 1.9, 8e5, 3.6, fno=True, index="NIFTY NEXT 50"),
    Instrument("JSWENERGY", "JSW Energy", "NIFTY ENERGY", 512, 1.30, 2.4, 3e6, 4.0, fno=False, index="NIFTY NEXT 50"),
]

BY_SYMBOL = {i.symbol: i for i in UNIVERSE}
INDEX_SYMBOL = "NIFTY 50"
