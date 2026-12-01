import itertools
import pytest
from fastapi.testclient import TestClient
from app.main import app
from app import demo_assets as D
from app.engines import logo_engine as L, audio_engine as A

API = "/api/v1"


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def test_logo_robust_and_discriminating():
    base = L.features(D.logo_png(3))
    assert L.similarity(base, L.features(D.logo_png(3))) > 0.99
    for kw in ({"scale": .8}, {"color": (200, 40, 50)}, {"noise": 40}):
        assert L.similarity(base, L.features(D.logo_png(3, **kw))) >= 0.75
    fs = [L.features(D.logo_png(k)) for k in range(12)]
    assert max(L.similarity(fs[a], fs[b]) for a, b in itertools.combinations(range(12), 2)) < 0.55


def test_audio_robust_and_discriminating():
    J = [D.N(j) for j in D.JINGLES]
    base = A.fingerprint(D.melody_wav(J[0]))
    assert A.similarity(base, A.fingerprint(D.melody_wav(J[0])))["sim"] > 0.95
    for kw in ({"transpose": 3}, {"timbre": 1}, {"noise": .15}):
        assert A.similarity(base, A.fingerprint(D.melody_wav(J[0], **kw)))["sim"] >= 0.8
    fps = [A.fingerprint(D.melody_wav(j)) for j in J]
    assert max(A.similarity(fps[a], fps[b])["sim"] for a, b in itertools.combinations(range(6), 2)) < 0.4


def test_audio_rejects_bad_input():
    import pytest
    for data, code in ((b"junk", "audio_format"), (b"", "audio_too_large")):
        with pytest.raises(ValueError):
            A.decode(data)


def test_full_analysis_with_logo_and_sound(client):
    logo = client.get(API + "/demo/logo.png?kind=3&variant=small").content
    snd = client.get(API + "/demo/sound.wav?i=0&variant=transpose").content
    r = client.post(API + "/analyses/full", data={"name": "تلال", "niceClass": "35"},
                    files={"logo": ("a.png", logo, "image/png"), "audio": ("a.wav", snd, "audio/wav")})
    assert r.status_code == 200
    j = r.json()
    assert j["parts"]["logo"] is not None and j["parts"]["audio"] is not None
    assert j["audioMatches"] and j["audioMatches"][0]["sim"] >= 80
    assert j["score"] >= j["parts"]["name"]
    assert client.get(API + "/analyses/" + j["id"]).json()["parts"]["audio"] == j["parts"]["audio"]


def test_name_only_keeps_none_parts(client):
    j = client.post(API + "/analyses", json={"name": "تلال", "niceClass": 35}).json()
    assert j["parts"]["logo"] is None and j["parts"]["audio"] is None


def test_bad_logo_gives_clear_error(client):
    r = client.post(API + "/analyses/full", data={"name": "x"}, files={"logo": ("a.png", b"bad", "image/png")})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "logo_invalid"


def test_registry_logo_and_sound_crud(client):
    mid = client.post(API + "/registry", json={"name": "اختبار", "cls": 35}).json()["id"]
    png = client.get(API + "/demo/logo.png?kind=7").content
    assert client.post(API + f"/registry/{mid}/logo", files={"file": ("l.png", png, "image/png")}).status_code == 200
    assert client.get(API + f"/registry/{mid}/logo").headers["content-type"] == "image/png"
    wav = client.get(API + "/demo/sound.wav?i=2").content
    sid = client.post(API + "/sounds", data={"title": "نغمتي", "cls": "41"}, files={"file": ("s.wav", wav, "audio/wav")}).json()["id"]
    assert any(s["id"] == sid for s in client.get(API + "/sounds").json())
    assert client.get(API + f"/sounds/{sid}/audio").status_code == 200
    assert client.delete(API + f"/sounds/{sid}").status_code == 204
    assert client.get(API + f"/sounds/{sid}/audio").status_code == 404
