"""Run python benchmark.py after saving adjusted Yahoo daily bars in .research-{ticker}.csv."""
import json
from pathlib import Path
import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge, ElasticNet
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from xgboost import XGBRegressor
from app.price_forecast import build_price_features, PRICE_FEATURES, PriceForecastModel, market_for_symbol

symbols = "AAPL NVDA MSFT AMD JPM INFY.NS RELIANCE.NS TCS.BO HDFCBANK.NS SBIN.NS".split()
holdout = ["NVDA", "TCS.BO"]
def load(s):
    data = pd.read_csv(f".research-{s}.csv")
    data.index = pd.to_datetime(data.Date.str[:10])
    return data.loc[:"2026-12-29"]

def samples(s):
    d = load(s)
    market = market_for_symbol(s)
    x = build_price_features(d, market)
    c = d.Close
    x["ema"] = c/c.ewm(span=20).mean()-1
    x["macd"] = (c.ewm(span=12).mean()-c.ewm(span=26).mean())/c
    x["index_return"] = load("^GSPC" if market=="US" else "^NSEI").Close.pct_change(fill_method=None)
    x["relative"] = x.ret_1-x.index_return
    x["target"] = x.ret_1.shift(-1)
    x["end"] = x.index.to_series().shift(-1)
    x["symbol"] = s
    return x.dropna()

def run():
    frame = pd.concat(list(map(samples,symbols))).sort_index()
    cols = list(PRICE_FEATURES)+["ema","macd","index_return","relative"]
    v = PriceForecastModel()
    outputs = []
    for start in pd.date_range("2025-01-01","2026-07-01",freq="6MS"):
        train = frame[~frame.symbol.isin(holdout)]
        cal = start-pd.DateOffset(months=6)
        fit = train[train.end<cal]
        validation = train[(train.index>=cal)&(train.end<start)]
        test = frame[(frame.index>=start)&(frame.end<start+pd.DateOffset(months=6))&frame.symbol.isin(holdout)]
        assert fit.end.max()<validation.index.min() and validation.end.max()<test.index.min()
        for name,model in [("Previous close",None),("V3",v),("Ridge",Ridge(1000)),
                           ("Elastic Net",ElasticNet(.001)),("XGBoost",XGBRegressor(max_depth=2,n_estimators=50,learning_rate=.03,n_jobs=2,random_state=0))]:
            if model is not None and model is not v:
                model = make_pipeline(StandardScaler(),model).fit(fit[cols],fit.target)
            def predict(d):
                if model is None:
                    return np.zeros(len(d))
                if model is v:
                    return v.weight*((d[list(PRICE_FEATURES)].values-v.mean)/v.scale@v.coef+v.intercept)
                return model.predict(d[cols])
            q = np.quantile(abs(validation.target-predict(validation))/validation.vol_20.clip(lower=.002),.8)
            if model is v:
                q = test.symbol.map(lambda s:v.artifact["candidate_interval"][market_for_symbol(s)])
            pred = predict(test)
            error = (test.target-pred).abs()
            outputs.append(pd.DataFrame(dict(model=name,mae=100*error,mse=(100*error)**2,
                direction=np.where(pred==0,np.nan,100.*(np.sign(test.target)==np.sign(pred))),
                coverage=100.*(error<=q*test.vol_20.clip(lower=.002)),width=200*q*test.vol_20.clip(lower=.002))))
    out = pd.concat(outputs)
    summary = out.groupby("model").mean(numeric_only=True)
    summary["rmse"] = np.sqrt(summary.pop("mse"))
    print(summary)
    Path("model/walk.json").write_text(json.dumps(dict(n=len(out)//5,first=str(out.index.min().date()),
        last=str(out.index.max().date()),results=json.loads(summary.round(4).to_json(orient="index"))),indent=2))
if __name__ == "__main__":
    run()
