"""Dökümdeki özel adlar: ses modeli adları duyduğu gibi yazar ("hiper freyms", "antropik"). Doğrusu çoğu zaman başlıkta ya
da açıklamada yazılıdır. Burası modelsizdir: yalnız iki yazım aynı okunuyorsa düzeltir, emin değilse dokunmaz."""
import difflib
import re

from yakala.ayar import ayar_oku

_HARF = str.maketrans("çğıöşüâîû", "cgiosuaiu")
_SOZCUK = re.compile(r"\w[\w+#]*")


def ad_duzelt_acik():
    """ayarlar.json "ad_duzelt" (yoksa kapalı: döküm ses modelinden geldiği gibi kalır)."""
    return ayar_oku("ad_duzelt", False) is True


def duz(s):
    """Büyük-küçük harf, Türkçe harf ve noktalama farkı silinmiş hâl."""
    return re.sub(r"[^a-z0-9]", "", s.replace("İ", "i").replace("I", "i").lower().translate(_HARF))


def okunus(s):
    """Kaba okunuş anahtarı: aynı ses için farklı yazımlar (c/k/q, ph/f, w/v, y/i, x/ks) tek harfe iner, çift harf teklenir."""
    s = duz(s)
    for a, b in (("ph", "f"), ("ck", "k"), ("th", "t"), ("sh", "s"), ("ch", "c"), ("q", "k"), ("c", "k"), ("w", "v"),
                 ("x", "ks"), ("y", "i")):
        s = s.replace(a, b)
    return re.sub(r"(.)\1+", r"\1", s)


def iskelet(s):
    return re.sub(r"[aeiou]", "", okunus(s))


def ozel_adlar(kaynak):
    """Saf: başlık ve açıklamadaki özel adlar. Kesin olanlar içinde büyük harf ya da rakam taşır (HyperFrames, GPT4);
    baş harfi büyük sözcük ancak cümle ortasındaysa ve satır "Her Sözcüğü Büyük" yazılmamışsa ad sayılır."""
    kesin, olasi = [], []
    for satir in re.split(r"[\n.!?:]+", re.sub(r"https?://\S+|[@#]\S+", " \n ", kaynak or "")):
        sozler = _SOZCUK.findall(satir)
        buyuk = sum(1 for s in sozler if s[:1].isupper())
        for i, s in enumerate(sozler):
            if len(duz(s)) < 5 or s.isdigit():
                continue
            if re.search(r"[a-zçğıöşü][A-ZÇĞİÖŞÜ]|[^\W\d]\d|\d[^\W\d]", s):
                kesin.append(s)
            elif i and s[:1].isupper() and not s.isupper() and buyuk <= len(sozler) / 2:
                olasi.append(s)
    return list(dict.fromkeys(kesin)), [a for a in dict.fromkeys(olasi) if a not in kesin]


def uclar(s):
    """Okunuşun ilk ve son sesi; sondaki okunmayan 'e' sayılmaz (code → kod)."""
    s = re.sub(r"(?<=[^aeiou])e$", "", okunus(s))
    return s[:1], s[-1:]


def ayni_ad_mi(soz, ad, kesin):
    """Dökümdeki söz bu adın yanlış yazılmışı mı? Aynı düz yazım (yalnız `kesin` adda: "eleven labs" → ElevenLabs) ya da
    sessiz harfleri, ilk ve son sesi aynı ve yazımı yakın. Kısa ya da belirsizse hayır: "cloud", "Claude" yapılmaz;
    "free pack" ile "FreePik", "stüdyosu" ile "Studios", "Unity AI" ile "Unity" ayrı kalır (gerçek dökümlerde görülen yanlış eşleşmeler)."""
    a, b = duz(soz), duz(ad)
    if a == b:
        return kesin
    k = iskelet(ad)
    if len(k) < (5 if " " in soz or "-" in soz else 4) or iskelet(soz) != k or uclar(soz) != uclar(ad):
        return False
    return difflib.SequenceMatcher(None, okunus(soz), okunus(ad), autojunk=False).ratio() >= (0.7 if len(k) >= 5 else 0.8)


def adlari_duzelt(dokum, kaynak):
    """Saf: (düzelmiş döküm, [(eski, yeni), ...]). En çok üç sözcük birleştirilir; kaynakta aynen geçen sözcüğe dokunulmaz."""
    kesin, olasi = ozel_adlar(kaynak)
    if not (kesin or olasi):
        return dokum, []
    bilinen = {duz(s) for s in _SOZCUK.findall(kaynak)}
    degisen = {}
    satirlar = []
    for satir in (dokum or "").split("\n"):
        sozler = list(_SOZCUK.finditer(satir))
        cikti, son, i = [], 0, 0
        while i < len(sozler):
            for n in (3, 2, 1):
                parca = sozler[i:i + n]
                if len(parca) < n or (n > 1 and any(not re.fullmatch(r"[ -]", satir[x.end():y.start()]) for x, y in zip(parca, parca[1:]))):
                    continue
                eski = satir[parca[0].start():parca[-1].end()]
                if n == 1 and duz(eski) in bilinen:
                    continue
                yeni = next((ad for grup, tam in ((kesin, True), (olasi if n == 1 else [], False))
                             for ad in grup if ayni_ad_mi(eski, ad, tam)), None)
                if yeni and yeni != eski:
                    cikti.append(satir[son:parca[0].start()] + yeni)
                    son = parca[-1].end()
                    degisen.setdefault((eski, yeni), None)
                    i += n
                    break
            else:
                i += 1
        satirlar.append("".join(cikti) + satir[son:])
    return "\n".join(satirlar), list(degisen)


def dokumu_duzelt(metin, bilgi):
    """Ses modelinden gelen döküm için: ayar açıksa adları düzeltir ve düzeltilenleri karta yazılmak üzere bilgiye koyar."""
    if not metin or not ad_duzelt_acik():
        return metin
    yeni, degisen = adlari_duzelt(metin, "\n".join(str(bilgi.get(a) or "") for a in ("title", "description")))
    if degisen:
        bilgi["_adlar"] = " · ".join(f"{a} → {b}" for a, b in degisen)  # hepsi: özgün yazım geri bulunabilsin
    return yeni
