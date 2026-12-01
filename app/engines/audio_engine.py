"""تشابه العلامات الصوتية (مقاطع قصيرة حتى 30 ثانية). تبعيات خفيفة: numpy + scipy، و ffmpeg اختياري لغير WAV.
بصمتان: (1) كوكبة قمم الطيف (تُلتقط إعادة التسجيل/الضغط/الضجيج) (2) الخط اللحني بالفواصل بين النغمات (يلتقط نفس اللحن بمفتاح/آلة مختلفة).
حدود معروفة: لحن أحادي الصوت أساساً؛ لا يلتقط تغيّر الإيقاع الكبير؛ ليس بديلاً عن تقدير مختص."""
import io, shutil, subprocess
import numpy as np
from scipy import signal
from scipy.io import wavfile
from scipy.ndimage import maximum_filter

SR = 8000
MAX_BYTES = 10 * 1024 * 1024
MAX_SEC = 30
NFFT, HOP = 512, 128


def decode(data: bytes) -> np.ndarray:
    if not data or len(data) > MAX_BYTES:
        raise ValueError("audio_too_large")
    x = None; sr = SR
    if data[:4] == b"RIFF":
        try:
            sr, x = wavfile.read(io.BytesIO(data))
        except Exception:
            x = None
    if x is None:
        ff = shutil.which("ffmpeg")
        if not ff:
            raise ValueError("audio_format")
        p = subprocess.run([ff, "-v", "error", "-i", "pipe:0", "-t", str(MAX_SEC), "-ac", "1", "-ar", str(SR), "-f", "wav", "pipe:1"],
                           input=data, capture_output=True, timeout=30)
        if p.returncode or not p.stdout:
            raise ValueError("audio_invalid")
        sr, x = wavfile.read(io.BytesIO(p.stdout))
    x = np.asarray(x)
    if x.ndim > 1:
        x = x.mean(axis=1)
    if x.dtype.kind in "iu":
        x = x.astype(np.float32) / max(1, np.iinfo(x.dtype).max if x.dtype.kind == "i" else 128)
    x = x.astype(np.float32)
    if sr != SR:
        g = np.gcd(int(sr), SR); x = signal.resample_poly(x, SR // g, int(sr) // g).astype(np.float32)
    x = x[: SR * MAX_SEC]
    if len(x) < SR * 1.0:
        raise ValueError("audio_short")
    pk = np.abs(x).max()
    if pk < 1e-4:
        raise ValueError("audio_silent")
    return x / pk


def _spec(x):
    f, t, S = signal.stft(x, SR, nperseg=NFFT, noverlap=NFFT - HOP, boundary=None)
    return f, np.abs(S)


def _hashes(S) -> list:
    L = np.log1p(S * 50)
    mx = maximum_filter(L, size=(9, 9))
    thr = L.mean() + 0.8 * L.std()
    fi, ti = np.where((L == mx) & (L > thr))
    order = np.argsort(ti, kind="stable"); fi, ti = fi[order], ti[order]
    out = []
    for i in range(len(ti)):
        j = i + 1; n = 0
        while j < len(ti) and ti[j] - ti[i] <= 40 and n < 5:
            dt = ti[j] - ti[i]
            if dt >= 2:
                out.append([int(fi[i]) * 65536 + int(fi[j]) * 256 + int(dt), int(ti[i])]); n += 1
            j += 1
    return out[:4000]


def _melody(f, S) -> list:
    """تسلسل الفواصل (نصف نغمة 0..11) بين النغمات المتعاقبة."""
    band = (f >= 180) & (f <= 1800)
    fb, Sb = f[band], S[band]
    frames = Sb.shape[1]; step = 12                         # ≈ 0.19 ث للإطار
    pcs = []
    for a in range(0, frames - step + 1, step):
        seg = Sb[:, a:a + step].mean(axis=1)
        if seg.max() < 0.02 * S.max():
            pcs.append(-1); continue
        pk = fb[int(seg.argmax())]
        pcs.append(int(round(12 * np.log2(pk / 261.63))) % 12)
    notes = []
    for pc in pcs:
        if pc >= 0 and (not notes or notes[-1][0] != pc):
            notes.append([pc, 1])
        elif pc >= 0:
            notes[-1][1] += 1
    seq = [n[0] for n in notes]
    return [int((b - a) % 12) for a, b in zip(seq, seq[1:])]


def fingerprint(data: bytes) -> dict:
    x = decode(data); f, S = _spec(x)
    return {"v": 1, "dur": round(len(x) / SR, 1), "hash": _hashes(S), "mel": _melody(f, S)}


def _hash_score(a: list, b: list) -> float:
    """تصويت على فرق الزمن. تسامح: الهاش يُقبل بفرق ±1 في فارق الزمن وفرق الزمن الكلي يُجمَّع في نافذة ±2 (يتحمّل القصّ وإعادة الترميز)."""
    if not a or not b:
        return 0.0
    idx = {}
    for h, t in b:
        idx.setdefault(h, []).append(t)
    offs = {}
    for h, t in a:
        for d in (0, 1, -1):
            for tb in idx.get(h + d, ()):
                offs[tb - t] = offs.get(tb - t, 0) + 1
    if not offs:
        return 0.0
    best = max(sum(offs.get(o + k, 0) for k in range(-2, 3)) for o in offs)
    ratio = best / max(1, min(len(a), len(b)))
    if best < min(12, max(3, int(0.5 * min(len(a), len(b))))):
        return 0.0
    return max(0.0, min(1.0, (ratio - 0.25) / 0.5))   # ما دون 0.25 تطابق عرضي بين مقطعين مختلفين


def _lev(a, b) -> int:
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        cur = [i]
        for j, y in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (x != y)))
        prev = cur
    return prev[-1]


def _mel_score(a: list, b: list) -> float:
    if len(a) < 4 or len(b) < 4:
        return 0.0
    n = max(len(a), len(b))
    s = 1.0 - _lev(a, b) / n
    return max(0.0, (s - 0.35) / 0.65)                       # قياس: ما دون 0.35 عشوائي


def similarity(a: dict, b: dict) -> dict:
    h = _hash_score(a["hash"], b["hash"]); m = _mel_score(a["mel"], b["mel"])
    return {"sim": round(max(h, 0.9 * m), 4), "hash": round(h, 3), "melody": round(m, 3)}


def rank(query: dict, items: list[dict], k: int = 5, floor: float = 0.30) -> list[dict]:
    out = []
    for it in items:
        r = similarity(query, it["feat"])
        if r["sim"] >= floor:
            out.append({**{x: it[x] for x in it if x != "feat"}, **r})
    out.sort(key=lambda x: -x["sim"])
    return out[:k]
