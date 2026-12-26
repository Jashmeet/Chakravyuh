from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from . import engine
from .data import SCENARIOS, case_accounts
from .model import score, train

STATIC = Path(__file__).resolve().parent.parent / "static"
app = FastAPI(title="Chakravyuh")
MODEL, METRICS = train()


@app.get("/api/scenarios")
def scenarios():
    return [{"id": k, **{f: v[f] for f in ("title", "story", "victim", "amount")}}
            for k, v in SCENARIOS.items()]


@app.get("/api/case/{case_id}")
def case(case_id: str, freeze: str = ""):
    """freeze = "M1:4.0,M2:6.5" (account:minute). Stateless, so many viewers can use it."""
    if case_id not in SCENARIOS:
        raise HTTPException(404, "Unknown case")
    try:
        freezes = {a: float(m) for a, m in (p.split(":") for p in freeze.split(",") if p)}
    except ValueError:
        raise HTTPException(400, "freeze must look like M1:4,M2:6")
    sc = SCENARIOS[case_id]
    events, _ = engine.replay(sc["events"], freezes)
    depth = engine.depths(sc["events"])
    nodes = [{"id": "V", "name": sc["victim"], "type": "victim", "depth": 0}]
    for acc_id, acc in case_accounts(case_id).items():
        nodes.append({"id": acc_id, "name": acc["name"], "bank": acc["bank"], "type": "account",
                      "age_days": acc["age_days"], "depth": depth[acc_id], **score(MODEL, acc)})
    nodes.append({"id": "CASH", "name": "ATM cash", "type": "cash",
                  "depth": max(depth[n["id"]] for n in nodes) + 1})
    return {"nodes": nodes, "events": events, "outcome": engine.outcome(sc["events"], freezes),
            "race": engine.race_curve(sc["events"]), "metrics": METRICS,
            "end": max(e[0] for e in sc["events"]) + 3}


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


app.mount("/static", StaticFiles(directory=STATIC), name="static")
