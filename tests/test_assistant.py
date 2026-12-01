import pytest
from fastapi.testclient import TestClient
from app.ai import dify, grounding
from app.main import app

C = TestClient(app)
A = "/api/v1"


def setup_module(_):
    C.__enter__()


def teardown_module(_):
    C.__exit__(None, None, None)


def fake(answer, content="قانون العلامات التجارية: مادة (3) لا تعد علامة تجارية"):
    def _chat(query, conversation_id=None, user="x"):
        _chat.last = query
        return {"answer": answer, "conversationId": "c1", "sources": [{"title": "haseen_knowledge.md", "snippet": "…"}], "_content": content}
    return _chat


def test_guard_rejects_case_numbers_and_unretrieved_articles():
    assert grounding.check("القضية رقم 1234/ق/1426", "x")[0] is False
    assert grounding.check("وفق مادة (500)", "مادة (3)")[0] is False
    assert grounding.check("وفق مادة (3)", "قانون العلامات التجارية: مادة (3) نص")[0] is True
    assert grounding.check("تشابه صوتي بين الاسمين", "")[0] is True


def test_status_not_configured(monkeypatch):
    monkeypatch.setenv("DIFY_API_KEY", "")
    assert C.get(A + "/assistant/status").json()["configured"] is False
    r = C.post(A + "/assistant/chat", json={"message": "ما مدة حماية العلامة؟", "lang": "ar"})
    assert r.status_code == 503 and r.json()["detail"]["code"] == "not_configured"


def test_chat_ok_and_guarded(monkeypatch):
    monkeypatch.setattr(dify, "chat", fake("لا يجوز تسجيل ما ورد في مادة (3)."))
    r = C.post(A + "/assistant/chat", json={"message": "ما الذي لا يجوز تسجيله؟", "lang": "ar"}).json()
    assert r["guarded"] is False and "مادة (3)" in r["answer"] and r["conversationId"] == "c1"
    monkeypatch.setattr(dify, "chat", fake("القضية رقم 55/ق/1426 حكمت بذلك."))
    r = C.post(A + "/assistant/chat", json={"message": "ما رقم القضية؟", "lang": "ar"}).json()
    assert r["guarded"] is True and "55" not in r["answer"]


def test_explain_cached_and_numbers_sent(monkeypatch):
    f = fake("الاسمان متقاربان صوتياً.")
    monkeypatch.setattr(dify, "chat", f)
    rep = C.post(A + "/analyses", json={"name": "رِواء", "niceClass": 35}).json()
    r1 = C.post(f"{A}/analyses/{rep['id']}/explain", json={"lang": "ar"}).json()
    assert r1["guarded"] is False and "risk_percent" in f.last and '"mark": "رِواء"' in f.last
    f.last = None
    C.post(f"{A}/analyses/{rep['id']}/explain", json={"lang": "ar"})
    assert f.last is None                       # من الذاكرة، لا استدعاء ثانٍ
    assert C.get(f"{A}/analyses/{rep['id']}").json()["ai"]["answer"] == r1["answer"]
    C.post(f"{A}/analyses/{rep['id']}/explain", json={"lang": "en"})
    assert f.last is not None                   # لغة مختلفة → شرح جديد


@pytest.mark.parametrize("code,status", [("bad_key", 502), ("busy", 503), ("timeout", 504)])
def test_upstream_errors_mapped(monkeypatch, code, status):
    def boom(*a, **k):
        raise dify.AssistantError(code)
    monkeypatch.setattr(dify, "chat", boom)
    assert C.post(A + "/assistant/chat", json={"message": "x", "lang": "en"}).status_code == status


def test_validation():
    assert C.post(A + "/assistant/chat", json={"message": "", "lang": "ar"}).status_code == 422
    assert C.post(A + "/assistant/chat", json={"message": "x", "lang": "fr"}).status_code == 422
    assert C.post(A + "/analyses/nope/explain", json={"lang": "ar"}).status_code == 404


def test_dify_client_parses_sources_and_maps_errors(monkeypatch):
    import httpx

    monkeypatch.setenv("DIFY_API_KEY", "k")

    class R:
        def __init__(self, code, js=None, text=""):
            self.status_code, self._js, self.text = code, js or {}, text

        def json(self):
            return self._js

    ok = R(200, {"answer": " نص ", "conversation_id": "z", "metadata": {"retriever_resources": [{"document_name": "d.md", "content": "مادة (3) نص"}]}})
    monkeypatch.setattr(httpx, "post", lambda *a, **k: ok)
    o = dify.chat("س")
    assert o["answer"] == "نص" and o["conversationId"] == "z" and o["sources"][0]["title"] == "d.md" and "مادة (3)" in o["_content"]
    for resp, code in [(R(401), "bad_key"), (R(429), "busy"), (R(500, text="boom"), "upstream")]:
        monkeypatch.setattr(httpx, "post", lambda *a, _r=resp, **k: _r)
        with pytest.raises(dify.AssistantError) as e:
            dify.chat("س")
        assert e.value.code == code

    def to(*a, **k):
        raise httpx.TimeoutException("t")
    monkeypatch.setattr(httpx, "post", to)
    with pytest.raises(dify.AssistantError) as e:
        dify.chat("س")
    assert e.value.code == "timeout"


def test_smalltalk_local(monkeypatch):
    monkeypatch.setenv("DIFY_API_KEY", "")  # لو استُدعي Dify لفشل
    r = C.post(A + "/assistant/chat", json={"message": "مرحباً!", "lang": "ar"})
    assert r.status_code == 200 and r.json()["local"] and "رقيب" in r.json()["answer"]
    r = C.post(A + "/assistant/chat", json={"message": "Thanks", "lang": "en"})
    assert r.status_code == 200 and r.json()["local"]


def test_guard_sentence_level_and_digits():
    from app.ai.grounding import verify
    ctx = "قانون العلامات: مادة (3) لا تعد علامة. مادة (5) مدة الحماية عشر سنوات"
    v = verify("مدة الحماية عشر سنوات وفق مادة (٥). ويرد في المادة 500 تفصيل آخر. والقضية رقم 55/ق/1426 قضت بذلك.", ctx)
    assert v["answer"] == "مدة الحماية عشر سنوات وفق مادة (٥)." and v["removed"] == 2
    assert verify("لا أجد ذلك في المصادر المتاحة", "")["removed"] == 0
    assert verify("تنص مادة (3) على ذلك", "", history="مادة (3) نص")["removed"] == 0   # من محادثة سابقة
    assert verify("هذه رقم القضية في النظام عموماً", ctx)["removed"] == 0                   # الكلمة وحدها ليست رقماً


def test_stream_endpoint(monkeypatch):
    def gen(q, conv=None, user="x", cancel=None):
        yield "delta", "مدة الحماية "
        yield "delta", "عشر سنوات وفق مادة (3)."
        yield "end", {"answer": "مدة الحماية عشر سنوات وفق مادة (3).", "conversationId": "c9", "sources": [], "_content": "مادة (3) نص", "llmMs": 900}
    monkeypatch.setattr(dify, "chat_stream", gen)
    monkeypatch.setenv("DIFY_API_KEY", "k")
    r = C.post(A + "/assistant/chat/stream", json={"message": "ما مدة الحماية؟", "lang": "ar"})
    lines = [__import__("json").loads(x) for x in r.text.strip().splitlines()]
    assert [x["t"] for x in lines] == ["delta", "delta", "final"]
    f = lines[-1]["data"]
    assert f["guarded"] is False and f["conversationId"] == "c9" and f["llmMs"] == 900 and "ms" in f


def test_smalltalk_what_can_you_do(monkeypatch):
    monkeypatch.setenv("DIFY_API_KEY", "")
    for q in ("ايش ممكن تساعدني او تقدم لي خدمة؟", "ماذا يمكنك أن تفعل؟", "what can you do"):
        r = C.post(A + "/assistant/chat", json={"message": q, "lang": "ar"})
        assert r.status_code == 200 and r.json().get("local"), q
    r = C.post(A + "/assistant/chat", json={"message": "ما مدة حماية العلامة؟", "lang": "ar"})
    assert r.status_code == 503   # سؤال حقيقي لا يُعامل كدردشة


def test_diag_verdicts(monkeypatch):
    monkeypatch.setenv("DIFY_API_KEY", "k")
    monkeypatch.setattr(dify.httpx, "get", lambda *a, **k: type("R", (), {"status_code": 200})())

    def stall(*a, **k):
        raise dify.AssistantError("timeout")
        yield
    monkeypatch.setattr(dify, "chat_stream", stall)
    assert dify.diag()["verdict"] == "no_response"

    def slow(*a, **k):
        yield "stage", {}
        yield "delta", "x"
        yield "end", {"answer": "x", "nodes": [{"title": "LLM", "type": "llm", "ms": 12000}]}
    monkeypatch.setattr(dify, "chat_stream", slow)
    assert dify.diag()["verdict"] == "slow_llm"


def test_cache_for_standalone(monkeypatch):
    from app.ai import assistant
    assistant._CACHE.clear()
    calls = []

    def gen(q, conv=None, user="x", cancel=None):
        calls.append(q)
        yield "end", {"answer": "تنص مادة (3) على ذلك.", "conversationId": "c1", "sources": [], "_content": "مادة (3) نص", "llmMs": 0, "nodes": []}
    monkeypatch.setattr(dify, "chat_stream", gen)
    monkeypatch.setenv("DIFY_API_KEY", "k")
    for _ in range(2):
        r = C.post(A + "/assistant/chat/stream", json={"message": "ما الذي لا يجوز تسجيله؟", "lang": "ar", "standalone": True})
    last = [__import__("json").loads(x) for x in r.text.strip().splitlines()][-1]["data"]
    assert len(calls) == 1 and last["cached"] is True


def test_blocking_non_json_is_clean_error(monkeypatch):
    monkeypatch.setenv("DIFY_API_KEY", "k")
    monkeypatch.setattr(dify.httpx, "post", lambda *a, **k: type("R", (), {"status_code": 200, "text": "<html>x</html>", "json": lambda self: (_ for _ in ()).throw(ValueError())})())
    r = C.post(A + "/assistant/chat", json={"message": "ما عاصمة فرنسا؟", "lang": "ar"})
    assert r.status_code == 502 and r.json()["detail"]["code"] == "upstream"


# ───────── بحث المعرفة المحلي + الرجوع إلى نص المادة (لقطة المستخدم: مادة 20 وحقوق المؤلف) ─────────
from app.ai import kb as localkb, assistant


@pytest.fixture(autouse=True)
def _clean_cache():
    assistant._CACHE.clear()
    yield
    assistant._CACHE.clear()


def test_local_kb_finds_the_right_articles():
    h = lambda q: [c["heading"] for c in localkb.get().search(q, 3)]
    assert "مادة (20)" in h("ما مدة حماية العلامة التجارية وكيف تُجدَّد؟")[0]
    assert any("الثانية والعشرون" in x for x in h("ما مدة حماية حقوق المؤلف؟")[:2])
    assert any("مادة (42)" in x or "مادة (43)" in x for x in h("ما عقوبة التقليد؟"))
    assert h("ما عاصمة فرنسا؟") == []


def test_query_has_no_style_rule_but_has_article_hints(monkeypatch):
    f = fake("مدة الحماية عشر سنوات وفق مادة (20).", content="قانون العلامات التجارية: مادة (20) مدة الحماية عشر سنوات")
    monkeypatch.setattr(dify, "chat", f)
    C.post(A + "/assistant/chat", json={"message": "ما مدة حماية العلامة التجارية وكيف تُجدَّد؟", "lang": "ar", "standalone": True})
    assert "أجب بالعربية" not in f.last and "مادة (20)" in f.last and f.last.startswith("ما مدة حماية")
    f.last = None
    C.post(A + "/assistant/chat", json={"message": "ما عاصمة فرنسا؟", "lang": "ar", "standalone": True})
    assert f.last == "ما عاصمة فرنسا؟"           # خارج النطاق: لا تلميحات ولا إضافات


def test_unretrieved_article_is_accepted_when_it_is_in_the_knowledge_file(monkeypatch):
    # Dify أخطأ الاسترجاع (لم يُرجع مادة 20) لكن الجواب صحيح ومادته موجودة فعلاً في ملف المعرفة
    monkeypatch.setattr(dify, "chat", fake("مدة حماية العلامة عشر سنوات وفق مادة (20)، ويُقدَّم طلب التجديد في السنة الأخيرة وفق مادة (20).",
                                           content="قانون العلامات التجارية: مادة (3) أمر آخر"))
    r = C.post(A + "/assistant/chat", json={"message": "ما مدة حماية العلامة التجارية وكيف تُجدَّد؟", "lang": "ar", "standalone": True}).json()
    assert r["guarded"] is False and "مادة (20)" in r["answer"] and not r.get("fromKb")


def test_fallback_to_article_text_when_nothing_verifiable_is_left(monkeypatch):
    monkeypatch.setattr(dify, "chat", fake("مدة الحماية بحسب مادة (99) عشر سنوات.", content="نص لا صلة له"))
    r = C.post(A + "/assistant/chat", json={"message": "ما مدة حماية العلامة التجارية وكيف تُجدَّد؟", "lang": "ar", "standalone": True}).json()
    assert r["fromKb"] is True and r["guarded"] is False and "عشرة سنوات" in r["answer"] and "مادة (20)" in r["answer"]
    assert r["reason"].startswith("kb_fallback")


def test_fallback_when_model_says_not_found_but_kb_has_it(monkeypatch):
    monkeypatch.setattr(dify, "chat", fake("لا أجد تحديد مدد حماية حقوق المؤلف في المصادر المتاحة لي حالياً. هذه معلومات عامة لا تُعد استشارة قانونية.", content="نص لا صلة له"))
    r = C.post(A + "/assistant/chat", json={"message": "ما مدة حماية حقوق المؤلف؟", "lang": "ar", "standalone": True}).json()
    assert r["fromKb"] is True and "خمسين" in r["answer"]


def test_no_fallback_for_out_of_scope_or_case_number_questions(monkeypatch):
    monkeypatch.setattr(dify, "chat", fake("لا أجد إجابة في المصادر.", content=""))
    r = C.post(A + "/assistant/chat", json={"message": "ما عاصمة فرنسا؟", "lang": "ar", "standalone": True}).json()
    assert not r.get("fromKb")


def test_stream_uses_same_query_and_fallback(monkeypatch):
    seen = {}

    def cs(query, conv=None, user="x", cancel=None, read_timeout=None):
        seen["q"] = query
        yield "delta", "لا أجد"
        yield "end", {"answer": "لا أجد المدة في المصادر.", "conversationId": "c9", "sources": [], "_content": "", "nodes": [], "llmMs": 1}
    monkeypatch.setattr(dify, "chat_stream", cs)
    ev = list(assistant.chat_stream("ما مدة حماية العلامة التجارية وكيف تُجدَّد؟", "ar", standalone=True))
    assert "مادة (20)" in seen["q"] and "أجب بالعربية" not in seen["q"]
    fin = ev[-1][1]
    assert fin["fromKb"] is True and "عشرة سنوات" in fin["answer"]


# ───────── تعثّر Dify (خطأ/بطء): نص المادة بدل «خطأ من خدمة المساعد» أو الانتظار الطويل ─────────
import json as _json, time as _time
from app import main as _main

Q20 = "ما مدة حماية العلامة التجارية وكيف تُجدَّد؟"


def _lines(r):
    return [_json.loads(x) for x in r.text.strip().splitlines()]


def test_dify_error_before_first_word_gives_article_text(monkeypatch):
    def cs(query, conv=None, user="x", cancel=None, read_timeout=None):
        raise dify.AssistantError("upstream", "500: boom")
        yield
    monkeypatch.setattr(dify, "chat_stream", cs)
    monkeypatch.setenv("DIFY_API_KEY", "k")
    ev = _lines(C.post(A + "/assistant/chat/stream", json={"message": Q20, "lang": "ar"}))
    fin = [x for x in ev if x["t"] == "final"][0]["data"]
    assert fin["fromKb"] and "عشرة سنوات" in fin["answer"] and fin["reason"].startswith("dify_upstream")


def test_dify_error_blocking_gives_article_text_but_bad_key_still_errors(monkeypatch):
    def boom(code):
        def _c(query, conversation_id=None, user="x"):
            raise dify.AssistantError(code, "x")
        return _c
    monkeypatch.setenv("DIFY_API_KEY", "k")
    monkeypatch.setattr(dify, "chat", boom("busy"))
    r = C.post(A + "/assistant/chat", json={"message": Q20, "lang": "ar", "standalone": True})
    assert r.status_code == 200 and r.json()["fromKb"]
    r = C.post(A + "/assistant/chat", json={"message": "ما عاصمة فرنسا؟", "lang": "ar", "standalone": True})
    assert r.status_code == 503                      # خارج النطاق: يبقى الخطأ ظاهراً
    monkeypatch.setattr(dify, "chat", boom("bad_key"))
    r = C.post(A + "/assistant/chat", json={"message": Q20, "lang": "ar", "standalone": True})
    assert r.status_code == 502                      # المفتاح الخاطئ لا يُخفى بنص المادة


def test_slow_dify_hits_soft_budget_and_returns_article_text(monkeypatch):
    def slow(query, conv=None, user="x", cancel=None, read_timeout=None):
        yield "stage", {"title": "LLM", "type": "llm", "state": "start"}
        _time.sleep(3)
        yield "end", {"answer": "x", "conversationId": "c", "sources": [], "_content": "", "nodes": [], "llmMs": 1}
    monkeypatch.setattr(dify, "chat_stream", slow)
    monkeypatch.setenv("DIFY_API_KEY", "k")
    monkeypatch.setattr(_main, "SOFT_BUDGET", 0.6)
    t = _time.time()
    ev = _lines(C.post(A + "/assistant/chat/stream", json={"message": Q20, "lang": "ar"}))
    assert _time.time() - t < 2.5
    fin = [x for x in ev if x["t"] == "final"][0]["data"]
    assert fin["fromKb"] and fin["reason"].startswith("dify_timeout")
    # سؤال خارج النطاق لا نص مادة له: ينتظر كالمعتاد (لا رجوع)
    monkeypatch.setattr(_main, "SOFT_BUDGET", 0.4)
    ev = _lines(C.post(A + "/assistant/chat/stream", json={"message": "ما عاصمة فرنسا؟", "lang": "ar"}))
    assert [x for x in ev if x["t"] == "final"][0]["data"]["answer"] == "x"


# ───────── نفاد حصة Gemini المجانية (الخطأ الحقيقي الذي ظهر في Dify) ─────────
def test_quota_text_is_recognised_and_falls_back_to_article_text(monkeypatch):
    msg = ("[gemini] You exceeded your current quota, please check your plan and billing details. "
           "Quota exceeded for metric: generate_content_free_tier_requests, limit: 20, model: gemini-3.6-flash")
    assert dify._code_for(msg) == "quota" and dify._code_for("model is overloaded") == "busy" and dify._code_for("boom") == "upstream"

    def cs(query, conv=None, user="x", cancel=None, read_timeout=None):
        raise dify.AssistantError(dify._code_for(msg), msg)
        yield
    monkeypatch.setattr(dify, "chat_stream", cs)
    monkeypatch.setenv("DIFY_API_KEY", "k")
    ev = _lines(C.post(A + "/assistant/chat/stream", json={"message": Q20, "lang": "ar"}))
    fin = [x for x in ev if x["t"] == "final"][0]["data"]
    assert fin["fromKb"] and fin["reason"].startswith("dify_quota")
    ev = _lines(C.post(A + "/assistant/chat/stream", json={"message": "مرحبا بك يا صديقي كيف حالك اليوم", "lang": "ar"}))
    err = [x for x in ev if x["t"] == "error"]
    assert err and err[0]["code"] == "quota"             # خارج النطاق: رسالة واضحة لا «خطأ عام»


def test_code_for_anthropic_errors():
    from app.ai import dify
    assert dify._code_for("Your credit balance is too low to access the Anthropic API") == "quota"
    assert dify._code_for('{"type":"rate_limit_error","message":"This request would exceed the rate limit"}') == "quota"
    assert dify._code_for('{"type":"overloaded_error","message":"Overloaded"}') == "busy"


def test_guard_keeps_line_structure():
    from app.ai.grounding import verify
    ans = "المقدمة.\n- بند أول (المادة 3).\n- بند ثان (المادة 99).\n- بند ثالث."
    v = verify(ans, "المادة 3 نص", "")
    assert v["answer"].split("\n") == ["المقدمة.", "- بند أول (المادة 3).", "- بند ثالث."]
    assert v["removed"] == 1


def test_cases_question_is_precedent_intent():
    from app.ai import kb
    assert kb._PREC_Q.search(kb.norm("ايش هي قضايا في العلامات التجارية؟"))


def test_suggestions_change_with_topic():
    from app.ai.suggest import suggest
    a = suggest("ما مدة حماية العلامة التجارية؟", "عشر سنوات", "ar", n=3)
    b = suggest("ما مدة حماية حقوق المؤلف؟", "حياة المؤلف وخمسين سنة", "ar", n=3)
    assert a and b and a != b
    assert all("مؤلف" not in q for q in a[:1]) and "مؤلف" in " ".join(b[:2])
    assert "ما مدة حماية العلامة التجارية؟" not in a


def test_chat_result_carries_suggestions(monkeypatch):
    from app.ai import assistant
    monkeypatch.setattr(assistant, "_chat", lambda *a, **k: {"answer": "عشر سنوات للعلامة التجارية", "sources": [], "guarded": False})
    r = assistant.chat("ما مدة حماية العلامة التجارية؟", "ar")
    assert r["suggestions"] and isinstance(r["suggestions"][0], str)
