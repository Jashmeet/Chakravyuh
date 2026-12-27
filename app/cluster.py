"""The central switch: simulates the bank, routes each payment to the region servers,
and holds payments for a server that is down until it returns."""
import json
import os
import random
import subprocess
import sys
import threading
import time
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor

from .live import DAY, IST, World, train_model
from .node import RegionNode
from .regions import PORTS, REGIONS, region_of
from datetime import datetime

DATA = os.getenv("CHAKRAVYUH_DATA", "data_v3")
SINGLE = os.getenv("CHAKRAVYUH_SINGLE") == "1"  # one process, for small free hosting


class Remote:
    def __init__(self, region):
        self.region, self.proc = region, None
        self.url = f"http://127.0.0.1:{PORTS[region]}"
        self.open = urllib.request.build_opener(urllib.request.ProxyHandler({})).open
        self.start()

    def start(self):
        if self.proc is None or self.proc.poll() is not None:
            self.proc = subprocess.Popen(
                [sys.executable, "-m", "uvicorn", "app.node:app", "--port", str(PORTS[self.region]), "--log-level", "warning"],
                env={**os.environ, "REGION": self.region, "CHAKRAVYUH_DATA": DATA})

    def stop(self):
        if self.proc:
            self.proc.terminate()
            self.proc.wait(timeout=10)

    def ready(self):
        try:
            return self.proc.poll() is None and bool(self.open(self.url + "/health", timeout=1).read())
        except OSError:
            return False

    def call(self, method, *args):
        req = urllib.request.Request(f"{self.url}/rpc/{method}", json.dumps(args).encode(), {"Content-Type": "application/json"})
        with self.open(req, timeout=30) as res:
            return json.load(res)


class Local:
    def __init__(self, region, model):
        self.node, self.up = RegionNode(region, DATA, model), True

    def start(self):
        self.up = True

    def stop(self):
        self.up = False

    def ready(self):
        return self.up

    def call(self, method, *args):
        if not self.up:
            raise OSError("node offline")
        return getattr(self.node, method)(*args)


class Cluster:
    def __init__(self):
        if SINGLE:
            model = train_model()
            self.nodes = {r: Local(r, model) for r in REGIONS}
        else:
            self.nodes = {r: Remote(r) for r in REGIONS}
            deadline = time.time() + 120
            while not all(n.ready() for n in self.nodes.values()):
                if time.time() > deadline:
                    self.close()
                    raise RuntimeError("Region servers did not start. Are ports 8101-8107 free?")
                time.sleep(.5)
        self.pool = ThreadPoolExecutor(8)
        self.model = model if SINGLE else train_model()  # also used to check uploaded files
        self.lock = threading.RLock()
        self.world = World(int(time.time()))
        self.queue, self.outbox = [], {r: [] for r in REGIONS}
        self.blocked = 0
        self.source, self.source_seen = None, 0  # a connected bank server
        self.held = {a for ids in self.gather("held").values() for a in ids}
        if all(self.gather("empty").values()):
            self.seed_history()

    def gather(self, method, *args, only=None):
        """Ask the region servers in parallel. Offline ones are left out."""
        def ask(r):
            try:
                return r, self.nodes[r].call(method, *args)
            except OSError:
                return r, None
        return {r: v for r, v in self.pool.map(ask, [only] if only else list(REGIONS)) if v is not None}

    def message(self, ts, src, dst, amount):
        ends = [a for a in (src, dst) if a != "ATM"]
        return {"uid": uuid.uuid4().hex[:12], "ts": ts, "src": src, "dst": dst, "amount": amount,
                "profiles": {a: self.world.profiles[a] for a in ends},
                "mules": [a for a in ends if a in self.world.mules]}

    def route(self, msg):
        for r in {region_of(msg["src"]), region_of(msg["dst"])} - {None}:
            self.outbox[r].append(msg)

    def flush(self):
        """Deliver waiting payments. Returns how many alerts were raised."""
        with self.lock:
            def send(r):
                batch = self.outbox[r][:1500]
                if not batch:
                    return 0
                try:
                    raised = self.nodes[r].call("ingest", batch)
                except OSError as err:
                    print(f"{r} server unreachable, {len(self.outbox[r])} payments waiting: {err}")
                    return 0  # keep them; try again next second
                del self.outbox[r][:len(batch)]
                return raised
            return sum(self.pool.map(send, REGIONS))

    def seed_history(self):
        now, rng = time.time(), self.world.rng
        for back in range(6, -1, -1):
            start = datetime.fromtimestamp(now, IST).replace(hour=0, minute=0, second=0).timestamp() - back * DAY
            span = DAY - 100 if back else max(now - start - 100, 1)
            events = []
            for _ in range(int(rng.randint(500, 900) * min(span / DAY, 1))):
                t = start + rng.random() * span
                roll = rng.random()
                steps = self.world.fraud() if roll < .012 else self.world.shop_rush() if roll < .015 else self.world.normal_tx()
                events += [(t + d, a, b, m) for d, a, b, m in steps]
            for e in sorted(events):
                if e[0] <= now:
                    self.route(self.message(*e))
        deadline = time.time() + 90
        while any(self.outbox.values()):
            if time.time() > deadline:
                raise RuntimeError("Could not load history into the region servers")
            self.flush()

    def tick(self):
        with self.lock:
            now, rng = time.time(), self.world.rng
            steps = []
            live_bank = now - self.source_seen < 60  # pause the simulator while a bank is sending
            for _ in range(0 if live_bank else rng.choice([1, 1, 2, 3])):
                steps += self.world.normal_tx()
            if not live_bank and rng.random() < .025:
                steps += self.world.fraud()
            self.queue += [(now + d, a, b, m) for d, a, b, m in steps]
            due = sorted(e for e in self.queue if e[0] <= now)
            self.queue = [e for e in self.queue if e[0] > now]
            for e in due:
                if e[1] in self.held:
                    self.blocked += 1
                else:
                    self.route(self.message(*e))
            self.flush()

    def inject_fraud(self, region=None):
        with self.lock:
            now, steps = time.time(), self.world.fraud()
            for _ in range(200):  # the receiving account should be in the chosen region, so its alerts show there
                if not region or region_of(steps[0][2]) == region:
                    break
                steps = self.world.fraud()
            if region:  # start the attack from a victim in the chosen region
                locals_ = [a for a in self.world.normal if region_of(a) == region]
                old, new = steps[0][1], random.choice(locals_)
                steps = [(d, new if a == old else a, b, m) for d, a, b, m in steps]
            self.queue += [(now + d, a, b, m) for d, a, b, m in steps]

    def payment(self, src, dst, amount, new_account, source=""):
        with self.lock:
            if source:
                self.source, self.source_seen = source, time.time()
            if src in self.held:
                self.blocked += 1
                return {"status": "blocked", "alerts_raised": 0}
            for acc in (src, dst):
                if acc != "ATM" and acc not in self.world.profiles:
                    self.world.profiles[acc] = {"age": 5 if new_account and acc == dst else 700, "idle": 1}
            msg = self.message(time.time(), src, dst, amount)
            msg["known"] = not source  # no answer key for data from outside
            self.route(msg)
            waiting = any(self.outbox[r] and not self.nodes[r].ready() for r in {region_of(src), region_of(dst)} - {None})
            return {"status": "queued" if waiting else "accepted", "alerts_raised": self.flush()}

    def set_hold(self, acc, on):
        home = self.nodes[region_of(acc)]
        home.call("hold", acc, on)
        (self.held.add if on else self.held.discard)(acc)

    def close(self):
        for n in self.nodes.values():
            n.stop()
