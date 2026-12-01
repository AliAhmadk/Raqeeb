import io
from fastapi.testclient import TestClient
from app.main import app

C = TestClient(app)
A = "/api/v1"


def setup_module(_):
    C.__enter__()


def teardown_module(_):
    C.__exit__(None, None, None)


def test_health_and_seed():
    r = C.get(A + "/health").json()
    assert r["ok"] and r["marks"] >= 60


def test_conflict_name():  # Rawaa (35) موجودة في السجل التجريبي
    r = C.post(A + "/analyses", json={"name": "رِواء", "niceClass": 35}).json()
    assert r["score"] >= 75 and r["level"] == "high" and r["matches"][0]["relation"] == "same"
    assert r["precedents"]


def test_clear_name():
    r = C.post(A + "/analyses", json={"name": "تلال", "niceClass": 35}).json()
    assert r["level"] == "low" and r["score"] < 55


def test_class_factor_lowers_risk():
    same = C.post(A + "/analyses", json={"name": "Rawaa", "niceClass": 35}).json()["score"]
    diff = C.post(A + "/analyses", json={"name": "Rawaa", "niceClass": 9}).json()["score"]
    assert diff < same


def test_validation():
    assert C.post(A + "/analyses", json={"name": "", "niceClass": 35}).status_code == 422
    assert C.post(A + "/analyses", json={"name": "x", "niceClass": 999}).status_code == 422


def test_history_and_get():
    r = C.post(A + "/analyses", json={"name": "Zentra", "niceClass": 9}).json()
    assert C.get(f"{A}/analyses/{r['id']}").json()["name"] == "Zentra"
    assert any(x["id"] == r["id"] for x in C.get(A + "/analyses").json())
    assert C.get(A + "/analyses/nope").status_code == 404


def test_registry_import_csv():
    csv = "name,cls,owner,status,filing_date\nاختبار,35,Test Co,مسجلة,2025-01-01\nBad,999,x,y,z\n,35,,,\n".encode("utf-8-sig")
    before = C.get(A + "/registry").json()["total"]
    r = C.post(A + "/registry/import", files={"file": ("m.csv", io.BytesIO(csv), "text/csv")}).json()
    assert r["imported"] == 1 and r["skipped"] == 2
    assert C.get(A + "/registry").json()["total"] == before + 1
    assert C.get(A + "/registry", params={"q": "اختبار"}).json()["total"] >= 1


def test_registry_import_bad_columns():
    r = C.post(A + "/registry/import", files={"file": ("m.csv", io.BytesIO(b"a,b\n1,2\n"), "text/csv")})
    assert r.status_code == 422


def test_dashboard():
    d = C.get(A + "/dashboard").json()
    assert d["analyses"] >= 1 and d["marks"] >= 60
