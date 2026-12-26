"""Synthetic bank data. No real accounts, people or banks are used."""
import random

FIRST = ["Aarav", "Diya", "Kabir", "Meera", "Rohan", "Sana", "Vikram", "Isha", "Arjun", "Neha",
         "Imran", "Pooja", "Harpreet", "Lakshmi", "Manoj", "Farah", "Nitin", "Ritu"]
BANKS = ["Bank A", "Bank B", "Bank C", "Bank D", "Co-op Bank E"]
DAY = 1440  # minutes


def _history(rng, kind):
    """30 days of past transactions for one account: (minute, direction, amount, party, channel)."""
    rows, party = [], lambda: rng.randrange(10_000)
    if kind == "mule":
        careful = rng.random() < 0.2  # some mules hide well, so the model is not perfect
        for _ in range(rng.randint(3, 14)):
            t = rng.uniform(20 * DAY, 30 * DAY)
            amt = rng.uniform(4_000, 60_000)
            hold = rng.uniform(90, 900) if careful else rng.uniform(1, 9)
            rows.append((t, "in", amt, party(), "upi"))
            rows.append((t + hold, "out", amt * rng.uniform(.85, .99), party(),
                         "atm" if rng.random() < .35 else "upi"))
    elif kind == "merchant":  # hard negative: many strangers pay, money settles quickly
        regulars = [party() for _ in range(60)]
        for _ in range(rng.randint(40, 120)):
            t = rng.uniform(0, 30 * DAY)
            amt = rng.uniform(40, 3_000)
            rows.append((t, "in", amt, rng.choice(regulars) if rng.random() < .5 else party(), "upi"))
            if rng.random() < .25:
                rows.append((t + rng.uniform(5, 600), "out", amt * .9, 1, "upi"))
    else:
        friends = [party() for _ in range(8)]
        for _ in range(rng.randint(8, 40)):
            t = rng.uniform(0, 30 * DAY)
            if rng.random() < .35:
                rows.append((t, "in", rng.uniform(500, 45_000), rng.choice(friends), "upi"))
            else:
                rows.append((t, "out", rng.uniform(50, 6_000), rng.choice(friends + [party()]),
                             "atm" if rng.random() < .1 else "upi"))
    return sorted(rows)


def make_account(rng, acc_id, kind):
    if kind == "mule":
        age = rng.randint(5, 200) if rng.random() < .75 else rng.randint(400, 2000)
    else:
        age = rng.randint(30, 3000)
    return {"id": acc_id, "name": f"{rng.choice(FIRST)} {chr(rng.randrange(65, 91))}.",
            "bank": rng.choice(BANKS), "age_days": age, "kind": kind,
            "history": _history(rng, kind)}


def make_population(seed, n=1200):
    rng = random.Random(seed)
    kinds = rng.choices(["normal", "merchant", "mule"], weights=[80, 12, 8], k=n)
    return [make_account(rng, f"P{i}", k) for i, k in enumerate(kinds)]


# Scripted fraud cases: (minute, from, to, rupees). "CASH" means ATM withdrawal.
SCENARIOS = {
    "kyc": {"title": "Fake KYC call", "story": "An elderly woman got a fake 'KYC update' call.",
            "victim": "Kamla Devi", "amount": 50000, "events": [
                (0, "V", "M1", 50000),
                (2.5, "M1", "M2", 20000), (3, "M1", "M3", 18000), (3.5, "M1", "M4", 12000),
                (7, "M2", "M5", 19000), (8, "M3", "M6", 17000),
                (10, "M4", "CASH", 10000), (13, "M5", "M7", 18500),
                (16, "M6", "CASH", 16500), (22, "M7", "CASH", 18000)]},
    "arrest": {"title": "Digital arrest", "story": "A fake 'police officer' threatened him on a video call.",
               "victim": "R. Sharma", "amount": 240000, "events": [
                   (0, "V", "M1", 240000),
                   (3, "M1", "M2", 120000), (4, "M1", "M3", 115000),
                   (7, "M2", "M4", 60000), (7.5, "M2", "M5", 58000),
                   (9, "M3", "M6", 55000), (9.5, "M3", "M7", 57000),
                   (14, "M4", "M8", 59000), (15, "M5", "M8", 56000),
                   (17, "M6", "CASH", 40000), (19, "M7", "M9", 55000),
                   (24, "M8", "M10", 112000), (27, "M9", "CASH", 50000),
                   (31, "M10", "CASH", 100000)]},
    "task": {"title": "Task / job scam", "story": "Asked to deposit money for a 'work from home' job.",
             "victim": "Aman K.", "amount": 85000, "events": [
                 (0, "V", "M1", 85000),
                 (1.5, "M1", "M2", 45000), (2, "M1", "M3", 39000),
                 (5, "M2", "M4", 44000), (6, "M3", "M4", 38000),
                 (9, "M4", "M5", 40000), (9.5, "M4", "M6", 40000),
                 (14, "M5", "CASH", 25000), (18, "M6", "CASH", 40000)]},
}


def case_accounts(case_id):
    """Accounts that appear in a scripted case, plus their past history."""
    sc = SCENARIOS[case_id]
    rng = random.Random(f"case-{case_id}")
    ids = sorted({x for _, a, b, _ in sc["events"] for x in (a, b) if x not in ("V", "CASH")},
                 key=lambda s: int(s[1:]))
    return {i: make_account(rng, i, "mule") for i in ids}
