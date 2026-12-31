# StockLab

An experimental machine-learning terminal for **next-session adjusted closing-price research** in US and Indian markets using Ridge regression, FastAPI, historical market data and separately displayed news sentiment. The prior XGBoost direction experiments remain available for reproducibility.

[**Launch StockLab**](https://breakingmach.github.io/StockLab/launch.html) · [Project overview](https://breakingmach.github.io/StockLab/) · [Model & audit](https://stocklab-qf07.onrender.com/model)

The hosted app uses Render's free tier and may take about a minute to wake after inactivity. Use the launch link above: it checks server readiness and opens the terminal only after the model is loaded. The launcher stops checking after two minutes and offers a manual retry; it does not keep the service running in the background.

## Research terminal

[Model methodology, walk-forward results and limitations](stock-app/MODEL.md)

V3 remains experimental. On the two-symbol comparison, previous close had lower mean absolute error. V3 had slightly lower root mean squared error. News is independent of the price estimate.

![Desktop equity research view](stock-app/terminal-1440.jpg)

[Mobile terminal screenshot](stock-app/terminal-390.jpg)

## Features

- Search supported US, NSE and BSE equity tickers (for example, `NVDA`, `INFY.NS`, and `TCS.BO`).
- Explore historical adjusted daily candlesticks, closing prices, moving averages and volume. The chart has a dedicated API and loads independently of model inference and headlines.
- Inspect Market Pulse: 20-session closing range, five-session return, daily volatility and relative volume.
- Explore the active V3 candidate next-close estimate, nominal 80% calibrated range, last-close baseline, trailing 252-session return, moving averages and feature contributions. Forecasting requires 253 valid completed bars; invalid or stale input is surfaced rather than filled.
- Review price-based features and recent headline sentiment as contextual evidence. News does **not** numerically change V3 estimates.
- Inspect V3 model provenance and historical performance, with legacy direction research retained in the model guide and API.
- Use the responsive terminal with light/dark themes and controllable background motion.

Historical bars come from Yahoo Finance via `yfinance`, with incomplete current-day bars excluded. Ticker and headline coverage depend on the upstream providers; no real-time quote or order execution is offered.

## V3 price research (active dashboard)

The tested [Kaggle V3 research notebook](stock-app/stocklab-price-v3.ipynb) compares Ridge, Huber and XGBoost return regression. Its selected standardized Ridge model is stored as plain, validated numeric [parameters and audit](stock-app/model/price_v3.json); no pickle is loaded in production.

| 2025–26 historical evaluation (11,444 outcomes) | Candidate V3 | Last-close baseline |
| --- | ---: | ---: |
| Return RMSE | 1.75473% | 1.75546% |
| Price MAPE | 1.20066% | 1.19745% |
| Nominal 80% interval coverage | 80.37% | 80.42% |

Eighteen development tickers and six held-out tickers. Training before 2023, selection on 2023, refit before 2024, interval calibration on 2024; subsequent 2025–26 evaluation. The block-bootstrap improvement interval contains zero, MAPE is slightly worse, and unseen-ticker RMSE did not improve. The model **does not establish a statistically reliable predictive or trading edge**. Its estimate is displayed for research with the last-close reference, not a recommendation.

The V3 historical target is next-session adjusted (split/dividend-adjusted) close, not a live intraday price. A missing latest observation can prevent a forecast while a valid earlier historical chart and current news remain available. News needs a historical timestamped archive before its predictive effect can be trained and evaluated. No proprietary Jane Street algorithm was reproduced.

## Legacy direction research results

The original notebook's recorded chronological out-of-sample evaluation:

| Test set | Model accuracy | Majority baseline |
| --- | ---: | ---: |
| Seen equities (2,968 rows) | 50.0% | 51.38% |
| Unseen equities (1,484 rows) | 49.8% | 51.68% |

The separate 2025–26 exploratory quarterly walk-forward audit evaluates **4,930 outcomes across 10 stocks**:

| Estimate | Brier loss (lower is better) |
| --- | ---: |
| Raw frozen classifier | 0.25097 |
| Fixed historical-rate baseline | 0.25047 |
| Rolling regional sigmoid | 0.25032 |

See the [audit artifact](stock-app/model/audit.json), [model and signal guide](https://stocklab-qf07.onrender.com/model) and [technical documentation](stock-app/README.md) for the distinction between the models and the calibration methodology. The block-bootstrap confidence interval for improvement versus the fixed rate includes zero; the calibrated estimate remains biased upward, and the combined rule has not been historically validated.

**The results do not establish a predictive or trading edge. StockLab is for education and research only, not investment or trading advice.**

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

Open [http://127.0.0.1:8000](http://127.0.0.1:8000). Historical market-data and headline requests require internet access.

## Project files

- [Application and technical documentation](stock-app/README.md)
- [V3 price research notebook](stock-app/stocklab-price-v3.ipynb)
- [Legacy direction research notebook](stock-app/pooled-equity-research.ipynb)
- [Model artifacts and audit](stock-app/model/)
- [Backend and frontend](stock-app/app/)
- [Tests](stock-app/tests/)

Run tests from `stock-app/`:

```bash
python -m pip install -r requirements-dev.txt
python -m pytest
```

## Deployment

StockLab requires a Python backend; GitHub Pages cannot execute FastAPI. The repository includes a [Render blueprint](render.yaml) configured to run from `stock-app/`. For manual setup, use that directory as the service root and `/health` as the health check. See the [app documentation](stock-app/README.md) for details.

The existing web service is available at [StockLab on Render](https://stocklab-qf07.onrender.com/). The health endpoint is [`/health`](https://stocklab-qf07.onrender.com/health). GitHub Pages hosts the static project overview and [cold-start-aware launcher](https://breakingmach.github.io/StockLab/launch.html). A direct Render URL can still produce a transient loading page or gateway error on the free plan.

## History

The original project is preserved in the [legacy-svdf branch](https://github.com/BreakingMach/StockLab/tree/legacy-svdf). The repository and its commit history remain intact.
