"""SQLite: كل الجداول تُنشأ من الآن (المراحل اللاحقة تستخدمها)."""
import csv, json, sqlite3, threading
from .config import DB_PATH, SEED_CSV, LOGO_DIR, SOUND_DIR

_lock = threading.Lock()
SCHEMA = """
CREATE TABLE IF NOT EXISTS marks(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, cls INTEGER NOT NULL,
  owner TEXT DEFAULT '', status TEXT DEFAULT '', filing_date TEXT DEFAULT '', logo_file TEXT DEFAULT '', demo INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS sound_marks(id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT, owner TEXT, audio_file TEXT, fingerprint TEXT);
CREATE TABLE IF NOT EXISTS analyses(id TEXT PRIMARY KEY, created_at TEXT, name TEXT, cls INTEGER, score INTEGER, level TEXT, body TEXT);
CREATE TABLE IF NOT EXISTS watches(id TEXT PRIMARY KEY, name TEXT, cls INTEGER, created_at TEXT, body TEXT);
CREATE TABLE IF NOT EXISTS alerts(id TEXT PRIMARY KEY, watch_id TEXT, created_at TEXT, read INTEGER DEFAULT 0, body TEXT);
CREATE TABLE IF NOT EXISTS feed_items(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, cls INTEGER, published_at TEXT);
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
"""


def conn():
    c = sqlite3.connect(DB_PATH, check_same_thread=False)
    c.row_factory = sqlite3.Row
    return c


def init():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with _lock, conn() as c:
        c.executescript(SCHEMA)
        if c.execute("SELECT COUNT(*) FROM marks").fetchone()[0] == 0 and SEED_CSV.exists():
            with open(SEED_CSV, encoding="utf-8-sig", newline="") as f:
                for r in csv.DictReader(f):
                    c.execute("INSERT INTO marks(name,cls,owner,status,filing_date,demo) VALUES(?,?,?,?,?,1)",
                              (r["name"], int(r["cls"]), r["owner"], r["status"], r["filing_date"]))
        _migrate(c)
        from . import watch as _w
        _w.migrate(c)
    _seed_assets()


def _cols(c, t):
    return {r[1] for r in c.execute(f"PRAGMA table_info({t})")}


def _migrate(c):
    if "logo_feat" not in _cols(c, "marks"):
        c.execute("ALTER TABLE marks ADD COLUMN logo_feat TEXT DEFAULT ''")
    sc = _cols(c, "sound_marks")
    for col, ddl in (("cls", "INTEGER DEFAULT 0"), ("demo", "INTEGER DEFAULT 0"), ("status", "TEXT DEFAULT ''")):
        if col not in sc:
            c.execute(f"ALTER TABLE sound_marks ADD COLUMN {col} {ddl}")


def _seed_assets():
    """شعارات وأصوات تجريبية مولَّدة (للعرض فقط). تُضاف مرة واحدة لآخر 36 علامة (الأظهر في الصفحة الأولى) تجريبية ولستة أصوات."""
    from . import demo_assets as D
    from .engines import logo_engine as L, audio_engine as A
    LOGO_DIR.mkdir(parents=True, exist_ok=True); SOUND_DIR.mkdir(parents=True, exist_ok=True)
    with _lock, conn() as c:
        rows = c.execute("SELECT id FROM (SELECT id, logo_feat FROM marks WHERE demo=1 ORDER BY id DESC LIMIT 36) WHERE logo_feat IS NULL OR logo_feat=''").fetchall()
        for (i,) in rows:
            png = D.logo_png(i % 12, color=D.PAL[(i // 12 + i) % len(D.PAL)])
            (LOGO_DIR / f"{i}.png").write_bytes(L.thumbnail(png))
            c.execute("UPDATE marks SET logo_feat=?, logo_file=? WHERE id=?", (json.dumps(L.features(png)), f"{i}.png", i))
        if c.execute("SELECT COUNT(*) FROM sound_marks").fetchone()[0] == 0:
            owners = ["شركة الأفق التجريبية", "مؤسسة الواحة (تجريبي)", "مجموعة الريادة (تجريبي)", "شركة المنارة (تجريبي)", "مؤسسة الندى (تجريبي)", "شركة الحصن (تجريبي)"]
            for k, (t, j) in enumerate(zip(D.DEMO_SOUND_TITLES, D.JINGLES)):
                wav = D.melody_wav(D.N(j))
                cur = c.execute("INSERT INTO sound_marks(title,owner,audio_file,fingerprint,cls,demo,status) VALUES(?,?,?,?,?,1,?)",
                                (t, owners[k], "", json.dumps(A.fingerprint(wav)), 35 if k % 2 == 0 else 41, "مسجلة"))
                (SOUND_DIR / f"{cur.lastrowid}.wav").write_bytes(wav)
                c.execute("UPDATE sound_marks SET audio_file=? WHERE id=?", (f"{cur.lastrowid}.wav", cur.lastrowid))


def q(sql, args=()):
    with _lock, conn() as c:
        return [dict(r) for r in c.execute(sql, args).fetchall()]


def run(sql, args=()):
    with _lock, conn() as c:
        cur = c.execute(sql, args)
        return cur.lastrowid


def many(sql, rows):
    with _lock, conn() as c:
        c.executemany(sql, rows)
