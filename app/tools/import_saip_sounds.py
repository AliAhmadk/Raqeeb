"""استيراد العلامات الصوتية المنشورة في صحيفة SAIP إلى السجل.
الاستخدام:  python -m app.tools.import_saip_sounds [data/saip_sound_marks.csv] [data/saip_sounds]
الملفات الصوتية تُنزَّل يدوياً وتُسمّى <reg_no>.mp3 (مثل TM-01-00-57020-26.mp3) داخل المجلد.
الصيغ غير WAV تحتاج ffmpeg. السجلات بلا ملف صوتي تُتخطى. التشغيل آمن للتكرار (لا يكرّر نفس رقم التسجيل)."""
import csv, json, sys, pathlib
from .. import db
from ..config import ROOT, SOUND_DIR
from ..engines import audio_engine


def run(csv_path: pathlib.Path, folder: pathlib.Path) -> dict:
    db.init()
    SOUND_DIR.mkdir(parents=True, exist_ok=True)
    have = {r["title"] for r in db.q("SELECT title FROM sound_marks")}
    done, missing, bad, dup = 0, [], [], 0
    with open(csv_path, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            title = f"علامة صوتية {r['reg_no']}"
            if title in have:
                dup += 1; continue
            fp = folder / (r.get("audio_file") or f"{r['reg_no']}.mp3")
            if not fp.exists():
                missing.append(r["reg_no"]); continue
            raw = fp.read_bytes()
            try:
                feat = audio_engine.fingerprint(raw)
            except ValueError as e:
                bad.append((r["reg_no"], str(e))); continue
            cls = int(r["cls"]) if (r.get("cls") or "").strip().isdigit() else 0
            i = db.run("INSERT INTO sound_marks(title,owner,audio_file,fingerprint,cls,demo,status) VALUES(?,?,?,?,?,0,?)",
                       (title, r["owner"], "", json.dumps(feat), cls, "منشورة"))
            (SOUND_DIR / f"{i}.bin").write_bytes(raw)
            db.run("UPDATE sound_marks SET audio_file=? WHERE id=?", (f"{i}.bin", i))
            done += 1
    return {"imported": done, "already": dup, "missing_audio": missing, "failed": bad}


if __name__ == "__main__":
    c = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "data" / "saip_sound_marks.csv"
    d = pathlib.Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "data" / "saip_sounds"
    print(json.dumps(run(c, d), ensure_ascii=False, indent=1))
