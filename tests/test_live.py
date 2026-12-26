from app.live import Detector


def test_patterns_fire():
    det = Detector({a: {"age": 5, "idle": 1} for a in ["M", "A", "B", "C"]})
    assert det.check(0, "VICTIM", "M", 60000)[0][1] == ["NEW_DORMANT"]
    det.check(10, "M", "A", 20000)
    det.check(20, "M", "B", 20000)
    hits = dict((acc, s) for acc, s, _, _ in det.check(30, "M", "C", 19000))
    assert "RAPID" in hits["M"] and "SPLIT" in hits["M"]


def test_many_senders_and_quiet_normal_payment():
    det = Detector({"M": {"age": 700, "idle": 1}})
    assert det.check(0, "S0", "M", 500) == []
    for i in range(1, 5):
        hits = det.check(i, f"S{i}", "M", 500)
    assert hits[0][1] == ["MANY_SENDERS"]
