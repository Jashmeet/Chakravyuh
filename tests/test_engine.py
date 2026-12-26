from app.data import SCENARIOS
from app.engine import outcome, race_curve


def test_no_freeze_loses_cash():
    for sc in SCENARIOS.values():
        assert outcome(sc["events"], {})["lost"] > 0


def test_instant_freeze_saves_all():
    for sc in SCENARIOS.values():
        assert outcome(sc["events"], {"M1": 0.5})["saved"] == sc["amount"]


def test_faster_is_never_worse():
    for sc in SCENARIOS.values():
        saved = [p["saved"] for p in race_curve(sc["events"])]
        assert saved == sorted(saved, reverse=True)
