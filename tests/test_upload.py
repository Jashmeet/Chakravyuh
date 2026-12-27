from app.live import train_model
from app.upload import analyse


def test_sheet_is_checked():
    model = train_model()
    with open("static/sample_payments.xlsx", "rb") as f:
        out = analyse(f.read(), "sample.xlsx", model)
    assert out["total"] == 100
    flagged = {(r["from"], r["to"]) for r in out["rows"] if r["suspicious"]}
    assert ("CUST201", "MULE01") in flagged and ("SLEEP07", "GL7781") in flagged
