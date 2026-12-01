"""يولّد data/registry_seed.csv: سجل علامات خيالي بالكامل (ليس من سجل الهيئة)."""
import csv, random, pathlib
random.seed(7)
MARKS = {
 3: ["نوره","Lumina","زهرة الصحراء","Amber Glow","عبير","Silk & Sand","Mira Beauty","لمسة"],
 9: ["Zentra","نظام بلس","Pixelon","بيانات","Orbitek","سحابة نت","Cubix","Nexora"],
 25: ["Nawa","ثوب الأصيل","Urban Thread","خيوط","Sahara Wear","Delta Boots","رداء","Moda Rey"],
 29: ["لحوم الوادي","Green Farm","ألبان النخيل","Dairy Gold","مزرعة السهل","Ocean Catch"],
 30: ["بن الديرة","Cardamom House","حلا","Sweet Dunes","قهوة الليل","Baker's Nest","مخبز الريف"],
 35: ["Rawaa","روان","Trade Wind","سوق المدينة","Prime Mart","Ajwa Store","متجر الأفق","BlueCart"],
 41: ["صقر الجزيرة","Academy Peak","نادي المعرفة","Play Lab","ورشة الإبداع","Sound Stage"],
 42: ["Falcon Tech","Codeline","تقنية الغد","Cloudnine Labs","Brightsoft","رقمنة"],
 43: ["Marina Cafe","مطعم الواحة","Olive Table","ضيافة الدار","Saffron Grill","مقهى البحر"],
}
OWNERS = ["شركة الأفق التجريبية","مؤسسة النخبة (تجريبي)","Demo Holdings","Sample Trading Co.","شركة الواحة (تجريبي)","Example Labs"]
rows=[]
for cls,names in MARKS.items():
    for n in names:
        rows.append({"name":n,"cls":cls,"owner":random.choice(OWNERS),
                     "status":random.choice(["مسجلة","مسجلة","مسجلة","قيد الفحص"]),
                     "filing_date":f"{random.randint(2017,2025)}-{random.randint(1,12):02d}-{random.randint(1,28):02d}"})
p=pathlib.Path(__file__).parent.parent/"data"/"registry_seed.csv"
with open(p,"w",newline="",encoding="utf-8-sig") as f:
    w=csv.DictWriter(f,fieldnames=["name","cls","owner","status","filing_date"]);w.writeheader();w.writerows(rows)
print(len(rows),"marks ->",p)
