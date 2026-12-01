"""تشابه الشعارات: بصمة بصرية خفيفة (Pillow + numpy فقط، تعمل على أي لابتوب بلا GPU).
المكوّنات: pHash (DCT) + dHash + قناع الشكل 16×16 + بصمة اللون. تُقارن مع النسخة المعكوسة أيضاً.
تحذير: هذا فحص أولي للشبه البصري العام، لا يحلّ محل تقدير المختص (العناصر المجرّدة/المعنى/تصنيف فيينا خارج النطاق)."""
import io
import numpy as np
from PIL import Image, ImageFilter, ImageOps

Image.MAX_IMAGE_PIXELS = 25_000_000
MAX_BYTES = 5 * 1024 * 1024
_N = 32


def _dct_mat(n=_N):
    k = np.arange(n)[:, None]; i = np.arange(n)[None, :]
    m = np.cos(np.pi * (2 * i + 1) * k / (2 * n)) * np.sqrt(2 / n)
    m[0] /= np.sqrt(2)
    return m


_DCT = _dct_mat()


def load(data: bytes) -> Image.Image:
    if not data or len(data) > MAX_BYTES:
        raise ValueError("logo_too_large")
    try:
        im = Image.open(io.BytesIO(data)); im.load()
    except Exception:
        raise ValueError("logo_invalid")
    if im.width < 16 or im.height < 16:
        raise ValueError("logo_small")
    im = ImageOps.exif_transpose(im)
    if im.mode in ("RGBA", "LA", "P"):
        im = im.convert("RGBA"); bg = Image.new("RGBA", im.size, (255, 255, 255, 255)); bg.alpha_composite(im); im = bg
    return im.convert("RGB")


def _crop_pad(im: Image.Image) -> Image.Image:
    g = np.asarray(im.convert("L"), dtype=np.float32)
    bg = np.median(np.concatenate([g[0], g[-1], g[:, 0], g[:, -1]]))
    mask = np.abs(g - bg) > 24
    if mask.any():
        ys, xs = np.where(mask); im = im.crop((xs.min(), ys.min(), xs.max() + 1, ys.max() + 1))
    s = max(im.size); sq = Image.new("RGB", (s, s), tuple(int(c) for c in np.asarray(im)[0, 0]))
    sq.paste(im, ((s - im.width) // 2, (s - im.height) // 2))
    return sq


def features(data: bytes) -> dict:
    im = load(data)
    im = im.filter(ImageFilter.GaussianBlur(max(1.0, max(im.size) / 160)))   # يقلّل أثر الضجيج والضغط قبل القصّ والبصمة
    im = _crop_pad(im)
    g = np.asarray(im.resize((_N, _N), Image.LANCZOS).convert("L"), dtype=np.float32)
    d = _DCT @ g @ _DCT.T
    low = d[:8, :8].copy(); low[0, 0] = 0
    ph = (low > np.median(low)).flatten()
    gs = np.asarray(im.resize((9, 8), Image.LANCZOS).convert("L"), dtype=np.float32)
    dh = (gs[:, 1:] > gs[:, :-1]).flatten()
    sh = np.asarray(im.resize((16, 16), Image.LANCZOS).convert("L"), dtype=np.float32)
    shape = (sh < (sh.max() + sh.min()) / 2 if sh.mean() > (sh.max() + sh.min()) / 2 else sh > (sh.max() + sh.min()) / 2).flatten()   # الجسم أمام الخلفية
    g64 = np.asarray(im.resize((64, 64), Image.LANCZOS).convert("L"), dtype=np.float32)
    gy, gx = np.gradient(g64)
    ed = np.hypot(gx, gy).reshape(16, 4, 16, 4).mean((1, 3))   # خريطة الحواف: تخطيط الشعار بغضّ النظر عن اللون/القطبية
    hsv = np.asarray(im.resize((32, 32)).convert("HSV"), dtype=np.float32)
    sat = hsv[..., 1] > 40
    hist = np.bincount((hsv[..., 0][sat] / 256 * 12).astype(int).clip(0, 11), minlength=12).astype(float)
    hist = hist / hist.sum() if hist.sum() else hist
    return {"ph": ph.tolist(), "dh": dh.tolist(), "sh": shape.tolist(), "col": hist.round(4).tolist(),
            "sat": round(float(sat.mean()), 3), "ed": ed.round(2).flatten().tolist(), "v": 2}


def _mirror(f: dict) -> dict:
    sh = np.array(f["sh"]).reshape(16, 16)[:, ::-1].flatten().tolist()
    dh = np.array(f["dh"]).reshape(8, 8)[:, ::-1]
    out = {**f, "sh": sh, "dh": (~dh).flatten().tolist()}   # dHash المعكوس تقريبي: يُقلب ويُنفى
    if "ed" in f:
        out["ed"] = np.array(f["ed"]).reshape(16, 16)[:, ::-1].flatten().tolist()
    return out


def _ham(a, b):
    a, b = np.array(a, bool), np.array(b, bool)
    return 1.0 - float(np.mean(a != b))


def _sim(a: dict, b: dict) -> float:
    ph = _ham(a["ph"], b["ph"]); dh = _ham(a["dh"], b["dh"])
    A, B = np.array(a["sh"], bool), np.array(b["sh"], bool)
    iou = float((A & B).sum() / max(1, (A | B).sum()))
    ca, cb = np.array(a["col"]), np.array(b["col"])
    colsim = 1.0 - 0.5 * float(np.abs(ca - cb).sum()) if ca.sum() and cb.sum() else 1.0 - abs(a["sat"] - b["sat"])
    # التشابه الحقيقي يبدأ فوق العشوائي (0.5): نعيد قياسه إلى 0..1
    rs = lambda x: max(0.0, (x - 0.5) / 0.5)  # noqa: E731
    base = 0.35 * rs(ph) + 0.20 * rs(dh) + 0.35 * iou + 0.10 * colsim * iou
    if "ed" in a and "ed" in b:   # تشابه البنية: يلتقط نفس الشعار بلون مختلف أو التقليد بنفس التخطيط
        ea, eb = np.array(a["ed"]), np.array(b["ed"]); ea = ea - ea.mean(); eb = eb - eb.mean()
        r = float(ea @ eb / (np.linalg.norm(ea) * np.linalg.norm(eb) + 1e-9))
        e = min(1.0, max(0.0, (r - 0.25) / 0.6))
        return max(base, 0.55 * e + 0.45 * base)
    return base


def similarity(a: dict, b: dict) -> float:
    return round(max(_sim(a, b), _sim(a, _mirror(b))), 4)


def rank(query: dict, items: list[dict], k: int = 5, floor: float = 0.30) -> list[dict]:
    """items: [{id, feat, ...}] → أعلى k مطابقات بدرجة 0..1."""
    out = []
    for it in items:
        s = similarity(query, it["feat"])
        if s >= floor:
            out.append({**{x: it[x] for x in it if x != "feat"}, "sim": s})
    out.sort(key=lambda x: -x["sim"])
    return out[:k]


def thumbnail(data: bytes, size=160) -> bytes:
    im = load(data); im.thumbnail((size, size)); b = io.BytesIO(); im.save(b, "PNG"); return b.getvalue()
