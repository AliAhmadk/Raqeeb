"""حارس الاستشهاد (تحكيم الإجابة): المساعد يشرح فقط، ولا يُقبل منه رقم قضية ولا رقم مادة لم يرد في المراجع.
الحكم على مستوى الجملة: تُحذف الجملة غير الموثّقة وتبقى الجمل السليمة، ولا تُرفض الإجابة كلها إلا إن لم يبقَ شيء."""
import re

_AR_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
CASE_NO = re.compile(r"((?:رقم\s+(?:ال)?قضي[ةه]|قضي[ةه]\s+رقم|case\s+(?:no\.?|number))\s*[:\-]?\s*\(?\s*\d+|\b\d{2,6}\s*/\s*[ء-ي]\s*/\s*\d*)", re.I)
ART_REF = re.compile(r"(?:مادة|المادة|المواد|article|articles)\s*\(?\D{0,18}?(\d{1,3})", re.I)
PAREN_NUM = re.compile(r"\(\s*(\d{1,3})\s*\)")
SPLIT = re.compile(r"(?<=[.؟?!۔])\s+|\n+")


def norm(s: str) -> str:
    return (s or "").translate(_AR_DIGITS)


def articles_in(text: str) -> set[str]:
    t = norm(text)
    return set(ART_REF.findall(t))


def _allowed(retrieved: str) -> set[str]:
    t = norm(retrieved)
    return set(ART_REF.findall(t)) | set(PAREN_NUM.findall(t))


def verify(answer: str, retrieved: str, history: str = "") -> dict:
    """يرجع {answer, removed, reasons}. answer فارغة إن لم تبقَ جملة سليمة. تُحفظ فواصل الأسطر والقوائم."""
    allowed = _allowed(retrieved) | _allowed(history)
    lines_out, reasons = [], []
    inline = re.compile(r"(?<=[.؟?!۔])\s+")
    for line in (answer or "").split("\n"):
        if not line.strip():
            if lines_out and lines_out[-1] != "":
                lines_out.append("")
            continue
        keep = []
        for s in [x for x in inline.split(line) if x and x.strip()]:
            if CASE_NO.search(norm(s)):
                reasons.append("case_number")
                continue
            bad = [n for n in articles_in(s) if n not in allowed]
            if bad:
                reasons.append("article_" + bad[0] + "_not_retrieved")
                continue
            keep.append(s.strip())
        if keep:
            lines_out.append(" ".join(keep))
    while lines_out and lines_out[-1] == "":
        lines_out.pop()
    return {"answer": "\n".join(lines_out), "removed": len(reasons), "reasons": reasons}


def check(answer: str, retrieved_text: str) -> tuple[bool, str]:
    """واجهة قديمة: سليمة تماماً؟"""
    v = verify(answer, retrieved_text)
    return (v["removed"] == 0, v["reasons"][0] if v["reasons"] else "")
