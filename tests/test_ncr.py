from starlette.applications import Starlette
from starlette.responses import PlainTextResponse
from starlette.routing import Route
from starlette.testclient import TestClient

from app.regions import CONS, DISTRICTS, members, region_of, state_of
from app.security import refuse


def test_geography():
    assert len(DISTRICTS) == 37 and len(CONS) == 182
    assert len(members("d-meerut")) == 7 and len(members("delhi")) == 70
    assert state_of(region_of("U1001")) in ("up", "delhi", "haryana", "rajasthan")


def test_outsiders_are_blocked(monkeypatch):
    monkeypatch.delenv("CHAKRAVYUH_PUBLIC", raising=False)
    monkeypatch.delenv("RENDER", raising=False)
    monkeypatch.delenv("CHAKRAVYUH_KEY", raising=False)

    async def page(request):
        return refuse(request) or PlainTextResponse("ok")

    app = Starlette(routes=[Route("/{p:path}", page, methods=["GET", "POST"])])
    mine = TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 1))
    other = TestClient(app, base_url="http://192.168.1.5", client=("192.168.1.9", 1))
    assert mine.get("/").status_code == 200
    assert other.get("/").status_code == 403
    assert mine.post("/api/nodes/up/stop", headers={"origin": "http://evil.example"}).status_code == 403
    assert mine.get("/", headers={"host": "evil.example"}).status_code == 403
    assert other.post("/api/transactions").status_code == 403
    monkeypatch.setenv("CHAKRAVYUH_KEY", "k")
    assert other.post("/api/transactions", headers={"x-api-key": "k"}).status_code == 200
    monkeypatch.setenv("CHAKRAVYUH_PUBLIC", "1")
    assert other.get("/").status_code == 200


def test_restart_keeps_account_age(tmp_path):
    from app.live import train_model
    from app.node import RegionNode

    def payment(uid, age):
        acc = "U1001"
        return {"uid": uid, "ts": 1000.0, "src": "IN1", "dst": acc, "amount": 90000,
                "profiles": {acc: {"age": age, "idle": 1}}, "mules": []}

    state, model = state_of(region_of("U1001")), train_model()
    assert RegionNode(state, tmp_path, model).ingest([payment("a", 5)]) == 1
    restarted = RegionNode(state, tmp_path, model)
    assert restarted.ingest([payment("b", 700)]) == 1  # still treated as a 5-day-old account
    assert restarted.hold("NOBODY", True) is False
    assert restarted.verdict(999, "fraud") is False
