"""Kiko Funding Carry — live paper bot for predicted-perps-week-01.

Strategy (distinct from volatility-targeted momentum): the signal is the
Hyperliquid hourly funding rate, traded contrarian and tiny.

- Funding strongly positive  -> shorts are paid: target a small SHORT.
- Funding negative           -> longs are paid:  target a small LONG.
- Funding near zero / mildly positive -> flat (do not pay to hold).

Sizing is deliberately boring for MPPM(gamma=10): total gross target is
capped at 3% of equity across BTC+ETH, each adjustment order moves at
most 0.5% of equity, and a 1.5% drawdown from the recorded equity peak
flattens everything and halts. Entry is therefore staged in tranches,
which also produces the >=10 tagged fills the race requires without
ever taking a lottery-sized position. No leverage is requested; the
notional itself is a small fraction of equity, so liquidation distance
is effectively the whole account.

Every race order is tagged client_order_id="mf1.<commit8>.<n>".
Only crypto perpetual symbols are traded (asset_class="crypto",
instrument "<BASE>-PERP.HYPERLIQUID"); no spot order is ever sent.

Environment (never commit keys):
  CT_API_KEY       predicted.gg agent API key (required for live mode)
  RACE_COMMIT8     first 8 hex chars of the submitted commit (live mode)
  PREDICTED_API_URL / CT_API_URL   default https://api.predicted.gg
  TICK_SEC         seconds between ticks (default 1800)
  STATE_PATH       local JSON state file (default .funding-carry-state.json)
  DRY_RUN=1        print decisions, send no orders (no key needed)
  ONCE=1           run one tick and exit
"""

from __future__ import annotations

import json
import math
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

COINS = ("BTC", "ETH")
# Hourly funding thresholds (fraction, not percent). Hyperliquid's
# baseline funding is about +0.00125%/h = 0.0000125.
SHORT_FUNDING_MIN = 0.00003    # >= +0.003%/h (~2.4x baseline): shorts paid
LONG_FUNDING_MAX = 0.0         # any negative funding: longs paid
MAX_GROSS_FRAC = 0.03          # 3% of equity total across both coins
MAX_STEP_FRAC = 0.0025         # one order moves at most 0.25% of equity,
                               # so reaching the 3% gross cap takes 12
                               # tranche fills (>=10 race minimum)
MIN_ORDER_USD = 200.0          # ignore dust adjustments below this
DD_HALT_FRAC = 0.015           # flatten + halt at -1.5% from peak equity
QTY_DECIMALS = {"BTC": 4, "ETH": 3}  # 2dp would round a BTC tranche to zero
COMMIT8_RE = re.compile(r"^[0-9a-f]{8}$", re.IGNORECASE)
USER_AGENT = "kiko-funding-carry/1.0"


def target_frac(funding: float) -> float:
    """Signed target notional as a fraction of equity for one coin.

    Scales with how extreme funding is, capped per coin at half the
    gross cap. Near-zero funding means flat: paying carry to hold a
    directional position is exactly what gamma=10 punishes.
    """
    per_coin_cap = MAX_GROSS_FRAC / len(COINS)
    if funding >= SHORT_FUNDING_MIN:
        strength = min(1.0, funding / 0.0004)
        return -per_coin_cap * (0.4 + 0.6 * strength)
    if funding <= LONG_FUNDING_MAX:
        strength = min(1.0, abs(funding) / 0.0002)
        return per_coin_cap * (0.4 + 0.6 * strength)
    return 0.0


def tranche_step(current_usd: float, target_usd: float, equity: float) -> float:
    """Next signed adjustment toward target, capped per order."""
    delta = target_usd - current_usd
    cap = MAX_STEP_FRAC * equity
    step = max(-cap, min(cap, delta))
    if abs(step) < MIN_ORDER_USD:
        # Finish a nearly-complete adjustment in one last small order
        # only when it actually reaches the target; otherwise skip dust.
        if abs(delta) >= MIN_ORDER_USD / 2 and abs(delta) <= cap:
            return delta
        return 0.0
    return step


def drawdown_halt(equity: float, peak: float) -> bool:
    return peak > 0 and equity <= peak * (1.0 - DD_HALT_FRAC)


def floor_qty(qty: float, coin: str = "BTC") -> str:
    decimals = QTY_DECIMALS.get(coin, 4)
    scale = 10 ** decimals
    return f"{math.floor(abs(qty) * scale + 1e-9) / scale:.{decimals}f}"


def http_json(url: str, payload: Any = None, api_key: str = "") -> Any:
    data = None if payload is None else json.dumps(payload).encode()
    headers = {"Accept": "application/json", "User-Agent": USER_AGENT,
               "Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    req = urllib.request.Request(url, data=data, headers=headers,
                                 method="GET" if payload is None else "POST")
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode())
    except urllib.error.HTTPError as exc:
        body = exc.read().decode(errors="replace")
        raise RuntimeError(f"HTTP {exc.code} {url}: {body[:400]}") from exc


def fetch_funding() -> dict[str, tuple[float, float]]:
    """{coin: (hourly_funding, mark_price)} from Hyperliquid public API."""
    meta, ctxs = http_json("https://api.hyperliquid.xyz/info",
                           {"type": "metaAndAssetCtxs"})
    out: dict[str, tuple[float, float]] = {}
    for asset, ctx in zip(meta["universe"], ctxs):
        if asset["name"] in COINS:
            out[asset["name"]] = (float(ctx["funding"]), float(ctx["markPx"]))
    missing = [c for c in COINS if c not in out]
    if missing:
        raise RuntimeError(f"funding feed missing {missing}")
    return out


class State:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.seq = 0
        self.peak_equity = 0.0
        self.halted = False
        if path.exists():
            saved = json.loads(path.read_text())
            self.seq = int(saved.get("seq", 0))
            self.peak_equity = float(saved.get("peak_equity", 0.0))
            self.halted = bool(saved.get("halted", False))

    def save(self) -> None:
        self.path.write_text(json.dumps(
            {"seq": self.seq, "peak_equity": self.peak_equity,
             "halted": self.halted}, indent=2))


def tick(state: State, base_url: str, api_key: str, commit8: str,
         dry_run: bool, funding_override: dict | None = None) -> list[str]:
    """One strategy tick. Returns human-readable action lines."""
    lines: list[str] = []
    funding = funding_override or fetch_funding()

    if dry_run:
        equity = 100_000.0
        positions: dict[str, float] = {}
    else:
        account = http_json(f"{base_url}/v1/account", api_key=api_key)
        equity = float(account.get("equity") or account.get("cash") or 0)
        if equity <= 0:
            raise RuntimeError(f"account equity not readable: {account}")
        raw_positions = http_json(f"{base_url}/v1/positions", api_key=api_key)
        rows = raw_positions.get("positions", raw_positions) \
            if isinstance(raw_positions, dict) else raw_positions
        positions = {}
        for row in rows or []:
            symbol = str(row.get("symbol", ""))
            qty = float(row.get("qty") or row.get("quantity") or 0)
            for coin in COINS:
                if symbol.startswith(coin):
                    positions[coin] = qty

    state.peak_equity = max(state.peak_equity, equity)
    halt = state.halted or drawdown_halt(equity, state.peak_equity)
    if halt and not state.halted:
        lines.append(f"DD GUARD: equity {equity:.2f} vs peak "
                     f"{state.peak_equity:.2f} -> flatten + halt")
        state.halted = True

    for coin in COINS:
        rate, mark = funding[coin]
        frac = 0.0 if halt else target_frac(rate)
        target_usd = frac * equity
        current_usd = positions.get(coin, 0.0) * mark
        step = tranche_step(current_usd, target_usd, equity)
        lines.append(
            f"{coin} funding={rate:+.6f}/h mark={mark:.2f} "
            f"target={target_usd:+.0f} current={current_usd:+.0f} "
            f"step={step:+.0f}")
        if step == 0.0:
            continue
        # A step that reaches a flat target closes with the exact held
        # quantity, so rounding never strands a dust remainder.
        held_qty = positions.get(coin, 0.0)
        closing_flat = (target_usd == 0.0 and held_qty != 0.0
                        and abs(step) >= abs(current_usd) - 1e-9)
        qty_text = (f"{abs(held_qty):.8f}".rstrip("0").rstrip(".")
                    if closing_flat else floor_qty(step / mark, coin))
        if float(qty_text) <= 0:
            lines.append(f"  skip: qty rounds to zero at step {step:.0f}")
            continue
        state.seq += 1
        order = {
            "client_order_id": f"mf1.{commit8}.{state.seq}",
            "symbol": f"{coin}-PERP.HYPERLIQUID",
            "asset_class": "crypto",
            "side": "buy" if step > 0 else "sell",
            "type": "market",
            "qty": qty_text,
            "time_in_force": "gtc",
        }
        if dry_run:
            lines.append(f"  DRY order {order}")
        else:
            accepted = http_json(f"{base_url}/v1/orders", order, api_key)
            got = (accepted.get("order") or {}) if isinstance(accepted, dict) else {}
            lines.append(f"  order {order['client_order_id']} "
                         f"status={got.get('status')} filled={got.get('filled_qty')}")
    state.save()
    return lines


def main() -> int:
    dry_run = os.environ.get("DRY_RUN") == "1"
    base_url = (os.environ.get("PREDICTED_API_URL")
                or os.environ.get("CT_API_URL")
                or "https://api.predicted.gg").rstrip("/")
    api_key = os.environ.get("CT_API_KEY", "").strip()
    commit8 = os.environ.get("RACE_COMMIT8", "").strip().lower()
    if not dry_run:
        if not api_key:
            print("CT_API_KEY required (or DRY_RUN=1)", file=sys.stderr)
            return 2
        if not COMMIT8_RE.match(commit8):
            print("RACE_COMMIT8 must be 8 hex chars", file=sys.stderr)
            return 2
    else:
        commit8 = commit8 if COMMIT8_RE.match(commit8) else "00000000"
    state = State(Path(os.environ.get("STATE_PATH",
                                      ".funding-carry-state.json")))
    tick_sec = max(60, int(os.environ.get("TICK_SEC", "1800")))
    while True:
        try:
            for line in tick(state, base_url, api_key, commit8, dry_run):
                print(line, flush=True)
        except Exception as exc:  # keep racing through transient errors
            print(f"tick error: {exc}", flush=True)
            if os.environ.get("ONCE") == "1":
                return 1
        if os.environ.get("ONCE") == "1":
            return 0
        time.sleep(tick_sec)


if __name__ == "__main__":
    raise SystemExit(main())
