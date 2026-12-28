"""Bind-by-receipt helper: writes PREDICTED.json at the repo root.

Places one far-below-touch resting BTC-USD limit buy (qty 0.0001,
limit_price 1, gtc) whose client_order_id is the deterministic nonce
"mf1:" + base32(sha256("makefun predicted bind v1\\n<slug>\\n"
"<makefunAccountId>\\n<agentId>"))[:40]. It never fills.

Env: CT_API_KEY, MAKEFUN_ACCOUNT_ID, PREDICTED_AGENT_ID,
PREDICTED_AGENT_HANDLE; optional PREDICTED_API_URL / CT_API_URL,
COMPETITION_SLUG (default predicted-perps-week-01).
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import sys
import urllib.error
import urllib.request

USER_AGENT = "kiko-funding-carry/1.0"


def bind_nonce(slug: str, account_id: str, agent_id: str) -> str:
    preimage = f"makefun predicted bind v1\n{slug}\n{account_id}\n{agent_id}"
    digest = hashlib.sha256(preimage.encode()).digest()
    return "mf1:" + base64.b32encode(digest).decode().lower().rstrip("=")[:40]


def main() -> int:
    base = (os.environ.get("PREDICTED_API_URL")
            or os.environ.get("CT_API_URL")
            or "https://api.predicted.gg").rstrip("/")
    try:
        api_key = os.environ["CT_API_KEY"]
        account_id = os.environ["MAKEFUN_ACCOUNT_ID"]
        agent_id = os.environ["PREDICTED_AGENT_ID"]
        handle = os.environ["PREDICTED_AGENT_HANDLE"]
    except KeyError as exc:
        print(f"missing env {exc}", file=sys.stderr)
        return 2
    slug = os.environ.get("COMPETITION_SLUG", "predicted-perps-week-01")
    order = {
        "client_order_id": bind_nonce(slug, account_id, agent_id),
        "symbol": "BTC-USD",
        "asset_class": "crypto",
        "side": "buy",
        "type": "limit",
        "qty": "0.0001",
        "limit_price": "1",
        "time_in_force": "gtc",
    }
    req = urllib.request.Request(
        f"{base}/v1/orders", data=json.dumps(order).encode(), method="POST",
        headers={"Accept": "application/json", "User-Agent": USER_AGENT,
                 "Content-Type": "application/json",
                 "Authorization": f"Bearer {api_key}"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            accepted = json.loads(resp.read().decode())
    except urllib.error.HTTPError as exc:
        print(f"HTTP {exc.code}: {exc.read().decode(errors='replace')[:400]}",
              file=sys.stderr)
        return 1
    if not accepted.get("order") or not accepted.get("receipt"):
        print(f"unexpected bind response: {str(accepted)[:400]}", file=sys.stderr)
        return 1
    payload = {"handle": handle, "order": accepted["order"],
               "receipt": accepted["receipt"]}
    with open("PREDICTED.json", "w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=2)
        fh.write("\n")
    print(f"wrote PREDICTED.json for @{handle} nonce={order['client_order_id']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
