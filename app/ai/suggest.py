"""اقتراحات المتابعة: تتغيّر بعد كل إجابة بحسب موضوع الحوار (محلية وفورية، بلا طلب إضافي للنموذج).
كل اقتراح يُقبل فقط إذا وجدت له قاعدة المعرفة جواباً (فلا يُقترح سؤال سيُجاب عنه بـ«لا أجد»)."""
import re
from functools import lru_cache

from . import kb

# (سؤال عربي, سؤال إنجليزي, كلمات الموضوع عربية, كلمات إنجليزية)
BANK = [
    ("ما الذي لا يجوز تسجيله علامة تجارية؟", "What cannot be registered as a trademark?", "منع لا يجوز تسجيل علامه مخالف الاداب النظام العام", "register refuse prohibited cannot"),
    ("ما مدة حماية العلامة التجارية وكيف تُجدَّد؟", "How long is a trademark protected and how is it renewed?", "مده حمايه تجديد علامه سنوات سنه انتهاء", "duration renew renewal years protection"),
    ("متى تُشطب العلامة التجارية من السجل؟", "When is a trademark removed from the register?", "شطب الغاء تجديد عدم استعمال ستة اشهر", "removed cancel cancellation lapse"),
    ("كيف أسجّل علامة تجارية وما الإجراءات؟", "How do I register a trademark and what are the steps?", "طلب تسجيل اجراءات تقديم فحص نشر", "apply application steps procedure filing"),
    ("كيف أعترض على تسجيل علامة مشابهة لعلامتي؟", "How can I oppose a similar mark's registration?", "اعتراض تظلم تشابه مشابهه نشر مهله", "oppose opposition objection similar"),
    ("ما معيار التشابه المانع من التسجيل؟", "What similarity standard blocks registration?", "تشابه لبس خلط جمهور مشابهه صوتي", "similarity confusion confusing similar"),
    ("ما العلامة المشهورة وكيف تُحمى؟", "What is a well-known mark and how is it protected?", "مشهوره شهره تقليد حمايه", "famous well-known protection imitation"),
    ("هل يمكن التنازل عن العلامة أو ترخيصها للغير؟", "Can a trademark be assigned or licensed to others?", "تنازل ترخيص رهن نقل ملكيه", "assign assignment license licence transfer"),
    ("هل يتشابه «ستيريلاك» مع «سيريلاك»؟", "Are “ستيريلاك” and “سيريلاك” confusingly similar?", "سابقه حكم تشابه صوتي ستيريلاك سيريلاك قضيه", "precedent ruling case similar sound"),
    ("ما قضية «فانتا» و«كوكا كولا» في التقليد؟", "What is the Fanta / Coca-Cola imitation case?", "قضايا قضيه سابقه تقليد كولا فانتا فاندا شعار", "case cases imitation logo precedent"),
    ("ما الفئات التي تُصنَّف فيها العلامات وكيف أختار فئتي؟", "What classes are marks filed under and how do I choose mine?", "فئه فئات تصنيف سلع خدمات نشاط", "class classes goods services category"),
    ("ما مدة حماية حقوق المؤلف؟", "How long does copyright last?", "مؤلف حقوق مده حمايه وفاه سنه", "copyright author duration years"),
    ("ما المصنفات التي يحميها نظام حقوق المؤلف؟", "Which works does the copyright law protect?", "مصنفات مصنف ادبيه فنيه برنامج حاسب حمايه", "works protected software literary artistic"),
    ("ما الحقوق المعنوية والمالية للمؤلف؟", "What are the author's moral and economic rights?", "حقوق معنويه ماليه مؤلف استغلال نسب", "moral economic rights author"),
    ("متى يجوز استخدام مصنف دون إذن صاحبه؟", "When can a work be used without the author's permission?", "استثناء استخدام اقتباس نسخ شخصي اذن ترخيص", "exception permission fair quotation copy"),
    ("ما حماية الرسوم والنماذج الصناعية؟", "How are industrial designs protected?", "نماذج صناعيه رسوم تصميم حمايه", "industrial design designs"),
]
DEFAULT = [0, 1, 8, 11]          # فهارس البداية
DOMAIN = {**{i: "tm" for i in range(0, 11)}, **{i: "cr" for i in range(11, 15)}, 15: "ds"}
_DKEY = {"tm": "علامه علامات تجاري تجاريه trademark mark marks brand", "cr": "مؤلف مصنف مصنفات المؤلف copyright author authors",
         "ds": "نماذج صناعيه تصميم design designs"}
_WORD = re.compile(r"[a-z]{3,}")


@lru_cache(maxsize=1)
def _valid() -> tuple:
    """الفهارس التي تجد قاعدة المعرفة لها جواباً."""
    k = kb.get()
    out = []
    for i, b in enumerate(BANK):
        try:
            top, _ = k.best(b[0], 3)
        except Exception:
            top = 99
        if top >= 6.0:
            out.append(i)
    return tuple(out) or tuple(range(len(BANK)))


def _tokens(text: str) -> set:
    t = set(kb.toks(text or ""))
    return t | set(_WORD.findall((text or "").lower()))


def suggest(message: str, answer: str, lang: str = "ar", asked=(), n: int = 3) -> list[str]:
    ctx = _tokens((message or "") + " " + (answer or ""))
    dom = {d: len(_tokens(k) & ctx) for d, k in _DKEY.items()}
    top_d = max(dom, key=dom.get) if any(dom.values()) else None
    mt = _tokens(message or "")
    done = {kb.norm(x) for x in asked} | {kb.norm(message or "")}
    li = 1 if lang == "en" else 0
    scored = []
    for i in _valid():
        q = BANK[i][li]
        if kb.norm(BANK[i][0]) in done or kb.norm(BANK[i][1]) in done or kb.norm(q) in done:
            continue
        qt = _tokens(BANK[i][0] + " " + BANK[i][1])
        if mt and len(qt & mt) / max(1, len(qt | mt)) > 0.5:           # قريب جداً مما سُئل للتو
            continue
        tags = _tokens(BANK[i][2] + " " + BANK[i][3])
        s = len(tags & ctx) + (3 if top_d and DOMAIN[i] == top_d else 0)
        scored.append((s, -i, q))
    if not scored:
        return []
    scored.sort(reverse=True)
    picks = [q for s, _, q in scored[:n]]
    if not any(s > 0 for s, _, _ in scored[:n]):                       # سياق غير معروف: مقترحات عامة
        picks = [BANK[i][li] for i in DEFAULT if i in _valid() and kb.norm(BANK[i][li]) not in done][:n] or picks
    return picks
