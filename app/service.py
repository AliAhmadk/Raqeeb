"""تقرير الفحص: محايد لغوياً (رموز + أرقام)؛ الواجهة تترجم. الأرقام من المحرك فقط."""
import json, uuid, datetime
from . import db
from .data_static import PRECEDENTS
from .engines.name_engine import NICE, NICE_EN, engine_rows, js_round, class_relation
from .engines.combine import overall
from .engines import logo_engine, audio_engine
from .engines.name_engine import class_relation

REL_CODE = {"نفس الفئة": "same", "فئتان متقاربتان": "related", "فئتان مختلفتان": "different", "الفئة غير محددة": "unset"}


def classes():
    return [{"id": k, "ar": v, "en": NICE_EN[k]} for k, v in NICE.items()]


def _prec(dominant: str, rel: str, k=3):
    want = {"same": "same", "related": "related"}.get(rel, "different")

    def sc(p):
        return (2 if p["type"] == dominant else 0) + (1 if p["rel"] == want else 0) + (1 if want == "different" and p["rel"] == "products-differ" else 0)
    return sorted(PRECEDENTS, key=lambda p: -sc(p))[:k]


def analyze_name(name: str, cls, logo: bytes | None = None, audio: bytes | None = None):
    name = name.strip()
    marks = [{"id": m["id"], "name": m["name"], "cls": m["cls"], "owner": m["owner"], "status": m["status"]} for m in db.q("SELECT * FROM marks")]
    rows = engine_rows(name, cls, marks)
    top = rows[0] if rows else None
    lg = _logo_part(logo, cls) if logo else None
    au = _audio_part(audio, cls) if audio else None
    parts = {"name": top["risk"] if top else 0.0, "logo": lg["risk"] if lg else None, "audio": au["risk"] if au else None}
    ov = overall(parts)
    P = lambda x: js_round(x * 100)  # noqa: E731
    rel = REL_CODE[top["cls"]["label"]] if top else "unset"
    rep = {
        "id": uuid.uuid4().hex[:10], "createdAt": datetime.datetime.now().isoformat(timespec="seconds"),
        "name": name, "niceClass": cls, "demo": True,
        "score": ov["score"], "level": ov["level"], "driver": ov["driver"],
        "parts": {"name": P(parts["name"]), "logo": P(parts["logo"]) if lg else None, "audio": P(parts["audio"]) if au else None},
        "logoMatches": lg["matches"] if lg else [], "audioMatches": au["matches"] if au else [],
        "metrics": {k: P(top["sim"]["scores"][k]) for k in ("phonetic", "orthographic", "semantic")} if top else {},
        "dominant": top["sim"]["dominant"] if top else None, "relation": rel,
        "factor": top["cls"]["factor"] if top else 1.0,
        "matches": [{"id": r["mark"]["id"], "name": r["mark"]["name"], "cls": r["mark"]["cls"], "owner": r["mark"]["owner"],
                     "status": r["mark"]["status"], "score": P(r["risk"]), "dominant": r["sim"]["dominant"],
                     "relation": REL_CODE[r["cls"]["label"]]} for r in rows if r["risk"] >= 0.2][:5],
        "precedents": [{"name": p["name"], "year": p["year"], "conf": p["conf"], "crit": p["crit"]}
                       for p in (_prec(top["sim"]["dominant"], rel) if top and top["risk"] >= 0.35 else [])],
    }
    db.run("INSERT INTO analyses(id,created_at,name,cls,score,level,body) VALUES(?,?,?,?,?,?,?)",
           (rep["id"], rep["createdAt"], name, cls, rep["score"], rep["level"], json.dumps(rep, ensure_ascii=False)))
    return rep


def _fac(cls, mcls):
    return class_relation(cls, mcls)["factor"] if cls and mcls else 1.0


def _logo_part(data: bytes, cls):
    """يرفع ValueError برمز واضح (logo_invalid/logo_too_large/logo_small) عند ملف غير صالح."""
    q = logo_engine.features(data)
    items = []
    for m in db.q("SELECT id,name,cls,owner,status,logo_feat FROM marks WHERE logo_feat<>''"):
        try:
            items.append({"id": m["id"], "name": m["name"], "cls": m["cls"], "owner": m["owner"], "status": m["status"], "feat": json.loads(m["logo_feat"])})
        except Exception:
            continue
    hits = logo_engine.rank(q, items, k=20, floor=0.25)
    for h in hits:
        h["risk"] = round(h["sim"] * _fac(cls, h["cls"]), 4)
    hits.sort(key=lambda x: -x["risk"])
    hits = hits[:5]
    risk = hits[0]["risk"] if hits else 0.0
    return {"risk": risk, "matches": [{"id": h["id"], "name": h["name"], "cls": h["cls"], "owner": h["owner"], "status": h["status"],
                                        "score": js_round(h["risk"] * 100), "sim": js_round(h["sim"] * 100),
                                        "relation": REL_CODE[class_relation(cls, h["cls"])["label"]] if cls else "unset"} for h in hits]}


def _audio_part(data: bytes, cls):
    q = audio_engine.fingerprint(data)
    items = []
    for m in db.q("SELECT id,title,owner,cls,status,fingerprint FROM sound_marks WHERE fingerprint<>''"):
        try:
            items.append({"id": m["id"], "name": m["title"], "cls": m["cls"], "owner": m["owner"], "status": m["status"], "feat": json.loads(m["fingerprint"])})
        except Exception:
            continue
    hits = audio_engine.rank(q, items, k=20, floor=0.25)
    for h in hits:
        h["risk"] = round(h["sim"] * _fac(cls, h["cls"]), 4)
    hits.sort(key=lambda x: -x["risk"])
    hits = hits[:5]
    risk = hits[0]["risk"] if hits else 0.0
    return {"risk": risk, "matches": [{"id": h["id"], "name": h["name"], "cls": h["cls"], "owner": h["owner"], "status": h["status"],
                                        "score": js_round(h["risk"] * 100), "sim": js_round(h["sim"] * 100),
                                        "kind": "recording" if h["hash"] >= 0.5 else "melody",
                                        "relation": REL_CODE[class_relation(cls, h["cls"])["label"]] if cls else "unset"} for h in hits]}
