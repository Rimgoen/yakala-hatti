"""'Bizde var mı' araması: bilgi kartlarında sözle arar. Model çağırmaz, ağ kullanmaz.
Örnek: python3 -m v2.bul "render çok uzun sürüyor"
        python3 -m v2.bul --kategori guc-yetmeyince      (bir kategorinin bütün kartları)
Arar: tetik sözleri, ad, 'ne', 'ayrica' (kaynaktaki ikinci bulgular) ve kartın kategorilerinin tanımı ile örnek sözleri.
En iyi 5 kartın dizin satırını ve tazelik uyarısını basar.
Eşleşme kök düzeyindedir (büyük-küçük harf, Türkçe harf ve ek farkına dayanıklı); ANLAM araması yoktur:
'bilgisayarım kasıyor' sözü 'render uzun sürüyor' kartını bulmaz, ortak kök yoksa. Bu yüzden sözle bulamayınca
"bizde yok" HÜKMÜ VERMEZ: "Sözle bulamadım" der ve kategori listesini basar; hükmü kategoriye bakan verir.
Yalnız hiç kart yoksa ya da soru boşsa tam şunu basar: Bizde yok. Saha araştırması yap; bulduğunu bilgi kartı olarak ekle."""
import argparse
import datetime as dt
import math
import os
import re
import sys
from pathlib import Path

from . import bilgi, dizin, sindir

YOK = "Bizde yok. Saha araştırması yap; bulduğunu bilgi kartı olarak ekle."
KOK = Path(__file__).resolve().parent.parent
BULAMADIM = ("Sözle bulamadım. Bu, \"bizde yok\" demek DEĞİL: arama yalnız kelime köküne bakar, aynı durum kartta başka "
             "kelimeyle yazılmış olabilir.")
ZAYIF = "Eşleşme zayıf (sorunun bir kısmı tutmadı); aradığın bu olmayabilir. Kategorilere de bak:"
ZAYIF_ESIK = 0.5   # en iyi eşleşme bunun altındaysa kategori listesi de basılır
AGIRLIK = {"tetik": 3.0, "ad": 2.5, "ne": 2.0, "ayrica": 1.5, "kategori": 1.0}
ESIK = 0.3   # sorgu ağırlığının en az bu kadarı eşleşmeli; altı 'bizde yok' sayılır
DOLGU = set("ve ile icin bir bi bu su o de da mi mu ne ya ama cok daha en gibi var yok lazim gerek gerekiyor bana ben benim "
            "bizim biz sen senin nasil neden olan olarak sey bisi bisey istiyorum ariyor ariyorum mi mu ki diye kadar hem "
            "veya yada her sonra once simdi".split())


def duzle(metin):
    """Büyük-küçük harf ve Türkçe harf farkını siler: 'Ekran Kartım' → 'ekran kartim'."""
    m = str(metin).replace("İ", "i").replace("I", "i").lower()
    for a, b in (("ı", "i"), ("ç", "c"), ("ğ", "g"), ("ö", "o"), ("ş", "s"), ("ü", "u"), ("â", "a"), ("î", "i"), ("û", "u")):
        m = m.replace(a, b)
    return m


def sozcukler(metin):
    return [s for s in re.findall(r'[a-z0-9]+', duzle(metin)) if s not in DOLGU and len(s) >= 2]


def esles(a, b):
    """Kök eşleşmesi: aynı söz; ya da kısa olan (en az 3 harf) uzunun başı ('ses' ~ 'sesi'); ya da ilk 4 harf ortak
    ('yetmiyor' ~ 'yetmeyince', 'kartım' ~ 'kartı')."""
    if a == b:
        return True
    kisa, uzun = (a, b) if len(a) <= len(b) else (b, a)
    if len(kisa) < 3:
        return False
    if uzun.startswith(kisa):
        return True
    return len(kisa) >= 4 and kisa[:4] == uzun[:4]


def _alanlar(ust, kategoriler):
    kat = {k["anahtar"]: k for k in kategoriler}
    kat_metin = " ".join(f"{kat[d]['ad']} {kat[d]['tanim']} {' '.join(kat[d].get('ornek_sozler', []))}" for d in ust["durumlar"] if d in kat)
    return {"tetik": sozcukler(" ".join(ust["tetik"])), "ad": sozcukler(ust["ad"]), "ne": sozcukler(ust["ne"]),
            "ayrica": sozcukler(" ".join(ust.get("ayrica", []))), "kategori": sozcukler(kat_metin)}


def ara(sorgu, kartlar, kategoriler, en_cok=5):
    """kartlar: geçerli kartların üst bilgileri. Dönen: [(puan, üst bilgi, eşleşen sorgu sözleri)], en iyiden başlayarak.
    Sık geçen söz (ör. 'yapay zekâ') az, seyrek söz çok puan getirir; tetik sözü en ağır alandır."""
    soru = list(dict.fromkeys(sozcukler(sorgu)))
    gecerli = [u for u in kartlar if u.get("gecerli") == "evet"]
    if not soru or not gecerli:
        return []
    alanlar = [(u, _alanlar(u, kategoriler)) for u in gecerli]
    n = len(gecerli)

    def en_iyi_alan(q, a):
        return max((AGIRLIK[ad] for ad, sozler in a.items() if any(esles(q, s) for s in sozler)), default=0.0)

    onem = {}
    for q in soru:
        df = sum(1 for _, a in alanlar if en_iyi_alan(q, a))
        onem[q] = math.log(1 + n / (df or 0.5))   # hiçbir kartta geçmeyen söz en ağır: eşleşmeyince puanı düşürür
    tavan = sum(onem.values()) * AGIRLIK["tetik"]
    sonuc = []
    for u, a in alanlar:
        eslesen = [(q, en_iyi_alan(q, a)) for q in soru]
        puan = sum(onem[q] * w for q, w in eslesen) / tavan
        if puan >= ESIK:
            sonuc.append((round(puan, 4), u, [q for q, w in eslesen if w]))
    sonuc.sort(key=lambda x: (-x[0], x[1]["id"]))
    return sonuc[:en_cok]


def tazelik_uyarisi(ust, bugun, cabuk_gun=14, yavas_gun=180):
    """Kartın bilgisinin yaşı ve doğrulama durumu için kısa uyarılar (liste; boş olabilir)."""
    u = []
    try:
        gun = (dt.date.fromisoformat(bugun) - dt.date.fromisoformat(ust["son_bakildi"])).days
    except ValueError:
        gun = None
    if gun is not None:
        if ust["tazelik"] == "cabuk-eskir":
            if gun >= cabuk_gun:
                u.append(f"fiyat ve sürüm bilgisi {gun} günlük, kullanmadan önce yeniden bak")
            else:
                u.append(f"çabuk eskiyen bilgi (fiyat, sürüm); {gun} gün önce bakıldı" if gun else "çabuk eskiyen bilgi (fiyat, sürüm); bugün bakıldı")
        elif gun >= yavas_gun:
            u.append(f"bilgi {gun} günlük; hâlâ geçerli mi bak")
    if ust["dogrulama"] == "kaynagin-sozu":
        u.append("doğrulanmadı: yalnız kaynağın sözü")
    elif ust["dogrulama"] == "curutuldu":
        u.append("kaynağın asıl iddiası çürütüldü; kartı oku")
    elif ust["dogrulama"] == "kismen":
        u.append("kaynağın iddiası kısmen doğru; kartı oku")
    return u


def kategori_listesi(kartlar, kategoriler):
    """Kartı olan kategoriler (anahtar, ad, kart sayısı, tanım, örnek sözler) ve en sonda hüküm cümlesi.
    'Bizde yok' hükmünü kelime araması değil, bu listeye bakan (model ya da kullanıcı) verir."""
    gecerli = [u for u in kartlar if u.get("gecerli") == "evet"]
    s, bos = [], []
    for k in kategoriler:
        n = sum(1 for u in gecerli if k["anahtar"] in u["durumlar"])
        if not n:
            bos.append(k["ad"])
            continue
        sozler = ", ".join(f'"{x}"' for x in k.get("ornek_sozler", [])[:3])
        s.append(f"- [{k['anahtar']}] {k['ad']} ({n} kart): {k['tanim']}" + (f" Örnek: {sozler}." if sozler else ""))
    if bos:
        s.append("- Henüz kartı olmayan kategoriler: " + "; ".join(bos) + ".")
    s.append("Durumuna uyan kategori varsa kartlarını gör: python3 -m v2.bul --kategori <anahtar>")
    s.append("Hiçbiri uymuyorsa: " + YOK)
    return s


def kategori_kartlari(anahtar, bilgi_klasoru, kategoriler=None):
    """Bir kategorinin geçerli kartları, dizin satırı olarak (en yeni üstte). Dönen: (metin, çıkış kodu)."""
    kategoriler = kategoriler or bilgi.kategorileri_oku()
    k = next((x for x in kategoriler if x["anahtar"] == anahtar), None)
    if k is None:
        return "Böyle bir kategori yok. Kategoriler: " + ", ".join(x["anahtar"] for x in kategoriler) + ".\n", 2
    okunan = [o for o in bilgi.klasor_oku(Path(bilgi_klasoru) / "kartlar", kategoriler) if not o["kusurlar"]]
    ilgili = sorted((o for o in okunan if o["ust"]["gecerli"] == "evet" and anahtar in o["ust"]["durumlar"]),
                    key=lambda o: o["ust"]["id"], reverse=True)
    if not ilgili:
        return f"[{anahtar}] {k['ad']}: bu kategoride kart yok. " + YOK + "\n", 0
    s = [f"[{anahtar}] {k['ad']} ({len(ilgili)} kart): {k['tanim']}"]
    for o in ilgili:
        s.append(dizin.dizin_satiri(o["ust"], "kartlar", o["yol"].name))
        if o["ust"].get("ayrica"):
            s.append("   bu kaynakta ayrıca: " + "; ".join(o["ust"]["ayrica"]))
    s.append("Aradığın bunların arasında değilse: " + YOK)
    return "\n".join(s) + "\n", 0


def cevap_kur(sorgu, bilgi_klasoru, bugun=None, en_cok=5, kategoriler=None, ayar=None):
    """Aramayı yapar, basılacak metni döner."""
    bilgi_klasoru = Path(bilgi_klasoru)
    kategoriler = kategoriler or bilgi.kategorileri_oku()
    ayar = ayar or {}
    bugun = bugun or dt.date.today().isoformat()
    okunan = [k for k in bilgi.klasor_oku(bilgi_klasoru / "kartlar", kategoriler) if not k["kusurlar"]]
    kartlar, dosyalar = [k["ust"] for k in okunan], {k["ust"]["id"]: k["yol"].name for k in okunan}
    bulunan = ara(sorgu, kartlar, kategoriler, en_cok)
    soru = list(dict.fromkeys(sozcukler(sorgu)))
    if not bulunan:
        if not soru or not any(u.get("gecerli") == "evet" for u in kartlar):   # boş soru ya da boş veritabanı: aranacak şey yok
            return YOK + "\n"
        return "\n".join([BULAMADIM] + kategori_listesi(kartlar, kategoriler)) + "\n"
    s = [f"Bizde var: {len(bulunan)} kart (en iyi eşleşme üstte)."]
    for no, (puan, u, eslesen) in enumerate(bulunan, 1):
        s.append(f"{no}. " + dizin.dizin_satiri(u, "kartlar", dosyalar.get(u["id"]))[2:])
        for uyari in tazelik_uyarisi(u, bugun, int(ayar.get("bilgi_cabuk_eskir_gun", 14)), int(ayar.get("bilgi_yavas_eskir_gun", 180))):
            s.append(f"   uyarı: {uyari}")
        ikinci = sozcukler(" ".join(u.get("ayrica", [])))
        if ikinci and any(esles(q, x) for q in eslesen for x in ikinci):
            s.append("   bu kaynakta ayrıca: " + "; ".join(u["ayrica"]))
        tutmayan = [q for q in soru if q not in eslesen]
        s.append(f"   eşleşen sözler: {', '.join(eslesen)} (puan {puan:.2f})" + (f" · eşleşmeyen: {', '.join(tutmayan)}" if tutmayan else ""))
    if bulunan[0][0] < ZAYIF_ESIK:
        s += [ZAYIF] + kategori_listesi(kartlar, kategoriler)
    return "\n".join(s) + "\n"


def main(argv=None):
    p = argparse.ArgumentParser(description="Yakala v2: 'bizde var mı' araması (model çağırmaz).")
    p.add_argument("sorgu", nargs="*", help="aranacak söz, günlük dille")
    p.add_argument("--kategori", help="söz aramak yerine bu kategorinin bütün kartlarını bas (anahtar; ör. guc-yetmeyince)")
    p.add_argument("--bilgi", help="bilgi klasörü (varsayılan: ayardaki 'bilgi_klasoru')")
    p.add_argument("--bugun", help="bugünün tarihi, YYYY-AA-GG (tazelik hesabı için; sınamada kullanılır)")
    p.add_argument("--en-cok", type=int, default=5)
    p.add_argument("--ayar", help="ayar dosyası (varsayılan: v2/ayar.json)")
    a = p.parse_args(argv)
    ayar = sindir.ayar_oku(a.ayar)
    klasor = Path(a.bilgi or os.environ.get("YAKALA_V2_BILGI") or ayar.get("bilgi_klasoru", "teslim/bilgi"))
    if not klasor.is_absolute():
        klasor = KOK / klasor
    if not (klasor / "kartlar").is_dir():
        print(f"GİRDİ HATASI: bilgi klasörü bulunamadı ({klasor}).", file=sys.stderr)
        return 2
    if a.kategori:
        metin, kod = kategori_kartlari(a.kategori, klasor)
        sys.stdout.write(metin)
        return kod
    if not a.sorgu:
        print("GİRDİ HATASI: aranacak söz ya da --kategori ver.", file=sys.stderr)
        return 2
    sys.stdout.write(cevap_kur(" ".join(a.sorgu), klasor, a.bugun, a.en_cok, ayar=ayar))
    return 0


if __name__ == "__main__":
    sys.exit(main())
