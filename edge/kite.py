"""Zerodha Kite Connect market-data client (REST + WebSocket), market data only.

* No order endpoints are implemented here. Live order placement stays locked (broker.py).
* Credentials live only on this machine: environment variables (KITE_API_KEY,
  KITE_API_SECRET, KITE_ACCESS_TOKEN) or a restricted-permission file (chmod 600) in the
  app's secrets folder. They are never written to SQLite or logs (spec §13.2).
* Needs the paid Kite Connect plan (live WebSocket + historical candles). The free
  "Personal" plan has no market data.

Daily login: Kite access tokens expire every morning (~06:00 IST). Open the app's Market Data
page and click "Log in to Kite"; Zerodha redirects back to
http://127.0.0.1:<port>/api/kite/callback with a request_token, which the app exchanges for
the day's access token using your API secret.
"""
from __future__ import annotations

import asyncio
import csv
import hashlib
import io
import json
import os
import stat
import ssl
import struct
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path

from .data import IST, Bar

API = "https://api.kite.trade"
LOGIN = "https://kite.zerodha.com/connect/login"
WS = "wss://ws.kite.trade"
NIFTY50_TOKEN = 256265

# NSE symbol changes: our universe name -> current tradingsymbol(s) to try
ALIASES = {"ZOMATO": ["ETERNAL", "ZOMATO"], "TATAMOTORS": ["TMPV", "TATAMOTORS"]}


def ssl_context() -> ssl.SSLContext:
    """python.org Python on macOS ships without system CA certificates: use certifi's bundle."""
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        return ssl.create_default_context()


# ---------------------------------------------------------------------------------- secrets
def secrets_dir() -> Path:
    if os.environ.get("EDGE_SECRETS"):
        return Path(os.environ["EDGE_SECRETS"])
    home = os.environ.get("EDGE_HOME")
    if home:
        return Path(home) / "secrets"
    from .db import DB_PATH
    return Path(DB_PATH).resolve().parent.parent / "secrets"


def _secrets_file() -> Path:
    return secrets_dir() / "kite.json"


def load_secrets() -> dict:
    s = {}
    f = _secrets_file()
    if f.exists():
        try:
            s = json.loads(f.read_text())
        except Exception:
            s = {}
    for env, key in (("KITE_API_KEY", "api_key"), ("KITE_API_SECRET", "api_secret"), ("KITE_ACCESS_TOKEN", "access_token")):
        if os.environ.get(env):
            s[key] = os.environ[env]
            if key == "access_token":
                s["token_date"] = s.get("token_date") or str(date.today())
    return s


def _write_secrets(data: dict) -> None:
    d = secrets_dir()
    d.mkdir(parents=True, exist_ok=True)
    os.chmod(d, stat.S_IRWXU)
    f = _secrets_file()
    tmp = f.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fh:
        json.dump(data, fh)
    os.replace(tmp, f)
    os.chmod(f, 0o600)


def _read_file() -> dict:
    f = _secrets_file()
    if not f.exists():
        return {}
    try:
        return json.loads(f.read_text())
    except Exception:
        return {}


def save_secrets(**updates) -> dict:
    cur = _read_file()
    cur.update({k: v for k, v in updates.items() if v is not None})
    _write_secrets(cur)
    return cur


def clear_token():
    cur = _read_file()
    for k in ("access_token", "token_date", "token_issued_at", "user_id", "user_name"):
        cur.pop(k, None)
    if cur:
        _write_secrets(cur)
    elif _secrets_file().exists():
        _secrets_file().unlink()


def mask(v: str | None) -> str | None:
    if not v:
        return None
    return v[:3] + "•" * max(0, len(v) - 6) + v[-3:] if len(v) > 6 else "•" * len(v)


def token_fresh(s: dict) -> bool:
    """Kite access tokens expire at the next 06:00 IST after they are issued."""
    if not s.get("access_token"):
        return False
    if s.get("token_issued_at"):
        issued = datetime.fromisoformat(s["token_issued_at"]).astimezone(IST)
    elif s.get("token_date"):
        issued = datetime.fromisoformat(s["token_date"] + "T06:00:00").replace(tzinfo=IST)
    else:
        return False
    expiry = issued.replace(hour=6, minute=0, second=0, microsecond=0)
    if issued >= expiry:
        expiry += timedelta(days=1)
    return datetime.now(IST) < expiry


# ---------------------------------------------------------------------------------- REST
class KiteError(RuntimeError):
    pass


class KiteREST:
    def __init__(self, api_key: str, access_token: str | None = None, timeout: float = 10):
        self.api_key = api_key
        self.access_token = access_token
        self.timeout = timeout
        self._last_hist = 0.0

    def login_url(self) -> str:
        return f"{LOGIN}?v=3&api_key={urllib.parse.quote(self.api_key)}"

    def _req(self, method: str, path: str, params: dict | None = None, data: dict | None = None, raw: bool = False):
        url = API + path
        if params:
            url += "?" + urllib.parse.urlencode(params, doseq=True)
        body = urllib.parse.urlencode(data).encode() if data else None
        headers = {"X-Kite-Version": "3", "User-Agent": "IntraDayEdge/1"}
        if self.access_token:
            headers["Authorization"] = f"token {self.api_key}:{self.access_token}"
        req = urllib.request.Request(url, data=body, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout, context=ssl_context()) as r:
                payload = r.read()
        except urllib.error.HTTPError as e:
            try:
                msg = json.loads(e.read()).get("message", str(e))
            except Exception:
                msg = str(e)
            raise KiteError(f"Kite {e.code}: {msg}") from None
        except urllib.error.URLError as e:
            raise KiteError(f"Cannot reach Kite: {e.reason}") from None
        if raw:
            return payload.decode()
        j = json.loads(payload)
        if j.get("status") != "success":
            raise KiteError(j.get("message", "Kite error"))
        return j["data"]

    def generate_session(self, request_token: str, api_secret: str) -> dict:
        checksum = hashlib.sha256((self.api_key + request_token + api_secret).encode()).hexdigest()
        d = self._req("POST", "/session/token", data={"api_key": self.api_key, "request_token": request_token, "checksum": checksum})
        self.access_token = d["access_token"]
        return d

    def profile(self) -> dict:
        return self._req("GET", "/user/profile")

    def instruments(self, exchange: str = "NSE") -> list[dict]:
        text = self._req("GET", f"/instruments/{exchange}", raw=True)
        return list(csv.DictReader(io.StringIO(text)))

    def quote(self, keys: list[str]) -> dict:
        return self._req("GET", "/quote", params={"i": keys})

    def historical(self, token: int, interval: str, start: datetime, end: datetime) -> list[Bar]:
        # historical API is limited to ~3 requests/second
        wait = 0.36 - (time.time() - self._last_hist)
        if wait > 0:
            time.sleep(wait)
        self._last_hist = time.time()
        d = self._req("GET", f"/instruments/historical/{token}/{interval}",
                      params={"from": start.strftime("%Y-%m-%d %H:%M:%S"), "to": end.strftime("%Y-%m-%d %H:%M:%S")})
        out = []
        for c in d.get("candles", []):
            ts = datetime.strptime(c[0], "%Y-%m-%dT%H:%M:%S%z").astimezone(IST)
            out.append(Bar(ts, float(c[1]), float(c[2]), float(c[3]), float(c[4]), float(c[5]) if len(c) > 5 else 0.0, source="kite_hist"))
        return out


def resolve_tokens(instruments: list[dict], symbols: list[str]) -> tuple[dict, dict, list]:
    """Map universe symbols to NSE EQ instrument tokens. Returns (sym->token, sym->tradingsymbol, missing)."""
    eq = {r["tradingsymbol"]: r for r in instruments if r.get("segment") == "NSE" and r.get("instrument_type") == "EQ"}
    tokens, names, missing = {}, {}, []
    for s in symbols:
        for cand in ALIASES.get(s, [s]):
            if cand in eq:
                tokens[s] = int(eq[cand]["instrument_token"])
                names[s] = cand
                break
        else:
            missing.append(s)
    return tokens, names, missing


# ---------------------------------------------------------------------------------- WebSocket
def parse_binary(msg: bytes) -> list[dict]:
    """Parse a Kite ticker binary frame (big-endian). Heartbeats (1 byte) return []."""
    if len(msg) < 4:
        return []
    n = struct.unpack(">H", msg[0:2])[0]
    off, ticks = 2, []
    for _ in range(n):
        ln = struct.unpack(">H", msg[off:off + 2])[0]
        pkt = msg[off + 2: off + 2 + ln]
        off += 2 + ln
        if len(pkt) < 8:
            continue
        token = struct.unpack(">I", pkt[0:4])[0]
        div = 100.0
        t = {"token": token, "ltp": struct.unpack(">i", pkt[4:8])[0] / div}
        if ln in (28, 32):  # index packet
            hi, lo, op, cl, chg = struct.unpack(">iiiii", pkt[8:28])
            t.update(high=hi / div, low=lo / div, open=op / div, close=cl / div, volume=0, index=True)
            if ln == 32:
                t["exchange_ts"] = struct.unpack(">I", pkt[28:32])[0]
        elif ln >= 44:
            f = struct.unpack(">iiiiiiiiii", pkt[4:44])
            t.update(ltq=f[1], avg=f[2] / div, volume=f[3], buy_qty=f[4], sell_qty=f[5],
                     open=f[6] / div, high=f[7] / div, low=f[8] / div, close=f[9] / div)
            if ln >= 184:
                t["last_trade_ts"] = struct.unpack(">I", pkt[44:48])[0]
                t["exchange_ts"] = struct.unpack(">I", pkt[60:64])[0]
                depth = []
                for i in range(10):
                    q, p, o = struct.unpack(">iiH", pkt[64 + 12 * i: 64 + 12 * i + 10])
                    depth.append((q, p / div, o))
                t["bids"], t["asks"] = depth[:5], depth[5:]
        ticks.append(t)
    return ticks


class KiteTicker:
    """WebSocket client in a background thread. Calls on_ticks(list[dict]) for every frame,
    reconnects quickly, and records connection state for the health checks.

    Kite sends a 1-byte heartbeat about every second even when prices do not change, so
    `silence_s` without ANY frame means the connection is dead (half-open sockets are not
    always noticed by TCP for minutes): the client drops it and reconnects."""

    def __init__(self, api_key: str, access_token: str, tokens: list[int], on_ticks, mode: str = "full", url: str = WS,
                 log=None, silence_s: float = 8.0):
        self.api_key, self.access_token = api_key, access_token
        self.tokens, self.on_ticks, self.mode, self.url = list(tokens), on_ticks, mode, url
        self.log = log or (lambda level, msg: None)
        self.silence_s = silence_s
        self.connected = False
        self.last_msg = 0.0
        self.last_error = ""
        self.reconnects = 0
        self.tick_errors = 0
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self):
        def target():
            try:
                asyncio.run(self._run())
            except BaseException as e:  # noqa: BLE001 - the thread must never die silently
                self.connected = False
                self.last_error = f"stream thread ended: {type(e).__name__}: {e}"[:200]
                self.log("critical", f"Kite stream thread ended: {type(e).__name__}: {e}")
        self._thread = threading.Thread(target=target, daemon=True, name="kite-ws")
        self._thread.start()

    def alive(self) -> bool:
        return bool(self._thread and self._thread.is_alive()) and not self._stop.is_set()

    def stop(self):
        self._stop.set()

    async def _run(self):
        import websockets
        backoff = 1.0
        while not self._stop.is_set():
            try:
                qs = urllib.parse.urlencode({"api_key": self.api_key, "access_token": self.access_token})
                async with websockets.connect(f"{self.url}?{qs}", ping_interval=10, ping_timeout=10, max_size=2**22,
                                              open_timeout=10,
                                              ssl=ssl_context() if self.url.startswith("wss") else None) as ws:
                    self.connected, backoff = True, 1.0
                    self.last_msg = time.time()
                    await ws.send(json.dumps({"a": "subscribe", "v": self.tokens}))
                    await ws.send(json.dumps({"a": "mode", "v": [self.mode, self.tokens]}))
                    if self.reconnects:
                        self.log("success", f"Kite stream reconnected (attempt {self.reconnects})")
                    while not self._stop.is_set():
                        try:
                            msg = await asyncio.wait_for(ws.recv(), timeout=1.0)
                        except asyncio.TimeoutError:
                            if time.time() - self.last_msg > self.silence_s:
                                raise ConnectionError(f"no data or heartbeat from Kite for {self.silence_s:.0f}s")
                            continue
                        self.last_msg = time.time()
                        if isinstance(msg, bytes):
                            try:
                                ticks = parse_binary(msg)
                                if ticks:
                                    self.on_ticks(ticks)
                            except Exception as e:  # noqa: BLE001 - one bad frame must not drop the stream
                                self.tick_errors += 1
                                self.last_error = f"tick handling: {type(e).__name__}: {e}"[:200]
                                if self.tick_errors <= 3:
                                    self.log("warning", f"Skipped a bad Kite frame: {self.last_error}")
                        else:
                            try:
                                j = json.loads(msg)
                                if j.get("type") == "error":
                                    self.last_error = str(j.get("data"))
                                    self.log("warning", f"Kite stream error: {self.last_error}")
                            except Exception:
                                pass
            except Exception as e:  # noqa: BLE001
                self.last_error = f"{type(e).__name__}: {e}"[:200]
            was = self.connected
            self.connected = False
            if self._stop.is_set():
                break
            self.reconnects += 1
            if was or self.reconnects <= 1 or self.reconnects % 10 == 0:
                self.log("warning", f"Kite stream disconnected ({self.last_error}); reconnecting in {min(backoff, 5):.0f}s")
            await asyncio.sleep(min(backoff, 5.0))
            backoff *= 2
