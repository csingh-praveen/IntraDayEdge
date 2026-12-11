"""Push alerts (§12). Telegram if EDGE_TELEGRAM_TOKEN and EDGE_TELEGRAM_CHAT are set in the
environment; otherwise alerts stay in the UI. Tokens are read from the environment only and
never written to SQLite or logs (§13.2)."""
from __future__ import annotations

import json
import os
import threading
import urllib.request


def configured() -> bool:
    return bool(os.environ.get("EDGE_TELEGRAM_TOKEN") and os.environ.get("EDGE_TELEGRAM_CHAT"))


def push(text: str) -> None:
    if not configured():
        return

    def _send():
        try:
            url = f"https://api.telegram.org/bot{os.environ['EDGE_TELEGRAM_TOKEN']}/sendMessage"
            data = json.dumps({"chat_id": os.environ["EDGE_TELEGRAM_CHAT"], "text": f"IntraDay Edge: {text}"}).encode()
            req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
            urllib.request.urlopen(req, timeout=5).read()
        except Exception:
            pass

    threading.Thread(target=_send, daemon=True).start()
