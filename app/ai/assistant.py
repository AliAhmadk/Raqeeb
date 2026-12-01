"""طبقة المساعد: شرح تقرير الفحص + محادثة حرة. يعتمد Dify، ويسقط إلى «بلا شرح» عند أي فشل."""
import json, logging, os, re, time
from collections import OrderedDict
from . import dify
from .grounding import verify
from . import kb as localkb

FALLBACK = {"ar": "تعذّر الحصول على شرح المساعد الآن. النتيجة الحسابية أعلاه سليمة ولا تعتمد عليه.",
            "en": "The assistant could not be reached right now. The computed result above is unaffected."}
GUARD_MSG = {"ar": "لم أستطع التحقق من مصدر هذه الإجابة في المراجع المتاحة، فلن أعرضها. جرّب صياغة أخرى للسؤال.",
             "en": "I could not verify this answer against the available sources, so I will not show it. Try rephrasing."}
LANG_RULE = {"ar": "أجب بالعربية في 3 إلى 6 جمل.", "en": "Answer in English in 3 to 6 sentences."}
# قاعدة اللغة العربية والإيجاز في موجّه Dify نفسه (البند 7)؛ لا نُلحقها بالسؤال حتى لا تلوّث الاسترجاع.
EN_TAG = "\n(Answer in English, briefly.)"
HINT_MIN = 6.0                      # أدنى درجة تطابق محلي لاعتماد المراجع المرجّحة
NOT_FOUND = re.compile(r"(لا أجد|لم أجد|لا يوجد (?:في|ضمن)|غير متوفر|لا تتوفر|لا تتضمن|لا تتناول|لا يمكنني (?:العثور|تحديد)|"
                       r"could not find|couldn.t find|cannot find|can.t find|not (?:found|available|covered) in)", re.I)
DISCLAIMER = re.compile(r"استشار[ةه]\s+قانوني|مراجعة\s+مختص|إرشادي|المعلومات\s+(?:عامة|إرشادية)|legal advice|general information|guidance only", re.I)
DOWN_HEAD = {"ar": "المساعد الذكي لا يستجيب الآن، وهذا أقرب نصّ نظامي في المراجع لسؤالك (مأخوذ حرفياً من الملف):",
             "en": "The AI assistant is not responding right now. Here is the closest legal text in the sources (Arabic original):"}
SOFT_CODES = {"busy", "timeout", "network", "upstream", "quota"}       # أعطال مؤقتة نتجاوزها بنص المادة؛ أما المفتاح الخاطئ فيجب أن يظهر
KB_HEAD = {"ar": "لم أتمكّن من صياغة إجابة موثّقة بالكامل، وهذا أقرب نصّ نظامي في المراجع لسؤالك:",
           "en": "I could not compose a fully verified answer. Here is the closest legal text in the sources (Arabic original):"}
log = logging.getLogger("raqeeb.ai")

_GREET = {"مرحبا", "مرحبا بك", "اهلا", "اهلا وسهلا", "اهلا بك", "هلا", "هلا والله", "السلام عليكم", "سلام", "صباح الخير", "مساء الخير",
          "hi", "hello", "hey", "good morning", "good evening"}
_THANKS = {"شكرا", "شكرا لك", "مشكور", "يعطيك العافيه", "الله يعطيك العافيه", "thanks", "thank you", "thx"}
_WHO = {"من انت", "مين انت", "ايش انت", "ماذا تفعل", "ايش تسوي", "وش تسوي", "مساعده", "ساعدني", "help", "who are you", "what can you do"}
SMALL = {
    "greet": {"ar": "أهلاً بك! أنا مساعد رقيب. أجيب عن أسئلة نظام العلامات التجارية ونظام حماية حقوق المؤلف بالاستناد إلى نصوص الأنظمة فقط. اسألني مثلاً: ما مدة حماية العلامة التجارية؟",
              "en": "Hello! I'm the Raqeeb assistant. I answer questions on the trademark and copyright laws using the legal texts only. Try: how long is a trademark protected?"},
    "thanks": {"ar": "العفو! إن كان لديك سؤال آخر عن العلامات التجارية أو حقوق المؤلف فأنا جاهز.",
               "en": "You're welcome! Ask me anything else about trademarks or copyright."},
    "who": {"ar": "أنا مساعد رقيب. أشرح نتائج فحص العلامة وأجيب عن أسئلة النظام من نصوصه، ولا أخمّن: إن لم أجد المصدر أقول ذلك. جرّب: ما الذي لا يجوز تسجيله علامة تجارية؟",
            "en": "I'm the Raqeeb assistant. I explain check results and answer from the legal texts. I don't guess: if I can't find a source I say so. Try: what can't be registered as a trademark?"},
}


def _kb_hits(message):
    """أقرب المواد محلياً من ملف المعرفة نفسه: (درجة، مقاطع). فارغ إن لم يكن السؤال في نطاق الأنظمة."""
    k = localkb.get()
    if not k or not message:
        return 0.0, []
    sc, res = k.best(message, 4)
    return (sc, res) if sc >= HINT_MIN else (0.0, [])


def _query(message, lang):
    """السؤال كما هو + عناوين أقرب المواد (تساعد استرجاع Dify على إيجاد المقطع الصحيح)."""
    sc, hits = _kb_hits(message)
    q = message
    if hits:
        q += "\n(مراجع ذات صلة: " + " ؛ ".join(h["heading"] for h in hits[:3]) + ")"
    return q + (EN_TAG if lang == "en" else "")


def _kb_answer(hits, lang, cut=520, head=None):
    parts = [(head or KB_HEAD)[lang]]
    srcs = []
    top = hits[0].get("score", 0)
    for h in [x for x in hits[:3] if x.get("score", top) >= 0.85 * top]:   # المقاطع المقاربة للأول فقط
        body = h["text"].partition("\n")[2].strip()
        if len(body) > cut:
            body = body[:cut].rsplit("\n", 1)[0] if "\n" in body[:cut] else body[:cut].rsplit(" ", 1)[0] + " …"
        parts.append(f"«{h['heading']}»\n{body}")
        srcs.append({"title": h["heading"], "snippet": body[:200]})
    return "\n\n".join(parts), srcs


def local_fallback(message, lang, code="timeout", detail=""):
    """إجابة من نص المادة وحده عند تعثّر Dify (بطء/خطأ). None إن لم يكن السؤال في نطاق الأنظمة."""
    if code not in SOFT_CODES:
        return None
    sc, hits = _kb_hits(message)
    if not hits:
        return None
    text, srcs = _kb_answer(hits, lang, head=DOWN_HEAD)
    log.warning("dify %s (%s) -> local article text for %r", code, detail[:120], message[:80])
    return {"answer": text, "conversationId": None, "sources": srcs, "guarded": False, "fromKb": True,
            "reason": "dify_" + code + (": " + detail[:90] if detail else ""), "ms": 0, "ttftMs": None, "llmMs": 0, "nodes": []}


def _small(msg, lang):
    n = re.sub(r"[ً-ْـ]", "", msg.lower())
    n = re.sub(r"[أإآ]", "ا", n).replace("ة", "ه").replace("ى", "ي")
    n = re.sub(r"[^\w\s]", " ", n)
    n = re.sub(r"\s+", " ", n).strip()
    if len(n.split()) <= 9 and re.search(r"(ايش|وش|شو|ماذا|ماذ|كيف).{0,22}(تساعد|تقدر|تقدم|تسوي|تفعل|تخدم|يمكنك)|what can you|how can you help", n):
        return {"answer": SMALL["who"][lang], "conversationId": None, "sources": [], "guarded": False, "local": True}
    for k, s in (("greet", _GREET), ("thanks", _THANKS), ("who", _WHO)):
        if n in s:
            return {"answer": SMALL[k][lang], "conversationId": None, "sources": [], "guarded": False, "local": True}
    return None


_CACHE: "OrderedDict[str, tuple]" = OrderedDict()   # ذاكرة مؤقتة لأسئلة مستقلة (فورية عند التكرار)
CACHE_TTL = 6 * 3600


def _ckey(msg, lang):
    n = re.sub(r"[ً-ْـ]", "", msg.lower())
    n = re.sub(r"[أإآ]", "ا", n).replace("ة", "ه").replace("ى", "ي")
    return lang + "|" + re.sub(r"[^\w]+", " ", n).strip()


def cache_get(msg, lang):
    k = _ckey(msg, lang)
    hit = _CACHE.get(k)
    if hit and time.time() - hit[0] < CACHE_TTL:
        _CACHE.move_to_end(k)
        return hit[1]
    return None


def cache_put(msg, lang, res):
    if res.get("guarded") or res.get("local") or res.get("fromKb"):
        return                                   # لا نخزّن إلا الإجابة السليمة تماماً
    _CACHE[_ckey(msg, lang)] = (time.time(), {k: res[k] for k in ("answer", "sources", "conversationId") if k in res})
    while len(_CACHE) > 200:
        _CACHE.popitem(last=False)


_MEM: "OrderedDict[str, str]" = OrderedDict()   # نص المراجع لكل محادثة، لتوثيق الأسئلة المتابِعة


def _remember(conv, text):
    if not conv:
        return
    _MEM[conv] = (_MEM.get(conv, "") + " " + text)[-20000:]
    _MEM.move_to_end(conv)
    while len(_MEM) > 200:
        _MEM.popitem(last=False)


def _finish(out, lang, conv, t0, ttft=None, message=""):
    """تحكيم الإجابة على مستوى الجملة، ثم رجوع إلى نص المادة المحلي إن لم تبقَ إجابة مفيدة."""
    content = out.pop("_content", "")
    cid = out.get("conversationId") or conv
    sc, hits = _kb_hits(message)
    ground = "\n".join(h["text"] for h in hits)                 # مراجع الأنظمة نفسها، لا تأليف
    v = verify(out["answer"], content + "\n" + ground, _MEM.get(cid, "") if cid else "")
    _remember(cid, content)
    timing = {"ms": int((time.time() - t0) * 1000), "ttftMs": ttft, "llmMs": out.pop("llmMs", 0), "nodes": out.pop("nodes", [])}
    if v["removed"]:
        log.warning("guard removed %d sentence(s) %s | answer=%r | sources=%d", v["removed"], v["reasons"], out["answer"][:400], len(out["sources"]))
    body = " ".join(x for x in re.split(r"(?<=[.؟?!])\s+|\n+", v["answer"]) if x.strip() and not DISCLAIMER.search(x))
    thin = not body.strip() or (v["removed"] > 0 and len(body.strip()) < 60)
    not_found = bool(NOT_FOUND.search(v["answer"])) and len(body.strip()) < 400
    if hits and (thin or not_found) and "case_number" not in v["reasons"]:
        text, srcs = _kb_answer(hits, lang)
        why = ("not_found" if not_found and not thin else "thin") + (":" + ",".join(dict.fromkeys(v["reasons"])) if v["reasons"] else "")
        log.warning("kb fallback (%s) for %r", why, message[:80])
        return {**out, "answer": text, "sources": srcs or out["sources"], "guarded": False, "fromKb": True, "reason": "kb_fallback:" + why, **timing}
    if not v["answer"]:
        res = {**out, "answer": GUARD_MSG[lang], "guarded": True, "reason": ",".join(dict.fromkeys(v["reasons"])) or "empty", **timing}
        if os.environ.get("RAQEEB_DEBUG"):
            res["raw"] = out["answer"]
        return res
    return {**out, "answer": v["answer"], "guarded": bool(v["removed"]), "reason": ",".join(dict.fromkeys(v["reasons"])), **timing}


def _ask(query, lang, conv=None, message=""):
    t0 = time.time()
    return _finish(dify.chat(query, conv), lang, conv, t0, message=message)


def explain(rep: dict, lang: str) -> dict:
    top = rep["matches"][0] if rep["matches"] else None
    facts = {"mark": rep["name"], "nice_class": rep["niceClass"], "risk_percent": rep["score"], "risk_level": rep["level"],
             "dominant_similarity": rep["dominant"], "class_relation": rep["relation"], "class_factor": rep["factor"],
             "closest_registered_mark": ({"name": top["name"], "class": top["cls"], "similarity_percent": top["score"]} if top else None),
             "precedents": [{"name": p["name"], "year_ah": p["year"], "held_to_block": p["conf"]} for p in rep["precedents"]]}
    head = ("اشرح لصاحب المشروع نتيجة فحص العلامة التالية بناءً على المراجع المتاحة لك فقط، دون أن تحسب أو تغيّر أي رقم، "
            "ودون ذكر أرقام قضايا. الحقائق (محسوبة بمحرك رقيب):\n") if lang == "ar" else (
            "Explain the following trademark check result to a small-business owner using ONLY the sources available to you. "
            "Do not compute or change any number and do not mention case numbers. Facts (computed by the Raqeeb engine):\n")
    q = head + json.dumps(facts, ensure_ascii=False) + "\n" + LANG_RULE[lang]
    return _ask(q, lang)


def _chat(message: str, lang: str, conv=None, standalone: bool = False):
    s = _small(message, lang)
    if s:
        s["conversationId"] = conv
        return s
    if standalone:
        conv = None
        c = cache_get(message, lang)
        if c:
            return {**c, "guarded": False, "cached": True, "ms": 0, "ttftMs": 0, "llmMs": 0, "nodes": []}
    try:
        res = _ask(_query(message, lang), lang, conv, message=message)
    except dify.AssistantError as e:
        fb = local_fallback(message, lang, e.code, e.detail)
        if not fb:
            raise
        return fb
    if standalone:
        cache_put(message, lang, res)
    return res


def _chat_stream(message: str, lang: str, conv=None, standalone: bool = False, cancel=None):
    """مولّد أحداث: ('stage', dict) / ('delta', نص) ... ثم ('final', نتيجة محكَّمة)."""
    s = _small(message, lang)
    if s:
        s["conversationId"] = conv
        yield "final", {**s, "ms": 0, "ttftMs": 0, "llmMs": 0, "nodes": []}
        return
    if standalone:
        conv = None
        c = cache_get(message, lang)
        if c:
            yield "final", {**c, "guarded": False, "cached": True, "ms": 0, "ttftMs": 0, "llmMs": 0, "nodes": []}
            return
    t0, ttft = time.time(), None
    try:
        for kind, val in dify.chat_stream(_query(message, lang), conv, cancel=cancel):
            if kind == "stage":
                yield "stage", val
            elif kind == "delta":
                if ttft is None:
                    ttft = int((time.time() - t0) * 1000)
                yield "delta", val
            else:
                res = _finish(val, lang, conv, t0, ttft, message=message)
                if standalone:
                    cache_put(message, lang, res)
                yield "final", res
    except dify.AssistantError as e:
        fb = local_fallback(message, lang, e.code, e.detail) if ttft is None else None   # بعد بدء الكتابة لا نبدّل الإجابة
        if not fb:
            raise
        yield "final", fb


def _with_sug(res: dict, message: str, lang: str) -> dict:
    """يُلحق اقتراحات متابعة مبنية على موضوع السؤال والإجابة (تتغيّر مع كل إجابة)."""
    try:
        from .suggest import suggest
        if res.get("guarded") and not res.get("answer"):
            return res
        return {**res, "suggestions": suggest(message, res.get("answer", ""), lang, n=6)}
    except Exception:
        return res


def chat(message: str, lang: str, conv=None, standalone: bool = False):
    return _with_sug(_chat(message, lang, conv, standalone), message, lang)


def chat_stream(message: str, lang: str, conv=None, standalone: bool = False, cancel=None):
    for kind, val in _chat_stream(message, lang, conv, standalone, cancel):
        yield (kind, _with_sug(val, message, lang)) if kind == "final" else (kind, val)
