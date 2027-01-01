# StockLab terminal validation

V3 is frozen in model/price_v3.json. Restore the pre-terminal application from 7585569 if needed. The legacy /api/predict XGBoost model loads on first use. The health endpoint checks readiness for V3.

## Walk-forward experiment

Run python benchmark.py in stock-app. Supply five-year yfinance Ticker.history(period="5y", auto_adjust=True) CSVs including the Date index as .research-{symbol}.csv for benchmark.symbols and ^NSEI and ^GSPC. Market data is excluded from Git. Downloads may change after corporate actions. Price history ends 2026-12-29. Prices are adjusted as of download. The latest incomplete observations are outside the study window.

Four expanding training windows start testing in January and July of 2025 and 2026. Training labels end strictly before the trailing six-month calibration period. Calibration labels end before each test window and boundary-crossing labels are discarded. NVDA and TCS.BO are excluded from all challenger fits and calibration. V3 is an external frozen reference whose prior symbol exposure may differ. Its original calibration is preserved. See model/walk.json for 962 paired observations.

|Model|MAE (pp)|RMSE (pp)|Direction|80% coverage|Mean width (pp)|
|---|---:|---:|---:|---:|---:|
|Previous close|1.7120|2.6474|Abstains|79.63%|5.665|
|V3|1.7157|2.6400|48.96%|80.35%|5.718|
|Ridge|1.7256|2.6543|48.54%|79.73%|5.761|
|Elastic Net|1.7184|2.6507|48.54%|80.25%|5.756|
|XGBoost|1.8322|2.8711|47.40%|79.63%|5.758|

Errors are next-session simple return percentage points. For challengers and previous close, intervals use the empirical 80th percentile of absolute calibration errors divided by trailing 20-session volatility floored at 0.2%. Widths report the full interval. Direction counts exact sign matches when the model predicts a nonzero return. Coverage is empirical, with no guarantee for individual forecasts.

The feature builder in app/price_forecast.py supplies both V3 inference and research. V3 uses the exported feature order, scaling and coefficients. The research-only challengers add normalized EMA and MACD plus same-market index and excess returns. Missing values are excluded. This fixed universe favors survivors, lacks delistings and reliable historical sector memberships, and spans only two holdout names. No reliable superiority was established. Keep V3 experimental and show previous close alongside it.

No point-in-time headline archive or labeled finance corpus was supplied. Neither a FinBERT comparison nor a price-plus-news backtest was performed. Live headline tone remains contextual. Revisions, timestamp uncertainty and source availability prevent defensible retrospective joins.

## Operations

Yahoo is the default. TIINGO_TOKEN optionally enables a server-side fallback for eligible US symbols with confirmed USD metadata. It needs independent credentialed testing. Never put the token in JavaScript. /api/news is independent. /api/price-forecast defaults to including news for compatibility. The dashboard requests include_news=false. Daily snapshots expire at the next minute boundary.

Regular sessions use pandas-market-calendars plus an Indian closure overlay for 2026 and 2027. Review [NSE dates](https://nsearchives.nseindia.com/content/circulars/CMTR78111.pdf) annually and verify unscheduled closures, BSE differences and special trading sessions separately. Invalid or missing latest prices block V3. Historical charts can still show the last valid bar. Sanity checks cannot independently certify all corporate actions or detect every historical gap.


## Exchange verification

If Yahoo returns a missing final close for an NSE or BSE listing, the service can use a single final-session OHLCV record from the official NSE or BSE equity bhavcopy. The listing, exchange, session, prior trading date, high, low, closing quote and prior adjusted close must agree. The service rejects ambiguous records, invalid prices or volume, splits and dividends on that session. It never patches older adjusted history. Exchange archives can be delayed or inaccessible from a hosting region. A failed verification leaves the forecast unavailable. The chart can show verified historical bars. A panel retry requests a fresh snapshot without clearing unrelated tickers or bypassing provider throttling.

## Browser regression checks

Run from stock-app with Chrome, Playwright for Python, httpx and pytest installed in addition to the application requirements.

```sh
python -m pytest -q
python qa_failures.py
python tools_terminal_check.py --screenshots
python tools_terminal_check.py --url https://stocklab-qf07.onrender.com
```

The failure suite intercepts requests in Chrome. The terminal checks use provider data, require connectivity and verify both themes at 320, 375, 390, 768, 1024 and 1440 pixels. Screenshots are updated only with the screenshots flag.
