"""Separate, time-split forecast and indicative silver spot quote."""
from datetime import datetime, timezone
from functools import lru_cache
import json
import math
from pathlib import Path
from threading import Lock
from time import monotonic

import pandas as pd
import requests
from xgboost import XGBClassifier

from .config import FEATURE_COLUMNS

ROOT = Path(__file__).resolve().parents[1] / "model"


@lru_cache(maxsize=1)
def calibrated_model():
    model = XGBClassifier(n_jobs=1)
    model.load_model(ROOT / "chronological.json")
    return model, json.loads((ROOT / "calibration.json").read_text())


@lru_cache(maxsize=1)
def audit_report():
    from hashlib import sha256
    report = json.loads((ROOT / "audit.json").read_text())
    if report["fingerprint"] != sha256((ROOT / "chronological.json").read_bytes()).hexdigest():
        raise ValueError("Calibration and model versions differ. Rerun audit.py.")
    return report


def estimate(features, symbol=""):
    model, report = calibrated_model()
    row = pd.DataFrame([{item.name: item.value for item in features}], columns=FEATURE_COLUMNS)
    margin = float(model.predict(row, output_margin=True)[0])
    audit = audit_report()
    params = audit["params"]
    india = symbol.endswith((".NS", ".BO"))
    market = "India" if india else "US"
    z = params["intercept"] + params["margin"] * margin + params["india"] * india
    p = 1 / (1 + math.exp(-z))
    stats = audit["market"][market]
    bias = f"{market} · Forecast {stats['mean']:.1%} vs actual {stats['observed']:.1%} higher closes."
    ticker = audit["symbol"].get(symbol)
    if ticker:
        bias += f" {symbol} bias {100*ticker['bias']:+.1f} pp ({ticker['n']} sessions)."
    else:
        bias += " This listing was not audited individually."
    up = round(p * 100, 1)
    return {"up": p, "up_label": f"{up:.1f}%", "flat_or_down_label": f"{100-up:.1f}%",
            "method": audit["method"], "bias_note":bias, "market":market,
            "evaluation": {"rows":[report["rows"][0],audit["calibration_rows"],audit["overall"]["n"]],
                           "overall":audit["overall"], "market":stats, "symbol":ticker,
                           "through":audit["through"], "brier_diff_95":audit["brier_diff_95"]}}


_lock = Lock()
_quote = None
_retry = 0


def silver():
    global _quote, _retry
    with _lock:
        if monotonic() >= _retry:
            try:
                r = requests.get("https://api.gold-api.com/price/XAG", timeout=(3, 5), allow_redirects=False)
                r.raise_for_status()
                data = r.json()
                price = float(data["price"])
                stamp = datetime.fromisoformat(data["updatedAt"].replace("Z", "+00:00"))
                if (data["symbol"] != "XAG" or data["currency"] != "USD"
                        or not math.isfinite(price) or price <= 0 or stamp.tzinfo is None
                        or (stamp-datetime.now(timezone.utc)).total_seconds() > 300):
                    raise ValueError("Invalid silver quote")
                _quote = (price, stamp)
                _retry = monotonic() + 60
            except (requests.RequestException, KeyError, ValueError, TypeError, AttributeError):
                _retry = monotonic() + 20
        if not _quote:
            return {"status":"unavailable"}
        price, stamp = _quote
        age = (datetime.now(timezone.utc)-stamp).total_seconds()
        return {"status":"delayed" if age > 900 else "recent", "price":price,
                "updated":stamp.isoformat(), "symbol":"XAG", "currency":"USD"}
