"""Bilgi kartı: yakalanan her şey için TEK dosya (tek kaynak). Dizin ve iş görünümleri bu karttan üretilir.
Bu modül kartın biçimini bilir: okur, yazar, denetler, gövdeyi kurar. Model çağırmaz, ağ kullanmaz.

Kart = üst bilgi (--- arası; her satır 'alan: JSON değeri', programın ve modelin okuduğu) + gövde (kullanıcının okuduğu sade Türkçe)."""
import datetime as dt
import json
import re
from pathlib import Path

KATEGORI_YOLU = Path(__file__).with_name("kategoriler.json")
TURLER = {"arac": "araç", "yontem": "yöntem", "icerik-bicimi": "içerik biçimi", "fikir": "fikir", "bilgi": "bilgi"}
BEDELLER = {"ucretsiz": "ücretsiz", "ucretli": "ücretli", "karma": "bir kısmı ücretsiz, bir kısmı ücretli", "bilinmiyor": "bilinmiyor"}
DOGRULAMALAR = {"dogrulandi": "doğrulandı", "kismen": "kısmen doğrulandı", "kaynagin-sozu": "kaynağın sözü", "curutuldu": "çürütüldü"}
TAZELIKLER = {"cabuk-eskir": "çabuk eskir", "yavas-eskir": "yavaş eskir"}
ALAN_SIRASI = ["id", "ad", "tur", "ne", "durumlar", "isler", "tetik", "ayrica", "bedel", "bedel_notu", "dogrulama", "dogrulama_notu",
               "bakilan", "aramada_gorulen", "kaynak_tarihi", "son_bakildi", "tazelik", "bagli", "gecerli", "gecersiz_neden", "gecersiz_tarih",
               "kategori_onerisi"]
ZORUNLU = ["id", "ad", "tur", "ne", "durumlar", "isler", "tetik", "bedel", "dogrulama", "dogrulama_notu", "bakilan",
           "kaynak_tarihi", "son_bakildi", "tazelik", "bagli", "gecerli"]
# Hüküm sözleri: kart bilgi verir, karar vermez. Bütün sözcük olarak aranır ("geçerli", "kurmadan" takılmaz).
YASAK_HUKUMLER = ["geç", "kurma", "gerek yok", "gerekmez", "işine yaramaz", "işe yaramaz", "yaramaz",
                  "şimdilik bekle", "bekle", "boşver", "uğraşma", "değmez", "önermem", "tavsiye etmem", "vazgeç", "uzak dur"]
GOVDE_ETIKETLERI = ("Ne", "Bizim işlerde nerede çözüm olur", "Şu sözleri duyunca akla gelmeli")
_HARF = "a-zA-Z0-9çğıöşüÇĞİÖŞÜâîûÂÎÛ"


def kategori_dosyasi():
    """Kullanıcının kendi listesi: kökteki ayarlar.json "kategori_dosyasi" (depo köküne göre ya da tam yol; git dışında).
    Anahtar yoksa depodaki örnek liste. Verilen dosya yoksa hata yükselir: yanlış listeyle sessizce sürülmez."""
    try:
        ad = json.loads((KATEGORI_YOLU.parent.parent / "ayarlar.json").read_text(encoding="utf-8")).get("kategori_dosyasi")
    except (OSError, ValueError, AttributeError):
        ad = None
    return KATEGORI_YOLU.parent.parent / ad if ad else KATEGORI_YOLU


def kategorileri_oku(yol=None):
    veri = json.loads(Path(yol or kategori_dosyasi()).read_text(encoding="utf-8"))
    return veri["kategoriler"]


def gun_yaz(iso, yil=False):
    """'2026-11-30' → '30.11' (yil=True ise '30.11.2026'); bozuksa olduğu gibi."""
    try:
        g = dt.date.fromisoformat(str(iso)[:10])
    except ValueError:
        return str(iso)
    return g.strftime("%d.%m.%Y" if yil else "%d.%m")


def yasak_sozler(metin, yasaklar=YASAK_HUKUMLER):
    """Metindeki hüküm sözlerini (bütün sözcük eşleşmesi) listeler. Boş liste: temiz."""
    kucuk = metin.replace("İ", "i").replace("I", "ı").lower()
    bulunan = []
    for y in yasaklar:
        if re.search(rf'(?<![{_HARF}]){re.escape(y)}(?![{_HARF}])', kucuk):
            bulunan.append(y)
    return bulunan


def teknik_izler(metin):
    """Gövdede kullanıcının okumayacağı şeyler: bağlantı, dosya yolu, kimlik kodu."""
    iz = []
    if re.search(r'https?://', metin):
        iz.append("bağlantı")
    if re.search(r'\b[\w\-/\\]+\.(?:md|py|json|sh|txt)\b', metin):
        iz.append("dosya adı")
    if re.search(r'(?<![\w])(?:npx|npm|pip|sudo|curl|git clone)\s+\S', metin):
        iz.append("komut")
    if re.search(r'\b\d{4}-\d{2}-\d{2}-\d{4}\b', metin):
        iz.append("kimlik kodu")
    if "`" in metin:
        iz.append("kod işareti")
    return iz


def _gecerli_gun(d):
    try:
        dt.date.fromisoformat(str(d))
        return len(str(d)) == 10
    except ValueError:
        return False


def denetle(ust, govde, kategori_anahtarlari, is_anahtarlari=None, bilinen_idler=None):
    """Kartın kusurlarını sade Türkçe listeler; boş liste: kart geçerli.
    is_anahtarlari / bilinen_idler verilmezse o denetim yapılmaz (dizin üretirken kapsam dosyası şart değil)."""
    k = []
    for alan in ZORUNLU:
        if alan not in ust or ust[alan] in ("", None):
            k.append(f"'{alan}' alanı eksik")
    if k:
        return k
    for alan in ("durumlar", "isler", "tetik", "bakilan", "bagli"):
        if not isinstance(ust[alan], list) or not all(isinstance(x, str) and x.strip() for x in ust[alan]):
            k.append(f"'{alan}' bir söz listesi olmalı")
    if k:
        return k
    if not (1 <= len(ust["durumlar"]) <= 3):
        k.append("kartın en az 1, en çok 3 durumu (kategorisi) olmalı")
    for d in ust["durumlar"]:
        if d not in kategori_anahtarlari:
            k.append(f"'{d}' kategori listesinde yok (yeni kategori 'kategori_onerisi' alanına yazılır)")
    if len(set(ust["durumlar"])) != len(ust["durumlar"]):
        k.append("aynı kategori iki kez yazılmış")
    if is_anahtarlari is not None:
        for i in ust["isler"]:
            if i not in is_anahtarlari:
                k.append(f"'{i}' iş listesinde yok")
    if bilinen_idler is not None:
        for b in ust["bagli"]:
            if b not in bilinen_idler:
                k.append(f"bağlı kart bulunamadı: {b}")
    if ust["id"] in ust["bagli"]:
        k.append("kart kendine bağlanmış")
    if len(str(ust["ad"]).split()) > 6 or len(str(ust["ad"])) > 60:
        k.append("ad en çok 6 kelime olmalı")
    if not (15 <= len(str(ust["ne"])) <= 110):
        k.append("'ne' tek kısa cümle olmalı (en çok 110 karakter; dizin satırına sığsın)")
    # İsteğe bağlı listeler. 'bakilan': gerçekten AÇILAN sayfalar; 'aramada_gorulen': açılmadan yalnız arama sonucunda görülenler.
    # 'ayrica': kaynağın asıl konusu dışındaki ikinci bulgular (video biçimi, açılış kalıbı gibi); aramada bulunur.
    for alan in ("aramada_gorulen", "ayrica"):
        if alan in ust and not (isinstance(ust[alan], list) and all(isinstance(x, str) and x.strip() for x in ust[alan])):
            k.append(f"'{alan}' bir söz listesi olmalı")
            return k
    if len(ust.get("ayrica", [])) > 4 or any(len(x) > 110 for x in ust.get("ayrica", [])):
        k.append("'ayrica' en çok 4 kısa söz olmalı (her biri en çok 110 karakter)")
    if any(not re.match(r'^https?://\S+$', a) for a in ust.get("aramada_gorulen", [])):
        k.append("aramada görülen adres bir internet adresi değil")
    if not (3 <= len(ust["tetik"]) <= 6):
        k.append("3-6 tetik sözü olmalı")
    for alan, secenek in (("tur", TURLER), ("bedel", BEDELLER), ("dogrulama", DOGRULAMALAR), ("tazelik", TAZELIKLER)):
        if ust[alan] not in secenek:
            k.append(f"'{alan}' şunlardan biri olmalı: {', '.join(secenek)}")
    if ust["gecerli"] not in ("evet", "hayir"):
        k.append("'gecerli' evet ya da hayir olmalı")
    if ust["gecerli"] == "hayir" and not (ust.get("gecersiz_neden") and _gecerli_gun(ust.get("gecersiz_tarih", ""))):
        k.append("geçersiz kartta neden ve tarih yazmalı")
    for alan in ("kaynak_tarihi", "son_bakildi"):
        if not _gecerli_gun(ust[alan]):
            k.append(f"'{alan}' gerçek bir gün değil")
    if len(str(ust["dogrulama_notu"])) < 20:
        k.append("doğrulama notu boş: neye bakıldı, ne görüldü yazmalı")
    if ust["dogrulama"] in ("dogrulandi", "kismen", "curutuldu") and not ust["bakilan"]:
        k.append("doğrulama yapıldı deniyor ama bakılan adres yok")
    for a in ust["bakilan"]:
        if not re.match(r'^https?://\S+$', a):
            k.append("bakılan adres bir internet adresi değil")
            break
    if not govde.strip():
        k.append("gövde boş")
    else:
        for e in GOVDE_ETIKETLERI:
            if f"- {e}:" not in govde:
                k.append(f"gövdede '{e}' satırı yok")
        y = yasak_sozler(govde)
        if y:
            k.append("gövdede hüküm sözü var: " + ", ".join(y))
        t = teknik_izler(govde)
        if t:
            k.append("gövdede teknik iz var: " + ", ".join(t))
    return k


def govde_kur(ust, metinler, kategoriler, bagli_adlar):
    """Gövdeyi üst bilgiden ve modelin yazdığı metinlerden kurar (biçim koddan gelir; kullanıcının onayladığı örnek).
    metinler: ne, fiyat, cozum_olur, cozum_olmaz, dikkat. bagli_adlar: {id: okunur ad}."""
    kat_ad = {k["anahtar"]: k["ad"] for k in kategoriler}
    gun = gun_yaz(ust["son_bakildi"])
    bakildi = ust["dogrulama"] != "kaynagin-sozu"
    s = [f"{ust['ad']} · kategori: {'; '.join(kat_ad.get(d, d) for d in ust['durumlar'])}",
         f"- Ne: {metinler['ne']}"]
    if metinler.get("fiyat"):
        s.append(f"- Fiyat ({gun}'de bakıldı): {metinler['fiyat']}" if bakildi else f"- Fiyat (kaynağın sözü, bakılamadı): {metinler['fiyat']}")
    n_acilan, n_gorulen = len(ust["bakilan"]), len(ust.get("aramada_gorulen", []))
    kac = f"{n_acilan} sayfa açıldı" if n_acilan else "sayfa açılmadı"
    if n_gorulen:
        kac += f", {n_gorulen} adres yalnız arama sonucunda görüldü"
    s.append(f"- Doğrulama ({gun}, {DOGRULAMALAR[ust['dogrulama']]}; {kac}): {ust['dogrulama_notu']}")
    s.append(f"- Bizim işlerde nerede çözüm olur: {metinler['cozum_olur']}")
    if metinler.get("cozum_olmaz"):
        s.append(f"- Nerede çözüm olmaz: {metinler['cozum_olmaz']}")
    if ust.get("ayrica"):
        s.append("- Bu kaynakta ayrıca: " + "; ".join(x.rstrip(".;") for x in ust["ayrica"]) + ".")
    adlar = [bagli_adlar[b] for b in ust["bagli"] if bagli_adlar.get(b)]
    if adlar:
        s.append("- Bağlı yakalananlar: " + ", ".join(adlar) + ".")
    s.append("- Şu sözleri duyunca akla gelmeli: " + ", ".join(f'"{t}"' for t in ust["tetik"]) + ".")
    if metinler.get("dikkat"):
        s.append(f"- Dikkat: {metinler['dikkat']}")
    if ust["gecerli"] == "hayir":
        s.append(f"- Artık geçerli değil ({gun_yaz(ust.get('gecersiz_tarih', ''))}): {ust.get('gecersiz_neden', '')}")
    return "\n".join(s) + "\n"


def metne_cevir(ust, govde):
    satirlar = ["---"]
    for alan in ALAN_SIRASI + sorted(a for a in ust if a not in ALAN_SIRASI):
        if alan in ust:
            satirlar.append(f"{alan}: {json.dumps(ust[alan], ensure_ascii=False)}")
    satirlar += ["---", "", govde.strip(), ""]
    return "\n".join(satirlar)


def dosya_adi(kimlik, sinir=40):
    """Kart dosyasının adı: id'nin ilk 40 karakteri (gün, saat ve ilk sözler). Tam id üst bilgide durur.
    Neden kısa: dizin satırı 220 karakterle sınırlı; 64 karakterlik dosya adı 'ne' açıklamasına yer bırakmıyor."""
    return kimlik if len(kimlik) <= sinir else kimlik[:sinir].rstrip("-")


def yaz(klasor, ust, govde):
    """Kartı güvenli yazar (önce geçici ad). Bir id'nin tek dosyası olur: aynı id'li kart varsa onun üstüne yazılır;
    kısa ad başka bir id'ye aitse sonuna -2, -3 eklenir."""
    klasor = Path(klasor)
    klasor.mkdir(parents=True, exist_ok=True)
    taban, hedef, no = dosya_adi(ust["id"]), None, 1
    while hedef is None:
        aday = klasor / (f"{taban}.md" if no == 1 else f"{taban}-{no}.md")
        if not aday.exists() or oku(aday)[0].get("id") in (ust["id"], None):
            hedef = aday
        no += 1
    gecici = hedef.with_suffix(".md.yeni")
    gecici.write_text(metne_cevir(ust, govde), encoding="utf-8")
    gecici.replace(hedef)
    return hedef


def oku(yol):
    """(üst bilgi, gövde, hata). Hata doluysa kart okunamadı; üst bilgi boş döner."""
    try:
        metin = Path(yol).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as e:
        return {}, "", f"kart dosyası okunamadı ({type(e).__name__})"
    if not metin.startswith("---"):
        return {}, "", "üst bilgi yok"
    son = metin.find("\n---", 3)
    if son < 0:
        return {}, "", "üst bilgi kapanmamış"
    ust = {}
    for satir in metin[3:son].splitlines():
        if not satir.strip():
            continue
        m = re.match(r'^([a-z_]+):\s*(.*)$', satir)
        if not m:
            return {}, "", "üst bilgide okunamayan satır"
        try:
            ust[m.group(1)] = json.loads(m.group(2))
        except ValueError:
            return {}, "", f"'{m.group(1)}' alanının değeri okunamadı"
    return ust, metin[son + 4:].strip() + "\n", ""


def klasor_oku(klasor, kategoriler=None, is_anahtarlari=None):
    """Klasördeki bütün kartlar: [{'yol', 'ust', 'govde', 'kusurlar'}], dosya adına göre sıralı.
    Aynı id iki dosyada duruyorsa ikincisi kusurludur (tek kaynak: bir id, bir dosya)."""
    kategori_anahtarlari = {k["anahtar"] for k in (kategoriler or kategorileri_oku())}
    sonuc, gorulen = [], set()
    for yol in sorted(Path(klasor).glob("*.md")):
        ust, govde, hata = oku(yol)
        kusurlar = [hata] if hata else denetle(ust, govde, kategori_anahtarlari, is_anahtarlari)
        if not hata:
            if ust.get("id") in gorulen:
                kusurlar.append("aynı id'li ikinci kart dosyası")
            gorulen.add(ust.get("id"))
        sonuc.append({"yol": yol, "ust": ust, "govde": govde, "kusurlar": kusurlar})
    return sonuc
