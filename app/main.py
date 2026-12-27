import asyncio
import csv
import io
import threading
import time
from collections import Counter
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import upload
from .cluster import SINGLE, Cluster
from .live import SIGNALS, day_of
from .regions import CONS, DISTRICTS, STATES, children, is_outside, name_of, place_of, region_of, state_of
from .security import refuse

STATIC = Path(__file__).resolve().parent.parent / "static"


C: Cluster | None = None  # built on the first API call, so the page itself opens at once
BUILD = threading.Lock()
last_tick = 0.0


def cluster():
    global C
    with BUILD:
        if C is None:
            C = Cluster()


@asynccontextmanager
async def lifespan(_):
    try:
        yield
    finally:
        if C:
            C.close()


app = FastAPI(title="Chakravyuh", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
ACCOUNT = "^[A-Za-z0-9_]+$"


@app.middleware("http")
async def guard(request: Request, call_next):
    denied = refuse(request)
    if denied:
        return denied
    if request.url.path.startswith("/api/") and C is None:
        await asyncio.to_thread(cluster)
    response = await call_next(request)
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Content-Security-Policy"] = ("default-src 'self'; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
                                                   "font-src https://fonts.gstatic.com; img-src 'self' data:; frame-ancestors 'none'")
    return response


class Payment(BaseModel):
    sender: str = Field(min_length=1, max_length=20, pattern=ACCOUNT)
    receiver: str = Field(min_length=1, max_length=20, pattern=ACCOUNT)
    amount: int = Field(gt=0, le=10_000_000)
    new_account: bool = False
    source: str = Field(default="", max_length=60)  # name of the bank server sending this


class Verdict(BaseModel):
    verdict: str = Field(pattern="^(fraud|false)$")


def pick(scope):
    if scope and scope not in STATES and scope not in DISTRICTS and scope not in CONS:
        raise HTTPException(404, "Unknown area")
    return scope


def servers_for(scope):
    """Which state servers hold data for this area."""
    if not scope:
        return list(STATES)
    if scope in STATES:
        return [scope]
    return [DISTRICTS[scope][1] if scope in DISTRICTS else state_of(scope)]


def split_alert_id(gid):
    state, _, number = gid.rpartition("-")
    if state not in STATES or not number.isdigit():
        raise HTTPException(404, "Unknown alert")
    return state, int(number)


def label(alert):
    return {**alert, "place": place_of(alert["account"])}


@app.post("/api/sim")
def simulate():
    """One step of fake traffic. The browser calls this every second while the simulation is on."""
    global last_tick
    with BUILD:
        now = time.time()
        if now - last_tick < .9:  # many visitors must not speed it up
            return {"ok": True}
        attack, last_tick = now - last_tick > 10, now  # a fresh start shows a fraud at once
    C.tick(attack)
    return {"ok": True}


@app.get("/api/geo")
def geo():
    return {"states": STATES, "districts": {k: {"name": n, "state": s} for k, (n, s) in DISTRICTS.items()},
            "cons": {k: {"name": n, "district": d} for k, (n, d) in CONS.items()}}


@app.get("/api/state")
def state(scope: str = ""):
    scope, today = pick(scope), day_of(time.time())
    stats, recent = C.gather("stats", today, scope), C.gather("recent", scope, 60)
    mine = [r for r in servers_for(scope) if r in stats]

    def merge(key, states):
        found = {}
        for r in states:
            for t in recent.get(r, {}).get(key, []):
                found[t["uid"]] = {**t, "flagged": max(t["flagged"], found.get(t["uid"], {}).get("flagged", 0))}
        return [{**t, "from_con": t["sc"], "to_con": t["dc"], "from_place": place_of(t["src"]), "to_place": place_of(t["dst"])}
                for t in sorted(found.values(), key=lambda t: -t["ts"])]

    alerts = sorted((a for r in mine for a in recent.get(r, {}).get("alerts", [])), key=lambda a: -a["ts"])[:60]
    union = lambda key: {u for r in mine for u in stats[r][key]}
    places, boxes, suspected = Counter(), Counter(), Counter()
    for r in stats:
        boxes.update(stats[r]["boxes"])
        suspected.update(stats[r]["suspected"])
    for r in mine:
        places.update(stats[r]["places"])
    lat = [stats[r]["latency"] for r in mine if stats[r]["latency"]]

    def box(key):
        server = servers_for(key)[0]
        return {"id": key, "name": name_of(key), "online": server in stats, "queued": len(C.outbox[server]),
                "tx": boxes.get(key, 0), "suspected": suspected.get(key, 0)}

    return {"single": SINGLE, "signals": SIGNALS, "blocked": C.blocked, "places": places.most_common(),
            "sent": sum(stats[r]["sent"] for r in mine), "scope": scope, "name": name_of(scope),
            "source": C.source if time.time() - C.source_seen < 60 else None,
            "boxes": [box(k) for k in children(scope)],
            "servers": [{"id": r, "name": n, "online": r in stats, "queued": len(C.outbox[r])} for r, n in STATES.items()],
            "stats": {"total": sum(stats[r]["total"] for r in mine), "flagged": len(union("flagged")),
                      "fraud": len(union("fraud")), "false_alarms": len(union("false")),
                      "latency": round(sum(lat) / len(lat), 2) if lat else 0},
            "tx": merge("tx", mine)[:60], "flow": merge("flow", list(recent))[:25],
            "alerts": [label(a) for a in alerts]}


@app.get("/api/search")
def search(q: str = ""):
    q = q.strip().lower()[:40]
    if not q:
        return {"areas": [], "accounts": []}
    areas = [{"id": k, "name": n, "kind": "State"} for k, n in STATES.items() if q in n.lower()]
    for k, (n, s) in DISTRICTS.items():
        if q in n.lower():
            areas.append({"id": k, "name": n, "kind": f"District · {STATES[s]}"})
            areas += [{"id": c, "name": name_of(c), "kind": "Constituency", "sub": True} for c in children(k)]
    seen = {a["id"] for a in areas}
    areas += [{"id": k, "name": n, "kind": f"Constituency · {DISTRICTS[d][0]}"}
              for k, (n, d) in CONS.items() if q in n.lower() and k not in seen]
    return {"areas": areas[:25], "accounts": [a for rows in C.gather("search", q).values() for a in rows][:8]}


@app.get("/api/account/{acc}")
def account(acc: str):
    acc = acc.upper()
    if is_outside(acc):
        return {"id": acc, "outside": place_of(acc)}
    if acc == "ATM":
        raise HTTPException(404, "ATM is not a customer account")
    home = state_of(region_of(acc))
    got = C.gather("account", acc, only=home)
    if got.get(home) is None:
        if C.nodes[home].ready():
            raise HTTPException(404, "Account not found")
        raise HTTPException(503, f"{STATES[home]} server is offline")
    return {**got[home], "alerts": [label(a) for a in got[home]["alerts"]], "signals": SIGNALS}


@app.post("/api/account/{acc}/hold")
def hold(acc: str, on: bool = True):
    try:
        C.set_hold(acc.upper(), on)
    except (OSError, KeyError):
        raise HTTPException(503, "Server is offline or account unknown")
    return {"held": on}


@app.post("/api/nodes/{server}/{action}")
def node_power(server: str, action: str):
    if server not in STATES or action not in ("start", "stop"):
        raise HTTPException(404)
    getattr(C.nodes[server], action)()
    if action == "start":
        C.flush()
    return {"ok": True}


@app.post("/api/transactions")
def add_transaction(p: Payment):
    """A bank system pushes each payment here."""
    src, dst = p.sender.upper(), p.receiver.upper()
    if all(a == "ATM" or is_outside(a) for a in (src, dst)):
        raise HTTPException(400, "Neither account belongs to this network")
    if src == dst or src == "ATM":
        raise HTTPException(400, "Invalid sender or receiver")
    return C.payment(src, dst, p.amount, p.new_account, p.source.strip())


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


def build_report(day, scope):
    day, scope = day or day_of(time.time()), pick(scope)
    parts = C.gather("report", day, scope)
    parts = [parts[r] for r in servers_for(scope) if r in parts]
    alerts = sorted((a for p in parts for a in p["alerts"]), key=lambda a: -a["ts"])
    flagged = {a["uid"]: a for a in alerts}
    real = {a["uid"] for a in alerts if a["truth"] == 1}
    wrong = {a["uid"] for a in alerts if a["truth"] == 0}
    hourly = [[0, 0] for _ in range(24)]
    for uid, a in flagged.items():
        hourly[time.gmtime(a["ts"] + 19800).tm_hour][0 if uid in real else 1] += 1
    days = {}
    for p in parts:
        for d in p["days"]:
            x = days.setdefault(d["day"], {"total": 0, "flagged": set(), "fraud": set()})
            x["total"] += d["total"]
            x["flagged"].update(d["flagged"])
            x["fraud"].update(d["fraud"])
    return {"day": day, "total": sum(p["total"] for p in parts), "flagged": len(flagged), "fraud": len(real),
            "false_alarms": len(wrong), "confirmed": sum(a["verdict"] == "fraud" for a in alerts),
            "cleared": sum(a["verdict"] == "false" for a in alerts),
            "by_signal": {s: sum(s in a["signals"] for a in alerts) for s in SIGNALS}, "hourly": hourly,
            "days": [{"day": k, "flagged": len(v["flagged"]), "fraud": len(v["fraud"])} for k, v in sorted(days.items())][-7:],
            "alerts": [label(a) for a in alerts], "signals": SIGNALS}


@app.get("/api/report")
def report(day: str = "", scope: str = ""):
    return build_report(day, scope)


@app.get("/api/report.csv")
def report_csv(day: str = "", scope: str = ""):
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["alert_id", "place", "time_ist", "flagged_account", "from", "to", "amount", "patterns", "severity", "ai_score", "analyst_verdict", "simulation_answer"])
    for a in build_report(day, scope)["alerts"]:
        w.writerow([a["id"], a["place"], time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(a["ts"] + 19800)), a["account"], a["src"],
                    a["dst"], a["amount"], "|".join(a["signals"]), a["severity"], a["score"], a["verdict"] or "pending",
                    {1: "fraud", 0: "genuine"}.get(a["truth"], "unknown")])
    return Response(out.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": "attachment; filename=chakravyuh_report.csv"})


@app.get("/api/alerts/{gid}/graph")
def alert_graph(gid: str):
    state, number = split_alert_id(gid)
    a = C.gather("alert", number, only=state).get(state)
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
    state, number = split_alert_id(gid)
    try:
        found = C.nodes[state].call("verdict", number, v.verdict)
    except OSError:
        raise HTTPException(503, "State server is offline")
    if not found:
        raise HTTPException(404, "Unknown alert")
    return {"ok": True}


@app.get("/")
@app.get("/monitor")
def home():
    return FileResponse(STATIC / "monitor.html")


app.mount("/static", StaticFiles(directory=STATIC), name="static")
