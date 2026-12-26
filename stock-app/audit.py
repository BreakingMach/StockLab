"""Run collect_audit.py DIRECTORY then audit.py DIRECTORY with the frozen 2022 classifier."""
from pathlib import Path
import json,sys,hashlib
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.isotonic import IsotonicRegression
from sklearn.metrics import log_loss,roc_auc_score
from app.config import TRAIN_SYMBOLS,FEATURE_COLUMNS
from app.research import calibrated_model,ROOT

def fit(kind,d):
    if kind=="isotonic":
        m=IsotonicRegression(out_of_bounds="clip",y_min=.01,y_max=.99).fit(d.margin,d.target)
        return dict(x=m.X_thresholds_.tolist(),y=m.y_thresholds_.tolist())
    cols=["margin","india"] if kind=="regional" else ["margin"]
    m=LogisticRegression(C=.05 if kind!="platt" else 1).fit(d[cols],d.target)
    return dict(intercept=float(m.intercept_[0]),**dict(zip(cols,m.coef_[0].tolist())))

def predict(params,d):
    if "x" in params:
        return np.interp(d.margin,params["x"],params["y"])
    return 1/(1+np.exp(-(params["intercept"]+params["margin"]*d.margin+params.get("india",0)*d.india)))

def metrics(d):
    y=d.target
    p=d.forecast
    return dict(n=len(y),mean=p.mean(),observed=y.mean(),bias=(p-y).mean(),
                up_calls=(p>=.5).mean(),accuracy=((p>=.5)==y).mean(),auc=roc_auc_score(y,p),
                brier=((p-y)**2).mean(),raw_brier=((d.raw-y)**2).mean(),
                constant_brier=((d.base-y)**2).mean(),log_loss=log_loss(y,p))

if __name__=="__main__":
    d=pd.read_csv(Path(sys.argv[1])/"audit.csv",parse_dates=["outcome"])
    d=d[d.outcome.dt.year>=2023].copy()
    assert d.symbol.nunique()==10 and not d.duplicated(["symbol","outcome"]).any()
    d["india"]=d.symbol.str.endswith(".NS").astype(float)
    d["market"]=np.where(d.india,"India","US")
    d["year"]=d.outcome.dt.year
    d["cohort"]=np.where(d.symbol.isin(TRAIN_SYMBOLS),"original","external")
    model,_=calibrated_model()
    d["margin"]=model.predict(d[list(FEATURE_COLUMNS)],output_margin=True)
    d["raw"]=model.predict_proba(d[list(FEATURE_COLUMNS)])[:,1]
    cal=d[(d.year<2025)&(d.cohort=="original")]
    test=d[d.year>=2025].copy()
    assert cal.outcome.max()<test.outcome.min()
    scores={}
    for kind in ("platt","shrink","regional","isotonic"):
        errors=[]
        for start in pd.date_range("2024-01-01",periods=4,freq="QS"):
            train=cal[cal.outcome<start]
            valid=cal[(cal.outcome>=start)&(cal.outcome<start+pd.DateOffset(months=3))]
            errors.extend((predict(fit(kind,train),valid)-valid.target)**2)
        scores[kind]=np.mean(errors)
    winner=min(scores,key=scores.get)
    params=fit(winner,cal)
    test["forecast"]=predict(params,test)
    test["base"]=cal.target.mean()
    def groups(frame):
        return {str(k):metrics(g) for k,g in frame.groupby("market")}
    candidates={}
    for kind in scores:
        trial=test.assign(forecast=predict(fit(kind,cal),test))
        candidates[kind]=dict(overall=metrics(trial),markets=groups(trial))
    # Exploratory rolling revision after reviewing the initial test. No future labels per fold.
    def update(start):
        hist=d[(d.outcome<start)&(d.outcome>=start-pd.DateOffset(years=2))&(d.cohort=="original")]
        return fit("regional",hist)
    for start in pd.date_range("2025-01-01",periods=8,freq="QS"):
        mask=(test.outcome>=start)&(test.outcome<start+pd.DateOffset(months=3))
        test.loc[mask,"forecast"]=predict(update(start),test.loc[mask])
    params=update(pd.Timestamp("2026-12-24"))
    report=dict(candidates=candidates,initial_winner=winner,through=str(test.outcome.max().date()),method="Rolling regional sigmoid",params=params,validation=scores,calibration_rows=int(((d.outcome>=pd.Timestamp("2024-12-24")) & (d.cohort=="original")).sum()),initial_calibration_rows=len(cal),baseline=cal.target.mean(),
                fingerprint=hashlib.sha256((ROOT/"chronological.json").read_bytes()).hexdigest(),
                overall=metrics(test))
    for key in ["market","cohort","year","symbol"]:
        report[key]={str(k):metrics(g) for k,g in test.groupby(key)}
    daily=test.assign(diff=(test.forecast-test.target)**2-(test.base-test.target)**2).groupby("outcome").agg({"diff":"sum","target":"size"}).to_numpy()
    rng=np.random.default_rng(42)
    starts=rng.integers(0,len(daily),size=(2000,int(np.ceil(len(daily)/20))))
    idx=(starts[:,:,None]+np.arange(20))%len(daily)
    draws=daily[idx.reshape(2000,-1)[:,:len(daily)]].sum(axis=1)
    report["brier_diff_95"]=np.quantile(draws[:,0]/draws[:,1],[.025,.975]).tolist()
    (ROOT/"audit.json").write_text(json.dumps(report,indent=2,allow_nan=False))
    print(report["method"],scores,params,report["overall"],report["brier_diff_95"])
    for k,v in {**report["market"],**report["year"],**report["cohort"],"MCX":report["symbol"]["MCX.NS"]}.items():
        print(k,*(round(v[x],5) for x in ["mean","observed","bias","up_calls","brier","constant_brier"]))
