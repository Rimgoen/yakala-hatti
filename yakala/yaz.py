"""Yazım: kart, yakalananlar listesi, raflar, katalog, proje listesi, `bitti` ve Telegram özeti. Vault'a yalnız burası yazar."""
import json
import re
import time
from pathlib import Path

from yakala.ortak import Hata, atomik_yaz, calistir
from yakala.ayar import (AJAN_ADI, AJAN_SATIRI, FIKIRLER_GORELI, KART_KLASORU, KATALOG_GORELI, LISTE_GORELI, MODEL, NOT_BASLIGI,
    PROJELER, PY, RAF, VAULT, yorum_kipi)
from yakala.model import eksik_satiri

PROJE_ISARET = "<!-- yeni girisler buraya -->\n\n"


def kart_yaz(url, bilgi, metin, analiz, sure, notu="", tur=None, eksik=None):
    baslik = re.sub(r"\s+", " ", (bilgi.get("description") or bilgi.get("title") or url)).strip()[:80]
    neden = f"Kullanıcının notu (telefondan): {notu}" if notu else "Telefondan paylaşıldı, otomatik analiz edildi."
    cikti = calistir([*PY, str(VAULT / "beyin.py"), "yakala", "ekle", url, "--baslik", baslik,
                      "--neden", neden, "--arac", "telefon"], "kart", 120, VAULT)
    veri = json.loads(cikti)
    yol = veri.get("kart") or veri.get("yol") or veri.get("path")
    if not yol:
        raise Hata("kart", "kart yolu dönmedi: " + cikti[:200])
    kart = Path(yol) if Path(yol).is_absolute() else VAULT / yol
    return kart_tamamla(kart, url, bilgi, baslik, metin, analiz, sure, tur, eksik)


def ust_bilgiye_tur(kart, tur):
    """Kartın üst bilgisine (--- arası) `tur: <tur>` satırı ekler. Üst bilgi yoksa False (çağıran gövdeye yazar)."""
    govde = kart.read_text(encoding="utf-8")
    son = govde.find("\n---\n", 4) if govde.startswith("---\n") else -1
    if son < 0:
        return False
    if not re.search(r"^tur:", govde[4:son], re.M):
        atomik_yaz(kart, govde[:son] + f"\ntur: {tur}" + govde[son:])
    return True


YARIM_ISARET = "<!-- yakala: yerlestirme suruyor -->"  # Karta analizle birlikte yazılır, `bitti`den sonra silinir


def karttaki_analiz(govde):
    """Karta daha önce yazılmış analiz metni; bulunamazsa None. Yarım kalan yazım yeniden denenirken raflara
    karttakiyle AYNI analiz gitsin diye (yeni model cevabı kartla çelişmesin)."""
    bas = govde.find("## Otomatik analiz")
    son = govde.find("\n## Döküm (otomatik", bas)
    if bas < 0 or son < 0:
        return None
    blok = govde[bas:son]
    yerler = [i for i in (blok.find(NOT_BASLIGI), blok.find("## Ne anlatıyor")) if i >= 0]
    return blok[min(yerler):].replace(AJAN_SATIRI, "").strip() if yerler else None


def yarim_mi(govde):
    """Kart yerleştirmesi yarım mı: işaret yalnız İLK `## Otomatik analiz` başlığının hemen altındaki satırda
    aranır. Bütün gövdede aranmaz: döküm kaynaktan gelen metindir, içinde aynı dizgi geçebilir."""
    b = re.search(r"^## Otomatik analiz[^\n]*\n([^\n]*)", govde, re.M)
    return bool(b) and b.group(1).strip() == YARIM_ISARET


def yerlestir(kart, url, bilgi, baslik, analiz):
    """Liste, raf, katalog, proje ve en sonda `bitti`. İlk dört adım "bu kart burada zaten var mı" diye bakar;
    hangisinde kesilirse kesilsin yeniden çalıştırmak eksik adımları tamamlar, yapılmış adımı ikinci kez yazmaz.
    `bitti` dış aracın komutudur: başarılı olup işaret silinemeden süreç ölürse bir kez daha çağrılır; bu yüzden
    not sistemi aracının `bitti` komutu tekrarlanabilir olmalıdır (README §4)."""
    listeye_ekle(kart, url, bilgi, baslik, analiz)
    fikirleri_kaydet(kart, url, analiz)
    projeye_ekle(kart, url, bilgi, baslik, analiz)
    # Kart işlendi sayılır: Oturum başında "bekliyor" diye tekrar tekrar anılmaz
    calistir([*PY, str(VAULT / "beyin.py"), "yakala", "bitti", kart.stem,
              "--bilgi", LISTE_GORELI, "--ozet", "Otomatik analiz edildi."], "kart", 120, VAULT)
    govde = kart.read_text(encoding="utf-8")  # `bitti` kartı değiştirmiş olabilir: taze oku
    if yarim_mi(govde):
        atomik_yaz(kart, re.sub(r"^(## Otomatik analiz[^\n]*\n)[^\n]*\n", r"\1", govde, count=1, flags=re.M))
    return kart


def kart_tamamla(kart, url, bilgi, baslik, metin, analiz, sure, tur=None, eksik=None):
    govde = kart.read_text(encoding="utf-8")
    if "## Otomatik analiz" in govde:  # Aynı link yine gelirse kart şişmesin
        if not yarim_mi(govde):
            return kart  # Yerleştirme bitmiş (ya da ajana bırakılmış): yapılacak iş yok
        return yerlestir(kart, url, bilgi, baslik, karttaki_analiz(govde) or analiz)  # Yarım kalmış: kaldığı yerden
    ajan = yorum_kipi() == "ajan"
    tur_satiri = ""
    if tur and not ust_bilgiye_tur(kart, tur):  # Sınıflandırma açıkken (17.12); tur=None iken kart eskisi gibi
        tur_satiri = f"Tür: {tur}\n\n"
    if tur and tur != "video" and not sure and bilgi.get("_araclar"):  # Video değilse "Süre: 0 sn" yazmasın
        ust = f"Kanal: {bilgi.get('uploader') or '?'} · Araçlar: {bilgi['_araclar']}, claude -p"
    else:
        ust = f"Kanal: {bilgi.get('uploader') or '?'} · Süre: {int(sure)} sn · Araçlar: yt-dlp, faster-whisper {MODEL}, ffmpeg, claude -p"
    ek =(f"\n## Otomatik analiz ({time.strftime('%Y-%m-%d %H:%M')})\n" + ("" if ajan else f"{YARIM_ISARET}\n") + "\n"
          + ust + (f", Gemini: {bilgi['_gemini']}" if bilgi.get('_gemini') else "") + "\n\n"
          + tur_satiri + (f"{bilgi['_olcum']}\n\n" if bilgi.get("_olcum") else "")
          + (f"Dökümde düzeltilen adlar (başlık ve açıklamaya göre): {bilgi['_adlar']}\n\n" if bilgi.get("_adlar") else "")
          + (f"{eksik_satiri(tur, eksik)}\n\n" if eksik else "") +
          f"{analiz}\n\n" + (f"{AJAN_SATIRI}\n\n" if ajan else "")
          + f"## Döküm (otomatik, hata içerebilir)\n\n{metin or '(konuşma yok)'}\n")
    # Analiz ve işaret tek atomik yazımda: kart ya eski hâlinde kalır ya ikisini birden taşır (yarım ek olmaz)
    atomik_yaz(kart, kart.read_text(encoding="utf-8") + ek)
    if ajan:  # Liste, raf, proje ve `bitti` ajanın işi: kart "bekliyor" kalır, ajan yerleştirip kendisi kapatır
        return kart
    return yerlestir(kart, url, bilgi, baslik, analiz)


def ilk_madde(analiz, bolum):
    """Analizin bir başlığındaki ilk satırı kısa haliyle verir."""
    parca = analiz.split(f"## {bolum}")[-1].split("\n## ")[0]
    satirlar = [s.strip().lstrip("-• ").strip() for s in parca.splitlines() if s.strip()]
    return (satirlar[0] if satirlar else "-")[:240]


def dosya_oku(yol, bos):
    """Dosyanın metni; dosya yoksa `bos` (ilk kurulumda liste, raf ve katalog kendiliğinden açılsın)."""
    return yol.read_text(encoding="utf-8") if yol.exists() else bos


def listeye_ekle(kart, url, bilgi, baslik, analiz):
    """Telefondan yakalanan her şeyin tek okunur listesi: En yeni üstte."""
    yol = VAULT / LISTE_GORELI
    isaret = "<!-- yeni girisler buraya -->\n\n"
    metin = dosya_oku(yol, "# Yakalananlar\n\n" + isaret)
    kart_yolu = kart.relative_to(VAULT).as_posix().replace(' ', '%20')
    if f"]({kart_yolu})" in metin:  # Bu kart listede zaten var
        return
    if isaret not in metin:  # Dosya elle bozulduysa giriş kaybolmasın, sona eklensin
        metin = metin.rstrip() + "\n\n" + isaret
    giris = (f"### {time.strftime('%Y-%m-%d')} · {bilgi.get('uploader') or '?'} · {baslik[:70]}\n"
             f"- **Ne:** {ilk_madde(analiz, 'Ne anlatıyor')}\n"
             + (f"- **Neden:** {ilk_madde(analiz, 'Neden attın')}\n" if "## Neden attın" in analiz else "")
             + f"- **Sana:** {ilk_madde(analiz, 'Sen nerede kullanırsın')}\n"
             f"- **Sıradaki:** {ilk_madde(analiz, 'Sıradaki adım')}\n"
             + (f"- [Kaynak]({url}) · " if url else "- ")
             + f"[Kart]({kart_yolu})\n\n")
    atomik_yaz(yol, metin.replace(isaret, isaret + giris, 1))


def proje_bul(analiz):
    """'## Proje' bölümü → (proje adı, madde). Bölüm yoksa (None, None): Model biçimi bozmuş demektir."""
    if "## Proje\n" not in analiz:
        return None, None
    parca = analiz.split("## Proje\n")[-1].split("\n## ")[0]
    satirlar = [s.strip() for s in parca.splitlines() if s.strip()]
    ad = (satirlar[0].strip("`*#. ").lower() if satirlar else "")
    if ad not in PROJELER:
        return "", ""
    madde = next((s.lstrip("-• ").strip() for s in satirlar[1:]), "") or ilk_madde(analiz, "Sen nerede kullanırsın")
    return ad, madde


def projeye_ekle(kart, url, bilgi, baslik, analiz):
    """Projeye yarayan kart, projenin yakalananlar dosyasına en yeni üstte düşer. Aynı kart iki kez yazılmaz."""
    ad, madde = proje_bul(analiz)
    if not ad:
        return
    yol = VAULT / PROJELER[ad] / "yakalananlar.md"
    metin = yol.read_text(encoding="utf-8") if yol.exists() else (
        f"---\nkind: note\nproject: {ad}\nvisibility: internal\naliases: [{ad} yakalananlar]\n---\n\n"
        f"# {ad}: Yakalananlar\n\nTelefondan yakalanıp bu projeye yarayan kaynaklar, kendiliğinden (analiz.py).\n\n"
        + PROJE_ISARET)
    if f"/{kart.stem}|" in metin:  # Tam bağlantı: `k1`, `k1-uzun` içinde aranmaz
        return
    if PROJE_ISARET not in metin:  # Dosya elle bozulduysa giriş kaybolmasın, sona eklensin
        metin = metin.rstrip() + "\n\n" + PROJE_ISARET
    giris = (f"### {time.strftime('%Y-%m-%d')} · {bilgi.get('uploader') or '?'} · {baslik[:70]}\n- {madde}\n"
             + (f"- [Kaynak]({url}) · " if url else "- ") + f"[[{KART_KLASORU}/{kart.stem}|Kart]]\n\n")
    atomik_yaz(yol, metin.replace(PROJE_ISARET, PROJE_ISARET + giris, 1))


def fikirler(analiz):
    """'Değerli olabilecekler' bölümünden (tür, metin) çiftleri. Bölüm hiç yoksa None: Model biçimi bozmuş demektir."""
    if "## Değerli olabilecekler" not in analiz:
        return None
    parca = analiz.split("## Değerli olabilecekler")[-1].split("\n## ")[0]
    return re.findall(r"^\s*[-•]\s*\[([^\]\n]+)\]\s*(.+?)\s*$", parca, re.M)


def fikir_parcala(icerik):
    """'Ad: ne, deneme · Tetik: durum' → (ad, ne, tetik). Biçim bozuksa ad metnin başı, tetik 'yok' olur."""
    govde, _, tetik = icerik.partition("· Tetik:")
    if not tetik:
        govde, _, tetik = icerik.partition("Tetik:")
    ad, _, ne = govde.partition(":")
    if not ne.strip() or len(ad) > 80:
        ad, ne = govde[:60], govde
    return ad.strip(" *·"), ne.strip(" ·"), (tetik.strip(" ·") or "yok")


def raf_anahtari(ad):
    """Başlık karşılaştırması: büyük-küçük harf, boşluk ve noktalama fark etmez ('HyperFrames' = 'Hyperframes').
    Türkçe ı/I/İ/i tek harf sayılır: 'X ARACI' ile 'x aracı' aynı maddedir."""
    return re.sub(r"[^\w+#]+|_", "", ad.casefold().replace("\u0307", "").replace("ı", "i"))  # + ve # kalır: C, C++, C#


def rafa_yaz(metin, isaret, ad, ne, tetik, damga, bag):
    """Bir fikri raf metnine yazar, yeni metni döner. Rafta aynı adla başlık varsa yeni başlık AÇMAZ: o maddenin
    sonuna tarihli bir ek satırı düşer (aynı araç her yakalandığında ayrı başlık açılınca raf şişiyor, bilgi
    yedi ayrı yere dağılıyordu). Ad eşleşmesi tamdır (anahtar eşitliği); benzer ama farklı adlar ayrı kalır."""
    anahtar = raf_anahtari(ad)
    for b in re.finditer(r"^### (.+)$", metin, re.M):
        if anahtar and raf_anahtari(b.group(1)) == anahtar:
            sonraki = re.compile(r"^#{1,3} |^<!-- ", re.M).search(metin, b.end())
            son = sonraki.start() if sonraki else len(metin)
            # Yalnız maddenin kendi sonundaki boş satırlar toplanır; sonrasına (işaret, sıradaki başlık) dokunulmaz
            ek = f"\n- ek ({damga}): {ne} · **Tetik:** {tetik} · {bag}\n"
            return metin[:son].rstrip("\n") + ek + ("\n" + metin[son:] if metin[son:] else "")
    if isaret not in metin:  # Dosya elle bozulduysa fikir kaybolmasın, sona eklensin
        metin = metin.rstrip() + "\n\n" + isaret
    blok = f"### {ad}\n{ne}\n- **Tetik:** {tetik}\n- yeni ({damga}) · {bag}\n\n"
    return metin.replace(isaret, isaret + blok, 1)


def fikirleri_kaydet(kart, url, analiz):
    """Şu anki işe yaramasa da değerli olan her şey kaybolmaz; okul önceliği fikri elemez (2026-11-08).
    Raf düzeni (2026-11-10): Her fikir türüne göre kendi rafının BAŞINA, kendi başlığıyla yazılır (aramada tek
    başına bulunsun); elle yerleştirme yok. Raf dosyası yoksa Sınıflanmamış'a. Kart da Kart kataloğuna eklenir."""
    bulunan = fikirler(analiz) or []
    kart_bag = f"[Kart]({kart.relative_to(VAULT).as_posix().replace(' ', '%20')})"
    bag = (f"[Kaynak]({url}) · " if url else "") + kart_bag
    gruplar, ilk = {}, None
    for tur, icerik in bulunan:
        tur = tur.strip().lower()
        hedef = VAULT / RAF.get(tur, FIKIRLER_GORELI)
        if not hedef.exists():
            hedef = VAULT / FIKIRLER_GORELI
        ad, ne, tetik = fikir_parcala(icerik)
        ilk = ilk or (hedef, tetik)
        gruplar.setdefault(hedef, []).append((ad, ne, tetik, tur))
    isaret = "<!-- yeni fikirler buraya -->\n\n"
    for yol, bloklar in gruplar.items():
        metin = dosya_oku(yol, "# Sınıflanmamış\n\n" + isaret)  # Yalnız yedek raf eksik olabilir (yukarıdaki bakış)
        if kart_bag in metin:  # Bu kartın fikirleri bu rafta zaten var (raf tek yazımda dolar)
            continue
        for ad, ne, tetik, tur in bloklar:
            metin = rafa_yaz(metin, isaret, ad, ne, tetik, f"{time.strftime('%Y-%m-%d')}, {tur}", bag)
        atomik_yaz(yol, metin)
    kataloga_ekle(kart, analiz, ilk)


def kataloga_ekle(kart, analiz, ilk):
    """Kartı Kart kataloğunda ilk fikrinin rafının tablosuna ekler; fikir yoksa 'Rafsız' bölümüne."""
    yol = VAULT / KATALOG_GORELI
    metin = dosya_oku(yol, "# Kart kataloğu\n")
    if f"/{kart.stem}\\|" in metin or f"/{kart.stem}|" in metin:  # Tam bağlantı: `k1`, `k1-uzun` içinde aranmaz
        return
    if ilk:
        hedef, tetik = ilk
        raf = hedef.relative_to(VAULT).with_suffix("").as_posix().replace("/", " / ")
    else:
        raf, tetik = "Rafsız (fikir çıkmadı)", "yok"
    temiz = lambda s: s.replace("|", "/").replace("\n", " ")
    satir = (f"| [[{KART_KLASORU}/{kart.stem}\\|{kart.stem[:15]}]] | {temiz(ilk_madde(analiz, 'Ne anlatıyor'))} | "
             f"{temiz(ilk_madde(analiz, 'Neden attın')) if '## Neden attın' in analiz else '-'} | {temiz(tetik)} | yeni |\n")
    baslik = f"\n## {raf}\n"
    if baslik in metin:
        bas = metin.index(baslik)
        ayrac = metin.index("|---|", bas)
        satir_sonu = metin.index("\n", ayrac) + 1
        metin = metin[:satir_sonu] + satir + metin[satir_sonu:]
    else:
        metin = (metin.rstrip() + f"\n{baslik}\n| Kart | Ne | Neden attın (tahmin) | Tetik | Değer |\n"
                 f"|---|---|---|---|---|\n{satir}")
    atomik_yaz(yol, metin)


def ozet_cikar(analiz):
    """Telegram özeti: Modelin yazdığı üç satır + fikir başlıkları; ayrıntı kartta. Metin kesilmez (2026-11-08:
    Yarım cümle olmasın, ama kısa olsun). Kısa özet çıkmazsa 'Sen nerede kullanırsın' bölümünün tamamı gider.
    Ajan kipinde: 'Ne:' satırı + ajanın yorumlayacağı haberi; proje ve fikir uyarısı yok (o bölümler istenmedi)."""
    if yorum_kipi() == "ajan":
        parca = analiz.split("## Kısa özet")[-1].split("\n## ")[0] if "## Kısa özet" in analiz else ""
        ne = next((s.strip().strip("`") for s in parca.splitlines() if s.strip().strip("`").startswith("Ne:")), None)
        return f"{ne or 'Ne: ' + ilk_madde(analiz, 'Ne anlatıyor')}\n🧠 {AJAN_ADI} yorumlayıp yerleştirecek."
    if "## Kısa özet" in analiz:
        ozet = analiz.split("## Kısa özet")[-1].split("\n## ")[0].strip()
    else:
        ozet = analiz.split("## Sen nerede kullanırsın")[-1].split("## Sıradaki adım")[0].strip()
    proje_adi, _ = proje_bul(analiz)
    if proje_adi:
        ozet += f"\n📌 {proje_adi} projesine eklendi."
    elif proje_adi is None:
        ozet += "\n⚠️ Proje bölümü çıkmadı."
    bulunan = fikirler(analiz)
    if bulunan is None:
        return ozet + "\n⚠️ Bu analizde fikir bölümü çıkmadı."
    if bulunan:
        basliklar = "; ".join(icerik.split(":")[0].strip() for _, icerik in bulunan)
        return f"{ozet}\n💡 {len(bulunan)} fikir listede: {basliklar}"
    return ozet
