import csv, io, json, queue, threading, time
from contextlib import asynccontextmanager
from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, PlainTextResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from . import db, service, watch
from .ai import assistant, dify
from . import config
from .config import LOGO_DIR, MAX_CSV_BYTES, SOUND_DIR, WEB_DIR
from .engines import audio_engine, logo_engine
from .engines.name_engine import NICE

@asynccontextmanager
async def lifespan(_):
    db.init()
    yield


app = FastAPI(title="Raqeeb API", version="0.1.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
API = "/api/v1"


class AnalysisIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    niceClass: int | None = None


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=600)
    lang: str = Field("ar", pattern="^(ar|en)$")
    conversationId: str | None = None
    standalone: bool = False


class ExplainIn(BaseModel):
    lang: str = Field("ar", pattern="^(ar|en)$")
    refresh: bool = False


ERR_HTTP = {"not_configured": 503, "bad_key": 502, "busy": 503, "quota": 503, "timeout": 504, "network": 502, "upstream": 502}


def _ai_call(fn, *a):
    try:
        return fn(*a)
    except dify.AssistantError as e:
        raise HTTPException(ERR_HTTP.get(e.code, 502), {"code": e.code, "detail": e.detail})


class MarkIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    cls: int
    owner: str = ""
    status: str = ""
    filing_date: str = ""


def _check_cls(c):
    if c is not None and c not in NICE:
        raise HTTPException(422, f"unknown class {c}")


@app.get(API + "/health")
def health():
    return {"ok": True, "marks": db.q("SELECT COUNT(*) n FROM marks")[0]["n"]}


@app.get(API + "/meta/classes")
def classes():
    return service.classes()


@app.post(API + "/analyses")
def create_analysis(a: AnalysisIn):
    _check_cls(a.niceClass)
    return service.analyze_name(a.name, a.niceClass)


_MEDIA_ERR = {"logo_invalid": "الملف ليس صورة صالحة", "logo_too_large": "حجم الشعار يتجاوز 5MB", "logo_small": "الصورة صغيرة جداً (16px على الأقل)",
              "audio_too_large": "حجم الملف الصوتي يتجاوز 10MB", "audio_format": "صيغة غير مدعومة بدون ffmpeg — استخدم WAV", "audio_invalid": "الملف الصوتي غير صالح",
              "audio_short": "المقطع أقصر من ثانية", "audio_silent": "المقطع صامت"}


def _media(fn, *a):
    try:
        return fn(*a)
    except ValueError as e:
        code = str(e)
        raise HTTPException(422, {"code": code, "detail": _MEDIA_ERR.get(code, code)})


@app.post(API + "/analyses/full")
async def create_analysis_full(name: str = Form(..., min_length=1, max_length=120), niceClass: int | None = Form(None),
                               logo: UploadFile | None = File(None), audio: UploadFile | None = File(None)):
    _check_cls(niceClass)
    lb = await logo.read() if logo and logo.filename else None
    ab = await audio.read() if audio and audio.filename else None
    return _media(service.analyze_name, name, niceClass, lb, ab)


@app.get(API + "/analyses")
def list_analyses(limit: int = 50):
    return [{k: r[k] for k in ("id", "created_at", "name", "cls", "score", "level")}
            for r in db.q("SELECT * FROM analyses ORDER BY created_at DESC, rowid DESC LIMIT ?", (min(limit, 200),))]


@app.get(API + "/analyses/{aid}")
def get_analysis(aid: str):
    r = db.q("SELECT body FROM analyses WHERE id=?", (aid,))
    if not r:
        raise HTTPException(404, "not found")
    return json.loads(r[0]["body"])


@app.delete(API + "/analyses/{aid}", status_code=204)
def del_analysis(aid: str):
    db.run("DELETE FROM analyses WHERE id=?", (aid,))


@app.get(API + "/registry")
def registry(q: str = "", cls: int | None = None, page: int = Query(1, ge=1), size: int = Query(20, ge=1, le=100)):
    where, args = ["1=1"], []
    if q.strip():
        where.append("(name LIKE ? OR owner LIKE ?)"); args += [f"%{q.strip()}%"] * 2
    if cls:
        where.append("cls=?"); args.append(cls)
    w = " AND ".join(where)
    total = db.q(f"SELECT COUNT(*) n FROM marks WHERE {w}", args)[0]["n"]
    items = db.q(f"SELECT * FROM marks WHERE {w} ORDER BY id DESC LIMIT ? OFFSET ?", args + [size, (page - 1) * size])
    return {"total": total, "page": page, "size": size, "items": items}


@app.post(API + "/registry", status_code=201)
def add_mark(m: MarkIn):
    _check_cls(m.cls)
    i = db.run("INSERT INTO marks(name,cls,owner,status,filing_date,demo) VALUES(?,?,?,?,?,0)", (m.name.strip(), m.cls, m.owner, m.status, m.filing_date))
    return {"id": i}


@app.delete(API + "/registry/{mid}", status_code=204)
def del_mark(mid: int):
    db.run("DELETE FROM marks WHERE id=?", (mid,))
    (LOGO_DIR / f"{mid}.png").unlink(missing_ok=True)


@app.post(API + "/registry/{mid}/logo")
async def set_logo(mid: int, file: UploadFile = File(...)):
    if not db.q("SELECT 1 FROM marks WHERE id=?", (mid,)):
        raise HTTPException(404, "not found")
    raw = await file.read()
    feat = _media(logo_engine.features, raw)
    thumb = _media(logo_engine.thumbnail, raw)
    LOGO_DIR.mkdir(parents=True, exist_ok=True)
    (LOGO_DIR / f"{mid}.png").write_bytes(thumb)
    db.run("UPDATE marks SET logo_feat=?, logo_file=? WHERE id=?", (json.dumps(feat), f"{mid}.png", mid))
    return {"ok": True}


@app.get(API + "/registry/{mid}/logo")
def get_logo(mid: int):
    f = LOGO_DIR / f"{mid}.png"
    if not f.exists():
        raise HTTPException(404, "no logo")
    return FileResponse(f, media_type="image/png", headers={"Cache-Control": "max-age=300"})


@app.get(API + "/sounds")
def list_sounds():
    return db.q("SELECT id,title,owner,cls,status,demo FROM sound_marks ORDER BY id DESC")


@app.post(API + "/sounds", status_code=201)
async def add_sound(title: str = Form(..., min_length=1, max_length=120), owner: str = Form(""), cls: int = Form(35), file: UploadFile = File(...)):
    _check_cls(cls)
    raw = await file.read()
    fp = _media(audio_engine.fingerprint, raw)
    SOUND_DIR.mkdir(parents=True, exist_ok=True)
    i = db.run("INSERT INTO sound_marks(title,owner,audio_file,fingerprint,cls,demo,status) VALUES(?,?,?,?,?,0,'')", (title.strip(), owner[:120], "", json.dumps(fp), cls))
    (SOUND_DIR / f"{i}.bin").write_bytes(raw)
    db.run("UPDATE sound_marks SET audio_file=? WHERE id=?", (f"{i}.bin", i))
    return {"id": i}


@app.delete(API + "/sounds/{sid}", status_code=204)
def del_sound(sid: int):
    db.run("DELETE FROM sound_marks WHERE id=?", (sid,))
    for ext in ("wav", "bin"):
        (SOUND_DIR / f"{sid}.{ext}").unlink(missing_ok=True)


@app.get(API + "/sounds/{sid}/audio")
def get_sound(sid: int):
    for ext, mt in (("wav", "audio/wav"), ("bin", "application/octet-stream")):
        f = SOUND_DIR / f"{sid}.{ext}"
        if f.exists():
            return FileResponse(f, media_type=mt)
    raise HTTPException(404, "no audio")


@app.get(API + "/demo/logo.png")
def demo_logo(kind: int = Query(0, ge=0, le=11), variant: str = "same"):
    """شعار تجريبي مولَّد لتجربة الفحص: variant=same|rot|small|recolor|other."""
    from . import demo_assets as D
    kw = {"same": {}, "rot": {"rot": 6}, "small": {"scale": .8}, "recolor": {"color": (200, 40, 50)}, "other": {}}.get(variant, {})
    k = (kind + 5) % 12 if variant == "other" else kind
    return Response(D.logo_png(k, **kw), media_type="image/png")


@app.get(API + "/demo/sound.wav")
def demo_sound(i: int = Query(0, ge=0, le=5), variant: str = "same"):
    from . import demo_assets as D
    kw = {"same": {}, "transpose": {"transpose": 3}, "timbre": {"timbre": 1}, "noisy": {"noise": .15}}.get(variant, {})
    return Response(D.melody_wav(D.N(D.JINGLES[i]), **kw), media_type="audio/wav")


@app.get(API + "/registry/template", response_class=PlainTextResponse)
def template():
    return PlainTextResponse("﻿name,cls,owner,status,filing_date\nExample Mark,35,Example Co.,مسجلة,2024-05-01\n",
                             headers={"Content-Disposition": "attachment; filename=raqeeb_registry_template.csv"}, media_type="text/csv")


@app.post(API + "/registry/import")
async def import_csv(file: UploadFile = File(...)):
    raw = await file.read()
    if len(raw) > MAX_CSV_BYTES:
        raise HTTPException(413, "file too large")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise HTTPException(422, "file must be UTF-8")
    rd = csv.DictReader(io.StringIO(text))
    if not rd.fieldnames or not {"name", "cls"} <= {f.strip() for f in rd.fieldnames}:
        raise HTTPException(422, "columns required: name, cls")
    ok, bad = [], []
    for n, r in enumerate(rd, start=2):
        r = {(k or "").strip(): (v or "").strip() for k, v in r.items()}
        try:
            c = int(r["cls"])
            if not r["name"] or c not in NICE:
                raise ValueError
        except (ValueError, KeyError):
            bad.append({"row": n, "name": r.get("name", ""), "cls": r.get("cls", "")}); continue
        ok.append((r["name"][:120], c, r.get("owner", "")[:120], r.get("status", "")[:40], r.get("filing_date", "")[:20]))
    db.many("INSERT INTO marks(name,cls,owner,status,filing_date,demo) VALUES(?,?,?,?,?,0)", ok)
    return {"imported": len(ok), "skipped": len(bad), "errors": bad[:20]}


@app.get(API + "/assistant/status")
def assistant_status():
    d = config.env_diag()
    return {"configured": dify.configured(), "hint": d["hint"], "envPath": d["env_path"], "envFile": d["env_file"]}


@app.post(API + "/assistant/chat")
def assistant_chat(c: ChatIn):
    return _ai_call(assistant.chat, c.message, c.lang, c.conversationId, c.standalone)


STREAM_DEADLINE = float(__import__("os").environ.get("RAQEEB_STREAM_DEADLINE", "40"))   # ثوانٍ: نقطع قبل أن يقطع النفق/الوسيط الاتصال (≈60ث) ونعطي رسالة واضحة
SOFT_BUDGET = float(__import__("os").environ.get("RAQEEB_SOFT_BUDGET", "14"))        # إن لم تبدأ الإجابة خلال هذه المدة نعرض نص المادة فوراً بدل الانتظار
PING_EVERY = 3            # نبضة كل 3 ثوانٍ كي لا يُغلق وسيط ما الاتصال الصامت


@app.post(API + "/assistant/chat/stream")
def assistant_chat_stream(c: ChatIn):
    if not dify.configured():
        raise HTTPException(503, {"code": "not_configured"})
    q: "queue.Queue" = queue.Queue()
    cancel = threading.Event()

    def work():
        try:
            for kind, val in assistant.chat_stream(c.message, c.lang, c.conversationId, c.standalone, cancel):
                q.put((kind, val))
        except dify.AssistantError as e:
            q.put(("error", {"code": e.code, "detail": e.detail}))
        except Exception as e:  # أي عطل غير متوقع يظهر برسالة واضحة بدل انقطاع صامت
            import logging
            logging.getLogger("raqeeb.ai").exception("stream failed")
            q.put(("error", {"code": "upstream", "detail": repr(e)[:200]}))
        q.put(("done", None))

    threading.Thread(target=work, daemon=True).start()

    def gen():
        t0, started = time.time(), False
        while True:
            if not started and time.time() - t0 > SOFT_BUDGET:
                fb = assistant.local_fallback(c.message, c.lang, "timeout", f"no first word within {SOFT_BUDGET:g}s")
                if fb:
                    cancel.set()
                    yield json.dumps({"t": "final", "data": fb}, ensure_ascii=False) + "\n"
                    return
            try:
                kind, val = q.get(timeout=min(PING_EVERY, 1.0) if not started else PING_EVERY)
            except queue.Empty:
                if time.time() - t0 > STREAM_DEADLINE:
                    cancel.set()
                    yield json.dumps({"t": "error", "code": "timeout", "detail": f"no answer within {STREAM_DEADLINE}s"}, ensure_ascii=False) + "\n"
                    return
                yield json.dumps({"t": "ping"}) + "\n"
                continue
            if kind == "done":
                return
            if kind == "error":
                yield json.dumps({"t": "error", **val}, ensure_ascii=False) + "\n"
                return
            started = started or kind == "delta"
            yield json.dumps({"t": kind, ("text" if kind == "delta" else "data"): val}, ensure_ascii=False) + "\n"
    return StreamingResponse(gen(), media_type="application/x-ndjson", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.post(API + "/assistant/diag")
def assistant_diag():
    return dify.diag()


@app.post(API + "/analyses/{aid}/explain")
def explain_analysis(aid: str, e: ExplainIn):
    r = db.q("SELECT body FROM analyses WHERE id=?", (aid,))
    if not r:
        raise HTTPException(404, "not found")
    rep = json.loads(r[0]["body"])
    if rep.get("ai") and rep["ai"].get("lang") == e.lang and not e.refresh:
        return rep["ai"]
    ex = _ai_call(assistant.explain, rep, e.lang)
    ex["lang"] = e.lang
    rep["ai"] = {"answer": ex["answer"], "guarded": ex["guarded"], "sources": ex["sources"], "lang": e.lang}
    db.run("UPDATE analyses SET body=? WHERE id=?", (json.dumps(rep, ensure_ascii=False), aid))
    return rep["ai"]


class WatchIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    niceClass: int | None = None
    threshold: int = Field(watch.DEFAULT_THRESHOLD, ge=30, le=95)


@app.get(API + "/watches")
def watches():
    return watch.list_watches()


@app.post(API + "/watches", status_code=201)
def add_watch(w: WatchIn):
    _check_cls(w.niceClass)
    return watch.add_watch(w.name, w.niceClass, w.threshold)


@app.delete(API + "/watches/{wid}", status_code=204)
def del_watch(wid: str):
    watch.delete_watch(wid)


@app.post(API + "/watches/scan")
def scan_watches():
    return {"new_alerts": watch.scan()}


@app.get(API + "/feed")
def feed(limit: int = Query(30, ge=1, le=200)):
    return {"total": db.q("SELECT COUNT(*) n FROM feed_items")[0]["n"],
            "items": db.q("SELECT * FROM feed_items ORDER BY published_at DESC, id DESC LIMIT ?", (limit,))}


@app.post(API + "/feed/simulate")
def feed_simulate(n: int = Query(12, ge=1, le=60)):
    return watch.simulate(n)


@app.post(API + "/feed/import")
async def feed_import(file: UploadFile = File(...)):
    raw = await file.read()
    if len(raw) > MAX_CSV_BYTES:
        raise HTTPException(413, "file too large")
    try:
        return watch.import_feed(raw.decode("utf-8-sig"), "csv")
    except UnicodeDecodeError:
        raise HTTPException(422, "file must be UTF-8")
    except ValueError as e:
        raise HTTPException(422, str(e))


@app.delete(API + "/feed", status_code=204)
def feed_clear():
    db.run("DELETE FROM feed_items")


@app.get(API + "/feed/template", response_class=PlainTextResponse)
def feed_template():
    return PlainTextResponse("\ufeffname,cls,owner,published_at\nExample Mark,35,Example Co.,2026-11-01\n",
                             headers={"Content-Disposition": "attachment; filename=raqeeb_feed_template.csv"}, media_type="text/csv")


@app.get(API + "/alerts")
def alerts(unread: bool = False):
    return watch.list_alerts(unread)


@app.get(API + "/alerts/count")
def alerts_count():
    return {"unread": db.q("SELECT COUNT(*) n FROM alerts WHERE read=0")[0]["n"]}


@app.post(API + "/alerts/read-all", status_code=204)
def alerts_read_all():
    db.run("UPDATE alerts SET read=1")


@app.post(API + "/alerts/{aid}/read", status_code=204)
def alert_read(aid: str, read: bool = True):
    db.run("UPDATE alerts SET read=? WHERE id=?", (1 if read else 0, aid))


@app.get(API + "/dashboard")
def dashboard():
    a = db.q("SELECT level, COUNT(*) n FROM analyses GROUP BY level")
    lv = {r["level"]: r["n"] for r in a}
    return {"marks": db.q("SELECT COUNT(*) n FROM marks")[0]["n"], "analyses": sum(lv.values()),
            "high": lv.get("high", 0), "medium": lv.get("medium", 0), "low": lv.get("low", 0),
            "recent": [{k: r[k] for k in ("id", "created_at", "name", "cls", "score", "level")}
                       for r in db.q("SELECT * FROM analyses ORDER BY created_at DESC, rowid DESC LIMIT 5")]}


app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")
