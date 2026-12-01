"""دمج درجات المحركات (اسم/شعار/صوت). المرحلة 1: الاسم فقط؛ الشعار والصوت يُضافان لاحقاً بنفس الواجهة."""
from .name_engine import LEVELS, class_relation, level_of, name_similarity, engine_rows, js_round  # noqa: F401


def overall(parts: dict) -> dict | None:
    """parts: {name: risk|None, logo: risk|None, audio: risk|None} → أعلى خطر متاح (متحفّظ: لا يُخفي تشابهاً بجزء آخر)."""
    avail = {k: v for k, v in parts.items() if v is not None}
    if not avail:
        return None
    k = max(avail, key=avail.get)
    return {"risk": avail[k], "driver": k, "level": level_of(avail[k]), "score": js_round(avail[k] * 100)}
