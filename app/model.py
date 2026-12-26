"""Mule-account risk model: hand-made behaviour features + Random Forest."""
from statistics import median

from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import precision_score, recall_score

from .data import make_population

FEATURES = ["quick_forward", "median_hold", "age_days", "senders", "cash_share", "avg_in", "txns"]


def features(acc):
    ins = [r for r in acc["history"] if r[1] == "in"]
    outs = [r for r in acc["history"] if r[1] == "out"]
    holds = []
    for t, *_ in ins:
        later = [o[0] - t for o in outs if o[0] >= t]
        if later:
            holds.append(min(later))
    n = max(len(ins), 1)
    return {
        "quick_forward": sum(h <= 15 for h in holds) / n,
        "median_hold": median(holds) if holds else 43200,
        "age_days": acc["age_days"],
        "senders": len({r[3] for r in ins}),
        "cash_share": sum(o[4] == "atm" for o in outs) / max(len(outs), 1),
        "avg_in": sum(r[2] for r in ins) / n,
        "txns": len(acc["history"]),
    }


def _matrix(people):
    X = [[features(p)[f] for f in FEATURES] for p in people]
    return X, [p["kind"] == "mule" for p in people]


def train():
    X, y = _matrix([p for s in range(4) for p in make_population(s)])
    model = RandomForestClassifier(n_estimators=80, min_samples_leaf=4, random_state=7).fit(X, y)
    Xt, yt = _matrix(make_population(99))  # unseen data
    pred = model.predict(Xt)
    metrics = {"precision": round(float(precision_score(yt, pred)), 3),
               "recall": round(float(recall_score(yt, pred)), 3),
               "tested_on": len(yt), "data": "synthetic"}
    return model, metrics


def score(model, acc):
    f = features(acc)
    risk = float(model.predict_proba([[f[k] for k in FEATURES]])[0][1])
    reasons = []  # plain-language signals seen in the account's history
    if f["quick_forward"] > .5:
        reasons.append(f"{f['quick_forward']:.0%} of credits forwarded within 15 minutes")
    if f["age_days"] < 180:
        reasons.append(f"New account: only {f['age_days']} days old")
    if f["cash_share"] > .2:
        reasons.append(f"{f['cash_share']:.0%} of withdrawals are ATM cash")
    if f["avg_in"] > 15000:
        reasons.append(f"Large credits: average ₹{f['avg_in']:,.0f}")
    return {"risk": round(risk * 100), "reasons": reasons or ["No strong signal"],
            "median_hold": round(min(f["median_hold"], 43200), 1),
            "cash_share": round(f["cash_share"], 2)}
