import asyncio
import csv
import io
import os
import time
from collections import Counter
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import engine, upload
from .cluster import SINGLE, Cluster
from .data import SCENARIOS, case_accounts
from .live import SIGNALS, day_of
from .model import score, train
from .regions import DISTRICT, REGIONS, is_outside, place_of, region_of

STATIC = Path(__file__).resolve().parent.parent / "static"
MODEL, METRICS = train()
C: Cluster  # created at startup


@asynccontextmanager
async def lifespan(_):
    global C
    C = await asyncio.to_thread(Cluster)

    async def stream():
        while True:
            try:
                await asyncio.to_thread(C.tick)
            except Exception as err:  # keep the stream alive
                print("stream error:", err)
            await asyncio.sleep(1)
    task = asyncio.create_task(stream())
    try:
        yield
    finally:
        task.cancel()
        C.close()


app = FastAPI(title="Chakravyuh", lifespan=lifespan)
ACCOUNT = "^[A-Za-z0-9_]+$"


class Payment(BaseModel):
    sender: str = Field(min_length=1, max_length=20, pattern=ACCOUNT)
    receiver: str = Field(min_length=1, max_length=20, pattern=ACCOUNT)
    amount: int = Field(gt=0, le=10_000_000)
    new_account: bool = False
    source: str = Field(default="", max_length=60)  # name of the bank server sending this


class Verdict(BaseModel):
    verdict: str = Field(pattern="^(fraud|false)$")


def pick(region):
    if region and region not in REGIONS:
        raise HTTPException(404, "Unknown region")
    return region or None


def split_alert_id(gid):
    region, _, number = gid.rpartition("-")
    if region not in REGIONS or not number.isdigit():
        raise HTTPException(404, "Unknown alert")
    return region, int(number)


@app.get("/api/state")
def state(region: str = ""):
    region, today = pick(region), day_of(time.time())
    stats, recent = C.gather("stats", today), C.gather("recent", 60)
    chosen = [region] if region else list(REGIONS)
    merged = {}
    for r in recent.values():
        merged.update({t["uid"]: {**t, "flagged": max(t["flagged"], merged.get(t["uid"], {}).get("flagged", 0))} for t in r["tx"]})
    tag = lambda t: {**t, "from_region": region_of(t["src"]), "to_region": region_of(t["dst"]),
                     "from_place": place_of(t["src"]), "to_place": place_of(t["dst"])}
    every = sorted((tag(t) for t in merged.values()), key=lambda t: -t["ts"])
    alerts = sorted((a for r in chosen for a in recent.get(r, {}).get("alerts", [])), key=lambda a: -a["ts"])[:60]
    flagged = {u for r in chosen if r in stats for u in stats[r]["flagged"]}
    fraud = {u for r in chosen if r in stats for u in stats[r]["fraud"]}
    false = {u for r in chosen if r in stats for u in stats[r]["false"]}
    places = Counter()
    for r in chosen:
        places.update(stats.get(r, {}).get("places", {}))
    lat = [stats[r]["latency"] for r in chosen if r in stats and stats[r]["latency"]]
    return {"district": DISTRICT, "single": SINGLE, "places": places.most_common(), "sent": sum(places.values()),
            "source": C.source if time.time() - C.source_seen < 60 else None, "signals": SIGNALS, "blocked": C.blocked,
            "regions": [{"id": r, "name": n, "x": x, "y": y, "online": r in stats, "queued": len(C.outbox[r]),
                         "tx": stats.get(r, {}).get("tx", 0), "suspected": len(stats.get(r, {}).get("flagged", []))}
                        for r, (n, x, y) in REGIONS.items()],
            "stats": {"total": stats.get(region, {}).get("tx", 0) if region else sum(s["owned"] for s in stats.values()),
                      "flagged": len(flagged), "fraud": len(fraud), "false_alarms": len(false),
                      "latency": round(sum(lat) / len(lat), 2) if lat else 0},
            "tx": [t for t in every if not region or region in (t["from_region"], t["to_region"])][:60],
            "flow": every[:25], "alerts": alerts}


@app.get("/api/search")
def search(q: str = ""):
    q = q.strip().lower()
    if not q:
        return {"regions": [], "accounts": []}
    whole = q in DISTRICT.lower()
    return {"district": DISTRICT if whole else None,
            "regions": [{"id": r, "name": v[0]} for r, v in REGIONS.items() if whole or q in v[0].lower()],
            "accounts": [a for rows in C.gather("search", q).values() for a in rows][:8]}


@app.get("/api/account/{acc}")
def account(acc: str):
    home = region_of(acc.upper())
    if is_outside(acc.upper()):
        return {"id": acc.upper(), "outside": place_of(acc.upper())}
    if not home:
        raise HTTPException(404, "ATM is not a customer account")
    got = C.gather("account", acc.upper(), only=home)
    if home not in got:
        raise HTTPException(404 if C.nodes[home].ready() else 503,
                            "Account not found" if C.nodes[home].ready() else f"{REGIONS[home][0]} server is offline")
    return {**got[home], "region_name": REGIONS[home][0], "signals": SIGNALS}


@app.post("/api/account/{acc}/hold")
def hold(acc: str, on: bool = True):
    try:
        C.set_hold(acc.upper(), on)
    except (OSError, KeyError):
        raise HTTPException(503, "Region server is offline")
    return {"held": on}


@app.post("/api/nodes/{region}/{action}")
def node_power(region: str, action: str):
    if region not in REGIONS or action not in ("start", "stop"):
        raise HTTPException(404)
    getattr(C.nodes[region], action)()
    return {"ok": True}


@app.post("/api/transactions")
def add_transaction(p: Payment, x_api_key: str = Header(default="")):
    """A bank system pushes each payment here. Set CHAKRAVYUH_KEY to require a key."""
    if os.getenv("CHAKRAVYUH_KEY") and x_api_key != os.environ["CHAKRAVYUH_KEY"]:
        raise HTTPException(401, "Wrong API key")
    return C.payment(p.sender.upper(), p.receiver.upper(), p.amount, p.new_account, p.source.strip())


@app.post("/api/upload")
async def check_file(request: Request, name: str = "payments.xlsx"):
    """The file is sent as the raw request body. It is analysed in memory and not saved."""
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > 5_000_000:
            raise HTTPException(413, "File is larger than 5 MB")
    try:
        return await asyncio.to_thread(upload.analyse, bytes(body), name, C.model)
    except ValueError as err:
        raise HTTPException(400, str(err))


@app.post("/api/inject-fraud")
def inject(region: str = ""):
    C.inject_fraud(pick(region))
    return {"ok": True}


def build_report(day, region):
    day, region = day or day_of(time.time()), pick(region)
    parts = C.gather("report", day, only=region)
    alerts = sorted((a for p in parts.values() for a in p["alerts"]), key=lambda a: -a["ts"])
    flagged = {a["uid"]: a for a in alerts}
    real = {a["uid"] for a in alerts if a["truth"]}
    wrong = {a["uid"] for a in alerts if a["truth"] == 0}
    hourly = [[0, 0] for _ in range(24)]
    for uid, a in flagged.items():
        hourly[time.gmtime(a["ts"] + 19800).tm_hour][0 if uid in real else 1] += 1
    days = {}
    for p in parts.values():
        for d in p["days"]:
            x = days.setdefault(d["day"], {"total": 0, "flagged": set(), "fraud": set()})
            x["total"] += d["total"]
            x["flagged"].update(d["flagged"])
            x["fraud"].update(d["fraud"])
    return {"day": day, "total": sum(p["total"] for p in parts.values()), "flagged": len(flagged), "fraud": len(real),
            "false_alarms": len(wrong), "confirmed": sum(a["verdict"] == "fraud" for a in alerts),
            "cleared": sum(a["verdict"] == "false" for a in alerts),
            "by_signal": {s: sum(s in a["signals"] for a in alerts) for s in SIGNALS}, "hourly": hourly,
            "days": [{"day": k, "flagged": len(v["flagged"]), "fraud": len(v["fraud"])} for k, v in sorted(days.items())][-7:],
            "alerts": alerts, "signals": SIGNALS}


@app.get("/api/report")
def report(day: str = "", region: str = ""):
    return build_report(day, region)


@app.get("/api/report.csv")
def report_csv(day: str = "", region: str = ""):
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["alert_id", "region", "time_ist", "flagged_account", "from", "to", "amount", "patterns", "severity", "ai_score", "analyst_verdict", "simulation_answer"])
    for a in build_report(day, region)["alerts"]:
        w.writerow([a["id"], a["region"], time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(a["ts"] + 19800)), a["account"], a["src"],
                    a["dst"], a["amount"], "|".join(a["signals"]), a["severity"], a["score"], a["verdict"] or "pending",
                    {1: "fraud", 0: "genuine"}.get(a["truth"], "unknown")])
    return Response(out.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": "attachment; filename=chakravyuh_report.csv"})


@app.get("/api/alerts/{gid}/graph")
def alert_graph(gid: str):
    region, number = split_alert_id(gid)
    a = C.gather("alert", number, only=region).get(region)
    if not a:
        raise HTTPException(404, "Alert not available")
    txs = {t["uid"]: t for rows in C.gather("around", a["ts"]).values() for t in rows}
    keep, nodes = {}, {a["account"]}
    for _ in range(2):  # two hops around the flagged account
        for t in sorted(txs.values(), key=lambda t: t["ts"]):
            if {t["src"], t["dst"]} & (nodes - {"ATM"}):
                keep[t["uid"]] = t
        nodes |= {x for t in keep.values() for x in (t["src"], t["dst"])}
    return {"alert": a, "edges": list(keep.values())[:30]}


@app.post("/api/alerts/{gid}/verdict")
def set_verdict(gid: str, v: Verdict):
    region, number = split_alert_id(gid)
    try:
        C.nodes[region].call("verdict", number, v.verdict)
    except OSError:
        raise HTTPException(503, "Region server is offline")
    return {"ok": True}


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
@app.get("/monitor")
def home():
    return FileResponse(STATIC / "monitor.html")


@app.get("/trail")
def trail_page():
    return FileResponse(STATIC / "index.html")


app.mount("/static", StaticFiles(directory=STATIC), name="static")
