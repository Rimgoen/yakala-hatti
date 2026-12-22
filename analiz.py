"""Bir bağlantıyı analiz edip vault'a yakala kartı olarak yazar. İnce giriş: iş yakala/ altındaki parçalarda.

Kullanım: .venv/Scripts/python.exe analiz.py <url> [--kuru]

Adımlar (yakala/hat.py): türünü bul ve oku (medya, gemini, okuyucu) -> analiz (model: claude -p) -> kart (yaz).
Son satır her zaman tek satır JSON'dur; n8n bunu okur: {"ok": true/false, "adim": ..., ...}
Hata olursa çıkış kodu 1 döner, böylece n8n Telegram'a haber verir (sessiz ölüm yok).
"""
import importlib
import json
import os  # noqa: F401  (analiz.os: testler)
import subprocess  # noqa: F401  (analiz.subprocess: testler)
import sys
import types

from yakala.durum import KIMLIK_ISARET, Kilit, isleme_basladi, sonucu_kaydet
from yakala.hat import gemini_ekle, isle, isle_kart
from yakala.medya import link_temizle
from yakala.ortak import Hata, adres_gizle

# --- Cephe: parçalar yakala/ altında, eski adları burada ---------------------------------------------------
# Parçalardaki her ad `analiz.<ad>` olarak da okunur (testler ve elle çağrılar için). `analiz.<ad> = değer` yazılınca
# değer, o adı taşıyan bütün parçalara da geçer: yoksa atama yalnız burada kalır, parça kendi kopyasıyla sürerdi.
_PARCALAR = tuple(importlib.import_module(f"yakala.{ad}") for ad in (
    "ortak", "ayar", "kutu", "durum", "medya", "adlar", "gemini", "tepki", "okuyucu", "elek", "slayt", "belge", "gecmis", "model", "akis", "dogrula", "paket", "yaz",
    "sira", "hat"))


class _Cephe(types.ModuleType):
    def __setattr__(self, ad, deger):
        super().__setattr__(ad, deger)
        for parca in _PARCALAR:
            if ad in vars(parca):
                setattr(parca, ad, deger)


for _parca in _PARCALAR:
    globals().update({_ad: _deger for _ad, _deger in vars(_parca).items() if not _ad.startswith("__")})
sys.modules[__name__].__class__ = _Cephe


def _yuk():
    """--hex ile gelen yük: (metin, kimlik). Kimliksiz yük (elle çağrı, eski kuyruk) durum kaydı tutmaz."""
    a = sys.argv[1:]
    if a[:1] != ["--hex"] or len(a) < 2:
        return None, None
    metin, _, kimlik = bytes.fromhex(a[1]).decode("utf-8").partition(KIMLIK_ISARET)
    return metin, (kimlik.strip() or None)


def main():
    argumanlar = sys.argv[1:]
    if argumanlar[:1] == ["--hex"]:
        argumanlar = [_yuk()[0]] + argumanlar[2:]
    if not argumanlar:
        raise Hata("link", "kullanım: analiz.py <url> [--kuru] | --hex <hex>")
    if argumanlar[0] == "gemini-ekle" and len(argumanlar) > 1:
        with Kilit():
            return gemini_ekle(argumanlar[1])
    kuru = "--kuru" in argumanlar
    kimlik = None if kuru else _yuk()[1]
    if argumanlar[0].startswith("kart:"):
        with Kilit():
            isleme_basladi(kimlik)
            return isle_kart(argumanlar[0][5:], kuru)
    ilk, _, notu = argumanlar[0].partition("\nNot: ")  # "Yakala + Not" kısayolundan gelen neden
    url = link_temizle(ilk)
    with Kilit():
        isleme_basladi(kimlik)
        return isle(url, kuru, notu=notu.strip())


def _gelen_link():
    """Hata mesajında gösterilecek link: `--hex` ile geldiyse çözülmüş hâli. Adresteki kullanıcı adı ve parola gösterilmez."""
    a = sys.argv[1:]
    try:
        link = bytes.fromhex(a[1]).decode("utf-8").split("\n")[0] if a[:1] == ["--hex"] else (a[0] if a else None)
    except (ValueError, IndexError):
        link = a[0] if a else None
    return adres_gizle(link) if link else link


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    try:
        sonuc = main()
        kod = 0
    except Hata as e:
        sonuc = {"ok": False, "adim": e.adim, "hata": str(e), "url": _gelen_link()}
        kod = 1
    except Exception as e:  # Beklenmeyen hata da haber verilsin
        sonuc = {"ok": False, "adim": "beklenmeyen", "hata": f"{type(e).__name__}: {e}"[:300],
                 "url": _gelen_link()}
        kod = 1
    try:
        _, kimlik = _yuk()
        if kimlik and "--kuru" not in sys.argv:
            sonuc = sonucu_kaydet(kimlik, sys.argv[2], sonuc)
    except Exception as e:  # Kayıt tutulamadıysa da sonuç haber verilsin; bayat `isleniyor` 2 saatte sıraya döner
        sonuc["durum_hatasi"] = f"{type(e).__name__}: {e}"[:200]
    print(json.dumps(sonuc, ensure_ascii=False))
    # n8n'den --hex ile çağrılınca hata da normal çıktıdır: Akış durmaz, Telegram'a haber gider.
    sys.exit(0 if sys.argv[1:2] == ["--hex"] else kod)
