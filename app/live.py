"""Fraud patterns, the detector and the traffic simulator. All data is simulated."""
import random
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
        self.normal = [self.account("U", 200, 3000, 0, 20) for _ in range(2200)]
        self.shops = [self.account("SHOP", 400, 3000, 0, 1) for _ in range(30)]
        self.outside = ([self.account("IN", 200, 3000, 0, 20) for _ in range(160)]
                        + [self.account("GL", 200, 3000, 0, 20) for _ in range(60)])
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
        if r.random() < .45:  # the other side is somewhere else in India or abroad
            other = r.choice(self.outside)
            a, b = (a, other) if r.random() < .6 else (other, b)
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
                out = r.choice(self.outside) if i == 2 else "ATM"
                steps += [(14 + i * 4, first, nxt, part), (35 + i * 6, nxt, out, part)]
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


def train_model():
    X, y = _training_set(1)
    return RandomForestClassifier(n_estimators=40, min_samples_leaf=3, random_state=3).fit(X, y)
