"""Live transaction monitoring: 4 fraud patterns + ML score, stored in SQLite. All data is simulated."""
import json
import random
import sqlite3
import threading
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone

from sklearn.ensemble import RandomForestClassifier

IST = timezone(timedelta(hours=5, minutes=30))
DAY = 86400
SIGNALS = {
    "RAPID": "Money received and moved out within 2 minutes",
    "MANY_SENDERS": "5+ unknown senders within 10 minutes",
    "NEW_DORMANT": "New or long-inactive account handling a large amount",
    "SPLIT": "Large credit split across 3+ accounts",
}


def day_of(ts):
    return datetime.fromtimestamp(ts, IST).strftime("%Y-%m-%d")


class Detector:
    """Looks at one transaction at a time, using only what happened before it."""

    def __init__(self, profiles):
        self.profiles = profiles  # account -> {"age": days, "idle": days since last use}
        self.ins = defaultdict(deque)
        self.outs = defaultdict(deque)
        self.known = defaultdict(set)

    def check(self, ts, src, dst, amount):
        """Returns a list of (account, signals, numbers) for accounts that hit a pattern."""
        for book in (self.ins[src], self.ins[dst], self.outs[src]):
            while book and ts - book[0][0] > 600:
                book.popleft()
        new_sender = src not in self.known[dst]
        self.ins[dst].append((ts, src, amount, new_sender))
        self.outs[src].append((ts, dst, amount))
        self.known[dst].add(src)

        hits = []
        for acc in (src, dst):
            if acc == "ATM" or acc not in self.profiles:
                continue
            p = self.profiles[acc]
            signals = []
            recent_in = [i for i in self.ins[acc] if ts - i[0] <= 120]
            got = sum(i[2] for i in recent_in)
            first_in = min((i[0] for i in recent_in), default=ts)
            sent = sum(o[2] for o in self.outs[acc] if o[0] >= first_in)
            if acc == src and got >= 5000 and sent >= .8 * got:
                signals.append("RAPID")
            strangers = {i[1] for i in self.ins[acc] if i[3]}
            if acc == dst and len(strangers) >= 5:
                signals.append("MANY_SENDERS")
            if amount >= 40000 and (p["age"] < 30 or p["idle"] > 90):
                signals.append("NEW_DORMANT")
            total_in = sum(i[2] for i in self.ins[acc])
            outs5 = [o for o in self.outs[acc] if ts - o[0] <= 300]
            if (acc == src and total_in >= 10000 and len({o[1] for o in outs5}) >= 3
                    and sum(o[2] for o in outs5) >= .8 * total_in):
                signals.append("SPLIT")
            if signals:
                why = {
                    "RAPID": f"Received ₹{got:,} and sent ₹{sent:,} ({min(sent * 100 // max(got, 1), 100)}%) onward within {max(int(ts - first_in), 1)} seconds.",
                    "MANY_SENDERS": f"{len(strangers)} first-time senders paid this account within 10 minutes.",
                    "NEW_DORMANT": (f"Account is only {p['age']} days old" if p["age"] < 30 else f"Account was inactive for {p['idle']} days")
                                   + f", yet handled ₹{amount:,} in one payment.",
                    "SPLIT": f"Incoming ₹{total_in:,} was split across {len({o[1] for o in outs5})} different accounts within 5 minutes.",
                }
                numbers = [amount, p["age"], p["idle"], len(strangers), got, sent,
                           len({o[1] for o in outs5})] + [int(s in signals) for s in SIGNALS]
                hits.append((acc, signals, numbers, [why[s] for s in signals]))
        return hits


class World:
    """Makes simulated bank traffic, including some fraud chains."""

    def __init__(self, seed):
        self.rng = random.Random(seed)
        self.profiles, self.n = {}, 0
        self.normal = [self.account("U", 200, 3000, 0, 20) for _ in range(300)]
        self.shops = [self.account("SHOP", 400, 3000, 0, 1) for _ in range(6)]
        self.mules = set()

    def account(self, prefix, age_lo, age_hi, idle_lo, idle_hi):
        self.n += 1
        name = f"{prefix}{1000 + self.n}"
        self.profiles[name] = {"age": self.rng.randint(age_lo, age_hi), "idle": self.rng.randint(idle_lo, idle_hi)}
        return name

    def mule(self):
        kind = self.rng.random()
        acc = (self.account("AC", 3, 25, 0, 2) if kind < .45 else
               self.account("AC", 400, 2000, 100, 400) if kind < .75 else
               self.account("AC", 100, 900, 0, 30))
        self.mules.add(acc)
        return acc

    def normal_tx(self):
        r = self.rng
        a, b = r.sample(self.normal, 2)
        amount = r.randint(50, 6000)
        if r.random() < .006:  # genuine large payment to a new account -> false alarm
            b, amount = self.account("U", 3, 25, 0, 2), r.randint(40000, 90000)
        return [(0, a, b, amount)]

    def shop_rush(self):  # genuine shop with many new customers -> false alarm
        shop = self.rng.choice(self.shops)
        return [(i * 8, c, shop, self.rng.randint(200, 2000)) for i, c in enumerate(self.rng.sample(self.normal, 7))]

    def fraud(self):
        """Returns [(delay_seconds, from, to, rupees)]."""
        r = self.rng
        if r.random() < .65:  # one victim, money split and cashed out
            first, amount = self.mule(), r.randint(45, 200) * 1000
            steps = [(0, r.choice(self.normal), first, amount)]
            for i in range(3):
                nxt, part = self.mule(), int(amount * .32)
                steps += [(14 + i * 4, first, nxt, part), (35 + i * 6, nxt, "ATM", part)]
        else:  # collector account: many victims
            first = self.mule()
            steps = [(i * 4, v, first, r.randint(3, 15) * 1000) for i, v in enumerate(r.sample(self.normal, 6))]
            steps.append((32, first, self.mule(), int(sum(s[3] for s in steps) * .95)))
        return sorted(steps, key=lambda s: s[0])


def _training_set(seed):
    world = World(seed)
    det, events, t = Detector(world.profiles), [], 0
    for _ in range(9000):
        t += 3
        roll = world.rng.random()
        steps = world.fraud() if roll < .025 else world.shop_rush() if roll < .03 else world.normal_tx()
        events += [(t + d, a, b, m) for d, a, b, m in steps]
    X, y = [], []
    for e in sorted(events):
        for acc, _, numbers, _ in det.check(*e):
            X.append(numbers)
            y.append(acc in world.mules)
    return X, y


class Monitor:
    def __init__(self, path=":memory:"):
        X, y = _training_set(1)
        self.model = RandomForestClassifier(n_estimators=40, min_samples_leaf=3, random_state=3).fit(X, y)
        self.lock = threading.RLock()
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS tx(id INTEGER PRIMARY KEY, ts REAL, day TEXT, src TEXT, dst TEXT, amount INT);
            CREATE TABLE IF NOT EXISTS alerts(id INTEGER PRIMARY KEY, tx INT, ts REAL, day TEXT, account TEXT,
              src TEXT, dst TEXT, amount INT, signals TEXT, severity TEXT, score INT, truth INT, verdict TEXT, reasons TEXT);
            CREATE INDEX IF NOT EXISTS tx_ts ON tx(ts);
            CREATE INDEX IF NOT EXISTS alerts_tx ON alerts(tx);
        """)
        self.world = World(int(time.time()))
        self.det = Detector(self.world.profiles)
        self.queue = []  # future simulated transactions
        if not self.db.execute("SELECT 1 FROM tx LIMIT 1").fetchone():
            self._seed_history()

    def _seed_history(self):
        """Six earlier days of simulated traffic so the daily report is not empty."""
        now, rng = time.time(), self.world.rng
        for back in range(6, -1, -1):
            midnight = datetime.fromtimestamp(now, IST).replace(hour=0, minute=0, second=0).timestamp()
            start = midnight - back * DAY
            span = DAY - 100 if back else max(now - start - 700, 1)
            events = []
            for _ in range(int(rng.randint(500, 900) * min(span / DAY, 1))):
                t = start + rng.random() * span
                roll = rng.random()
                steps = self.world.fraud() if roll < .012 else self.world.shop_rush() if roll < .015 else self.world.normal_tx()
                events += [(t + d, a, b, m) for d, a, b, m in steps]
            for e in sorted(events):
                if e[0] <= now:
                    self.process(*e, commit=False)
        self.db.commit()

    def process(self, ts, src, dst, amount, commit=True):
        with self.lock:
            cur = self.db.execute("INSERT INTO tx(ts,day,src,dst,amount) VALUES(?,?,?,?,?)",
                                  (ts, day_of(ts), src, dst, amount))
            raised = []
            for acc, signals, numbers, reasons in self.det.check(ts, src, dst, amount):
                score = round(float(self.model.predict_proba([numbers])[0][1]) * 100)
                severity = "HIGH" if len(signals) >= 2 or score >= 80 else "MEDIUM" if score >= 50 else "LOW"
                a = self.db.execute(
                    "INSERT INTO alerts(tx,ts,day,account,src,dst,amount,signals,severity,score,truth,reasons) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                    (cur.lastrowid, ts, day_of(ts), acc, src, dst, amount, json.dumps(signals), severity, score,
                     int(acc in self.world.mules), json.dumps(reasons)))
                raised.append(a.lastrowid)
            if commit:
                self.db.commit()
            return raised

    def tick(self):
        """Called every second by the server."""
        with self.lock:
            now, rng = time.time(), self.world.rng
            steps = []
            if rng.random() < .8:
                steps += self.world.normal_tx()
            if rng.random() < .025:
                steps += self.world.fraud()
            self.queue += [(now + d, a, b, m) for d, a, b, m in steps]
            due = sorted(e for e in self.queue if e[0] <= now)
            self.queue = [e for e in self.queue if e[0] > now]
            for e in due:
                self.process(*e)

    def inject_fraud(self):
        with self.lock:
            now = time.time()
            self.queue += [(now + d, a, b, m) for d, a, b, m in self.world.fraud()]

    def manual(self, src, dst, amount, new_account=False):
        with self.lock:
            for acc in (src, dst):
                if acc != "ATM" and acc not in self.world.profiles:
                    fresh = new_account and acc == dst
                    self.world.profiles[acc] = {"age": 5 if fresh else 700, "idle": 1}
            return self.process(time.time(), src, dst, amount)

    def rows(self, sql, *args):
        with self.lock:
            out = [dict(r) for r in self.db.execute(sql, args)]
        for r in out:
            if "signals" in r:
                r["signals"] = json.loads(r["signals"])
                r["reasons"] = json.loads(r["reasons"])
        return out

    def report(self, day):
        alerts = self.rows("SELECT * FROM alerts WHERE day=? ORDER BY ts DESC", day)
        flagged = {a["tx"]: a for a in alerts}
        real = {a["tx"] for a in alerts if a["truth"]}
        by_signal = {s: sum(s in a["signals"] for a in alerts) for s in SIGNALS}
        hourly = [[0, 0] for _ in range(24)]
        for tx, a in flagged.items():
            hourly[datetime.fromtimestamp(a["ts"], IST).hour][0 if tx in real else 1] += 1
        days = self.rows("""SELECT t.day AS day, COUNT(*) AS total,
              (SELECT COUNT(DISTINCT tx) FROM alerts a WHERE a.day=t.day) AS flagged,
              (SELECT COUNT(DISTINCT tx) FROM alerts a WHERE a.day=t.day AND truth=1) AS fraud
            FROM tx t GROUP BY t.day ORDER BY t.day DESC LIMIT 7""")
        return {"day": day, "total": self.rows("SELECT COUNT(*) n FROM tx WHERE day=?", day)[0]["n"],
                "flagged": len(flagged), "fraud": len(real), "false_alarms": len(flagged) - len(real),
                "confirmed": sum(a["verdict"] == "fraud" for a in alerts),
                "cleared": sum(a["verdict"] == "false" for a in alerts),
                "by_signal": by_signal, "hourly": hourly, "days": days[::-1], "alerts": alerts}

    def graph(self, alert_id):
        found = self.rows("SELECT * FROM alerts WHERE id=?", alert_id)
        if not found:
            return None
        a = found[0]
        txs = self.rows("SELECT src,dst,amount,ts FROM tx WHERE ts BETWEEN ? AND ? ORDER BY ts", a["ts"] - 120, a["ts"] + 120)
        keep, nodes = [], {a["account"]}
        for _ in range(2):  # two hops around the flagged account
            for t in txs:
                if t not in keep and t["amount"] >= 3000 and ({t["src"], t["dst"]} & (nodes - {"ATM"})):
                    keep.append(t)
            nodes |= {x for t in keep for x in (t["src"], t["dst"])}
        return {"alert": a, "edges": keep[:30]}
