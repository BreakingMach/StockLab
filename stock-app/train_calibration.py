"""Run from stock-app. Split on target date, keeping evaluation labels out of both fitting stages."""
from pathlib import Path
import json
import numpy as np
import pandas as pd
import yfinance as yf
from xgboost import XGBClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, log_loss
from app.features import compute_pooled_features, compute_training_target
from app.config import TRAIN_SYMBOLS, FEATURE_COLUMNS

def train():
    rows=[]
    for symbol in TRAIN_SYMBOLS:
        close=yf.Ticker(symbol).history(start="2015-01-01",end="2026-12-24",auto_adjust=True).Close
        assert len(close)>1800, symbol
        close.index=close.index.tz_localize(None)
        frame=compute_pooled_features(close).join(compute_training_target(close))
        frame["outcome"]=close.index.to_series().shift(-1)
        rows.append(frame.dropna())
    data=pd.concat(rows).sort_values("outcome")
    year=data.outcome.dt.year
    fit,cal,test=data[year<2023],data[year.between(2023,2024)],data[year>=2025]
    def x(frame): return frame[list(FEATURE_COLUMNS)]
    model=XGBClassifier(n_estimators=80,max_depth=3,learning_rate=.045,min_child_weight=30,reg_lambda=5,n_jobs=2,random_state=42)
    model.fit(x(fit),fit.target)
    def margin(frame): return model.predict(x(frame),output_margin=True).reshape(-1,1)
    sigmoid=LogisticRegression(C=1).fit(margin(cal),cal.target)
    report=dict(slope=float(sigmoid.coef_[0,0]),intercept=float(sigmoid.intercept_[0]),rows=list(map(len,[fit,cal,test])),through=str(test.outcome.max().date()))
    for label,p in [('raw',model.predict_proba(x(test))[:,1]),('calibrated',sigmoid.predict_proba(margin(test))[:,1]),('constant',np.full(len(test),cal.target.mean()))]:
        report[label]=dict(brier=brier_score_loss(test.target,p),log_loss=log_loss(test.target,p))
    print(report)
    model.save_model("model/chronological.json")
    Path("model/calibration.json").write_text(json.dumps(report,indent=2))

if __name__=="__main__":
    train()
