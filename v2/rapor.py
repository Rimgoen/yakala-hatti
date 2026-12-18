"""Sabah raporu: sindirim sonucundan kullanıcının Telegram'da okuyacağı tek düz metin. Model çağırmaz."""
import datetime as dt
import re

AYLAR = ["", "Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"]
DURUM_NOTU = {"bekliyor": "beklemede"}


def _gun(deger):
    """'YYYY-AA-GG' gerçek bir günse date döner; değilse None (ör. 31 Kasım). Rapor tek bozuk tarih yüzünden düşmez."""
    try:
        return dt.date.fromisoformat(str(deger or "")[:10]) if re.match(r'^\d{4}-\d{2}-\d{2}', str(deger or "")) else None
    except ValueError:
        return None


def son_gunler(sonuclar, gun, bitis=None):
    """Son 'gun' takvim gününün kartları. bitis verilmezse en yeni kartın günü.
    Döner: (seçilenler, ilk gün, son gün, tarihi okunamayan kart sayısı)."""
    gunler = [(_gun(s.get("tarih")), s) for s in sonuclar]
    tarihsiz = sum(1 for g, _ in gunler if g is None)
    son = _gun(bitis) if bitis else max((g for g, _ in gunler if g), default=None)
    if son is None:
        return [], None, None, tarihsiz
    ilk = son - dt.timedelta(days=max(1, gun) - 1)
    return [s for g, s in gunler if g and ilk <= g <= son], ilk, son, tarihsiz


def _aralik(ilk, son):
    if ilk == son:
        return f"{son.day} {AYLAR[son.month]}"
    if ilk.month == son.month:
        return f"{ilk.day}-{son.day} {AYLAR[son.month]}"
    return f"{ilk.day} {AYLAR[ilk.month]} - {son.day} {AYLAR[son.month]}"


def sade(metin):
    """Kullanıcıya giden satırdan bağlantı, dosya yolu ve işaretleme kalıntısını ayıklar."""
    m = re.sub(r'https?://\S+', '', str(metin or ""))
    m = re.sub(r'[*_`#|<>\[\]]', '', m)
    m = re.sub(r'[~.]?(?:[/\\][\w.-]+){2,}|\b[A-Za-z]:\\\S+|\b(?:[\w.-]+[/\\]){2,}[\w.-]*', '', m)   # dosya yolu (iki ve daha çok basamak)
    m = re.sub(r'\b[\w-]+(?:[/\\][\w-]+)*\.(?:md|py|json|txt|sh|cmd|vbs|ya?ml|toml|log)\b', '', m, flags=re.I)   # dosya adı
    m = re.sub(r'\b\d{9,}\b', '', m)                            # kimlik numarası
    return re.sub(r'\s+', ' ', m).strip(" ·-")


def _kisalt(metin, sinir):
    return metin if len(metin) <= sinir else metin[:max(1, sinir - 1)].rsplit(" ", 1)[0].rstrip(" ,;:") + "…"


def _buyuk(metin):
    return metin.replace("i", "İ").replace("ı", "I").upper()


def _ad(s):
    return sade(s.get("kisa_ad")) or _kisalt(sade(s.get("baslik")), 50) or "adsız kart"


ARIZA_SATIRI = "model cevap vermedi"


def ariza_metni(neden, ilk_satir="", son_satir=""):
    """Rapor hiç üretilemediğinde (kart klasörü yok, iş listesi boş) kullanıcıya gidecek sade metin."""
    return "\n".join([ilk_satir, "", f"Sabah raporu çıkmadı: {sade(neden)}. Bu bir arıza; 'yakalanan bir şey yok' demek değil. "
                      "Kartlarına ve notlarına dokunulmadı.", "", son_satir])


def _yaz(secilen, isler, ilk, son, ilk_satir, son_satir, tam, yer_goster, ad_goster, tarihsiz=0):
    """tam: adımı tam yazılacak kartların kimlikleri (en yeniler). Öbürleri yalnız adıyla (ad_goster) ya da sayıyla geçer.
    Hiçbir satır cümlenin ortasında kesilmez: bir adım ya tam yazılır ya hiç yazılmaz."""
    ad = {i["anahtar"]: i["ad"] for i in isler}
    durum = {i["anahtar"]: i.get("durum", "") for i in isler}
    yeni_once = sorted(secilen, key=lambda x: (x.get("tarih", ""), x.get("kart", "")), reverse=True)
    giren = [s for s in yeni_once if s["durum"] == "sindirildi" and s["is"] != "yok"]
    girmeyen = [s for s in yeni_once if s["durum"] == "sindirildi" and s["is"] == "yok"]
    arizali = [s for s in yeni_once if s["durum"] == "islenemedi" and s.get("ariza")]
    olmayan = [s for s in yeni_once if s["durum"] == "islenemedi" and not s.get("ariza")]
    s = [ilk_satir, ""]
    aralik = _aralik(ilk, son) if son else ""
    if not secilen:
        s.append("Bu günlerde yakalanmış kart yok; rapor boş.")
    elif arizali and not giren and not girmeyen:
        s.append(f"{aralik}: {len(secilen)} şey yakaladın ama bu kez sindirilemedi: {ARIZA_SATIRI}. Bu bir arıza; "
                 "'hiçbiri işine girmiyor' demek değil. Kartların duruyor, bir sonraki çalışmada yeniden denenir.")
    else:
        bas = f"{aralik}: {len(secilen)} şey yakaladın, {len(giren)} tanesi bir işine giriyor."
        gorunen = sum(1 for g in giren if g["kart"] in tam)
        if gorunen < len(giren):
            bas += (f" Hepsi tek mesaja sığmıyor: en yeni {gorunen} tanesinin adımı aşağıda, gerisi yalnız adıyla."
                    if gorunen else " Hepsi tek mesaja sığmıyor; aşağıda yalnız adlarıyla, işine göre.")
        else:
            bas += " Hangisi nereye, yarın ne yapılır:"
        s.append(bas)
        if arizali:
            s.append(f"Dikkat: {len(arizali)} kart sindirilemedi ({ARIZA_SATIRI}); bir sonraki çalışmada yeniden denenir.")
    sira = sorted({g["is"] for g in giren}, key=lambda a: (durum.get(a) == "bekliyor", -sum(1 for g in giren if g["is"] == a), a))
    for anahtar in sira:
        grup = [g for g in giren if g["is"] == anahtar]
        ek = DURUM_NOTU.get(durum.get(anahtar, ""), "")
        s += ["", f"{_buyuk(ad.get(anahtar, anahtar))} ({len(grup)}" + (f", iş {ek}" if ek else "") + ")"]
        kalan = []
        for g in grup:
            if g["kart"] not in tam:
                kalan.append(g)
                continue
            yer = f" [{sade(g['nereye'])}]" if yer_goster and g.get("nereye") else ""
            iz = "kanıtlı" if g["kanit"] == "kanitli" else "denenmedi"
            s.append(f"• {_ad(g)}{yer}: {sade(g['satir'])} ({iz})")
        if kalan and ad_goster:
            s.append(("• Ayrıca, yalnız adıyla: " if len(kalan) < len(grup) else "• Yalnız adıyla: ") + "; ".join(_ad(g) for g in kalan) + ".")
        elif kalan:
            s.append(f"• … ve {len(kalan)} kart daha bu işe giriyor.")
    if girmeyen:
        s += ["", f"HİÇBİR İŞE GİRMEYEN ({len(girmeyen)})"]
        if len(girmeyen) <= 3 and ad_goster and len(tam) >= len(giren):
            s += [f"• {_ad(g)}: {sade(g['neden_yok'])}" for g in girmeyen]
        elif ad_goster:
            s.append("• " + "; ".join(_ad(g) for g in girmeyen) + ".")
        else:
            s.append(f"• {len(girmeyen)} kart; nedenleri sindirim dökümünde.")
    if olmayan:
        s += ["", f"İŞLENEMEYEN ({len(olmayan)})"]
        for g in olmayan[:3]:
            s.append(f"• {_kisalt(sade(g['baslik']), 50)}: {sade(g['neden'])}")
        if len(olmayan) > 3:
            s.append(f"• … ve {len(olmayan) - 3} kart daha.")
    if tarihsiz:
        s += ["", f"Tarihi okunamayan {tarihsiz} kart bu rapora girmedi."]
    gorunenler = [g for g in giren if g["kart"] in tam]
    if gorunenler:
        aciklama = []
        if any(g["kanit"] != "kanitli" for g in gorunenler):
            aciklama.append("Denenmedi: yalnız videonun ya da yazının sözü.")
        if any(g["kanit"] == "kanitli" for g in gorunenler):
            aciklama.append("Kanıtlı: kartta kaynağına inilip doğrulandığı yazıyor.")
        s += ["", " ".join(aciklama)]
    s += ["", son_satir]
    return "\n".join(s)


def yaz(sindirim, gun=3, bitis=None, sinir=3500, ilk_satir="", son_satir=""):
    """Rapor metni; her durumda 'sinir' karakteri geçmez, ilk ve son satır korunur.
    Sığmazsa sırayla: yer bilgisi atılır; adımı tam yazılan kart sayısı en eskiden başlayarak azaltılır (kalanlar adıyla
    görünür, en yeniler tam kalır); o da sığmazsa adlar sayıya iner. Hiçbir adım cümlenin ortasında kesilmez."""
    secilen, ilk, son, tarihsiz = son_gunler(sindirim["sonuclar"], gun, bitis)
    isler = sindirim["isler"]
    giren = sorted((s for s in secilen if s["durum"] == "sindirildi" and s["is"] != "yok"),
                   key=lambda x: (x.get("tarih", ""), x.get("kart", "")), reverse=True)
    kimlikler = [g["kart"] for g in giren]
    denemeler = [(len(kimlikler), True, True)] + [(n, False, True) for n in range(len(kimlikler), -1, -1)] + [(0, False, False)]
    metin = ""
    for n, yer, ad_goster in denemeler:
        metin = _yaz(secilen, isler, ilk, son, ilk_satir, son_satir, set(kimlikler[:n]), yer, ad_goster, tarihsiz)
        if len(metin) <= sinir:
            return metin
    govde = metin[:-(len(son_satir) + 2)] if son_satir else metin   # son çare: gövdeyi satır sınırından kes, sabit satırları koru
    yer = sinir - len(son_satir) - 4
    return govde[:max(0, yer)].rsplit("\n", 1)[0] + "\n…\n\n" + son_satir
