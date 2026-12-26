# Stock Direction Research Workbench

> **Experimental Research Only — Not Trading Advice.**
> Output scores are **uncalibrated** raw model probabilities (`XGBClassifier.predict_proba`) from an experimental research prototype. They are **not** calibrated probabilities, price predictions, or financial/trading recommendations.
>
> **Generalization Is Unproven:** In 2024+ chronological out-of-sample tests in `pooled-equity-research.ipynb`, the model achieved **50.0% vs 51.38% majority baseline on seen symbols** (`51.35%` in earlier summary; recorded notebook run: `2,968` rows, accuracy `0.5000`, baseline `0.5138`, log loss `0.6973`, Brier `0.2521`) and **49.8% vs 51.68% majority baseline on unseen symbols** (recorded notebook run: `1,484` rows, accuracy `0.4980`, baseline `0.5168`, log loss `0.6984`, Brier `0.2525`).

## Overview

This standalone FastAPI web application (`stock-app`) serves the serialized XGBoost classifier (`model/pooled_equity_model.json`) and reproduces the pooled equity training cell's exact preprocessing, feature order, price adjustment, target framing, and completed-bar cutoff.

### Exact Model Contract

- **Model artifact:** `model/pooled_equity_model.json` (XGBoost `3.4.1` JSON format with vector `base_score`, compatible with `xgboost>=3.2.0,<4.0.0`; refit across `10,862` rows through `2026-12-23` on `MSFT`, `JPM`, `INFY.NS`, and `HINDCOPPER.NS`).
- **Adjustment:** Yahoo Finance daily history via `yfinance.Ticker(symbol).history(period="6mo", auto_adjust=True)`.
- **No-lookahead bar filter:** Rows are filtered with `prices.index < pd.Timestamp.now(tz=prices.index.tz).normalize()`, excluding any partial or in-progress bar for the current calendar day in the symbol's exchange timezone.
- **Exact features (in exact order):**
  1. `return_1`: `close.pct_change(1, fill_method=None)`
  2. `return_5`: `close.pct_change(5, fill_method=None)`
  3. `return_20`: `close.pct_change(20, fill_method=None)`
  4. `close_vs_ma_5`: `close / close.rolling(5).mean() - 1`
  5. `close_vs_ma_20`: `close / close.rolling(20).mean() - 1`
  6. `volatility_20`: `return_1.rolling(20).std()`
- **Target definition:** `forward_return = close.shift(-1) / close - 1`; `target = (forward_return > 0).astype(int)` (next-session adjusted close strictly higher vs unchanged or lower).
- **Minimum history:** At least **21 completed daily bars** with finite positive adjusted close values (required for 20-day return and 20-day rolling standard deviation of 1-day returns).
- **Staleness guard:** Latest completed bar older than `10` calendar days (configurable via `STOCK_APP_MAX_STALENESS_DAYS`) is rejected as stale.

### Non-Substitution Policy

This app accepts **Yahoo Finance equity tickers only** (for example, `AAPL`, `MSFT`, `JPM`, `INFY.NS`, `RELIANCE.NS`, `BRK-B`). It **never substitutes instruments**:

- `XAGUSD` spot was unavailable from the tested Yahoo endpoint and is explicitly rejected rather than mapped to silver futures (`SI=F`) or ETFs (`SLV`).
- FX spot pairs (`=X`), futures contracts (`=F`), market indices (`^...`), and crypto pairs (`-USD`, etc.) are explicitly rejected.

## Project Structure

```text
stock-app/
├── app/
│   ├── __init__.py
│   ├── chart.py          # Candlestick & close-only SVG geometry + summary builder
│   ├── config.py         # Feature order, provenance metadata, disclaimers, env settings
│   ├── errors.py         # Typed domain errors mapped to HTTP statuses
│   ├── features.py       # Exact pooled feature pipeline & completed-bar cutoff
│   ├── main.py           # FastAPI app, SSR HTML routes, JSON API endpoints
│   ├── market_data.py    # Equity ticker validation, non-substitution, yfinance fetcher
│   ├── model.py          # XGBoost JSON loader & strict schema/feature verification
│   ├── news.py           # News retrieval (unconfigured default; opt-in GDELT DOC 2.0) & sanitizer
│   ├── sentiment.py      # Transparent headline lexicon scorer & tentative relevance helper
│   ├── service.py        # End-to-end prediction + news orchestration
│   ├── xagusd.py         # Spot XAG/USD availability status & provider configuration path
│   ├── static/
│   │   ├── app.js        # Progressive enhancement (fetch API, theme toggle, interactive chart)
│   │   └── styles.css    # Accessible light/dark responsive terminal stylesheet
│   └── templates/
│       └── index.html    # Jinja2 responsive terminal UI
├── model/
│   └── pooled_equity_model.json
├── tests/
│   ├── test_api_ui.py
│   ├── test_chart_ohlc.py
│   ├── test_features_parity.py
│   ├── test_market_data.py
│   ├── test_model_load.py
│   ├── test_news_sentiment.py
│   ├── test_notebook.py
│   └── test_xagusd.py
├── pooled-equity-research.ipynb
├── Procfile
├── pytest.ini
├── README.md
├── render.yaml
├── requirements-dev.txt
└── requirements.txt
```

## Local Development

From inside `stock-app/`:

```bash
pip install -r requirements.txt
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open `http://127.0.0.1:8000` in your browser.

### Environment Variables

| Variable | Default | Purpose |
| --- | --- | --- |
| `STOCK_APP_MODEL_PATH` | `stock-app/model/pooled_equity_model.json` | Override path to serialized XGBoost JSON model |
| `STOCK_APP_MAX_STALENESS_DAYS` | `10` | Maximum allowed calendar days since latest completed bar |
| `STOCK_APP_HISTORY_PERIOD` | `6mo` | History window passed to `yfinance.Ticker.history` |
| `NEWS_PROVIDER` | unset (`unconfigured`) | Set `gdelt` to evaluate GDELT DOC 2.0 metadata (unverified live due to 1 req/5s rate-limit notice; enforces local 5s cooldown & TTL cache, with citation to `gdeltproject.org`) |

### API Endpoints

- `GET /` — Interactive research UI (supports optional `?symbol=AAPL` query parameter)
- `POST /` — Form submission fallback (works without JavaScript)
- `POST /api/predict` — JSON endpoint accepting `{"symbol": "AAPL"}`
- `GET /api/provenance` — Model training provenance and 2024+ evaluation metrics
- `GET /api/xagusd/status` — Spot `XAG/USD` availability, missing requirements, and provider options
- `GET /health` — Health and model-loaded status check

## Running Tests

From inside `stock-app/`:

```bash
python -m pip install -r requirements-dev.txt
python -m pytest
```

The test suite covers:
- Exact feature-order, calculation, and target parity against `pooled-equity-research.ipynb`
- Strict no-lookahead verification across timezones (perturbing today's excluded bar leaves features, OHLC bars, and predictions unchanged)
- Synthetic mocked OHLCV candlestick chart generation, split/dividend adjustments, close-only/missing-OHLC fallbacks, and keyboard-accessible terminal markup
- Model loading, `feature_names_in_` verification, optional SHA-256 comparison if the original artifact is available, and missing/corrupt model error handling
- Symbol validation, non-substitution rejections (`XAGUSD`, `=X`, `=F`, `^GSPC`, `-USD`), empty/missing/stale/insufficient-bar error handling, and missing-`yfinance` error handling
- Spot `XAG/USD` unavailability/configuration checks (`test_xagusd.py`, documenting Yahoo `XAGUSD=X` 404, Stooq key requirement, CurrencyFreaks Open Rates personal/non-commercial limit, commercial API key plan requirement, and blended official-source/central-bank daily reference vs live spot distinction)
- News policy & security checks (`test_news_sentiment.py`: unconfigured default, opt-in GDELT DOC 2.0 host/timeout/payload caps, 1-per-5s rate-limit cooldown & TTL cache, non-JSON throttling, XSS/URL sanitization, transparent headline sentiment & clause-bounded negation reversal, ambiguity/staleness, and tentative relevance)
- FastAPI HTML + JSON routes, XSS escaping, and mandatory research disclaimer presence

## Render Deployment

This directory includes both `render.yaml` and `Procfile` for [Render](https://render.com), configured with restricted-default Uvicorn (no `--proxy-headers` or `--forwarded-allow-ips="*"` trust, as templates use root-relative `/static/...` URLs):

- **If deploying `stock-app/` as the repository root:** Render detects `render.yaml` directly (`pip install -r requirements.txt`, `uvicorn app.main:app --host 0.0.0.0 --port $PORT`, health check `/health`).
- **If deploying this repository:** Use the root `render.yaml` Blueprint, or create a Python Web Service with **Root Directory** set to `stock-app`, Build Command `pip install -r requirements.txt`, Start Command `uvicorn app.main:app --host 0.0.0.0 --port $PORT`, and Health Check Path `/health`.

## Limitations

1. **No proven predictive edge:** Out-of-sample 2024+ accuracy was below naive majority baselines on both seen and unseen equities.
2. **Uncalibrated scores:** Tree probabilities are uncalibrated and trained on only four equities (`MSFT`, `JPM`, `INFY.NS`, `HINDCOPPER.NS`).
3. **In-sample bias on the 4 training symbols:** The deployed artifact was refit on all labeled rows of those 4 symbols through `2026-12-23`.
4. **Next-session timing nuance:** Because today's incomplete bar is excluded, the score targets the session immediately after `latest_data_date`, which may already be in progress or finished depending on exchange timezone, trading hours, and holidays.
5. **External data dependency:** Live fetching relies on Yahoo Finance availability via `yfinance`; data may be delayed, unavailable, or rate-limited.
6. **Spot `XAG/USD` unavailable:** No verified live or continuous market-spot `XAG/USD` data source or trained silver model is configured (`SI=F`, `SLV`, and `pooled_equity_model.json` are never substituted). CurrencyFreaks Open Rates (`currencyfreaks.com/open-rates-api`) returns one blended official-source/central-bank daily reference rate per day strictly for personal and non-commercial projects (distinct from live or continuous market spot `XAG/USD`); commercial use requires a paid API key plan.
