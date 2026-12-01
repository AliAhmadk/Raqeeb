"""بيانات تجريبية مولَّدة برمجياً (شعارات + أصوات) لأغراض العرض والاختبار فقط — ليست علامات حقيقية."""
import io, math, random, struct, wave
from PIL import Image, ImageDraw

PAL = [(20, 60, 120), (200, 40, 50), (30, 140, 90), (240, 170, 20), (110, 50, 150), (20, 20, 20), (0, 150, 170), (230, 90, 30)]


def logo_png(kind: int, color=None, rot=0.0, scale=1.0, size=256, noise=0, bg=(255, 255, 255)) -> bytes:
    """kind 0..11: أشكال مختلفة. rot/scale/noise لتوليد 'نسخ مشابهة'."""
    col = color or PAL[kind % len(PAL)]
    S = size * 2
    im = Image.new("RGB", (S, S), bg); d = ImageDraw.Draw(im); c = S // 2; r = int(S * 0.34 * scale)
    k = kind % 12
    if k == 0:   d.ellipse([c-r, c-r, c+r, c+r], fill=col); d.ellipse([c-r//2, c-r//2, c+r//2, c+r//2], fill=bg)
    elif k == 1: d.polygon([(c, c-r), (c+r, c+r), (c-r, c+r)], fill=col)
    elif k == 2: d.rectangle([c-r, c-r//2, c+r, c+r//2], fill=col); d.rectangle([c-r//3, c-r, c+r//3, c+r], fill=col)
    elif k == 3: d.polygon([(c + r*math.cos(a*math.pi/5 - math.pi/2) * (1 if a % 2 == 0 else .45), c + r*math.sin(a*math.pi/5 - math.pi/2) * (1 if a % 2 == 0 else .45)) for a in range(10)], fill=col)
    elif k == 4: d.polygon([(c + r*math.cos(a*math.pi/3), c + r*math.sin(a*math.pi/3)) for a in range(6)], fill=col)
    elif k == 5: d.pieslice([c-r, c-r, c+r, c+r], 30, 330, fill=col)
    elif k == 6: d.ellipse([c-r, c-r//2, c+r, c+r//2], fill=col); d.ellipse([c-r//2, c-r, c+r//2, c+r], fill=col)
    elif k == 7: d.polygon([(c-r, c-r), (c+r, c-r), (c, c+r)], fill=col); d.ellipse([c-r//4, c-r//2, c+r//4, c-r//6], fill=bg)
    elif k == 8:
        for i in range(3): d.rectangle([c-r+i*(r*2//3), c-r+i*r//2, c-r+i*(r*2//3)+r//2, c+r], fill=col)
    elif k == 9:  d.arc([c-r, c-r, c+r, c+r], 20, 340, fill=col, width=r//3); d.ellipse([c-r//6, c-r//6, c+r//6, c+r//6], fill=col)
    elif k == 10: d.polygon([(c, c-r), (c+r, c), (c, c+r), (c-r, c)], fill=col); d.polygon([(c, c-r//2), (c+r//2, c), (c, c+r//2), (c-r//2, c)], fill=bg)
    else:         d.rectangle([c-r, c-r, c+r, c+r], outline=col, width=r//4); d.line([c-r, c+r, c+r, c-r], fill=col, width=r//5)
    im = im.rotate(rot, resample=Image.BICUBIC, fillcolor=bg).resize((size, size), Image.LANCZOS)
    if noise:
        rnd = random.Random(7); px = im.load()
        for _ in range(size * size // 12):
            x, y = rnd.randrange(size), rnd.randrange(size); v = rnd.randint(-noise, noise)
            p = px[x, y]; px[x, y] = tuple(max(0, min(255, q + v)) for q in p)
    b = io.BytesIO(); im.save(b, "PNG"); return b.getvalue()


# ───────── أصوات ─────────
SR = 8000
_NOTE = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}


def _freq(semi: int) -> float:
    return 261.63 * 2 ** (semi / 12)


def melody_wav(notes: list[tuple[int, float]], transpose=0, timbre=0, tempo=1.0, noise=0.0, sr=SR) -> bytes:
    """notes: [(نصف-نغمة نسبةً إلى C4، المدة بالثواني)]"""
    rnd = random.Random(3); out = []
    for semi, dur in notes:
        n = int(sr * dur / tempo); f = _freq(semi + transpose)
        for i in range(n):
            t = i / sr; env = min(1, i / (0.01 * sr)) * min(1, (n - i) / (0.05 * sr))
            if timbre == 0:   v = math.sin(2 * math.pi * f * t) + .4 * math.sin(4 * math.pi * f * t)
            elif timbre == 1: v = math.sin(2 * math.pi * f * t) + .5 * math.sin(6 * math.pi * f * t) + .25 * math.sin(10 * math.pi * f * t)
            else:             v = 1.0 if math.sin(2 * math.pi * f * t) > 0 else -1.0
            out.append(env * v * 0.35 + (rnd.uniform(-noise, noise) if noise else 0))
    pcm = b"".join(struct.pack("<h", int(max(-1, min(1, x)) * 32000)) for x in out)
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr); w.writeframes(pcm)
    return b.getvalue()


def N(s: str) -> list[tuple[int, float]]:
    """'C.4 E.4 G.8' → نغمات؛ المدة = 1/رقم ثانية×2"""
    out = []
    for tok in s.split():
        n, d = tok.split("."); out.append((_NOTE[n[0]] + (12 if n.endswith("'") else 0), 2 / int(d)))
    return out


JINGLES = [
    "C.4 E.4 G.4 E.4 C.2 G.4 A.4 G.2",
    "E.4 E.4 F.4 G.4 G.4 F.4 E.4 D.2",
    "G.4 G.4 C'.2 B.4 A.4 G.4 F.4 E.2",
    "C.8 D.8 E.8 F.8 G.4 G.4 A.8 G.8 F.4 E.2",
    "A.4 C'.4 A.4 E.4 F.4 E.4 D.4 C.2",
    "D.4 F.4 A.4 F.4 D.2 A.4 C'.4 A.2",
]
DEMO_SOUND_TITLES = ["نغمة الأفق (تجريبي)", "رنّة الواحة (تجريبي)", "لحن الريادة (تجريبي)", "مقطع المنارة (تجريبي)", "جنغل الندى (تجريبي)", "إيقاع الحصن (تجريبي)"]
