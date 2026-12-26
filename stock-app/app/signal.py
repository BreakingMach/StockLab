"""Transparent, unvalidated research signal. No execution or account integration."""
from statistics import mean


def decision(prices, probability, news):
    closes = [point.close for point in prices]
    if len(closes) < 21:
        return {"label":"Hold", "score":0, "inputs":"Insufficient history", "news":"Excluded"}
    fast, slow = mean(closes[-5:]), mean(closes[-20:])
    def sign(value):
        return int(value > 0) - int(value < 0)
    trend = (sign(fast-slow) + sign(closes[-1]-slow))/2
    momentum = (sign(closes[-1]-closes[-6]) + sign(closes[-1]-closes[-21]))/2
    changes = [b-a for a,b in zip(closes[-15:-1],closes[-14:])]
    total = sum(map(abs,changes))
    rsi = 100*sum(max(0,d) for d in changes)/total if total else 50
    eligible = [i.sentiment_score for i in news.items if i.relevance=="direct"
                and i.age_days is not None and 0 <= i.age_days <= 7]
    tone = sum(eligible)/max(3,len(eligible))
    # Fixed contribution caps. Missing news receives no vote.
    score = round(30*max(-1,min(1,(probability-.5)/.05))
                  + 25*trend + 15*momentum + 10*(rsi-50)/50 + 20*tone)
    label = "Buy" if score >= 30 else "Sell" if score <= -30 else "Hold"
    return dict(label=label,score=score,sma5=fast,sma20=slow,rsi14=rsi,
                inputs=f"SMA 5 / 20   {fast:,.2f} / {slow:,.2f}  ·  RSI 14   {rsi:.1f}",
                news=(f"{len(eligible)} headlines · tone {tone:+.2f}" if eligible else "No fresh matches · excluded"))
