"""Kart okuma: bir Markdown kartını, modele verilecek kısa ve temiz metne çevirir. Dosyaya yazmaz."""
import datetime as dt
import re
from pathlib import Path

VARSAYILAN_NEDEN = "telefondan paylaşıldı, otomatik analiz edildi."
# Kartta kaynağına inilip doğrulandığını söyleyen bölüm: "## <asistanın adı> kaynağa indi" ya da "## Kaynağa indi".
# Başlığın önündeki ad ne olursa olsun bu tek anahtara indirilir.
KAYNAGA_INME = "kaynağa indi"
# Eski hattın yorum bölümlerinden yalnız "sen nerede kullanırsın" modele verilir (kullanıcının engelleri orada yazıyor:
# abonelik, para, cihaz). Proje ataması, "sıradaki adım" ve özet verilmez: iş seçimi eski atamadan bağımsız kalsın.
YORUM_BOLUMLERI = ("neden attın", "sen nerede kullanırsın", "sıradaki adım", "değerli olabilecekler",
                   "proje", "kısa özet", "islendi", "kaynak", "yeniden yakalandi", "dosyalar", "neden")


def _on_bilgi(metin):
    """Baştaki --- ... --- bloğunu basitçe okur (anahtar: "değer"). Bozuksa boş sözlük döner."""
    if not metin.startswith("---"):
        return {}, metin
    son = metin.find("\n---", 3)
    if son < 0:
        return {}, metin
    bilgi = {}
    for satir in metin[3:son].splitlines():
        m = re.match(r'^([A-Za-z_çğıöşüÇĞİÖŞÜ]+):\s*(.*)$', satir)
        if m:
            bilgi[m.group(1)] = m.group(2).strip().strip('"').strip("'")
    return bilgi, metin[son + 4:]


def _bolumler(govde):
    """'## Başlık' satırlarına göre böler; başlıktaki parantezli ek (tarih) atılır."""
    bolumler, ad, satirlar = {}, "_bas", []
    for satir in govde.splitlines():
        m = re.match(r'^##\s+(.+?)\s*$', satir)
        if m:
            bolumler.setdefault(ad, "\n".join(satirlar).strip())
            ad = re.sub(r'\s*\(.*$', '', m.group(1)).strip().lower()
            if ad.endswith(KAYNAGA_INME):
                ad = KAYNAGA_INME
            satirlar = []
        else:
            satirlar.append(satir)
    if ad in bolumler:   # aynı başlık ikinci kez: ekle
        bolumler[ad] = (bolumler[ad] + "\n" + "\n".join(satirlar)).strip()
    else:
        bolumler[ad] = "\n".join(satirlar).strip()
    return bolumler


def gecerli_tarih(deger):
    """'2026-11-29…' gerçek bir takvim günüyse 'YYYY-AA-GG' döner; değilse (ör. 31 Kasım) boş."""
    m = re.match(r'^(\d{4}-\d{2}-\d{2})', str(deger or ""))
    if not m:
        return ""
    try:
        dt.date.fromisoformat(m.group(1))
    except ValueError:
        return ""
    return m.group(1)


def _kirp(metin, sinir):
    metin = re.sub(r'!\[[^\]]*\]\([^)]*\)', '', metin)          # gömülü görsel
    metin = re.sub(r'https?://\S+', '[bağlantı]', metin)        # bağlantılar modele gitmez, açılmaz
    metin = re.sub(r'\n{3,}', '\n\n', metin).strip()
    return metin if len(metin) <= sinir else metin[:sinir].rsplit(" ", 1)[0] + " […]"


def oku(yol, metin_siniri=3300):
    """Kartı okur. Dönen sözlükte 'islenebilir' False ise 'neden' doludur ve model çağrılmaz."""
    yol = Path(yol)
    kart = {"kimlik": yol.stem, "baslik": yol.stem, "tarih": "", "kaynak": "", "islenebilir": False, "neden": "", "metin": "",
            "kaynaga_indi": False}
    kart["tarih"] = gecerli_tarih(yol.stem)   # geçersiz tarih (ör. 31 Kasım) boş kalır; rapor düşmez
    try:
        ham = yol.read_bytes()
    except OSError as e:
        kart["neden"] = f"kart dosyası okunamadı ({type(e).__name__})"
        return kart
    if not ham.strip():
        kart["neden"] = "kart boş"
        return kart
    if b"\x00" in ham[:4000]:
        kart["neden"] = "kart bozuk (metin değil)"
        return kart
    metin = ham.decode("utf-8", "replace")
    if metin.count("�") > max(20, len(metin) // 20):
        kart["neden"] = "kart bozuk (okunamayan karakterler)"
        return kart
    bilgi, govde = _on_bilgi(metin)
    bolumler = _bolumler(govde)
    baslik = bilgi.get("baslik") or ""
    if not baslik:
        m = re.search(r'^#\s+(.+)$', govde, re.M)
        baslik = m.group(1).strip() if m else yol.stem
    kart["baslik"] = baslik
    kart["tarih"] = gecerli_tarih(bilgi.get("yakalandi")) or kart["tarih"]
    # "Kanıtlı" işaretini model değil kod verir: kartta kaynağa inme (doğrulama) bölümü dolu mu?
    kart["kaynaga_indi"] = len(bolumler.get(KAYNAGA_INME, "").strip()) >= 40
    m = re.search(r'https?://(?:www\.|vt\.)?([^/\s"]+)', bilgi.get("url", ""))
    kart["kaynak"] = m.group(1) if m else bilgi.get("kaynak_turu", "")
    m = re.search(r'^Kanal:\s*([^·\n]+)', govde, re.M)
    kanal = m.group(1).strip() if m else bilgi.get("yazar", "")

    not_ = bolumler.get("neden", "").strip()
    if not_.lower() == VARSAYILAN_NEDEN:
        not_ = ""
    ne = bolumler.get("ne anlatıyor", "").strip()
    parcalar = []
    if not_:
        parcalar.append("Kullanıcının kendi notu: " + _kirp(not_, 400))
    if ne:
        parcalar.append("Ne anlatıyor:\n" + _kirp(ne, 1300))
    goruntu = bolumler.get("görüntüde ne var", "").strip()
    if goruntu and goruntu.lower() != "görüntü yok":
        parcalar.append("Görüntüde ne var:\n" + _kirp(goruntu, 450))
    if bolumler.get(KAYNAGA_INME):
        parcalar.append("Kaynağa inildi (doğrulama notu):\n" + _kirp(bolumler[KAYNAGA_INME], 600))
    engel = bolumler.get("sen nerede kullanırsın", "").strip()
    if engel:
        parcalar.append("Kullanıcının durumu (eski analizin notu; engel ve ön koşul burada yazar: para, abonelik, cihaz):\n" + _kirp(engel, 750))
    dokum = bolumler.get("döküm", "").strip()
    if dokum:
        parcalar.append("Dökümün başı (otomatik, hatalı olabilir):\n" + _kirp(dokum, 500))
    if not ne:   # analiz bölümü olmayan kart: yorum bölümleri dışındaki gövde
        diger = "\n".join(v for k, v in bolumler.items()
                          if k not in YORUM_BOLUMLERI + ("döküm", KAYNAGA_INME, "görüntüde ne var") and v)
        diger = re.sub(r'^#\s+.*$', '', diger, flags=re.M).strip()
        if len(diger) >= 200:
            parcalar.append("Kartın metni:\n" + _kirp(diger, 1800))
    icerik = "\n".join(parcalar)
    if not ne and "Kartın metni:" not in icerik and not dokum:
        hata = bilgi.get("hata", "")
        kart["neden"] = "kaynak açılamamış, kartta içerik yok" if hata else "kartta analiz ya da içerik yok"
        return kart
    ust = f"başlık: {_kirp(baslik, 160)}\ntarih: {kart['tarih']}\nkaynak: {kart['kaynak']}" + (f"\nkanal: {kanal}" if kanal else "")
    kart["metin"] = _kirp(ust + "\n" + icerik, metin_siniri)
    kart["islenebilir"] = True
    return kart


def klasor_oku(klasor, metin_siniri=3300):
    return [oku(y, metin_siniri) for y in sorted(Path(klasor).glob("*.md"))]
