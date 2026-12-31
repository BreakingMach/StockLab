# StockLab

An experimental machine-learning terminal for studying **next-session equity direction** in US and Indian markets using XGBoost, FastAPI, and historical market data.

[**Launch StockLab**](https://breakingmach.github.io/StockLab/launch.html) · [Project overview](https://breakingmach.github.io/StockLab/) · [Model & audit](https://stocklab-qf07.onrender.com/model)

The hosted app uses Render's free tier and may take about a minute to wake after inactivity. Use the launch link above: it checks server readiness and opens the terminal only after the model is loaded. The launcher stops checking after two minutes and offers a manual retry; it does not keep the service running in the background.

## Features

- Search supported US, NSE and BSE equity tickers (for example, `NVDA`, `INFY.NS`, and `TCS.BO`).
- Explore historical adjusted daily candlesticks, closing prices, moving averages and volume. The chart has a dedicated API and loads independently of model inference and headlines.
- Inspect Market Pulse: 20-session closing range, five-session return, daily volatility and relative volume.
- Compare the raw pooled XGBoost score with a separate chronologically trained and regionally calibrated model estimate.
- Review an experimental Buy / Hold / Sell rule combining model score, trend, momentum, RSI and recent relevant headline sentiment. The rule is **not** a validated trading strategy or a probability.
- Inspect the six model features, provenance, historical calibration and bias by market and ticker.
- Use the responsive terminal with light/dark themes and controllable background motion.

Historical bars come from Yahoo Finance via `yfinance`, with incomplete current-day bars excluded. Ticker and headline coverage depend on the upstream providers; no real-time quote or order execution is offered.

## Research results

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
- [Research notebook](stock-app/pooled-equity-research.ipynb)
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
