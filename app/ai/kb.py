"""بحث محلي خفيف (BM25 عربي) في ملف المعرفة نفسه الذي رُفع إلى Dify.
وظيفتان: (1) تلميحات للاسترجاع: نُلحق عناوين أقرب المواد بالسؤال فيجد Dify المقطع الصحيح،
(2) أرضية للحارس: نص المواد المرجّحة يُعدّ مصدراً مشروعاً للتحقق من أرقام المواد."""
import math, re
from functools import lru_cache
from .. import config

_STOP = set("ما هل كيف من في علي الي عن هو هي ان التي الذي لا او و ثم قد كل بين هذا هذه ذلك تلك اي ايه ماذا لماذا متي اين هل يكون تكون كان".split())
_SYN = {"تجدد": "تجديد", "يجدد": "تجديد", "اجدد": "تجديد", "جدد": "تجديد", "نجدد": "تجديد", "تجدي": "تجديد",
        "تقليد": "تقليد", "اقلد": "تقليد", "مقلد": "تقليد", "اعتراض": "اعتراض", "اعترض": "اعتراض", "معترض": "اعتراض",
        "سنه": "سنه", "سنوات": "سنه", "سنين": "سنه"}
_PREC_Q = re.compile(r"سابق|حكم|قضي|قضاء|قضايا|دعو|نزاع|محكم|تشابه|شبيه|مثل|يشبه|سيريلاك|precedent|case|ruling|similar", re.I)
_PRE = ("بال", "وال", "فال", "كال", "لل", "ال")


def norm(s: str) -> str:
    s = re.sub(r"[ً-ْـ]", "", s or "")
    s = re.sub(r"[أإآٱ]", "ا", s).replace("ى", "ي").replace("ة", "ه")
    return s.lower()


def toks(s: str) -> list[str]:
    out = []
    for w in re.findall(r"[\w]+", norm(s)):
        if w.isdigit() or len(w) < 2:
            continue
        for p in _PRE:
            if w.startswith(p) and len(w) - len(p) >= 3:
                w = w[len(p):]
                break
        for suf in ("ات", "ون", "ين", "ان", "ه", "ي"):
            if w.endswith(suf) and len(w) - len(suf) >= 3:
                w = w[: -len(suf)]
                break
        w = _SYN.get(w, w)
        if w not in _STOP:
            out.append(w)
    return out


class KB:
    def __init__(self, text: str):
        self.chunks = []
        for c in text.split("\n---\n"):
            c = c.strip()
            if not c.startswith("## "):
                continue
            head, _, body = c.partition("\n")
            self.chunks.append({"heading": head[3:].strip(), "text": c})
        self.last_scores: list[float] = []
        self.tf, self.dl, self.bg = [], [], []
        df: dict[str, int] = {}
        for ch in self.chunks:
            body = toks(ch["text"].partition("\n")[2])          # بلا سطر العنوان
            t = toks(ch["heading"]) * 3 + body                  # العنوان له وزن أكبر
            self.bg.append({(a, b) for a, b in zip(body, body[1:])})
            tf: dict[str, int] = {}
            for w in t:
                tf[w] = tf.get(w, 0) + 1
            self.tf.append(tf)
            self.dl.append(len(t))
            for w in tf:
                df[w] = df.get(w, 0) + 1
        n = len(self.chunks) or 1
        self.idf = {w: math.log(1 + (n - d + .5) / (d + .5)) for w, d in df.items()}
        self.avg = (sum(self.dl) / n) or 1

    def search(self, q: str, k: int = 3) -> list[dict]:
        qt = [w for w in toks(q)]
        if not qt or not self.chunks:
            return []
        sc = []
        for i, tf in enumerate(self.tf):
            s = 0.0
            for w in set(qt):
                f = tf.get(w, 0)
                if f:
                    s += self.idf.get(w, 0) * f * 2.2 / (f + 1.2 * (0.55 + 0.45 * self.dl[i] / self.avg))
            for a, b in zip(qt, qt[1:]):                       # مكافأة العبارة المتجاورة («مدة حماية»)
                if (a, b) in self.bg[i]:
                    s += self.idf.get(a, 0) + self.idf.get(b, 0)
            if self.chunks[i]["heading"].startswith("سابقة") and not _PREC_Q.search(norm(q)):
                s *= 0.5                                       # السوابق لا تتصدّر إلا إن سُئل عنها
            sc.append((s, i))
        sc.sort(reverse=True)
        self.last_scores = [round(s, 2) for s, _ in sc[:k]]
        return [{**self.chunks[i], "score": round(s, 2)} for s, i in sc[:k] if s > 0]

    def best(self, q: str, k: int = 3) -> tuple[float, list[dict]]:
        res = self.search(q, k)
        return (self.last_scores[0] if res else 0.0), res


@lru_cache(maxsize=1)
def get() -> KB | None:
    f = config.ROOT / "knowledge" / "raqeeb_knowledge.md"
    try:
        return KB(f.read_text(encoding="utf-8"))
    except Exception:
        return None


def hints(q: str, k: int = 3) -> list[str]:
    kb = get()
    return [c["heading"] for c in kb.search(q, k)] if kb else []


def ground(q: str, k: int = 6) -> str:
    kb = get()
    return "\n".join(c["text"] for c in kb.search(q, k)) if kb else ""
