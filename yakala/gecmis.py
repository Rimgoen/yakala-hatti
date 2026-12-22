"""Geçmiş ve iş panosu: analizden önce modelsiz "bizde var mı" araması yapar ve süren işlerin sıradaki adımını toplar.
İkisi de yalnız dosya okuyan analiz modeline gider; internete çıkan doğrulama işçisine VERİLMEZ (bkz. dogrula.py)."""
import math
import re
from urllib.parse import parse_qs, urlsplit

from yakala.ayar import KART_KLASORU, VAULT, ayar_oku

EN_COK_KART = 3
KART_OZET_SINIRI = 900  # eski kart başına modele giden karakter
IS_SINIRI = 260  # iş başına karakter
EN_COK_IS = 15
NADIR_PAY = 0.05  # kartların en çok bu kadarında geçen söz ayırt edici sayılır
ESIK = 3.0  # benzerlik puanının altı "benzer kart yok" sayılır (294 gerçek kartta bakılarak seçildi)
_HARF = str.maketrans("çğıöşüâîû", "cgiosuaiu")
_DOLGU = set("""ve ile icin bir bu su o de da mi mu ne ya ama cok daha en gibi var yok olan olarak kadar her sonra once diye gore
video videoya videoda tweet tweete gonderi kaynak kaynaga sayfa site metin iddia soyluyor anlatiyor gosteriyor kullanici the and for with
that this you your are from have has not can will what how why when all more than into out about just like get use using yapay zeka
yeni iki uc dort bes tek ilk son ayni baska icinde uzerinde arasinda tarafindan olur oldu olmayan degil bunu bunun buna""".split())


def gecmis_acik():
    """ayarlar.json "gecmis_ara" (yoksa kapalı)."""
    return ayar_oku("gecmis_ara", False) is True


def sozler(metin):
    """Ayırt edici sözler: küçük harf, Türkçe harfsiz, dolgusuz, uzun sözcüğün ilk 6 harfi (kaba kök)."""
    m = str(metin or "").replace("İ", "i").replace("I", "i").lower().translate(_HARF)
    m = re.sub(r"https?://\S+", " ", m)
    return {s[:6] for s in re.findall(r"[a-z0-9]+", m) if len(s) >= 3 and s not in _DOLGU and not s.isdigit()}


def _bolum(govde, ad):
    b = re.search(rf"^## {ad}[^\n]*\n(.*?)(?=^## |\Z)", govde, re.M | re.S)
    return b.group(1).strip() if b else ""


def kart_ozeti(yol):
    """Eski kartın aranacak ve modele gidecek kısmı; analiz edilmemiş kartta None. Dökümü alınmaz (kaynağın ham metni)."""
    try:
        govde = yol.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    ne_anlatiyor = _bolum(govde, "Ne anlatıyor")
    if not ne_anlatiyor:
        return None
    alan = lambda ad: (re.search(rf'^{ad}: "?(.*?)"?$', govde, re.M) or [None, ""])[1]
    ne = next((s.strip("` ") for s in _bolum(govde, "Kısa özet").splitlines() if s.strip("` ").startswith("Ne:")), "")
    return {"kimlik": yol.stem, "tarih": yol.stem[:10], "baslik": alan("baslik") or yol.stem, "url": alan("url"),
            "ozet": (ne + "\n" if ne else "") + ne_anlatiyor}


def kartlari_oku(klasor=None):
    klasor = klasor or VAULT / KART_KLASORU
    try:
        yollar = sorted(klasor.glob("*.md"))
    except OSError:
        return []
    return [k for k in map(kart_ozeti, yollar) if k]


def kaynak_kimligi(url):
    """Aynı içeriğin farklı yazılmış adresleri tek kimliğe iner: YouTube'da video numarası, X'te gönderi numarası, öbürlerinde
    site + yol + izleme eki olmayan sorgu. Kısa bağlantılar (vt.tiktok.com) çözülmez: ağa çıkılmaz."""
    try:
        p = urlsplit(url or "")
        host = re.sub(r"^(www|m|mobile)\.", "", (p.hostname or "").lower())
    except ValueError:
        return ""
    m = re.search(r"/(?:shorts|live|embed)/([\w-]{6,})", p.path)
    if host == "youtu.be" or host.endswith(("youtube.com", "youtube-nocookie.com")):
        no = p.path.strip("/") if host == "youtu.be" else (parse_qs(p.query).get("v") or [m.group(1) if m else ""])[0]
        if no:
            return f"youtube:{no}"
    m = re.search(r"/status(?:es)?/(\d+)", p.path)
    if m and host in ("x.com", "twitter.com"):
        return f"x:{m.group(1)}"
    if host.endswith(("instagram.com", "tiktok.com")):
        return host + p.path.rstrip("/")
    sorgu = "&".join(sorted(s for s in p.query.split("&") if s and not re.match(r"(utm\w*|fbclid|gclid|igsh|si|ref|source)=", s)))
    yol = p.path.rstrip("/")  # Yolda büyük-küçük harf ayrı sayfa olabilir; GitHub'da yalnız hesap ve depo adında değildir
    if host == "github.com":
        yol = re.sub(r"^/[^/]+(/[^/]+)?", lambda m: m.group(0).lower(), yol)
    return host + yol + (f"?{sorgu}" if sorgu else "")


def benzer_kartlar(sorgu, kartlar, url="", en_cok=EN_COK_KART, kendi=""):
    """Saf: sorguya en çok benzeyen eski kartlar [(puan, kart)]. Nadir söz çok, sık söz az sayılır; en az iki nadir söz ortak
    olmalı. Aynı kaynağın kartı ve işlenen kartın kendisi (`kendi`) sayılmaz. Kelime benzerliğidir, anlam araması değil: hükmü modele bırakır."""
    kimlik = kaynak_kimligi(url)
    belgeler = [(k, sozler(k["baslik"]), sozler(k["ozet"])) for k in kartlar
                if k["kimlik"] != kendi and not (kimlik and kaynak_kimligi(k["url"]) == kimlik)]
    n = len(belgeler)
    soru = sozler(sorgu)
    if not n or not soru:
        return []
    sayim = {}
    for _, b, o in belgeler:
        for s in soru & (b | o):
            sayim[s] = sayim.get(s, 0) + 1
    nadir = max(2, n * NADIR_PAY)
    esik = ESIK * min(1, math.log(n + 1) / math.log(300))  # az kartta puanların tavanı da düşük
    sonuc = []
    for k, b, o in belgeler:
        ortak = soru & (b | o)
        if sum(1 for s in ortak if sayim[s] <= nadir) < 2:
            continue
        puan = sum(math.log((n + 1) / sayim[s]) * (1.5 if s in b else 1) for s in ortak) / math.sqrt(len(b | o) + 10)
        if puan >= esik:
            sonuc.append((round(puan, 2), k))
    sonuc.sort(key=lambda x: (-x[0], x[1]["kimlik"]))
    return [x for x in sonuc[:en_cok] if x[0] >= 0.35 * sonuc[0][0]]


def gecmis_metni(url, bilgi, metin, kendi=""):
    """gecmis.txt'in içeriği ya da "" (kapalı ya da benzer kart yok: o zaman istemde de bu bölüm açılmaz)."""
    if not gecmis_acik():
        return ""
    sorgu = "\n".join(str(bilgi.get(a) or "") for a in ("title", "description")) + "\n" + (metin or "")[:4000]
    parcalar = [f"### {k['tarih']} · {k['baslik'][:90]}\n{k['ozet'][:KART_OZET_SINIRI]}"
                for _, k in benzer_kartlar(sorgu, kartlari_oku(), url, kendi=kendi)]
    return "\n\n".join(parcalar)


def baglam_dosyalari_yaz(url, bilgi, metin, klasor, kendi=""):
    """Analizden hemen önce: benzer eski kart varsa gecmis.txt, iş panosu ayarlıysa isler.txt. İstem yalnız var olan dosya için
    bölüm açar; ikisi de kapalıyken istem eskisiyle aynıdır."""
    for ad, icerik in (("gecmis.txt", gecmis_metni(url, bilgi, metin, kendi)), ("isler.txt", is_panosu())):
        if icerik:
            (klasor / ad).write_text(icerik, encoding="utf-8")


def is_panosu():
    """Süren işler: ayarlar.json "is_panosu" (vault köküne göre dosya kalıpları, ör. ["Projeler/*/README.md"]; yoksa kapalı).
    Üst bilgisinde `durum: aktif` ve `siradaki:` olan her nottan tek satır → "- <iş>: <sıradaki adım>"."""
    kaliplar = ayar_oku("is_panosu", [])
    satirlar = []
    for kalip in kaliplar if isinstance(kaliplar, list) else []:
        try:
            yollar = sorted(VAULT.glob(str(kalip)))
        except (OSError, ValueError, NotImplementedError):
            continue
        for yol in yollar:
            try:
                bas = yol.read_text(encoding="utf-8")[:6000]
            except (OSError, UnicodeDecodeError):
                continue
            ust = bas[4:bas.find("\n---", 4)] if bas.startswith("---\n") else ""
            alan = lambda ad: (re.search(rf'^{ad}:\s*"?(.*?)"?\s*$', ust, re.M) or [None, ""])[1]
            if alan("durum") != "aktif" or not alan("siradaki"):
                continue
            ad = yol.parent.name if yol.stem.lower() == "readme" else yol.stem
            satirlar.append(f"- {ad}: {alan('siradaki')[:IS_SINIRI]}")
    return "\n".join(list(dict.fromkeys(satirlar))[:EN_COK_IS])
