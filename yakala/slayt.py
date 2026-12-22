"""Slayt okuyucu: TikTok fotoğraf gönderisi (kaydırılan resimler). İndirme aracı bu türü desteklemez; gönderinin
sayfası aynı araçla alınır, içindeki veriden slayt adresleri çıkarılır ve slaytlar ikişer ikişer tek resme dizilir."""
import json
import re
import shutil
from urllib.parse import urlsplit

from yakala.ortak import Hata, calistir
from yakala.ayar import METIN_SINIRI, ayar_oku
from yakala.medya import denetli_ac
from yakala.okuyucu import FOTO_SINIRI, _host

SLAYT_SINIRI = 12  # Modele giden en çok slayt (6 resim); fazlası varsa kart "Eksik okundu" der
SLAYT_TOPLAM = 60 * 1024 * 1024  # Bir gönderide inen slaytların toplamı; aşılırsa kalanı "okunamadı" sayılır
SLAYT_X, SLAYT_Y = 780, 1000  # Tek slaytın hücresi: ikisi yan yana 1560x1000, slayttaki yazı okunur kalır
_FOTO_YOLU = re.compile(r"/@([^/]+)/photo/(\d+)")


def foto_acik():
    """ayarlar.json "tiktok_foto" (yoksa kapalı: gönderi video sayılır, inmez). Yalnız sınıflandırma açıkken etkili."""
    return ayar_oku("tiktok_foto", False) is True


def _tiktok_sitesi(h):
    return h == "tiktok.com" or h.endswith(".tiktok.com")


def _gorsel_sunucusu(h):
    return bool(re.search(r"(^|\.)tiktokcdn(-[a-z]+)?\.com$", h))


def _slayt_adresi(a):
    try:
        return isinstance(a, str) and a.startswith("https://") and _gorsel_sunucusu(_host(a))
    except ValueError:  # "https://[" gibi ayrıştırılamayan adres bütün okumayı düşürmesin
        return False


def _tiktok_mu(url):
    return _tiktok_sitesi(_host(url))


def acik_adres(url):
    """Kısa TikTok bağlantısının (vt./vm.tiktok.com, tiktok.com/t/...) gösterdiği adres; yönlendirme yalnız tiktok.com içinde
    izlenir. Çözülemezse gelen adres."""
    if not _tiktok_mu(url) or re.match(r"/@[^/]+/(video|photo)/", urlsplit(url).path):
        return url
    try:
        with denetli_ac(url, {"User-Agent": "Mozilla/5.0"}, 20, _tiktok_sitesi) as cevap:
            return cevap.geturl()
    except (OSError, ValueError, Hata):
        return url


def foto_gonderisi(url):
    """TikTok fotoğraf gönderisiyse (hesap, gönderi no), değilse None. Kısa bağlantı için bir kez ağa çıkar."""
    if not foto_acik() or not _tiktok_mu(url):
        return None
    m = _FOTO_YOLU.search(urlsplit(acik_adres(url)).path)
    return (m.group(1), m.group(2)) if m else None


def sayfadaki_slaytlar(html):
    """Saf: TikTok sayfasındaki veriden (açıklama, slayt adresleri). Yalnız TikTok'un görsel sunucuları; adresi kullanılamayan
    slayt yerinde None olarak kalır (sıra ve toplam sayı bozulmasın). Veri yoksa ("", [])."""
    m = re.search(r'<script[^>]*id="__UNIVERSAL_DATA_FOR_REHYDRATION__"[^>]*>(.*?)</script>', html or "", re.S)
    try:
        oge = json.loads(m.group(1))["__DEFAULT_SCOPE__"]["webapp.video-detail"]["itemInfo"]["itemStruct"]
        resimler = oge["imagePost"]["images"]
    except (AttributeError, KeyError, TypeError, ValueError):
        return "", []
    adresler = []
    for r in resimler if isinstance(resimler, list) else []:
        liste = ((r.get("imageURL") or {}).get("urlList") or []) if isinstance(r, dict) else []
        adresler.append(next((a for a in liste if _slayt_adresi(a)), None))
    return str(oge.get("desc") or ""), adresler


def slayt_komutu(girdiler, cikti):
    """Saf: 1-2 slaytı tek resme dizen ffmpeg komutu; en-boy oranı korunur, boşluk beyaz."""
    komut = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y"]
    for g in girdiler:
        komut += ["-i", str(g)]
    hucre = (f"scale={SLAYT_X}:{SLAYT_Y}:force_original_aspect_ratio=decrease,"
             f"pad={SLAYT_X}:{SLAYT_Y}:(ow-iw)/2:(oh-ih)/2:color=white,setsar=1")
    if len(girdiler) == 1:
        komut += ["-vf", hucre]
    else:
        komut += ["-filter_complex", f"[0:v]{hucre}[a];[1:v]{hucre}[b];[a][b]hstack=inputs=2[o]", "-map", "[o]"]
    return komut + ["-frames:v", "1", "-q:v", "3", str(cikti)]


def slaytlari_indir(adresler, klasor):
    """Slaytları sırayla indirir; inen (slayt no, yol) çiftleri. İnmeyen atlanır (kart eksik olduğunu yazar)."""
    inen, toplam = [], 0
    for no, adres in enumerate(adresler, 1):
        if not adres:
            continue
        sinir = min(FOTO_SINIRI, SLAYT_TOPLAM - toplam)
        if sinir <= 0:
            break
        try:
            with denetli_ac(adres, {"User-Agent": "Mozilla/5.0", "Referer": "https://www.tiktok.com/"}, 30, _gorsel_sunucusu) as cevap:
                veri = cevap.read(sinir + 1)
        except (OSError, ValueError, Hata):
            continue
        toplam += len(veri)  # Kabul edilmeyen de sayılır: sınır inen veriyedir
        if 0 < len(veri) <= sinir:
            yol = klasor / f"slayt_{no}.jpg"
            yol.write_bytes(veri)
            inen.append((no, yol))
    return inen


def foto_oku(gonderi, klasor):
    """(metin, bilgi, ilk resim ya da None). Slaytlar foto.jpg, foto2.jpg... olur. Ne açıklama ne slayt çıkarsa Hata:
    kayıt eski yoldan üç kez denenir, sonra `hata` etiketiyle kutuda kalır."""
    hesap, no = gonderi
    sayfa = klasor / "sayfa"
    sayfa.mkdir()
    # `/photo/` adresini araç tanımıyor; aynı numara `/video/` ile açıklamayı ve sayfanın kendisini veriyor
    veri = json.loads(calistir(["yt-dlp", "--no-playlist", "--no-warnings", "--skip-download", "--write-pages", "-J",
                                f"https://www.tiktok.com/@{hesap}/video/{no}"], "slayt", 120, sayfa))
    aciklama, adresler = "", []
    for dokum in sorted(sayfa.glob("*.dump")):
        aciklama, adresler = sayfadaki_slaytlar(dokum.read_text(encoding="utf-8", errors="replace"))
        if adresler:
            break
    shutil.rmtree(sayfa, ignore_errors=True)
    aciklama = aciklama or veri.get("description") or ""
    inen = slaytlari_indir(adresler[:SLAYT_SINIRI], klasor)
    resimler, yerler, okunan = [], [], 0
    for i in range(0, len(inen), 2):
        cift = inen[i:i + 2]
        cikti = klasor / ("foto.jpg" if not resimler else f"foto{len(resimler) + 1}.jpg")
        try:
            calistir(slayt_komutu([y for _, y in cift], cikti), "slayt", 120)
        except Hata:
            continue
        if cikti.is_file():
            resimler.append(cikti)
            yerler.append(f"{cikti.name}: slayt " + " ve ".join(str(n) for n, _ in cift))
            okunan += len(cift)
    if not okunan and not aciklama.strip():
        raise Hata("slayt", "fotoğraf gönderisinin ne açıklaması ne slaytı okunabildi")
    satirlar = [f"TikTok fotoğraf gönderisi · @{veri.get('uploader') or hesap} · {len(adresler) or '?'} slayt, {okunan} tanesi okundu",
                f"Açıklama: {aciklama or '(yok)'}"]
    if veri.get("duration"):
        satirlar.append(f"Arka plandaki ses: {int(veri['duration'])} sn ({veri.get('track') or 'adı yok'}); yazıya dökülmedi")
    if yerler:
        satirlar.append("Resimler (soldan sağa): " + " · ".join(yerler))
    bilgi = {"id": no, "description": aciklama, "title": veri.get("title") or aciklama[:80], "uploader": veri.get("uploader") or hesap,
             "_araclar": "yt-dlp (sayfa), ffmpeg (slaytlar)", "_slayt": len(resimler)}
    if not adresler:
        bilgi["_slayt_eksik"] = "slayt adresleri sayfada bulunamadı, yalnız açıklama okundu"
    elif okunan < len(adresler):
        bilgi["_slayt_eksik"] = f"{len(adresler)} slaytın {okunan} tanesi okundu"
    return "\n".join(satirlar)[:METIN_SINIRI], bilgi, (resimler[0] if resimler else None)
