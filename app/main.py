import asyncio
import csv
import io
import os
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import engine
from .data import SCENARIOS, case_accounts
from .live import SIGNALS, Monitor, day_of
from .model import score, train

STATIC = Path(__file__).resolve().parent.parent / "static"
MODEL, METRICS = train()
MONITOR = Monitor(os.getenv("CHAKRAVYUH_DB", "chakravyuh_v2.db"))


@asynccontextmanager
async def lifespan(_):
    async def stream():
        while True:
            await asyncio.to_thread(MONITOR.tick)
            await asyncio.sleep(1)
    task = asyncio.create_task(stream())
    yield
    task.cancel()


app = FastAPI(title="Chakravyuh", lifespan=lifespan)


class Payment(BaseModel):
    sender: str = Field(min_length=1, max_length=20, pattern="^[A-Za-z0-9_]+$")
    receiver: str = Field(min_length=1, max_length=20, pattern="^[A-Za-z0-9_]+$")
    amount: int = Field(gt=0, le=10_000_000)
    new_account: bool = False


class Verdict(BaseModel):
    verdict: str = Field(pattern="^(fraud|false)$")


@app.post("/api/transactions")
def add_transaction(p: Payment):
    """This is where a bank system would push each payment in real use."""
    ids = MONITOR.manual(p.sender.upper(), p.receiver.upper(), p.amount, p.new_account)
    return {"alerts_raised": len(ids)}


@app.post("/api/inject-fraud")
def inject():
    MONITOR.inject_fraud()
    return {"ok": True}


@app.get("/api/live")
def live():
    today = day_of(time.time())
    r = MONITOR.report(today)
    return {"stats": {k: r[k] for k in ("total", "flagged", "fraud", "false_alarms")},
            "tx": MONITOR.rows("SELECT *, EXISTS(SELECT 1 FROM alerts a WHERE a.tx=tx.id) AS flagged FROM tx ORDER BY ts DESC, id DESC LIMIT 60"),
            "alerts": MONITOR.rows("SELECT * FROM alerts ORDER BY ts DESC, id DESC LIMIT 60"), "signals": SIGNALS}


@app.get("/api/report")
def report(day: str = ""):
    return {**MONITOR.report(day or day_of(time.time())), "signals": SIGNALS}


@app.get("/api/report.csv")
def report_csv(day: str = ""):
    r = MONITOR.report(day or day_of(time.time()))
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["alert_id", "time_ist", "flagged_account", "from", "to", "amount", "patterns", "severity", "ai_score", "analyst_verdict", "simulation_answer"])
    for a in r["alerts"]:
        w.writerow([a["id"], time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(a["ts"] + 19800)), a["account"], a["src"], a["dst"],
                    a["amount"], "|".join(a["signals"]), a["severity"], a["score"], a["verdict"] or "pending",
                    "fraud" if a["truth"] else "genuine"])
    return Response(out.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": "attachment; filename=chakravyuh_report.csv"})


@app.get("/api/alerts/{alert_id}/graph")
def alert_graph(alert_id: int):
    g = MONITOR.graph(alert_id)
    if not g:
        raise HTTPException(404, "Unknown alert")
    return g


@app.post("/api/alerts/{alert_id}/verdict")
def set_verdict(alert_id: int, v: Verdict):
    with MONITOR.lock:
        MONITOR.db.execute("UPDATE alerts SET verdict=? WHERE id=?", (v.verdict, alert_id))
        MONITOR.db.commit()
    return {"ok": True}


@app.get("/monitor")
def monitor_page():
    return FileResponse(STATIC / "monitor.html")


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
    return FileResponse(STATIC / "monitor.html")


@app.get("/trail")
def trail_page():
    return FileResponse(STATIC / "index.html")


app.mount("/static", StaticFiles(directory=STATIC), name="static")
