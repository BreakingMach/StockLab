# StockLab

An experimental machine-learning workbench for studying **next-session stock direction** from historical adjusted daily prices.

StockLab combines a pooled XGBoost classifier with a FastAPI web interface, interactive price charts, feature inspection and optional headline sentiment. It is designed to make the research pipeline and its limitations visible, rather than to provide buy/sell signals.

[**Launch StockLab**](https://breakingmach.github.io/StockLab/launch.html) · [Project overview](https://breakingmach.github.io/StockLab/)

The hosted app uses Render's free tier and may take about a minute to wake after inactivity. Use the launch link above: it checks the server's readiness and opens the terminal only after the model is loaded. The launcher stops checking after two minutes and offers a manual retry; it does not keep the service running in the background.

## What it does

- Loads completed daily adjusted prices for supported Yahoo Finance equity tickers.
- Computes six price and volatility features, then scores the next-session direction.
- Displays historical price charts, research scores and model provenance.
- Optionally displays news and transparent lexicon-based sentiment separately from the classifier.

## Research results

Recorded chronological out-of-sample evaluation:

| Test set | Model accuracy | Majority baseline |
| --- | ---: | ---: |
| Seen equities (2,968 rows) | 50.0% | 51.38% |
| Unseen equities (1,484 rows) | 49.8% | 51.68% |

The model did not beat the majority baseline. Scores are uncalibrated, not forecasts of price or guaranteed returns. The app is for education and research only, **not trading advice**.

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

Open [http://127.0.0.1:8000](http://127.0.0.1:8000). Live history requires internet access.

## Project files

- [Application and technical documentation](stock-app/README.md)
- [Research notebook](stock-app/pooled-equity-research.ipynb)
- [Model artifact](stock-app/model/pooled_equity_model.json)
- [Tests](stock-app/tests)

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
