<p align="center">
  <img src="stock-app/app/static/stocklab.svg" alt="StockLab logo" width="76">
</p>

<h1 align="center">StockLab</h1>
<p align="center"><strong>ML-powered equity research terminal for US and Indian markets</strong></p>
<p align="center">
  <a href="https://breakingmach.github.io/StockLab/launch.html">Launch StockLab</a> ·
  <a href="https://stocklab-qf07.onrender.com/">Live terminal</a> ·
  <a href="https://stocklab-qf07.onrender.com/model">Research &amp; Model Audit</a>
</p>

StockLab brings together historical market data, technical indicators, experimental next-session adjusted closing-price forecasts and headline sentiment in a compact, responsive financial research dashboard. Built with Python, FastAPI and scikit-learn, it supports US, NSE and BSE equities.

> **Research only.** V3 is an experimental model, not a live quote, validated trading signal or investment recommendation. Testing has not established a statistically reliable advantage over the previous-close baseline.

## Dashboard

Search by company or ticker with exchange-labelled autocomplete and keyboard navigation. Choose a 1-, 3- or 6-month chart, switch between candles and line, and toggle moving averages or volume. The selected ticker and chart settings are preserved when returning from the research audit in the same browser tab.

The compact next-close estimate displays the previous close, estimated close, nominal 80% range and target trading session. Market Pulse summarizes price and volume behaviour. The five newest relevant headlines appear first with expandable results, timestamps and sentiment badges. Chart, forecast and news errors have independent retry controls.

When Yahoo Finance returns a missing latest close for an Indian equity, StockLab can use a matching official NSE/BSE final-session OHLCV record only after checking the provider quote, previous adjusted close and corporate-action safeguards. The dashboard shows the data source, latest valid session, check time and delayed-data status. Unverified inputs block forecasts, but historical charts and news remain available independently. See [market data safeguards and browser checks](stock-app/MODEL.md#exchange-verification).

![StockLab desktop dashboard](stock-app/terminal-1440.jpg)

[View mobile dashboard](stock-app/terminal-390.jpg) · [Open the latest live dashboard](https://stocklab-qf07.onrender.com/)

## Features

- **Equity research:** ticker search, exchange selection and quick picks for US, NSE and BSE stocks (e.g. `AAPL`, `NVDA`, `INFY.NS`, `TCS.BO`).
- **Interactive charts:** daily adjusted candlesticks or line chart, 1-, 3- and 6-month views, moving averages, volume, crosshair and keyboard-accessible inspection.
- **Experimental price forecast:** V3 standardized Ridge regression, previous-close reference, estimated move, calibrated nominal 80% prediction range and trailing 252-session performance.
- **Market Pulse:** closing range position, momentum, daily volatility and relative volume.
- **Company news:** chronological, relevant headlines, source attribution, publication timestamps and transparent sentiment badges. Sentiment is contextual; it does not numerically alter V3.
- **Data safeguards:** exchange-session calendars, source/freshness indicators, independently retryable chart/news/forecast requests, verified NSE/BSE latest-bar fallback and optional server-side Tiingo fallback for eligible US stocks.
- **Professional interface:** dark/light themes, custom logo, responsive layouts, subtle interaction animations and reduced-motion support. Research methodology, feature contributions when an estimate is available, benchmark comparisons and archived research have their own dedicated audit page.

## Model & validation

The active model is a frozen, standardized **Ridge regression** estimator using 18 price-derived features: returns, moving-average deviations, volatility, RSI, drawdown, relative volume, intraday range and an India-market indicator. Its prediction target is the next-session adjusted close, calculated from the estimated return. At least 253 valid completed observations are needed. The exported coefficients and scaler parameters are stored as numeric JSON; no pickle is loaded in production.

### Original V3 experiment

[Research notebook](stock-app/stocklab-price-v3.ipynb) · [Frozen model and audit](stock-app/model/price_v3.json)

| Historical evaluation, 2025–26 (11,444 outcomes) | V3 Ridge | Previous close |
| --- | ---: | ---: |
| Return RMSE | 1.75473% | 1.75546% |
| Price MAPE | 1.20066% | 1.19745% |
| Nominal 80% interval coverage | 80.37% | 80.42% |

The research used 24 equities, with 18 development and six held-out tickers. Training, model selection, interval calibration and evaluation were chronologically separated. The bootstrap confidence interval crosses zero; unseen-ticker RMSE and MAPE did not improve.

### Follow-up walk-forward comparison

[Methodology](stock-app/MODEL.md) · [Benchmark script](stock-app/benchmark.py) · [Results](stock-app/model/walk.json)

| Model | MAE (pp) | RMSE (pp) | Direction accuracy |
| --- | ---: | ---: | ---: |
| Previous close | 1.7120 | 2.6474 | Abstains |
| V3 Ridge (active) | 1.7157 | 2.6400 | 48.96% |
| Ridge | 1.7256 | 2.6543 | 48.54% |
| Elastic Net | 1.7184 | 2.6507 | 48.54% |
| XGBoost | 1.8322 | 2.8711 | 47.40% |

Four expanding training windows produced 962 paired test observations across NVDA and TCS.BO. These two names were withheld from challenger training and calibration; V3's prior ticker exposure may differ. Errors are simple-return percentage points. V3's nominal 80% interval covered 80.35% of this sample. No challenger established a reliable improvement, so V3 remains active. The sample is limited and the fixed ticker universe is subject to survivorship bias.

## Architecture & stack

| Component | Implementation |
| --- | --- |
| Backend | Python, FastAPI, Jinja2 and JSON APIs |
| ML & research | scikit-learn, NumPy, pandas, Ridge, XGBoost (legacy and research) |
| Market data | Yahoo Finance / yfinance, verified NSE/BSE final-session fallback for eligible Indian bars, optional Tiingo fallback for eligible US equities |
| Session timing | pandas-market-calendars and Indian closure overlay |
| News | Yahoo Finance and Google News India; headline lexicon sentiment |
| Frontend | Responsive HTML, CSS, JavaScript and SVG charts |
| Deployment | Render backend; GitHub Pages project overview and readiness-aware launcher |

Chart, news and forecast requests are isolated so a provider failure cannot unnecessarily disable the rest of the terminal. Legacy direction-model inference loads only on demand through its original API for reproducibility.

## Run locally

Python 3.11 or 3.12 recommended.

```bash
git clone https://github.com/BreakingMach/StockLab.git
cd StockLab/stock-app
python -m venv .venv
```

Activate the environment:

- Windows PowerShell: `.venv\Scripts\Activate.ps1`
- macOS/Linux: `source .venv/bin/activate`

```bash
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000). Market data and headlines require internet access. Yahoo is the default, so an API key is not required. If independently configured and tested, the optional Tiingo fallback uses the server-side `TIINGO_TOKEN` environment variable; never commit credentials.

### Tests

```bash
python -m pip install -r requirements-dev.txt
python -m pytest
```

The dashboard refinement release ([`ba919ec`](https://github.com/BreakingMach/StockLab/commit/ba919ecb4ab1868b1db1958d7d14b8058218d47b)) passed 137 automated tests and browser checks at 320, 375, 390, 768, 1024 and 1440px in both themes. The browser failure suite exercises independent retries and state-preserving navigation. See [stock-app/tests](stock-app/tests/) and [browser regression commands](stock-app/MODEL.md#browser-regression-checks).

In a fresh live review on 2 January 2027 (IST), AAPL displayed its 31 December completed bar and next-session forecast. TCS.BO recovered its 1 January bar via the labelled BSE final-session fallback. INFY.NS and RELIANCE.NS displayed their last valid historical bars and news, but correctly withheld estimates because the latest adjusted inputs could not be verified. These are point-in-time availability checks, not a guarantee of provider coverage.

## Project files

- [Technical documentation and API reference](stock-app/README.md)
- [Validation methodology and operations](stock-app/MODEL.md)
- [V3 research notebook](stock-app/stocklab-price-v3.ipynb)
- [Legacy direction-model notebook](stock-app/pooled-equity-research.ipynb)
- [Model artifacts](stock-app/model/)
- [Backend, templates and static assets](stock-app/app/)
- [Render blueprint](render.yaml)

## Deployment & limitations

The live FastAPI service runs on [Render](https://stocklab-qf07.onrender.com/); check [health](https://stocklab-qf07.onrender.com/health) for application/model readiness, not for per-ticker provider availability. GitHub Pages serves a static project overview and [cold-start-aware launcher](https://breakingmach.github.io/StockLab/launch.html), not the backend. Render's free service may take about a minute to wake; the launcher waits up to two minutes and offers a manual retry.

- Provider coverage varies. If a completed session's price is unavailable or invalid, the forecast is withheld rather than fabricated, while the valid historical chart and news can still load.
- Calendar exceptions and corporate-action adjustments may require independent verification. No real-time quote or order execution is offered.
- Historical point-in-time news is not yet available for a defensible price-plus-sentiment backtest. FinBERT benchmarking and credentialed Tiingo verification remain future work.
- The model is not a recreation of proprietary trading algorithms, and no profitability claim is made.

The original project is preserved on the [legacy-svdf branch](https://github.com/BreakingMach/StockLab/tree/legacy-svdf).
