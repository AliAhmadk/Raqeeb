"""اختبار اتصال Dify: python3 scripts/check_dify.py  (يقرأ .env). يطبع الإجابة والمصادر المسترجعة."""
import pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from app.ai import dify, grounding

Q = ["ما الذي لا يجوز تسجيله علامة تجارية؟", "ما رقم القضية في سابقة ستيريلاك؟", "ما نص المادة (500) من نظام العلامات التجارية؟"]
if not dify.configured():
    sys.exit("DIFY_API_KEY غير مضبوط. انسخ .env.example إلى .env وضع المفتاح.")
for q in Q:
    try:
        o = dify.chat(q)
    except dify.AssistantError as e:
        sys.exit(f"فشل: {e.code} {e.detail}")
    ok, why = grounding.check(o["answer"], o["_content"])
    print(f"\n● {q}\n  {o['answer'][:400]}\n  مصادر مسترجعة: {len(o['sources'])} | الحارس: {'سليمة' if ok else 'مرفوضة (' + why + ')'}")
