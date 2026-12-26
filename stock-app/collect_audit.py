from app.config import TRAIN_SYMBOLS
from app.features import compute_pooled_features,compute_training_target
import yfinance as yf,pandas as pd
from pathlib import Path
import sys
rows=[]
for symbol in (*TRAIN_SYMBOLS,"AAPL","NVDA","AMZN","MCX.NS","RELIANCE.NS","TCS.NS"):
    close=yf.Ticker(symbol).history(start="2022-09-01",end="2026-12-24",auto_adjust=True).Close
    print(symbol,len(close),flush=True)
    close.index=close.index.tz_localize(None)
    frame=compute_pooled_features(close).join(compute_training_target(close))
    frame["outcome"]=close.index.to_series().shift(-1)
    frame["symbol"]=symbol
    rows.append(frame.dropna())
pd.concat(rows).sort_values("outcome").to_csv(Path(sys.argv[1])/"audit.csv",index=False)
