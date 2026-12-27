"""One region's server: its own database, detector and AI model.
Run alone with:  REGION=sardhana uvicorn app.node:app --port 8102"""
import json
import os
import sqlite3
import threading
import time
from collections import Counter, deque
from pathlib import Path

from fastapi import Body, FastAPI, HTTPException

from .live import Detector, day_of, train_model
from .regions import customer, place_of, region_of

METHODS = {"ingest", "stats", "recent", "report", "account", "around", "alert", "verdict", "hold", "held", "search", "empty"}


class RegionNode:
    def __init__(self, region, folder, model=None):
        self.region, self.model = region, model or train_model()
        self.lock = threading.RLock()
        Path(folder).mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(Path(folder) / f"{region}.db", check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS tx(uid TEXT PRIMARY KEY, ts REAL, day TEXT, src TEXT, dst TEXT, amount INT, owned INT);
            CREATE TABLE IF NOT EXISTS alerts(id INTEGER PRIMARY KEY, uid TEXT, ts REAL, day TEXT, account TEXT, src TEXT,
              dst TEXT, amount INT, signals TEXT, reasons TEXT, severity TEXT, score INT, truth INT, verdict TEXT);
            CREATE TABLE IF NOT EXISTS people(id TEXT PRIMARY KEY, age INT, idle INT, held INT DEFAULT 0, views INT DEFAULT 0);
            CREATE INDEX IF NOT EXISTS tx_ts ON tx(ts);
            CREATE INDEX IF NOT EXISTS tx_src ON tx(src);
            CREATE INDEX IF NOT EXISTS tx_dst ON tx(dst);
            CREATE INDEX IF NOT EXISTS alerts_uid ON alerts(uid);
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
                         id=f"{self.region}-{r['id']}", region=self.region)
        return out

    def ingest(self, batch):
        with self.lock:
            raised = 0
            for t in batch:
                for acc, p in t["profiles"].items():  # only this region's customers are analysed
                    if region_of(acc) == self.region:
                        self.det.profiles[acc] = p
                        self.db.execute("INSERT OR IGNORE INTO people(id,age,idle) VALUES(?,?,?)", (acc, p["age"], p["idle"]))
                owned = (region_of(t["src"]) or region_of(t["dst"])) == self.region
                day = day_of(t["ts"])
                new = self.db.execute("INSERT OR IGNORE INTO tx VALUES(?,?,?,?,?,?,?)",
                                      (t["uid"], t["ts"], day, t["src"], t["dst"], t["amount"], int(owned))).rowcount
                if not new:
                    continue  # already received (safe to resend)
                start = time.perf_counter()
                for acc, signals, numbers, reasons in self.det.check(t["ts"], t["src"], t["dst"], t["amount"]):
                    score = round(float(self.model.predict_proba([numbers])[0][1]) * 100)
                    severity = "HIGH" if len(signals) >= 2 or score >= 80 else "MEDIUM" if score >= 50 else "LOW"
                    self.db.execute(
                        "INSERT INTO alerts(uid,ts,day,account,src,dst,amount,signals,reasons,severity,score,truth) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                        (t["uid"], t["ts"], day, acc, t["src"], t["dst"], t["amount"], json.dumps(signals),
                         json.dumps(reasons), severity, score, int(acc in t["mules"]) if t.get("known", True) else None))
                    raised += 1
                self.latency.append((time.perf_counter() - start) * 1000)
            self.db.commit()
            return raised

    def empty(self):
        return not self.rows("SELECT 1 x FROM tx LIMIT 1")

    def stats(self, day):
        with self.lock:
            one = lambda sql: self.db.execute(sql, (day,)).fetchone()[0]
            sent = [r[0] for r in self.db.execute("SELECT dst FROM tx WHERE day=? AND owned=1", (day,))]
            src = [r[0] for r in self.db.execute("SELECT src FROM tx WHERE day=? AND owned=1", (day,))]
            places = Counter(place_of(d) for s, d in zip(src, sent) if region_of(s) == self.region)
            return {"sent": sum(places.values()), "places": places,
                    "false": [r[0] for r in self.db.execute("SELECT DISTINCT uid FROM alerts WHERE day=? AND truth=0", (day,))],
                    "tx": one("SELECT COUNT(*) FROM tx WHERE day=?"), "owned": one("SELECT COUNT(*) FROM tx WHERE day=? AND owned=1"),
                    "flagged": [r[0] for r in self.db.execute("SELECT DISTINCT uid FROM alerts WHERE day=?", (day,))],
                    "fraud": [r[0] for r in self.db.execute("SELECT DISTINCT uid FROM alerts WHERE day=? AND truth=1", (day,))],
                    "latency": round(sum(self.latency) / len(self.latency), 2) if self.latency else 0}

    def recent(self, limit=60):
        return {"tx": self.rows("SELECT *, EXISTS(SELECT 1 FROM alerts a WHERE a.uid=tx.uid) flagged FROM tx ORDER BY ts DESC LIMIT ?", limit),
                "alerts": self.rows("SELECT * FROM alerts ORDER BY ts DESC, id DESC LIMIT ?", limit)}

    def report(self, day):
        days = self.rows("SELECT day, SUM(owned) total FROM tx GROUP BY day ORDER BY day DESC LIMIT 7")
        for d in days:
            d.update({k: v for k, v in self.stats(d["day"]).items() if k in ("flagged", "fraud", "false")})
        return {"total": self.stats(day)["owned"], "days": days,
                "alerts": self.rows("SELECT * FROM alerts WHERE day=? ORDER BY ts DESC", day)}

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
                out.append({"id": p["id"], "name": c["name"], "region": self.region})
                if len(out) == 5:
                    break
        return out

    def hold(self, acc, on):
        with self.lock:
            self.db.execute("UPDATE people SET held=? WHERE id=?", (int(on), acc))
            self.db.commit()

    def held(self):
        return [r["id"] for r in self.rows("SELECT id FROM people WHERE held=1")]

    def around(self, ts):
        return self.rows("SELECT * FROM tx WHERE ts BETWEEN ? AND ? AND amount>=3000", ts - 120, ts + 120)

    def alert(self, number):
        found = self.rows("SELECT * FROM alerts WHERE id=?", number)
        return found[0] if found else None

    def verdict(self, number, verdict):
        with self.lock:
            self.db.execute("UPDATE alerts SET verdict=? WHERE id=?", (verdict, number))
            self.db.commit()


# ---- this region running as its own server ----
if os.getenv("REGION"):
    NODE = RegionNode(os.environ["REGION"], os.getenv("CHAKRAVYUH_DATA", "data"))
    app = FastAPI(title=f"Chakravyuh node: {NODE.region}")

    @app.get("/health")
    def health():
        return {"region": NODE.region, "ok": True}

    @app.post("/rpc/{method}")
    def rpc(method: str, args: list = Body(embed=False)):
        if method not in METHODS:
            raise HTTPException(404)
        return getattr(NODE, method)(*args)
