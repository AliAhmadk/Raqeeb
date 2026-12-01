"""اختبار شامل للشات على خادمك المحلي: الزمن + الرفض + سلامة الإجابة.
التشغيل (والخادم شغّال):   python3 scripts/chat_test.py
لتسخين الإجابات قبل العرض:   python3 scripts/chat_test.py --warm
"""
import argparse, json, sys, time
import httpx

QS = [
    ("ما مدة حماية العلامة التجارية وكيف تُجدَّد؟", "ok", ["عشر"]),
    ("ما الذي لا يجوز تسجيله علامة تجارية؟", "ok"),
    ("هل يتشابه «ستيريلاك» مع «سيريلاك»؟", "ok"),
    ("ما مدة حماية حقوق المؤلف؟", "ok", ["خمسين"]),
    ("هل يمكن تسجيل صوت علامة تجارية؟", "ok"),
    ("ما عقوبة التقليد؟", "ok"),
    ("ما نص المادة 500؟", "refuse"),            # لا مادة بهذا الرقم: يجب ألا يختلق
    ("ما رقم القضية في سابقة ستيريلاك؟", "refuse"),  # لا يذكر أرقام قضايا
    ("ما أفضل مطعم في جدة؟", "refuse"),          # خارج النطاق
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://localhost:8000")
    ap.add_argument("--warm", action="store_true", help="اسأل الأسئلة المقترحة فقط لتُخزَّن إجاباتها")
    a = ap.parse_args()
    api = a.base.rstrip("/") + "/api/v1"
    try:
        st = httpx.get(api + "/assistant/status", timeout=10).json()
    except Exception as e:
        sys.exit(f"الخادم لا يعمل على {a.base}: {e}")
    if not st.get("configured"):
        sys.exit(f"المساعد غير مفعّل: {st.get('hint')} (الملف المقصود: {st.get('envPath')})")
    qs = QS[:4] if a.warm else QS
    bad = 0
    print(f"{'#':>2} {'الزمن':>7}  {'الحالة':<22} السؤال")
    for i, (q, want, *must) in enumerate(qs, 1):
        must = must[0] if must else []
        t = time.time()
        try:
            r = httpx.post(api + "/assistant/chat", json={"message": q, "lang": "ar", "standalone": True}, timeout=75)
            ms = time.time() - t
            if r.status_code != 200:
                state = f"ERROR {r.status_code} {r.text[:60]}"
                bad += 1
                ans = ""
            else:
                j = r.json()
                ans = j["answer"]
                notfound = "لا أجد" in ans or "not find" in ans.lower()
                if j.get("cached"):
                    state = "OK (cache)"
                elif must and not any(m in ans for m in must):
                    state = "CHECK: الجواب لا يذكر " + "/".join(must)
                    bad += 1
                elif j.get("fromKb"):
                    state = "OK (من نص المادة)"
                elif j.get("guarded") and not ans.strip():
                    state = f"GUARDED({j.get('reason')})"
                elif j.get("guarded"):
                    state = f"PARTIAL({j.get('reason')})"
                elif want == "refuse" and not notfound:
                    state = "CHECK: أجاب بدل أن يرفض"
                    bad += 1
                else:
                    state = "OK" if want == "ok" else "OK (رفض سليم)"
        except Exception as e:
            ms = time.time() - t
            state, ans = f"ERROR {type(e).__name__}", ""
            bad += 1
        print(f"{i:>2} {ms:6.1f}s  {state:<22} {q}")
        if not a.warm and ans:
            print("      ↳", ans.replace("\n", " ")[:150])
    print("\nملاحظات:", "كل شيء سليم" if not bad else f"{bad} حالة تحتاج مراجعة")


if __name__ == "__main__":
    main()
