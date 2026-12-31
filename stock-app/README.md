# StockLab — Technical documentation

> **Experimental research only. Not investment or trading advice.** V3 is the active dashboard's next-session adjusted-close estimate, not a validated trading signal. The following legacy direction-model details are retained for reproducibility.
>
> V3: standardized Ridge regression (alpha=1000), 18 inputs, 24 equities, 11,444 test outcomes. Return RMSE 1.75473% vs 1.75546% baseline; price MAPE 1.20066% vs 1.19745%. Nominal 80% interval coverage 80.37% vs 80.42%. No statistically reliable predictive advantage; news is descriptive context only.

### Active V3 API and model

- `GET /api/price-forecast?symbol=AAPL` returns the experimental estimated next adjusted close, model range, no-change baseline and range, MA 5/20/50/200, previous 252-session performance, sorted feature contributions and separately retrieved news.
- `GET /api/price-model` returns recorded model provenance, evaluation gates and feature order.
- `GET /api/chart` is independent of forecast eligibility; it omits invalid closes/candles without imputation and labels the last valid date and data-quality issue. V3 requires 253 valid completed sessions from a two-year request and withholds predictions on invalid latest inputs.
- `model/price_v3.json` contains the exact scaler mean/scale, Ridge coefficients, intercept and calibrated range factors extracted from the tested Kaggle artifact. `app/price_forecast.py` uses the frozen numeric calculation directly; it does not load a pickle.
- `stocklab-price-v3.ipynb` reproduces the V3 experiment and live input diagnostics. It retains the non-promotion gate and does not claim an edge; the web dashboard exposes the candidate transparently for research. `POST /api/predict` and its original artifacts remain available as **legacy direction research**, not the active forecast.

### Legacy model details

> The raw pooled score is uncalibrated. A separate, chronologically trained model produces a regionally calibrated experimental estimate. Neither establishes a predictive edge; the combined Buy / Hold / Sell rule has not been validated as a trading strategy.

[Launch StockLab](https://breakingmach.github.io/StockLab/launch.html) · [Live model & audit](https://stocklab-qf07.onrender.com/model)

## Architecture and model contract

FastAPI serves the Jinja2 terminal and JSON APIs. The browser requests `/api/chart` separately from `/api/price-forecast`, so a chart can load before or without successful inference and news retrieval. A short-lived cache is keyed by ticker and requested period. The legacy `/api/predict` endpoint remains callable. The chart uses browser-rendered SVG candles and volume, with close-only fallback for unavailable OHLC prices.

Two model artifacts have distinct roles:

- **Raw pooled classifier:** `model/pooled_equity_model.json` (XGBoost JSON, refit across 10,862 labeled rows through 2026-12-23 on MSFT, JPM, INFY.NS and HINDCOPPER.NS). The raw `predict_proba` score is uncalibrated; the original notebook's chronological test is documented below.
- **Chronological classifier:** `model/chronological.json`, trained through 2022 on the same four equities. `research.py` loads this model and a rolling regional sigmoid from `model/audit.json`; the model fingerprint must match the audit. The latest fit uses outcomes through 2026-12-23. BSE and NSE symbols share the India adjustment. These scores are separately reported from the raw classifier.

Both use the same documented feature pipeline:

- Yahoo Finance daily data via `yfinance.Ticker(symbol).history(period="6mo", auto_adjust=True)`.
- Bars dated today (in the exchange timezone) are excluded: `prices.index < pd.Timestamp.now(tz=prices.index.tz).normalize()`.
- Exact feature order:
  1. `return_1`: `close.pct_change(1, fill_method=None)`
  2. `return_5`: `close.pct_change(5, fill_method=None)`
  3. `return_20`: `close.pct_change(20, fill_method=None)`
  4. `close_vs_ma_5`: `close / close.rolling(5).mean() - 1`
  5. `close_vs_ma_20`: `close / close.rolling(20).mean() - 1`
  6. `volatility_20`: `return_1.rolling(20).std()`
- Target: `forward_return = close.shift(-1) / close - 1`; `target = (forward_return > 0).astype(int)` (next adjusted close strictly higher versus unchanged or lower).
- Minimum history: 21 completed daily bars with finite positive adjusted close.
- The latest completed bar is rejected when older than the configured staleness limit (10 calendar days by default).

### Symbol coverage and news

US, NSE and BSE equity tickers are accepted; data coverage varies by provider. Examples: AAPL, MSFT, NVDA, INFY.NS, RELIANCE.NS, TCS.BO, BRK-B. Symbol search and exchange selectors are available. Non-equity tickers including FX, futures, market indices and crypto are explicitly rejected. The app never silently substitutes instruments.

The standalone app defaults to Yahoo Finance equity headlines, with Google News India for .NS/.BO symbols and a company-search fallback when Yahoo coverage is sparse. News is sanitized, deduplicated, filtered for relevance, and scored through a transparent headline lexicon; stale or missing coverage is not treated as reliable sentiment. `NEWS_PROVIDER=gdelt` enables the alternate GDELT metadata provider for evaluation, subject to its local cooldown and cache. Headline data is not an input to either XGBoost classifier.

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

The combined signal is different from the calibrated next-close estimate. It adds model (±30 points), trend (±25), momentum (±15), 14-session RSI (±10) and recent direct-match headline sentiment (±20), then rounds the total. Buy denotes a score of at least +30, Sell at most -30, and Hold everything in between. Multiple inputs use the same price history, and missing/stale news contributes zero. These weights are heuristic; no historical timestamped news validation, execution costs, spreads or slippage assessment is included. The full calculation is documented at `/model` in the UI and implemented in [signal.py](app/signal.py).

## Project structure

| Path | Purpose |
| --- | --- |
| `app/main.py` | FastAPI routes and templates |
| `app/features.py`, `app/model.py`, `app/service.py` | Pooled-model feature pipeline, model loading and inference |
| `app/chart.py`, `app/market_data.py`, `app/symbols.py` | Market data, ticker lookup and chart payload |
| `app/news.py`, `app/sentiment.py` | Headline retrieval, sanitization and lexicon score |
| `app/research.py`, `app/signal.py` | Regional calibration and heuristic combined rule |
| `app/templates/`, `app/static/` | Responsive terminal, model audit page, interactions, light/dark themes and controllable motion |
| `model/` | Two classifier artifacts, calibration metadata and bias audit |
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

Tests cover completed-bar and feature parity, chart/adjustment behavior and OHLC fallbacks, model loading and provenance, ticker validation, unavailable/stale/insufficient history, optional legacy silver endpoints, news relevance and security, calibrated research and rules, and FastAPI HTML and JSON routes. Run the separate static launcher tests from the repository root with `node --test tests/launch.test.cjs`.

### Environment variables

| Variable | Default | Purpose |
| --- | --- | --- |
| `STOCK_APP_MODEL_PATH` | `stock-app/model/pooled_equity_model.json` | Override raw pooled classifier path |
| `STOCK_APP_MAX_STALENESS_DAYS` | `10` | Maximum calendar days since latest completed bar |
| `STOCK_APP_HISTORY_PERIOD` | `6mo` | Requested Yahoo Finance history window |
| `NEWS_PROVIDER` | unset (default equity headlines in the standalone app) | Set `gdelt` to evaluate the alternate GDELT DOC metadata provider |

### API endpoints

| Method & path | Purpose |
| --- | --- |
| `GET /` | Interactive terminal; optional `?symbol=AAPL` |
| `POST /` | HTML form fallback |
| `GET /api/symbols?q=NVDA` | Search supported equity symbols |
| `GET /api/chart?symbol=NVDA` | Historical chart payload independent of inference and news |
| `POST /api/predict` | JSON request `{"symbol":"AAPL"}`; raw model and calibrated estimate, combined signal, news and chart |
| `GET /model` | Model & audit guide |
| `GET /api/provenance` | Raw pooled model provenance and original test metrics |
| `GET /api/calibration` | Chronological calibration/bias audit |
| `GET /api/xagusd/status`, `GET /api/spot/silver` | Legacy standalone silver status and indicative quote |
| `GET /health` | Shallow readiness and raw-model-loaded check |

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
- The next-session target refers to the session immediately following the latest completed bar, which may already be in progress or finished depending on exchange timezone and holidays.
- Yahoo Finance historical prices and news coverage depend on upstream availability and may be delayed, rate-limited, incomplete or unavailable. No live quote guarantee or order execution.
- News may arrive after the close; the signal is a contemporary heuristic rather than a historically validated model. No fees, spreads or slippage are assessed.
