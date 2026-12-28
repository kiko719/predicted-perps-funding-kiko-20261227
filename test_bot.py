"""Kill-tests for the funding-carry rules. Run: python3 test_bot.py"""

from bot import (MAX_GROSS_FRAC, drawdown_halt, floor_qty, target_frac,
                 tranche_step)

EQUITY = 100_000.0
checks = []


def check(name, cond):
    checks.append((name, bool(cond)))
    print(("PASS" if cond else "FAIL"), name)


# Signal direction: paid side only, flat in the dead zone.
check("extreme positive funding -> short", target_frac(0.0004) < 0)
check("negative funding -> long", target_frac(-0.0002) > 0)
check("baseline funding -> flat", target_frac(0.0000125) == 0.0)
check("above-baseline funding -> short carry", target_frac(0.00005) < 0)
check("slightly negative funding -> long carry", target_frac(-0.00001) > 0)

# Sizing caps: per-coin half of 3% gross, even at absurd funding.
check("per-coin cap at extreme funding",
      abs(target_frac(0.01)) <= MAX_GROSS_FRAC / 2 + 1e-12)
check("gross cap both coins",
      abs(target_frac(0.01)) + abs(target_frac(-0.01)) <= MAX_GROSS_FRAC + 1e-12)
# A -30% adverse move on a full 3% gross book costs 0.9% of equity.
check("-30% shock on full book <= 0.9% equity",
      MAX_GROSS_FRAC * 0.30 <= 0.009 + 1e-12)

# Tranche staging: one order moves at most 0.5% of equity, so reaching
# a full per-coin target takes several fills (>=10 across the race).
step = tranche_step(0.0, -1500.0, EQUITY)
check("tranche step capped at 0.25% equity", step == -250.0)
check("full gross cap needs >=10 tranche fills",
      (0.03 * EQUITY) / abs(step) >= 10)
check("dust adjustment skipped", tranche_step(-1490.0, -1500.0, EQUITY) == 0.0)
check("final tranche reaches target",
      tranche_step(-1400.0, -1500.0, EQUITY) == -100.0)

# Drawdown guard.
check("DD halt at -1.5% from peak", drawdown_halt(98_500.0, 100_000.0))
check("no halt inside guard", not drawdown_halt(99_000.0, 100_000.0))

# Qty formatting never rounds up past the intended step.
check("BTC qty floors to 4dp", floor_qty(0.00559, "BTC") == "0.0055")
check("BTC tranche step is non-zero qty",
      float(floor_qty(500.0 / 90_000.0, "BTC")) > 0)
check("ETH qty floors to 3dp", floor_qty(0.1669, "ETH") == "0.166")

failed = [n for n, ok in checks if not ok]
print(f"{len(checks) - len(failed)}/{len(checks)} PASS")
raise SystemExit(1 if failed else 0)
