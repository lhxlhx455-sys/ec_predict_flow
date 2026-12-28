# BTC / ETH 5-minute event-contract signals

This standalone module generates **paper signals only** for BTCUSDT and ETHUSDT using Binance Spot market data. It does not place orders and requires no API keys.

## What it does
- Scans only BTCUSDT and ETHUSDT.
- Uses completed 5-minute candles and EMA 9/21/50, RSI(14), MACD, short-term momentum, and relative volume to score direction.
- Generates UP/DOWN signals for the active 5-minute window only when the scheduled run arrives within 90 seconds of that window opening.
- Uses the active 5-minute candle's actual open as the event reference price and its close timestamp as the settlement deadline.
- Settles against the exact matching Binance 1-minute close candle. If that exact candle is unavailable, the signal remains pending; the program never substitutes a later price.
- Stores signal history and settlement results in `binance_signal_bot/signals.sqlite3`, then prints settled win/loss/flat counts and win rate.

## GitHub Actions
The workflow runs every five minutes at minutes 1, 6, 11, ... (UTC) to avoid the busiest top-of-hour minute. GitHub Actions scheduled jobs can still be delayed; if the run is more than 90 seconds after the active 5-minute window opens, it skips creating a stale signal. Existing due signals are still settled when possible.

1. Open repository **Settings → Actions → General → Workflow permissions**.
2. Select **Read and write permissions** so the workflow can commit SQLite history.
3. Open the **Actions** tab and run **Binance Spot Signals** manually, or wait for its schedule.
4. Open the latest run and inspect the **Run scanner** step for `SIGNAL`, `SETTLEMENT`, and `STATS` lines.
5. The history is committed to `binance_signal_bot/signals.sqlite3`.

## Configuration
- `MIN_SCORE`: minimum rule-based score; current workflow value is 2.0.
- `QUOTE_ASSETS`: retained for exchange metadata filtering; this module explicitly selects BTCUSDT and ETHUSDT.

## Important limitations
- This is a transparent indicator baseline, not a trained model or a proven high-win-rate strategy. A score is not a probability.
- The reported win rate is based on settled UP/DOWN direction signals only; FLAT is reported separately.
- Binance spot close-price settlement is a proxy for direction, not a full Polymarket execution/P&L calculation. Fees, spread, slippage, contract pricing, and market liquidity are not included.
- GitHub Actions has a minimum scheduled interval of five minutes and scheduled runs may be delayed. This is not a continuous terminal or a real-time 3-second signal feed.
- Keep this in paper-signal mode; no wallet credentials or live order code are used.

## Local run
Use Python 3.12 or newer:
```bash
python binance_signal_bot/bot.py
```
