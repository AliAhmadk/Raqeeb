"""محرك التشابه — نقل حرفي لـ core.js (النموذج الأولي). أي تعديل هنا يجب أن يبقى مغطى باختبار التكافؤ."""
from __future__ import annotations
import math
import re

_AR_DIAC = re.compile("[ً-ٰٟـ]")
_IS_AR = re.compile("[؀-ۿ]")


def is_arabic(s: str) -> bool:
    return bool(_IS_AR.search(s))


def js_round(x: float) -> int:
    """Math.round في JS (النصف لأعلى) — round في بايثون يقرّب النصف للزوجي فتختلف النتائج."""
    return math.floor(x + 0.5)


def norm_arabic(s: str) -> str:
    t = _AR_DIAC.sub("", s)
    t = re.sub("[أإآٱ]", "ا", t).replace("ى", "ي").replace("ة", "ه").replace("ؤ", "و").replace("ئ", "ي")
    t = re.sub("[^ء-ي\\s]", "", t)
    t = re.sub(r"\s+", " ", t).strip()
    return " ".join(w[2:] if (len(w) > 3 and w.startswith("ال")) else w for w in t.split(" "))


def norm_latin(s: str) -> str:
    t = re.sub("[^a-z\\s]", "", s.lower())
    return re.sub(r"\s+", " ", t).strip()


AR_MAP = {
    "ا": "a", "ء": "", "ب": "b", "ت": "t", "ث": "s", "ج": "j", "ح": "h", "خ": "x", "د": "d", "ذ": "z",
    "ر": "r", "ز": "z", "س": "s", "ش": "x", "ص": "s", "ض": "d", "ط": "t", "ظ": "z", "ع": "a", "غ": "g",
    "ف": "f", "ق": "k", "ك": "k", "ل": "l", "م": "m", "ن": "n", "ه": "h", "و": "w", "ي": "y",
}


def collapse(s: str) -> str:
    return re.sub(r"(.)\1+", r"\1", s)


def skeleton(ph: str) -> str:
    c = collapse(ph)
    return c[:1] + c[1:].replace("a", "")


def ar_phonemes(ar: str, vowel_mode: bool) -> str:
    out = ""
    for ch in re.sub(r"\s", "", ar):
        p = AR_MAP.get(ch, "")
        if vowel_mode and ch in ("و", "ي"):
            p = "a"
        out += p
    return out


def lat_phonemes(lt: str) -> str:
    s = re.sub(r"\s", "", lt)
    for a, b in (("ph", "f"), ("sh", "x"), ("kh", "x"), ("ch", "x"), ("th", "s"), ("gh", "g"), ("ck", "k"), ("qu", "k")):
        s = s.replace(a, b)
    s = re.sub(r"c(?=[aou]|$)", "k", s)
    s = s.replace("c", "s").replace("q", "k").replace("v", "f").replace("p", "b")
    return re.sub("[eiou]", "a", s)


def lev(a: str, b: str) -> int:
    m, n = len(a), len(b)
    if not m:
        return n
    if not n:
        return m
    prev = list(range(n + 1))
    for i in range(1, m + 1):
        cur = [i]
        for j in range(1, n + 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (0 if a[i - 1] == b[j - 1] else 1)))
        prev = cur
    return prev[n]


def sim_str(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    return 1 - lev(a, b) / max(len(a), len(b))


def keys(name: str) -> dict:
    if is_arabic(name):
        n = norm_arabic(name)
        c, v = ar_phonemes(n, False), ar_phonemes(n, True)
        return {"script": "ar", "norm": n, "skels": [skeleton(c), skeleton(v)], "full": collapse(c)}
    n = norm_latin(name)
    ph = lat_phonemes(n)
    return {"script": "lat", "norm": n, "skels": [skeleton(ph)], "full": collapse(ph)}


CONCEPTS = [  # قاموس دلالي تجريبي صغير — مرشّح للاستبدال بـ embeddings
    ["نور", "ضوء", "سنا", "شعاع", "light", "lumina", "luce", "ray"],
    ["صقر", "شاهين", "falcon", "hawk"],
    ["بحر", "موج", "sea", "ocean", "wave", "marina"],
    ["نخلة", "نخيل", "palm", "date"],
    ["قهوه", "بن", "coffee", "cafe", "kahwa"],
]
_CONCEPTS_NORM = [[norm_arabic(x) if is_arabic(x) else x for x in g] for g in CONCEPTS]


def concepts(name: str) -> set[int]:
    toks = (norm_arabic(name) if is_arabic(name) else norm_latin(name)).split(" ")
    return {i for i, g in enumerate(_CONCEPTS_NORM) if any(t in g for t in toks)}


def name_similarity(a: str, b: str) -> dict:
    ka, kb = keys(a), keys(b)
    skel = 0.0
    for x in ka["skels"]:
        for y in kb["skels"]:
            if len(x) > 1 or len(y) > 1:
                skel = max(skel, sim_str(x, y))
    same = ka["script"] == kb["script"]
    phon = 0.7 * skel + 0.3 * sim_str(ka["full"], kb["full"]) if same else skel
    orth = sim_str(ka["norm"].replace(" ", ""), kb["norm"].replace(" ", "")) if same else 0.0
    sem = 0.9 if concepts(a) & concepts(b) else 0.0
    scores = {"phonetic": phon, "orthographic": orth, "semantic": sem}
    dominant = "phonetic"
    for k in scores:
        if scores[k] > scores[dominant]:
            dominant = k
    return {"score": scores[dominant], "dominant": dominant, "scores": scores}


NICE = {3: "مستحضرات التجميل والعناية", 9: "برمجيات وأجهزة", 25: "ملابس وأحذية", 29: "أغذية (لحوم وألبان)",
        30: "أغذية (قهوة وحلويات)", 35: "دعاية وتجارة وتجزئة", 41: "تعليم وترفيه وفنون", 42: "خدمات تقنية وتصميم",
        43: "مطاعم وضيافة"}
RELATED = [(29, 30), (29, 43), (30, 43), (35, 25), (35, 3), (35, 30), (35, 29), (9, 42), (41, 42), (35, 41),
           (35, 9), (35, 42), (35, 43)]
LEVELS = {"high": 0.75, "medium": 0.55}  # مؤقتة — تُضبط من eval/run_eval.py
LEVEL_AR = {"high": "مرتفع", "medium": "متوسط", "low": "منخفض"}


def class_relation(a, b) -> dict:
    a, b = int(a), int(b)
    if a == b:
        return {"factor": 1.0, "label": "نفس الفئة"}
    if any((x == a and y == b) or (x == b and y == a) for x, y in RELATED):
        return {"factor": 0.75, "label": "فئتان متقاربتان"}
    return {"factor": 0.4, "label": "فئتان مختلفتان"}


def level_of(r: float) -> str:
    return "high" if r >= LEVELS["high"] else "medium" if r >= LEVELS["medium"] else "low"


def engine_rows(name: str, cls, db: list[dict]) -> list[dict]:
    rows = []
    for m in db:
        s = name_similarity(name, m["name"])
        c = class_relation(cls, m["cls"]) if cls else {"factor": 1.0, "label": "الفئة غير محددة"}
        risk = s["score"] * c["factor"]
        rows.append({"mark": m, "sim": s, "cls": c, "risk": risk, "level": level_of(risk)})
    rows.sort(key=lambda r: -r["risk"])  # مستقر كما في JS
    return rows


NICE_EN = {3: "Cosmetics & personal care", 9: "Software & devices", 25: "Clothing & footwear", 29: "Food (meat & dairy)",
           30: "Food (coffee & sweets)", 35: "Advertising, trade & retail", 41: "Education, entertainment & arts",
           42: "Tech services & design", 43: "Restaurants & hospitality"}
