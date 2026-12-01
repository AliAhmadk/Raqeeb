"""الراصد والتنبيهات: يقارن «المنشورات الجديدة» (خلاصة الجريدة/الإيداعات) بالعلامات المراقَبة وينشئ تنبيهاً عند التشابه.
مصدر الخلاصة: استيراد CSV (من الجريدة الرسمية أو أي مصدر مرخّص) + محاكاة تجريبية. لا اتصال مباشر بأي جهة رسمية."""
import csv, datetime, io, json, random, uuid
from . import db
from .engines.name_engine import class_relation, level_of, js_round, name_similarity

OPPOSITION_DAYS = 60       # مدة الاعتراض بعد النشر — تُراجَع مع المختص القانوني
REL = {"نفس الفئة": "same", "فئتان متقاربتان": "related", "فئتان مختلفتان": "different", "الفئة غير محددة": "unset"}
DEFAULT_THRESHOLD = 55     # يطابق عتبة «متوسط» في محرك الاسم


def migrate(c):
    ac = {r[1] for r in c.execute("PRAGMA table_info(alerts)")}
    if "feed_id" not in ac:
        c.execute("ALTER TABLE alerts ADD COLUMN feed_id INTEGER")
    fc = {r[1] for r in c.execute("PRAGMA table_info(feed_items)")}
    for col, ddl in (("owner", "TEXT DEFAULT ''"), ("source", "TEXT DEFAULT ''")):
        if col not in fc:
            c.execute(f"ALTER TABLE feed_items ADD COLUMN {col} {ddl}")
    c.execute("CREATE UNIQUE INDEX IF NOT EXISTS ux_alert ON alerts(watch_id, feed_id)")


def _deadline(pub: str) -> str:
    try:
        return (datetime.date.fromisoformat(pub[:10]) + datetime.timedelta(days=OPPOSITION_DAYS)).isoformat()
    except Exception:
        return ""


def add_watch(name: str, cls, threshold: int = DEFAULT_THRESHOLD) -> dict:
    wid = uuid.uuid4().hex[:10]
    now = datetime.datetime.now().isoformat(timespec="seconds")
    body = {"id": wid, "name": name.strip(), "cls": cls, "threshold": int(threshold), "createdAt": now}
    db.run("INSERT INTO watches(id,name,cls,created_at,body) VALUES(?,?,?,?,?)", (wid, body["name"], cls, now, json.dumps(body, ensure_ascii=False)))
    return {**body, "new_alerts": scan(wid)}


def list_watches() -> list[dict]:
    out = []
    for w in db.q("SELECT * FROM watches ORDER BY created_at DESC, rowid DESC"):
        b = json.loads(w["body"])
        n = db.q("SELECT COUNT(*) n, COALESCE(SUM(1-read),0) u FROM alerts WHERE watch_id=?", (w["id"],))[0]
        out.append({**b, "alerts": n["n"], "unread": n["u"]})
    return out


def delete_watch(wid: str):
    db.run("DELETE FROM alerts WHERE watch_id=?", (wid,))
    db.run("DELETE FROM watches WHERE id=?", (wid,))


def scan(watch_id: str | None = None) -> int:
    """يقارن كل عناصر الخلاصة بكل علامة مراقَبة؛ التنبيه فريد لكل (مراقبة، عنصر)."""
    ws = db.q("SELECT * FROM watches" + (" WHERE id=?" if watch_id else ""), (watch_id,) if watch_id else ())
    items = db.q("SELECT * FROM feed_items")
    seen = {(r["watch_id"], r["feed_id"]) for r in db.q("SELECT watch_id, feed_id FROM alerts")}
    now = datetime.datetime.now().isoformat(timespec="seconds")
    rows = []
    for w in ws:
        b = json.loads(w["body"]); thr = b.get("threshold", DEFAULT_THRESHOLD) / 100
        for it in items:
            if (w["id"], it["id"]) in seen:
                continue
            s = name_similarity(w["name"], it["name"])
            c = class_relation(w["cls"], it["cls"]) if w["cls"] else {"factor": 1.0, "label": "الفئة غير محددة"}
            risk = s["score"] * c["factor"]
            if risk < thr:
                continue
            body = {"watch": {"id": w["id"], "name": w["name"], "cls": w["cls"]},
                    "item": {"id": it["id"], "name": it["name"], "cls": it["cls"], "owner": it.get("owner", ""), "published_at": it["published_at"], "source": it.get("source", "")},
                    "score": js_round(risk * 100), "level": level_of(risk), "dominant": s["dominant"], "relation": REL[c["label"]],
                    "deadline": _deadline(it["published_at"])}
            rows.append((uuid.uuid4().hex[:10], w["id"], now, json.dumps(body, ensure_ascii=False), it["id"]))
    if rows:
        db.many("INSERT OR IGNORE INTO alerts(id,watch_id,created_at,read,body,feed_id) VALUES(?,?,?,0,?,?)", [(a, b, c_, d, e) for a, b, c_, d, e in rows])
    return len(rows)


def import_feed(text: str, source="csv") -> dict:
    rd = csv.DictReader(io.StringIO(text))
    if not rd.fieldnames or not {"name", "cls"} <= {f.strip() for f in rd.fieldnames}:
        raise ValueError("columns required: name, cls")
    from .engines.name_engine import NICE
    ok, bad = [], 0
    today = datetime.date.today().isoformat()
    for r in rd:
        r = {(k or "").strip(): (v or "").strip() for k, v in r.items()}
        try:
            c = int(r["cls"])
            if not r["name"] or c not in NICE:
                raise ValueError
        except (ValueError, KeyError):
            bad += 1; continue
        ok.append((r["name"][:120], c, (r.get("published_at") or today)[:10], r.get("owner", "")[:120], source))
    db.many("INSERT INTO feed_items(name,cls,published_at,owner,source) VALUES(?,?,?,?,?)", ok)
    return {"imported": len(ok), "skipped": bad, "new_alerts": scan()}


_AR_SWAP = [("ت", "ط"), ("س", "ص"), ("ذ", "ز"), ("ه", "ة"), ("ك", "ق"), ("ث", "س"), ("ض", "ظ"), ("ء", "ا")]
_LAT = [("ph", "f"), ("c", "k"), ("y", "i"), ("ee", "i"), ("oo", "u"), ("z", "s")]
_FILL_AR = ["بيان", "سما", "كروم", "نخبة", "مدار", "ركن", "ضياء", "مسار", "فنار", "ظلال", "قمم", "لجين"]
_FILL_EN = ["Nexora", "Brightline", "Solvia", "Kandor", "Marlow", "Vireo", "Tandem", "Oasys", "Zephra", "Quanta"]


def _variant(name: str, rnd: random.Random) -> str:
    base = "".join(ch for ch in name if not ("\u064b" <= ch <= "\u065f"))      # بلا تشكيل
    ar = any("\u0600" <= ch <= "\u06ff" for ch in base)
    kinds = ["swap", "drop_last", "double", "affix", "nodiac"]
    for k in rnd.sample(kinds, len(kinds)):
        if k == "swap":
            for a, b in rnd.sample(_AR_SWAP if ar else _LAT, len(_AR_SWAP if ar else _LAT)):
                src = base if ar else base.lower()
                if a in src:
                    return src.replace(a, b, 1) if ar else src.replace(a, b, 1).capitalize()
                if ar and b in src:
                    return src.replace(b, a, 1)
        elif k == "drop_last" and len(base) > 4:
            return base[:-1]
        elif k == "double" and len(base) > 2:
            m = len(base) // 2
            return base[:m] + base[m] + base[m:]
        elif k == "affix":
            return ("ال" + base) if ar else base + "s"
        elif k == "nodiac" and base != name:
            return base
    return base + ("ة" if ar else "x")


def simulate(n: int = 12, seed: int | None = None) -> dict:
    """محاكاة: عناصر جديدة، بعضها صياغات قريبة من العلامات المراقَبة وبعضها عشوائي. للعرض فقط."""
    rnd = random.Random(seed)
    ws = db.q("SELECT name, cls FROM watches")
    today = datetime.date.today()
    rows = []
    for i in range(n):
        if ws and i % 3 != 2:
            w = rnd.choice(ws); nm = _variant(w["name"], rnd); cl = w["cls"] or rnd.choice([3, 9, 25, 30, 35, 41, 42])
            if rnd.random() < .3 and w["cls"]:
                cl = rnd.choice([c for c in (3, 9, 25, 29, 30, 35, 41, 42, 43) if c != w["cls"]])
        else:
            nm = rnd.choice(_FILL_AR + _FILL_EN); cl = rnd.choice([3, 9, 25, 29, 30, 35, 41, 42, 43])
        rows.append((nm, cl, (today - datetime.timedelta(days=rnd.randint(0, 20))).isoformat(), "مودع تجريبي", "simulated"))
    db.many("INSERT INTO feed_items(name,cls,published_at,owner,source) VALUES(?,?,?,?,?)", rows)
    return {"added": len(rows), "new_alerts": scan()}


def list_alerts(unread_only=False, limit=100) -> list[dict]:
    rows = db.q("SELECT id, read, created_at, body FROM alerts" + (" WHERE read=0" if unread_only else "") + " ORDER BY created_at DESC, rowid DESC LIMIT ?", (limit,))
    return [{"id": r["id"], "read": bool(r["read"]), "created_at": r["created_at"], **json.loads(r["body"])} for r in rows]
