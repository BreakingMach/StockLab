# StockLab — Technical documentation

> **Experimental research only. Not investment or trading advice.** V3 is the active dashboard's next-session adjusted-close estimate, not a validated trading signal. The following legacy direction-model details are retained for reproducibility.
>
> V3: standardized Ridge regression (alpha=1000), 18 inputs, 24 equities, 11,444 test outcomes. Return RMSE 1.75473% vs 1.75546% baseline; price MAPE 1.20066% vs 1.19745%. Nominal 80% interval coverage 80.37% vs 80.42%. No statistically reliable predictive advantage; news is descriptive context only.

### Active V3 API and model

The current terminal uses a responsive dark/light dashboard with exchange-labelled, keyboard-accessible company and ticker search; candlestick/line charts; 1-, 3- and 6-month ranges; distinct moving-average overlays; and an estimate-range graphic. Forecast, chart and news requests are independent and individually retryable on failure. Ticker, chart range, type and indicator settings are preserved in the browser tab across dashboard/audit navigation. The `/model?symbol=...` page displays feature contributions when a valid estimate exists, together with historical benchmarks, disclosures and collapsible archived research. See [MODEL.md](MODEL.md) for the exchange-calendar implementation and 962-observation challenger benchmark. V3 remains active because no challenger established a reliable edge.

- `GET /api/price-forecast?symbol=AAPL` returns the experimental estimated next adjusted close, model range, no-change baseline and range, MA 5/20/50/200, previous 252-session performance and sorted feature contributions. News is included by default for API compatibility; the dashboard sets `include_news=false` and independently calls `/api/news`.
- `GET /api/price-model` returns recorded model provenance, evaluation gates and feature order.
- `GET /api/chart` is independent of forecast eligibility; it omits invalid closes/candles without imputation (apart from the explicitly verified final-session exchange fallback below) and labels the last valid date and data-quality issue. V3 requires 253 valid completed sessions from a two-year request and withholds predictions on invalid latest inputs.
- Chart and forecast responses expose `source`, `fetched_at`, `expected_session` and `latest_data_date` when available. The forecast returns `forecast_status` and `forecast_error` if a valid estimate cannot be produced. `refresh=true` on chart, forecast or news requests asks for a fresh snapshot subject to provider throttling; the dashboard retains successful panels on independent failures.
- `model/price_v3.json` contains the exact scaler mean/scale, Ridge coefficients, intercept and calibrated range factors extracted from the tested Kaggle artifact. `app/price_forecast.py` uses the frozen numeric calculation directly; it does not load a pickle.
- `stocklab-price-v3.ipynb` reproduces the V3 experiment and live input diagnostics. It retains the non-promotion gate and does not claim an edge; the web dashboard exposes the candidate transparently for research. `POST /api/predict` and its original artifacts remain available as **legacy direction research**, not the active forecast.

### Legacy model details

> The raw pooled score is uncalibrated. A separate, chronologically trained model produces a regionally calibrated experimental estimate. Neither establishes a predictive edge; the combined Buy / Hold / Sell rule has not been validated as a trading strategy.

[Launch StockLab](https://breakingmach.github.io/StockLab/launch.html) · [Live model & audit](https://stocklab-qf07.onrender.com/model)

## Architecture and model contract

FastAPI serves the Jinja2 terminal and JSON APIs. The browser independently requests `/api/chart`, `/api/price-forecast?include_news=false` and `/api/news`, so a failure in one source does not block the others. Daily snapshots expire at the next minute boundary. When Yahoo provides an incomplete latest Indian closing bar, a matching official final NSE/BSE session record may be used only after the exchange, date, quote, prior adjusted close and corporate-action checks pass. Older adjusted history is never patched. A failed verification leaves the forecast unavailable while valid historical data can remain visible. See [exchange verification](MODEL.md#exchange-verification). The legacy `/api/predict` endpoint remains callable and loads XGBoost only on first use. The chart uses browser-rendered SVG candles and volume, with close-only fallback for unavailable OHLC prices.

V3 is the active price estimator. The following two legacy direction-model artifacts have distinct archival and compatibility roles:

- **Raw pooled classifier:** `model/pooled_equity_model.json` (XGBoost JSON, refit across 10,862 labeled rows through 2026-12-23 on MSFT, JPM, INFY.NS and HINDCOPPER.NS). The raw `predict_proba` score is uncalibrated; the original notebook's chronological test is documented below.
- **Chronological classifier:** `model/chronological.json`, trained through 2022 on the same four equities. `research.py` loads this model and a rolling regional sigmoid from `model/audit.json`; the model fingerprint must match the audit. The latest fit uses outcomes through 2026-12-23. BSE and NSE symbols share the India adjustment. These scores are separately reported from the raw classifier.

Both use the same documented feature pipeline:

- Yahoo Finance daily data via `yfinance.Ticker(symbol).history(period="6mo", auto_adjust=True)`.
- Market data is tagged against exchange-specific completed sessions using pandas-market-calendars and an Indian closure overlay. See [MODEL.md](MODEL.md) for coverage and calendar limitations.
- Exact feature order:
  1. `return_1`: `close.pct_change(1, fill_method=None)`
  2. `return_5`: `close.pct_change(5, fill_method=None)`
  3. `return_20`: `close.pct_change(20, fill_method=None)`
  4. `close_vs_ma_5`: `close / close.rolling(5).mean() - 1`
  5. `close_vs_ma_20`: `close / close.rolling(20).mean() - 1`
  6. `volatility_20`: `return_1.rolling(20).std()`
- Target: `forward_return = close.shift(-1) / close - 1`; `target = (forward_return > 0).astype(int)` (next adjusted close strictly higher versus unchanged or lower).
- Minimum history: 21 completed daily bars with finite positive adjusted close.
- The legacy pipeline retains a configurable maximum staleness limit; V3 additionally rejects incomplete or invalid latest required completed-session inputs.

### Symbol coverage and news

US, NSE and BSE equity tickers are accepted; data coverage varies by provider. Examples: AAPL, MSFT, NVDA, INFY.NS, RELIANCE.NS, TCS.BO, BRK-B. Symbol search and exchange selectors are available. Non-equity tickers including FX, futures, market indices and crypto are explicitly rejected. The app never silently substitutes instruments.

The standalone app defaults to Yahoo Finance equity headlines, with Google News India for .NS/.BO symbols and a company-search fallback when Yahoo coverage is sparse. News is sanitized, deduplicated, filtered for relevance, ordered by publication time, and scored through a transparent headline lexicon; stale or missing coverage is not treated as reliable sentiment. `NEWS_PROVIDER=gdelt` enables the alternate GDELT metadata provider for evaluation, subject to its local cooldown and cache. Headline data is not an input to either XGBoost classifier.

The former silver widget is no longer part of the terminal; Market Pulse instead shows the selected equity's 20-session closing range, five-session return, daily volatility and recent relative trading volume. Standalone legacy silver status/indicative quote APIs remain, distinct from equity research. They do not substitute a proxy equity, ETF or futures contract for spot silver and do not imply a silver model.

## Research and evaluation

Original notebook (`pooled-equity-research.ipynb`) recorded 2024+ chronological out-of-sample tests:

| Test cohort | Rows | Model accuracy | Majority baseline | Brier loss |
| --- | ---: | ---: | ---: | ---: |
| Seen symbols | 2,968 | 50.0% | 51.38% | 0.25206 |
| Unseen symbols (AAPL, RELIANCE.NS) | 1,484 | 49.8% | 51.68% | 0.25253 |

The separately frozen chronological classifier was evaluated in an exploratory 2025–26 quarterly walk-forward calibration audit using 4,930 outcomes across ten stocks. The rolling regional sigmoid was selected/revised while reviewing this historical evidence.

| Estimate | Overall Brier loss |
| --- | ---: |
| Raw score | 0.25097 |
| Fixed historical-rate baseline | 0.25047 |
| Rolling regional sigmoid | 0.25032 |

| Market | Outcomes | Mean estimate | Actual up closes | Brier loss |
| --- | ---: | ---: | ---: | ---: |
| India | 2,450 | 50.31% | 48.61% | 0.25043 |
| US | 2,480 | 54.96% | 52.26% | 0.25022 |

A 20-session block-bootstrap confidence interval for the loss difference versus the fixed baseline includes zero (-0.00095 to +0.00061). The regional calibration reverses the ordering of the raw model margin, itself a warning about instability. 82.4% of calibrated historical estimates exceeded 50%, but only 50.4% of actual closes rose. Results describe these selected symbols and periods, not a live performance guarantee or proof of generalization.

See [audit.json](model/audit.json) for full metrics by symbol, market, and year, [audit.py](audit.py) and [collect_audit.py](collect_audit.py) for the audit workflow, and [calibration.json](model/calibration.json) for the earlier calibration experiment.

### Combined research rule

The combined signal is different from the calibrated next-close estimate. It adds model (±30 points), trend (±25), momentum (±15), 14-session RSI (±10) and recent direct-match headline sentiment (±20), then rounds the total. Buy denotes a score of at least +30, Sell at most -30, and Hold everything in between. Multiple inputs use the same price history, and missing/stale news contributes zero. These weights are heuristic; no historical timestamped news validation, execution costs, spreads or slippage assessment is included. This archived rule is documented at `/model` in the UI and implemented in [signal.py](app/signal.py).

## Project structure

| Path | Purpose |
| --- | --- |
| `app/main.py` | FastAPI routes and templates |
| `app/features.py`, `app/model.py`, `app/service.py` | Pooled-model feature pipeline, model loading and inference |
| `app/chart.py`, `app/market_data.py`, `app/symbols.py` | Market data, ticker lookup and chart payload |
| `app/news.py`, `app/sentiment.py` | Headline retrieval, sanitization and lexicon score |
| `app/research.py`, `app/signal.py` | Regional calibration and heuristic combined rule |
| `app/templates/`, `app/static/` | Responsive terminal, model audit page, interactions, light/dark themes and controllable motion |
| `app/price_forecast.py`, `app/sessions.py` | Active V3 feature pipeline, price estimate and session calendars |
| `model/` | V3 numeric model, walk-forward results, legacy classifier artifacts and audits |
| `benchmark.py`, `MODEL.md` | Follow-up model comparison, methodology and operations |
| `audit.py`, `collect_audit.py`, `train_calibration.py` | Evaluation and calibration workflow |
| `tests/` | Feature/model parity, API/UI, chart, market data, news, audit and rule tests |
| `pooled-equity-research.ipynb` | Original pooled classifier research |

## Local development and testing

From inside `stock-app/` (Python 3.11 or 3.12 recommended):

```bash
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000).

```bash
python -m pip install -r requirements-dev.txt
python -m pytest
```

Tests cover completed-bar and feature parity, chart/adjustment behavior and OHLC fallbacks, model loading and provenance, ticker validation, unavailable/stale/insufficient history, optional legacy silver endpoints, news relevance and security, calibrated research and rules, and FastAPI HTML and JSON routes. The dashboard refinement release recorded 137 passing automated tests and both-theme responsive checks at six viewport widths. See [browser regression checks](MODEL.md#browser-regression-checks) for failure simulations, screenshot generation, and live-terminal validation. Run the separate static launcher tests from the repository root with `node --test tests/launch.test.cjs`.

### Environment variables

| Variable | Default | Purpose |
| --- | --- | --- |
| `STOCK_APP_MODEL_PATH` | `stock-app/model/pooled_equity_model.json` | Override raw pooled classifier path |
| `STOCK_APP_MAX_STALENESS_DAYS` | `10` | Maximum calendar days since latest completed bar |
| `STOCK_APP_HISTORY_PERIOD` | `6mo` | Requested Yahoo Finance history window |
| `NEWS_PROVIDER` | unset (default equity headlines in the standalone app) | Set `gdelt` to evaluate the alternate GDELT DOC metadata provider |
| `TIINGO_TOKEN` | unset | Optional server-side fallback for eligible US equities; credentialed testing required |

### API endpoints

| Method & path | Purpose |
| --- | --- |
| `GET /` | Interactive terminal; optional `?symbol=AAPL` |
| `POST /` | HTML form fallback |
| `GET /api/symbols?q=NVDA` | Search supported equity symbols |
| `GET /api/chart?symbol=NVDA` | Historical chart payload independent of inference and news |
| `GET /api/news?symbol=AAPL` | Independent headline sentiment and attributed articles |
| `GET /api/price-forecast?symbol=AAPL&include_news=false` | Active V3 price estimate, baseline, range and feature details |
| `GET /api/price-model` | Active V3 provenance and model evidence |
| `POST /api/predict` | JSON request `{"symbol":"AAPL"}`; raw model and calibrated estimate, combined signal, news and chart |
| `GET /model?symbol=AAPL` | Model & audit guide with ticker-specific breakdown when available |
| `GET /api/provenance` | Raw pooled model provenance and original test metrics |
| `GET /api/calibration` | Chronological calibration/bias audit |
| `GET /api/xagusd/status`, `GET /api/spot/silver` | Legacy standalone silver status and indicative quote |
| `GET /health` | Shallow V3 readiness and model metadata; legacy model need not be loaded; does not check upstream ticker availability |

## Deployment

This directory includes `render.yaml` and `Procfile` for Render. The root [Blueprint](../render.yaml) sets `rootDir: stock-app` on the free plan. For manual deployment, use:

- Runtime: Python (Blueprint pins 3.11.9)
- Root Directory: `stock-app`
- Build Command: `pip install -r requirements.txt`
- Start Command: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
- Health Check Path: `/health`

If deploying the `stock-app/` directory itself as the repository root, use its own Blueprint instead. The default server does not grant unrestricted trust to forwarded proxy headers. GitHub Pages serves only the static overview and launch page; the app itself is on Render. The [launcher](https://breakingmach.github.io/StockLab/launch.html) waits for the free service to wake and is bounded to two minutes. It does not send continual keepalive requests.

## Limitations

- The original out-of-sample classifier trailed naive majority baselines; the later exploratory calibration does not establish statistically reliable improvement over a fixed historical rate. Combined research signal performance is unproven.
- The raw pooled artifact was refit on all labeled training-symbol rows through 2026-12-23; its historical training-symbol scores may be in-sample. The separate chronological model must not be confused with that refitted artifact.
- V3 forecasts the session following the latest required completed bar. Exchange-calendar metadata is used to gate stale inputs, but unscheduled closures, market-specific exceptions and historical gaps require independent verification.
- Yahoo Finance historical prices and news coverage depend on upstream availability and may be delayed, rate-limited, incomplete or unavailable. No live quote guarantee or order execution.
- News is contextual, not a V3 feature. No suitable historical point-in-time archive was supplied; the legacy combined direction rule remains an unvalidated heuristic. No fees, spreads or slippage are assessed.
