"""جامع أخبار السيطرة في اليمن (نسخة أولى).

التشغيل: python collector.py          يجلب الأخبار ويكتب status.json
         python collector.py --test   يختبر القواعد بعناوين خيالية
"""
import json, re, sys, urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

# رابط سبأ الحكومة تم التحقق منه. رابط الجزيرة من دليل خارجي ولم يُجرَّب.
# بقية الروابط فارغة لأنها لم تُتحقق.
# side: من يمثل المصدر (gov / houthi)، أو None للمصدر المستقل.
SOURCES = [
    {"name": "سبأ (الحكومة)", "side": "gov", "rss": "https://www.sabanew.net/rss.php?lang=ar"},
    {"name": "سبأ (الحوثيين)", "side": "houthi", "rss": ""},
    {"name": "الجزيرة نت", "side": None, "rss": "https://www.aljazeera.net/aljazeerarss/a7c186be-1baa-4bd4-9d80-a84db769f779/73d0e1b4-532f-45ef-b135-bfdff8b8cab9"},
    {"name": "BBC عربي", "side": None, "rss": "https://feeds.bbci.co.uk/arabic/rss.xml"},
]
PLACES = ["المخا", "ذباب", "باب المندب", "جبل العروس", "تعز", "مأرب", "الجوف", "البيضاء", "الحديدة"]
SIDES = {"gov": ["القوات الحكومية", "قوات الشرعية", "الجيش اليمني"], "houthi": ["الحوثي", "أنصار الله"]}
TAKE = ["تحرر", "تحرير", "يسيطر", "تسيطر", "سيطرت", "سيطرة", "يستعيد", "تستعيد", "استعادت"]
# ألفاظ يصف بها كل طرف خصمه
ENEMY = {"gov": ("houthi", ["المليشيا", "المليشيات"]), "houthi": ("gov", ["المرتزقة", "مرتزقة"])}
# العناوين التي فيها نفي أو محاولة تُتجاهل
SKIP = ["تنفي", "ينفي", "نفى", "محاولة", "تحاول", "لم ", "إفشال", "تصد"]
WINDOW = timedelta(days=3)


def extract(title, source, when):
    """يرجع ادعاءات (مكان، طرف) من عنوان واحد."""
    if any(w in title for w in SKIP) or not any(w in title for w in TAKE):
        return []
    named = [s for s, words in SIDES.items() if any(w in title for w in words)]
    if source["side"]:
        enemy, words = ENEMY[source["side"]]
        if enemy not in named and any(w in title for w in words):
            named.append(enemy)
    # "من المليشيا" تعني أن هذا الطرف هو الذي خسر المكان
    lost = [k for k, words in {k: SIDES[k] + ENEMY["houthi" if k == "gov" else "gov"][1] for k in SIDES}.items()
            if any(re.search("من (قبضة |أيدي )?" + w, title) for w in words)]
    if len(lost) == 1:
        side = "gov" if lost[0] == "houthi" else "houthi"
    elif len(named) == 1:
        side = named[0]
    elif not named:
        side = source["side"]  # المصدر الرسمي يتكلم عن نفسه
    else:
        return []  # ذُكر الطرفان: المعنى غير واضح
    if not side:
        return []
    return [{"place": p, "side": side, "source": source["name"], "from": source["side"],
             "time": when, "title": title} for p in PLACES if p in title]


def judge(claims):
    """يحدد حالة كل مكان من ادعاءات آخر 3 أيام من أحدث خبر عنه."""
    result = {}
    for place in {c["place"] for c in claims}:
        here = [c for c in claims if c["place"] == place]
        newest = max(c["time"] for c in here)
        here = [c for c in here if newest - c["time"] <= WINDOW]
        sides = {c["side"] for c in here}
        if len(sides) > 1:
            status, side = "متنازع", None
        else:
            side = sides.pop()
            loser_admits = any(c["from"] and c["from"] != side for c in here)
            independent = {c["source"] for c in here if c["from"] is None}
            status = "مؤكد" if loser_admits or len(independent) >= 2 else "ادعاء"
        result[place] = {"status": status, "side": side, "updated": newest.isoformat(),
                         "evidence": [{"source": c["source"], "title": c["title"]} for c in here]}
    return result


def fetch(source):
    req = urllib.request.Request(source["rss"], headers={"User-Agent": "yemen-map/0.1"})
    root = ET.fromstring(urllib.request.urlopen(req, timeout=20).read())
    claims = []
    for item in root.iter("item"):
        title, date = item.findtext("title"), item.findtext("pubDate")
        if not title or not date:
            continue
        # للتشخيص: اطبع العناوين التي ذكرت مكانًا نتابعه
        if any(p in title for p in PLACES):
            print("  خبر عن مكان متابَع:", source["name"], "|", " ".join(title.split()))
        when = parsedate_to_datetime(date)
        if when.tzinfo is None:
            when = when.replace(tzinfo=timezone.utc)
        for c in extract(re.sub(r"\s+", " ", title), source, when):
            c["link"] = item.findtext("link")
            claims.append(c)
    print(source["name"], "- عدد الأخبار:", len(root.findall(".//item")), "- الادعاءات:", len(claims))
    return claims


def test():
    now = datetime.now(timezone.utc)
    gov, houthi, ind1, ind2 = SOURCES
    run = lambda *items: judge([c for t, s in items for c in extract(t, s, now)])
    a = "القوات الحكومية تستعيد المخا"
    assert run((a, gov))["المخا"]["status"] == "ادعاء"
    assert run((a, gov), (a, ind1))["المخا"]["status"] == "ادعاء"
    assert run((a, ind1), (a, ind2))["المخا"]["status"] == "مؤكد"
    assert run((a, gov), ("الحوثيون: سيطرة على المخا", houthi))["المخا"]["status"] == "متنازع"
    assert run((a, houthi))["المخا"]["status"] == "مؤكد"  # الخاسر يعترف
    assert run(("الحوثي ينفي سيطرة القوات الحكومية على المخا", houthi)) == {}
    b = "القوات المسلحة تحرر جبل العروس من المليشيا"
    assert extract(b, gov, now)[0]["side"] == "gov"  # الخاسر يأتي بعد "من"
    print("نجحت كل الاختبارات")


def borders():
    """حدود المحافظات من geoBoundaries، مع تقريب الإحداثيات لتصغير الملف."""
    def get(url):
        req = urllib.request.Request(url, headers={"User-Agent": "yemen-map/0.1"})
        return json.loads(urllib.request.urlopen(req, timeout=60).read())

    def small(c):
        return round(c, 3) if isinstance(c, (int, float)) else [small(x) for x in c]

    meta = get("https://www.geoboundaries.org/api/current/gbOpen/YEM/ADM1/")
    shapes = get(meta["simplifiedGeometryGeoJSON"])["features"]
    print("حدود المحافظات:", len(shapes))
    return [{"type": "Feature", "properties": {},
             "geometry": {"type": f["geometry"]["type"], "coordinates": small(f["geometry"]["coordinates"])}}
            for f in shapes]


if __name__ == "__main__":
    if "--test" in sys.argv:
        test()
        sys.exit()
    claims = []
    for s in SOURCES:
        if not s["rss"]:
            print("بدون رابط:", s["name"])
            continue
        try:
            claims += fetch(s)
        except Exception as e:
            print("تعذر الجلب:", s["name"], e)
    if not claims:
        print("لا توجد ادعاءات حاليًا")
    out = judge(claims)
    out["_time"] = datetime.now(timezone.utc).isoformat()
    try:
        out["_geo"] = borders()
    except Exception as e:
        print("تعذر جلب الحدود:", e)
    with open("status.json", "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
    print("تم تحديث status.json")
