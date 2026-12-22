"""Okuma paketi: kaynak okunduktan sonra (indirme, döküm, kareler, Gemini) sonucu saklar. Model ya da kart adımı düşerse
yeniden deneme buradan sürer; aynı video ikinci kez inmez, dökülmez, Gemini'ye gitmez. Kart yazılınca paket silinir."""
import hashlib
import json
import os
import re
import shutil
import time

from yakala.ayar import PROJE, ayar_oku

PAKET_KLASORU = PROJE / "okuma"  # git dışında; paket başına bir klasör
PAKET_SURUMU = 2  # `bilgi` alanlarının anlamı değişince artar: eski sürümün paketi (ör. `_ozel_metin` işareti yok) kullanılmaz
PAKET_SAAT = 24  # Üçüncü deneme en geç 7 saat sonra: bundan eski paket bayattır, silinir
SAKLANAN_BILGI = ("title", "description", "uploader", "duration")  # ve hattın kendi "_..." alanları
SAKLANMAYAN = {"_tepki"}  # Yabancıların ham yorumları diske yazılmaz; yeniden denemede kart yorumsuz yazılır
# Modele gitmeyen ara dosyalar saklanmaz: videonun kendisi, ses, birleştirilmeden önceki tek tek görseller
ATLA = re.compile(r"(video|ses|agy|alt)\..*|(foto|makale\d*|slayt)_\d+\.jpg")
PAKET_BOYUT = 60_000_000  # bayt; aşan okuma saklanmaz, yeniden deneme baştan okur


def paket_acik():
    """ayarlar.json "okuma_paketi" (yoksa kapalı: her deneme baştan okur)."""
    return ayar_oku("okuma_paketi", False) is True


def _yer(url, gorsel=None):
    return PAKET_KLASORU / hashlib.sha256(f"{url}\n{getattr(gorsel, 'name', gorsel) or ''}".encode("utf-8")).hexdigest()[:20]


def paketi_kaydet(url, klasor, tur, metin, bilgi, sure, pano, gorsel=None):
    """Kaydedilemezse hat sürer (False): paket yalnız kolaylıktır."""
    yer = _yer(url, gorsel)
    gecici = yer.with_name(yer.name + ".yeni")
    try:
        shutil.rmtree(gecici, ignore_errors=True)
        gecici.mkdir(parents=True)
        dosyalar = [p for p in klasor.iterdir() if p.is_file() and not ATLA.fullmatch(p.name)]
        if sum(p.stat().st_size for p in dosyalar) > PAKET_BOYUT:
            raise ValueError("paket çok büyük")
        for p in dosyalar:
            shutil.copyfile(p, gecici / p.name)
        veri = {"surum": PAKET_SURUMU, "url": url, "zaman": time.time(), "tur": tur, "metin": metin, "sure": sure, "pano": pano.name if pano else None,
                "dosyalar": {p.name: p.stat().st_size for p in dosyalar},
                "bilgi": {k: v for k, v in bilgi.items() if k in SAKLANAN_BILGI or (k.startswith("_") and k not in SAKLANMAYAN)}}
        (gecici / "paket.json").write_text(json.dumps(veri, ensure_ascii=False), encoding="utf-8")
        shutil.rmtree(yer, ignore_errors=True)
        os.replace(gecici, yer)
        return True
    except (OSError, TypeError, ValueError):
        shutil.rmtree(gecici, ignore_errors=True)
        return False


def paketi_yukle(url, klasor, gorsel=None, simdi=None):
    """(tur, metin, bilgi, sure, pano) ya da None (paket yok, bayat ya da bozuk). Önce bütün paket denetlenir, dosyalar ancak
    hepsi sağlamsa iş klasörüne geçer: yarım kopya yeni okumaya karışmasın. Bozuk paket silinir, yoksa her deneme ona takılırdı."""
    yer = _yer(url, gorsel)
    if not yer.is_dir():
        return None
    ara, tasinan = klasor / ".paket", []
    try:
        veri = json.loads((yer / "paket.json").read_text(encoding="utf-8"))
        if veri["surum"] != PAKET_SURUMU or veri["url"] != url or not 0 <= (simdi or time.time()) - veri["zaman"] + 60 <= PAKET_SAAT * 3600:
            raise ValueError("bayat")
        if not (isinstance(veri["bilgi"], dict) and isinstance(veri["metin"], str) and isinstance(veri["dosyalar"], dict)
                and isinstance(veri["sure"], (int, float, type(None))) and isinstance(veri["tur"], (str, type(None)))
                and (veri["pano"] is None or veri["pano"] in veri["dosyalar"])):
            raise ValueError("biçim")
        ara.mkdir()
        for ad, boyut in veri["dosyalar"].items():
            if ad != os.path.basename(ad) or (yer / ad).stat().st_size != boyut:
                raise ValueError("eksik dosya")
            shutil.copyfile(yer / ad, ara / ad)
        for ad in veri["dosyalar"]:
            os.replace(ara / ad, klasor / ad)
            tasinan.append(klasor / ad)
        return veri["tur"], veri["metin"], veri["bilgi"], veri["sure"], (klasor / veri["pano"] if veri["pano"] else None)
    except (OSError, KeyError, TypeError, ValueError):
        for p in tasinan:  # Taşıma yarıda kaldıysa geçenler de geri alınır
            p.unlink(missing_ok=True)
        shutil.rmtree(yer, ignore_errors=True)
        return None
    finally:
        shutil.rmtree(ara, ignore_errors=True)


def paketi_sil(url, gorsel=None):
    shutil.rmtree(_yer(url, gorsel), ignore_errors=True)


def bayat_paketleri_sil(simdi=None):
    """Üç denemesi de bitmiş ya da kutudan elle kapatılmış bağlantının paketi diskte kalmasın."""
    try:
        for yer in PAKET_KLASORU.iterdir():
            if (simdi or time.time()) - yer.stat().st_mtime > PAKET_SAAT * 3600:
                shutil.rmtree(yer, ignore_errors=True)
    except OSError:
        pass
