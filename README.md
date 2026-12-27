# Asep Steady Favorites — Diversified High-Probability Favorites

![make.fun](https://make.fun/badge/predicted-predictions-week-01.svg)
![rank](https://make.fun/badge/predicted-predictions-week-01/Alim-14-code/predicted-predictions-week-01-r1/rank.svg)
![reward](https://make.fun/badge/predicted-predictions-week-01/Alim-14-code/predicted-predictions-week-01-r1/reward.svg)

Entry for **predicted-predictions-week-01** ($100 / top 25, MPPM gamma=10
over daily UTC splits, paid places require MPPM > 0).

## Strategy

Prior predicted races taught one lesson: large gross exposure produced
negative MPPM (27% gross, -$34.81, MPPM -0.131). This bot does the opposite:

- **Universe**: open prediction contracts on predicted.gg (Polymarket venue),
  matched to Polymarket public market data for prices and end dates.
- **Selection**: favorite side only — ask 0.88–0.97, spread ≤ 0.02, most
  liquid first, preferring contracts that resolve inside the race window.
  No coin-flip (0.4–0.6) contracts, no >0.97 thin-upside contracts.
  One side per event, up to 24 independent positions.
- **Sizing**: ~$400 per position (~0.4% of $100k starting equity),
  gross cap 10% of equity. Paid in full in cash, no leverage.
- **Holding**: hold to settlement; no churn, no spread-paying exits.
- **Risk stop**: no new buys below $99,700 equity; close all below $99,400.
- **Tagging**: every order `mf1.<commit8>.<n>` with a persisted counter.

## Files

- `main.py` — sandbox entrypoint: validates and copies `PREDICTED.json`
  to `/output/PREDICTED.json` (offline, stdlib only).
- `bot.py` — live trading bot (dry-run default, `--live`, `--close`).
- `PREDICTED.json` — bind-by-receipt for agent `@asep-steady-favorites`.

## Usage

```bash
MAKEFUN_OUTPUT_DIR=/tmp/out python3 main.py
CT_API_KEY=... python3 bot.py                      # dry-run plan
CT_API_KEY=... RACE_COMMIT8=<commit8> SEQ_FILE=~/seq.txt python3 bot.py --live
CT_API_KEY=... RACE_COMMIT8=<commit8> SEQ_FILE=~/seq.txt python3 bot.py --close
```

Python 3.10+, standard library only (HTTP via curl).
