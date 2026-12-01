import pytest
from fastapi.testclient import TestClient
from app.main import app

API = "/api/v1"


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def test_watch_flow(client):
    w = client.post(API + "/watches", json={"name": "رِواء", "niceClass": 35}).json()
    assert w["new_alerts"] == 0
    csv = "name,cls,owner,published_at\nرواء,35,شركة س,2026-11-20\nكتاب الورق,41,ص,2026-11-21\nbad,999,,\n".encode("utf-8")
    r = client.post(API + "/feed/import", files={"file": ("f.csv", csv, "text/csv")}).json()
    assert r["imported"] == 2 and r["skipped"] == 1 and r["new_alerts"] >= 1
    al = client.get(API + "/alerts").json()
    top = al[0]
    assert top["watch"]["name"] == "رِواء" and top["level"] in ("high", "medium") and top["deadline"] == "2027-01-19"
    assert client.get(API + "/alerts/count").json()["unread"] == len(al)
    # إعادة الفحص لا تكرّر التنبيه
    assert client.post(API + "/watches/scan").json()["new_alerts"] == 0
    assert client.post(API + f"/alerts/{top['id']}/read").status_code == 204
    assert client.get(API + "/alerts/count").json()["unread"] == len(al) - 1
    client.post(API + "/alerts/read-all")
    assert client.get(API + "/alerts/count").json()["unread"] == 0


def test_new_watch_scans_existing_feed(client):
    client.post(API + "/feed/simulate?n=6")
    w = client.post(API + "/watches", json={"name": "Zentra", "niceClass": 9, "threshold": 40}).json()
    assert isinstance(w["new_alerts"], int)
    assert any(x["id"] == w["id"] for x in client.get(API + "/watches").json())
    assert client.delete(API + f"/watches/{w['id']}").status_code == 204
    assert not any(a["watch"]["id"] == w["id"] for a in client.get(API + "/alerts").json())


def test_feed_import_validation(client):
    assert client.post(API + "/feed/import", files={"file": ("f.csv", b"a,b\n1,2\n", "text/csv")}).status_code == 422
    assert client.post(API + "/watches", json={"name": "x", "niceClass": 999}).status_code == 422
