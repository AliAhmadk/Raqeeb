"""عميل Dify (chat-messages، وضع blocking). لم يُختبر على حسابك بعد: شغّل scripts/check_dify.py أولاً."""
import json, time
import httpx
from .. import config


_QUOTA = ("quota", "resource_exhausted", "per day", "rate-limit", "rate_limit", "rate limit", "billing details",
          "exceeded your current", "credit balance", "insufficient_quota", "too many requests")


def _code_for(text: str, default: str = "upstream") -> str:
    """نصوص أخطاء Gemini/Claude/Dify → رمز مفهوم: quota (انتهت الحصة اليومية/الشهرية) أو busy (ازدحام) أو الافتراضي."""
    t = (text or "").lower()
    if any(k in t for k in _QUOTA):
        return "quota"
    if "overload" in t or "demand" in t or "unavailable" in t:
        return "busy"
    return default


class AssistantError(Exception):
    def __init__(self, code: str, detail: str = ""):
        super().__init__(code)
        self.code, self.detail = code, detail


def configured() -> bool:
    return bool(config.DIFY_API_KEY())


def chat(query: str, conversation_id: str | None = None, user: str = "raqeeb-web") -> dict:
    if not configured():
        raise AssistantError("not_configured")
    body = {"inputs": {}, "query": query, "response_mode": "blocking", "user": user}
    if conversation_id:
        body["conversation_id"] = conversation_id
    try:
        r = httpx.post(f"{config.DIFY_BASE_URL()}/chat-messages", json=body, timeout=config.DIFY_TIMEOUT,
                       headers={"Authorization": f"Bearer {config.DIFY_API_KEY()}"})
    except httpx.TimeoutException:
        raise AssistantError("timeout")
    except httpx.HTTPError as e:
        raise AssistantError("network", str(e))
    if r.status_code == 401:
        raise AssistantError("bad_key")
    if r.status_code >= 400:
        raise AssistantError(_code_for(r.text, "busy" if r.status_code == 429 else "upstream"), f"{r.status_code}: {r.text[:300]}")
    try:
        j = r.json()
    except ValueError:
        raise AssistantError("upstream", "non-JSON reply: " + r.text[:200])
    out = _pack(j.get("answer"), j.get("conversation_id"), j.get("metadata"))
    out["nodes"] = []
    return out


def _pack(answer, conv, meta):
    meta = meta or {}
    res = meta.get("retriever_resources") or []
    return {"answer": (answer or "").strip(), "conversationId": conv,
            "sources": [{"title": x.get("document_name") or "", "snippet": (x.get("content") or "")[:400]} for x in res[:4]],
            "_content": " ".join((x.get("content") or "") for x in res),
            "llmMs": int(float((meta.get("usage") or {}).get("latency") or 0) * 1000)}


def chat_stream(query: str, conversation_id: str | None = None, user: str = "raqeeb-web", cancel=None, read_timeout: float | None = None):
    """مولّد: ('stage', dict) أثناء عقد Chatflow، ('delta', نص) للإجابة، ثم ('end', dict)."""
    if not configured():
        raise AssistantError("not_configured")
    body = {"inputs": {}, "query": query, "response_mode": "streaming", "user": user}
    if conversation_id:
        body["conversation_id"] = conversation_id
    parts, conv, meta, nodes = [], conversation_id, {}, []
    tmo = httpx.Timeout(connect=10, read=read_timeout or config.DIFY_TIMEOUT, write=10, pool=10)
    try:
        with httpx.stream("POST", f"{config.DIFY_BASE_URL()}/chat-messages", json=body, timeout=tmo,
                          headers={"Authorization": f"Bearer {config.DIFY_API_KEY()}"}) as r:
            if r.status_code == 401:
                raise AssistantError("bad_key")
            if r.status_code >= 400:
                txt = r.read().decode("utf-8", "ignore")
                raise AssistantError(_code_for(txt, "busy" if r.status_code == 429 else "upstream"), f"{r.status_code}: {txt[:300]}")
            for line in r.iter_lines():
                if cancel is not None and cancel.is_set():
                    return
                if not line.startswith("data:"):
                    continue
                try:
                    j = json.loads(line[5:].strip())
                except ValueError:
                    continue
                conv = j.get("conversation_id") or conv
                ev = j.get("event")
                d = j.get("data") or {}
                if ev == "node_started":
                    yield "stage", {"title": d.get("title") or "", "type": d.get("node_type") or "", "state": "start"}
                elif ev == "node_finished":
                    ms = int(float(d.get("elapsed_time") or 0) * 1000)
                    nodes.append({"title": d.get("title") or "", "type": d.get("node_type") or "", "ms": ms})
                    yield "stage", {"title": d.get("title") or "", "type": d.get("node_type") or "", "state": "done", "ms": ms}
                elif ev in ("message", "agent_message") and j.get("answer"):
                    parts.append(j["answer"])
                    yield "delta", j["answer"]
                elif ev == "message_end":
                    meta = j.get("metadata") or {}
                elif ev == "error":
                    m = str(j.get("message") or j)
                    raise AssistantError(_code_for(m), m[:300])
    except httpx.TimeoutException:
        raise AssistantError("timeout")
    except httpx.HTTPError as e:
        raise AssistantError("network", str(e))
    out = _pack("".join(parts), conv, meta)
    out["nodes"] = nodes
    yield "end", out


def diag(query: str = "ما مدة حماية العلامة التجارية؟") -> dict:
    """فحص سريع لزمن Dify مرحلةً مرحلة (لا يمرّ على الحارس ولا الذاكرة المؤقتة)."""
    out = {"ok": False, "parametersMs": None, "firstEventMs": None, "ttftMs": None, "totalMs": None, "nodes": [], "error": "", "verdict": ""}
    if not configured():
        out.update(error="not_configured", verdict="not_configured")
        return out
    t0 = time.time()
    try:
        r = httpx.get(f"{config.DIFY_BASE_URL()}/parameters", headers={"Authorization": f"Bearer {config.DIFY_API_KEY()}"}, timeout=10)
        out["parametersMs"] = int((time.time() - t0) * 1000)
        if r.status_code == 401:
            out.update(error="bad_key", verdict="bad_key")
            return out
    except httpx.HTTPError as e:
        out.update(error="network", verdict="network", detail=str(e)[:200])
        return out
    t1 = time.time()
    try:
        for kind, val in chat_stream(query, None, "raqeeb-diag", read_timeout=40):
            if out["firstEventMs"] is None:
                out["firstEventMs"] = int((time.time() - t1) * 1000)
            if kind == "delta" and out["ttftMs"] is None:
                out["ttftMs"] = int((time.time() - t1) * 1000)
            if kind == "end":
                out["nodes"] = val.get("nodes", [])
                out["answerChars"] = len(val.get("answer", ""))
        out["ok"] = True
    except AssistantError as e:
        out["error"] = e.code
        out["detail"] = e.detail
    out["totalMs"] = int((time.time() - t1) * 1000)
    llm = max([n["ms"] for n in out["nodes"] if n["type"] == "llm"] or [0])
    kb = max([n["ms"] for n in out["nodes"] if "knowledge" in n["type"]] or [0])
    if out["error"] in ("timeout",) and out["firstEventMs"] is None:
        out["verdict"] = "no_response"
    elif out["error"]:
        out["verdict"] = out["error"]
    elif llm > 8000 or (out["ttftMs"] or 0) > 9000:
        out["verdict"] = "slow_llm"
    elif kb > 3000:
        out["verdict"] = "slow_retrieval"
    elif out["totalMs"] > 12000:
        out["verdict"] = "slow_other"
    else:
        out["verdict"] = "ok"
    return out
