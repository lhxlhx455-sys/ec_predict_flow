# Binance Spot Signals

This standalone module scans active Binance Spot USDT symbols, ranks them by 24h quote volume, and generates 1m/3m/5m directional paper signals. SQLite stores each signal and later settles it against a completed 1m candle.

## Safety and scope
- Signals only: no order placement and no API key required.
- Default universe is the top 60 active Spot USDT pairs by 24h quote volume. It does not include Futures, Margin, Options, or every quote-asset market. Set TOP_N to change coverage.
- GitHub Actions scheduled workflows run no more frequently than every 5 minutes. This workflow runs every 5 minutes, not every minute. It still evaluates the three horizons using completed candles and settles due signals on subsequent runs.
- Win rate is calculated only from settled WIN/LOSS signals. FLAT is reported separately. The score is a rule-based indicator score, not a probability or guaranteed win rate.
- Backtest-like close-price settlement excludes fees, spread, slippage, and event-contract payout rules. Validate out of sample before relying on it.

## Setup
1. In GitHub, open Settings → Actions → General → Workflow permissions and enable Read and write permissions so Actions can commit the SQLite history.
2. Open the Actions tab and run “Binance Spot Signals” manually once, or wait for the schedule.
3. Review logs for SIGNAL and STATS. History is committed to binance_signal_bot/signals.sqlite3.
4. Edit TOP_N, MIN_SCORE, and QUOTE_ASSETS in .github/workflows/binance-signals.yml.

## Strategy
EMA 9/21/50, RSI(14), MACD, short-term momentum, and relative volume vote on direction. A signal is emitted only when the stronger side reaches MIN_SCORE. This is a transparent baseline, not a trained or validated high-win-rate model.

## Local run
Install Python 3.12 or newer, then run:
    python binance_signal_bot/bot.py
