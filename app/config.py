import os, pathlib
ROOT = pathlib.Path(__file__).resolve().parent.parent


def _parse(text):
    out = {}
    for line in text.lstrip("\ufeff").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.lower().startswith("export "):
            line = line[7:].strip()
        k, v = line.split("=", 1)
        v = v.strip()
        if v[:1] in "\"'" and v[-1:] == v[:1] and len(v) >= 2:
            v = v[1:-1]
        elif " #" in v:
            v = v.split(" #", 1)[0].strip()
        out[k.strip()] = v.strip()
    return out


def _load_env():
    """قارئ .env بسيط (بلا تبعيات): يتحمّل BOM وCRLF و export والاقتباس. القيم الفارغة في البيئة لا تمنع القراءة."""
    f = ROOT / ".env"
    if not f.exists():
        return
    try:
        vals = _parse(f.read_text(encoding="utf-8-sig"))
    except Exception:
        return
    for k, v in vals.items():
        if not os.environ.get(k):
            os.environ[k] = v


def env_diag():
    """تشخيص آمن (بلا كشف المفتاح) لسبب عدم تفعيل المساعد."""
    f, ex, txt = ROOT / ".env", ROOT / ".env.example", ROOT / ".env.txt"
    d = {"env_path": str(f), "env_file": f.exists(), "key_set": bool(os.environ.get("DIFY_API_KEY", "").strip()), "hint": "ok"}
    if d["key_set"]:
        return d
    if not f.exists():
        d["hint"] = "wrong_name" if txt.exists() else ("in_example" if ex.exists() and _parse(ex.read_text(encoding="utf-8-sig")).get("DIFY_API_KEY") else "no_env")
    else:
        try:
            keys = _parse(f.read_text(encoding="utf-8-sig"))
        except Exception:
            keys = {}
        d["hint"] = "key_empty" if "DIFY_API_KEY" in keys else "key_missing"
    return d


_load_env()
DB_PATH = pathlib.Path(os.environ.get("RAQEEB_DB", ROOT / "data" / "raqeeb.db"))
SEED_CSV = ROOT / "data" / "registry_seed.csv"
LOGO_DIR = DB_PATH.parent / "logos"
SOUND_DIR = DB_PATH.parent / "sounds"
WEB_DIR = ROOT / "web"
MAX_CSV_BYTES = 2 * 1024 * 1024

DIFY_API_KEY = lambda: os.environ.get("DIFY_API_KEY", "").strip()  # noqa: E731  (تُقرأ عند الطلب)
DIFY_BASE_URL = lambda: os.environ.get("DIFY_BASE_URL", "https://api.dify.ai/v1").rstrip("/")  # noqa: E731
DIFY_TIMEOUT = float(os.environ.get("DIFY_TIMEOUT", "60"))
