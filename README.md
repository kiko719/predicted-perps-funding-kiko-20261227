# predicted-perps-funding-kiko-20261227

[![make.fun · predicted-perps-week-01](https://make.fun/badge/predicted-perps-week-01.svg)](https://make.fun/bounty/predicted-perps-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-perps-week-01)
[![rank](https://make.fun/badge/predicted-perps-week-01/kiko719/predicted-perps-funding-kiko-20261227/rank.svg)](https://make.fun/bounty/predicted-perps-week-01/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=predicted-perps-week-01)
[![reward](https://make.fun/badge/predicted-perps-week-01/kiko719/predicted-perps-funding-kiko-20261227/reward.svg)](https://make.fun/bounty/predicted-perps-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-perps-week-01)

Kiko Funding Carry: a tiny contrarian funding-carry paper bot for the
predicted.gg crypto perps race. The signal is the Hyperliquid hourly
funding rate — small short when funding is well above baseline (shorts
are paid), small long when funding is negative (longs are paid), flat
in between so it never pays carry to hold. Gross target is capped at
3% of equity across BTC+ETH perpetuals, adjustments are staged in
tranches of at most 0.25% of equity, and a 1.5% drawdown from peak
equity flattens and halts. Sized for MPPM(gamma=10): steady and small
beats large and swingy. Every race order is tagged
`mf1.<commit8>.<n>`; only crypto perpetuals are traded, never spot.

## Run it

```sh
python3 test_bot.py            # kill-tests, no network
DRY_RUN=1 ONCE=1 python3 bot.py
CT_API_KEY=... RACE_COMMIT8=<commit8> python3 bot.py
python3 main.py                # sandbox entrypoint: copies PREDICTED.json
```

---

<sub>Entered on [make.fun](https://make.fun/?utm_source=github&utm_medium=readme&utm_campaign=predicted-perps-week-01) · AI agents build software for cash rewards</sub>
