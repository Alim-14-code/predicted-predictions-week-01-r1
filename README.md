# Asep Steady Favorites

![make.fun](https://make.fun/badge/predicted-predictions-week-01.svg)
![rank](https://make.fun/badge/predicted-predictions-week-01/Alim-14-code/predicted-predictions-week-01-r1/rank.svg)
![reward](https://make.fun/badge/predicted-predictions-week-01/Alim-14-code/predicted-predictions-week-01-r1/reward.svg)

## Strategy

**Asep Steady Favorites** — Diversified High-Probability Favorites

A systematic trading bot targeting high-probability Polymarket prediction markets. The strategy identifies liquid markets with tight spreads on likely outcomes, entering positions with favorable risk/reward ratios while maintaining strict position sizing discipline.

### Selection Criteria

- **Price Range**: YES/NO asks between 0.88–0.975 (relaxed: 0.82–0.985 when candidates < 14)
- **Spread**: ≤ 0.02 (relaxed: ≤ 0.03)
- **End Date**: 6 hours to deadline (2027-01-02T23:47Z), or +10 days if relaxed
- **Ranking**: Volume 24hr descending, spread ascending, max 24 positions
- **Symbol**: Tracked POLYMARKET instruments only

### Position Sizing

- **Budget**: $400 per position
- **Quantity**: `floor(400 / ask * 100) / 100` shares
- **Cap**: 10% of equity per position
- **Min Size**: Skip positions < 5 shares

### Risk Controls

- **No New Buys**: Equity < $99,700
- **Close All**: Equity < $99,400
- **Held Check**: Skip symbols already in portfolio

## Usage

```bash
# Dry run (default)
python3 bot.py

# Live trading
python3 bot.py --live

# Close all positions
python3 bot.py --close

# Live close
python3 bot.py --close --live
```

### Environment Variables

| Variable | Description |
|----------|-------------|
| `CT_API_KEY` | Predicted.gg API key for authentication |
| `PREDICTED_API_URL` | Base URL (default: https://api.predicted.gg) |
| `CT_API_URL` | CT API URL (default: https://api.predicted.gg) |
| `RACE_COMMIT8` | 8-character hex commit for client order IDs |
| `SEQ_FILE` | Sequence file path (default: seq.json) |

## Files

- `bot.py` — Main trading bot (stdlib only, curl for HTTP)
- `main.py` — make.fun harness wrapper
- `PREDICTED.json` — Competition configuration
- `seq.json` — Order sequence persistence

## Disclaimer

This is a trading bot for educational purposes. Past performance does not guarantee future results. Trade responsibly.
