"""One state's server: its own database, detector and AI model.
The central server starts these itself and gives each a secret token."""
import hmac
import json
import os
import sqlite3
import threading
import time
from collections import Counter, deque
from pathlib import Path

from fastapi import Body, FastAPI, Header, HTTPException

from .live import Detector, day_of, train_model
from .regions import child_of, customer, members, place_of, region_of, state_of

METHODS = {"ingest", "stats", "recent", "report", "account", "around", "alert", "verdict", "hold", "held", "search", "empty"}


class RegionNode:
    def __init__(self, region, folder, model=None):
        self.region, self.model = region, model or train_model()
        self.lock = threading.RLock()
        Path(folder).mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(Path(folder) / f"{region}.db", check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS tx(uid TEXT PRIMARY KEY, ts REAL, day TEXT, src TEXT, dst TEXT, amount INT,
              sc TEXT, dc TEXT, owned INT);
            CREATE TABLE IF NOT EXISTS alerts(id INTEGER PRIMARY KEY, uid TEXT, ts REAL, day TEXT, account TEXT, con TEXT,
              src TEXT, dst TEXT, amount INT, signals TEXT, reasons TEXT, severity TEXT, score INT, truth INT, verdict TEXT);
            CREATE TABLE IF NOT EXISTS people(id TEXT PRIMARY KEY, age INT, idle INT, held INT DEFAULT 0, views INT DEFAULT 0);
            CREATE INDEX IF NOT EXISTS tx_ts ON tx(ts);
            CREATE INDEX IF NOT EXISTS tx_day ON tx(day);
            CREATE INDEX IF NOT EXISTS tx_src ON tx(src);
            CREATE INDEX IF NOT EXISTS tx_dst ON tx(dst);
            CREATE INDEX IF NOT EXISTS alerts_uid ON alerts(uid);
            CREATE INDEX IF NOT EXISTS alerts_day ON alerts(day);
        """)
        self.latency = deque(maxlen=200)
        profiles = {r["id"]: {"age": r["age"], "idle": r["idle"]} for r in self.db.execute("SELECT * FROM people")}
        self.det = Detector(profiles)
        for r in self.db.execute("SELECT * FROM tx ORDER BY ts"):  # warm restart: rebuild memory
            self.det.check(r["ts"], r["src"], r["dst"], r["amount"])

    def rows(self, sql, *args):
        with self.lock:
            out = [dict(r) for r in self.db.execute(sql, args)]
        for r in out:
            if "signals" in r:
                r.update(signals=json.loads(r["signals"]), reasons=json.loads(r["reasons"]),
                         id=f"{self.region}-{r['id']}")
        return out

    def mine(self, con):
        return con is not None and state_of(con) == self.region

    def ingest(self, batch):
        with self.lock:
            raised = 0
            for t in batch:
                for acc, p in t["profiles"].items():  # only this state's customers are analysed
                    if self.mine(region_of(acc)):
                        self.det.profiles.setdefault(acc, p)  # what we already know wins
                        self.db.execute("INSERT OR IGNORE INTO people(id,age,idle) VALUES(?,?,?)", (acc, p["age"], p["idle"]))
                sc, dc = region_of(t["src"]), region_of(t["dst"])
                day = day_of(t["ts"])
                new = self.db.execute("INSERT OR IGNORE INTO tx VALUES(?,?,?,?,?,?,?,?,?)",
                                      (t["uid"], t["ts"], day, t["src"], t["dst"], t["amount"], sc, dc,
                                       int(self.mine(sc or dc)))).rowcount
                if not new:
                    continue  # already received (safe to resend)
                start = time.perf_counter()
                for acc, signals, numbers, reasons in self.det.check(t["ts"], t["src"], t["dst"], t["amount"]):
                    score = round(float(self.model.predict_proba([numbers])[0][1]) * 100)
                    severity = "HIGH" if len(signals) >= 2 or score >= 80 else "MEDIUM" if score >= 50 else "LOW"
                    self.db.execute(
                        "INSERT INTO alerts(uid,ts,day,account,con,src,dst,amount,signals,reasons,severity,score,truth) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (t["uid"], t["ts"], day, acc, region_of(acc), t["src"], t["dst"], t["amount"], json.dumps(signals),
                         json.dumps(reasons), severity, score, int(acc in t["mules"]) if t.get("known", True) else None))
                    raised += 1
                self.latency.append((time.perf_counter() - start) * 1000)
            self.db.commit()
            return raised

    def empty(self):
        return not self.rows("SELECT 1 x FROM tx LIMIT 1")

    def stats(self, day, scope=""):
        inside = members(scope)
        total, sent, boxes, places, hot = 0, 0, Counter(), Counter(), {}
        flagged, fraud, false = set(), set(), set()
        with self.lock:
            for sc, dc, dst in self.db.execute("SELECT sc, dc, dst FROM tx WHERE day=?", (day,)):
                # each payment is counted by one server only: the sender's if it is in view
                if (sc in inside and self.mine(sc)) or (sc not in inside and dc in inside and self.mine(dc)):
                    total += 1
                if sc in inside and self.mine(sc):
                    sent += 1
                    places[place_of(dst)] += 1
                boxes.update({child_of(c, scope) for c in (sc, dc) if self.mine(c)})
            for uid, con, truth in self.db.execute("SELECT uid, con, truth FROM alerts WHERE day=?", (day,)):
                hot.setdefault(child_of(con, scope), set()).add(uid)
                if con in inside:
                    flagged.add(uid)
                    if truth == 1:
                        fraud.add(uid)
                    elif truth == 0:
                        false.add(uid)
        return {"total": total, "sent": sent, "places": places, "boxes": boxes,
                "suspected": {k: len(v) for k, v in hot.items()},
                "flagged": list(flagged), "fraud": list(fraud), "false": list(false),
                "latency": round(sum(self.latency) / len(self.latency), 2) if self.latency else 0}

    def _within(self, scope, *columns):
        """SQL filter for a scope. Returns (condition, values)."""
        if not scope:
            return "1", []
        ids = list(members(scope))
        marks = ",".join("?" * len(ids))
        return "(" + " OR ".join(f"{c} IN ({marks})" for c in columns) + ")", ids * len(columns)

    def recent(self, scope="", limit=60):
        tx_where, tx_args = self._within(scope, "sc", "dc")
        al_where, al_args = self._within(scope, "con")
        flag = "EXISTS(SELECT 1 FROM alerts a WHERE a.uid=tx.uid) flagged"
        return {"tx": self.rows(f"SELECT *, {flag} FROM tx WHERE {tx_where} ORDER BY ts DESC LIMIT ?", *tx_args, limit),
                "flow": self.rows(f"SELECT *, {flag} FROM tx ORDER BY ts DESC LIMIT 20"),
                "alerts": self.rows(f"SELECT * FROM alerts WHERE {al_where} ORDER BY ts DESC, id DESC LIMIT ?", *al_args, limit)}

    def report(self, day, scope=""):
        where, args = self._within(scope, "con")
        days = self.rows("SELECT DISTINCT day FROM tx ORDER BY day DESC LIMIT 7")
        for d in days:
            s = self.stats(d["day"], scope)
            d.update({k: s[k] for k in ("total", "flagged", "fraud")})
        return {"total": self.stats(day, scope)["total"], "days": days,
                "alerts": self.rows(f"SELECT * FROM alerts WHERE day=? AND {where} ORDER BY ts DESC", day, *args)}

    def account(self, acc):
        with self.lock:
            self.db.execute("UPDATE people SET views=views+1 WHERE id=?", (acc,))  # access log
            self.db.commit()
            p = self.rows("SELECT * FROM people WHERE id=?", acc)
        if not p:
            return None
        p = p[0]
        history = self.rows("SELECT * FROM tx WHERE src=? OR dst=? ORDER BY ts DESC LIMIT 200", acc, acc)
        today = day_of(time.time())
        return {**customer(acc, p), "held": bool(p["held"]), "views": p["views"], "history": history,
                "in_today": sum(t["amount"] for t in history if t["dst"] == acc and t["day"] == today),
                "out_today": sum(t["amount"] for t in history if t["src"] == acc and t["day"] == today),
                "alerts": self.rows("SELECT * FROM alerts WHERE account=? ORDER BY ts DESC LIMIT 20", acc)}

    def search(self, q):
        out = []
        for p in self.rows("SELECT * FROM people"):
            c = customer(p["id"], p)
            if q in p["id"].lower() or q in c["name"].lower():
                out.append({"id": p["id"], "name": c["name"], "place": place_of(p["id"])})
                if len(out) == 5:
                    break
        return out

    def hold(self, acc, on):
        with self.lock:
            found = self.db.execute("UPDATE people SET held=? WHERE id=?", (int(on), acc)).rowcount
            self.db.commit()
            return bool(found)

    def held(self):
        return [r["id"] for r in self.rows("SELECT id FROM people WHERE held=1")]

    def around(self, ts):
        return self.rows("SELECT * FROM tx WHERE ts BETWEEN ? AND ? AND amount>=3000", ts - 120, ts + 120)

    def alert(self, number):
        found = self.rows("SELECT * FROM alerts WHERE id=?", number)
        return found[0] if found else None

    def verdict(self, number, verdict):
        with self.lock:
            found = self.db.execute("UPDATE alerts SET verdict=? WHERE id=?", (verdict, number)).rowcount
            self.db.commit()
            return bool(found)


# ---- this state running as its own server ----
if os.getenv("REGION"):
    NODE = RegionNode(os.environ["REGION"], os.getenv("CHAKRAVYUH_DATA", "data_ncr"))
    TOKEN = os.environ["CHAKRAVYUH_NODE_TOKEN"]
    app = FastAPI(title=f"Chakravyuh node: {NODE.region}", docs_url=None, openapi_url=None)

    @app.get("/health")
    def health(x_node_token: str = Header(default="")):
        if not hmac.compare_digest(x_node_token, TOKEN):
            raise HTTPException(403)
        return {"region": NODE.region, "ok": True}

    @app.post("/rpc/{method}")
    def rpc(method: str, args: list = Body(embed=False), x_node_token: str = Header(default="")):
        if not hmac.compare_digest(x_node_token, TOKEN):
            raise HTTPException(403)
        if method not in METHODS:
            raise HTTPException(404)
        return getattr(NODE, method)(*args)
