# BTC / ETH 5-minute event-contract signals

This module generates **paper signals only** for BTCUSDT and ETHUSDT using Binance Spot market data. It never places live orders.

## Strategy filters
- Scans BTCUSDT and ETHUSDT only; prediction horizon remains 5 minutes.
- Uses completed 5-minute candles and requires the 5-minute EMA 9/21/50 trend to agree with the completed 15-minute EMA 9/21/50 trend.
- Requires ADX >= 18 to avoid weak, sideways conditions; adds a score bonus when ADX >= 25.
- Requires RSI to be in a trend-supporting, non-extreme range: 50-68 for UP and 32-50 for DOWN.
- Confirms MACD momentum, short-term momentum, and relative volume. Relative volume below 0.75x is filtered out.
- Requires a score of at least 4.5. A score is a rule-based filter, not a probability or guaranteed win rate.
- If trend, momentum, RSI, ADX, or volume conditions disagree, no signal is generated.

## Signal timing and settlement
- The scheduled runner executes every five minutes at UTC minutes 1, 6, 11, ...; GitHub may delay scheduled jobs.
- A new signal is created only if the run arrives within 90 seconds after the active 5-minute window opens; otherwise the stale entry is skipped.
- Entry is the actual open of the active 5-minute Binance candle; expiry is that candle's close timestamp.
- Settlement uses the exact matching Binance 1-minute close candle. If unavailable, the signal remains pending; a later price is never substituted.
- History and settlement outcomes are stored in `binance_signal_bot/signals.sqlite3`.

## GitHub Actions
1. Open repository **Settings → Actions → General → Workflow permissions**.
2. Select **Read and write permissions** so Actions can commit SQLite history.
3. Open **Actions → Binance Spot Signals** to inspect runs.
4. In the **Run scanner** log, inspect `SIGNAL`, `SETTLEMENT`, and `STATS` lines.

## Important limitations
- This is a stricter indicator-based baseline, not a trained or independently validated predictive model. Fewer signals are expected; no high win rate is promised.
- Evaluate performance using out-of-sample history and a meaningful sample size. Do not loosen filters merely to increase signal count.
- Reported win rate is based on settled UP/DOWN direction signals; FLAT is reported separately.
- Binance spot close-price settlement is only a directional proxy. It does not model event-contract odds, fees, spread, slippage, liquidity, or actual P&L.
- GitHub Actions is not a continuous real-time feed and may be delayed. The program remains paper-signal only.

## Local run
Python 3.12 or newer:
```bash
python -m py_compile binance_signal_bot/bot.py
python binance_signal_bot/bot.py
```
