"""Kapsam dosyasını (kullanıcının işleri) okur: her '## ' başlığı bir iş."""
import re
from pathlib import Path


def _anahtar(not_yolu, baslik):
    y = (not_yolu or baslik).replace("\\", "/").strip()
    parca = [p for p in y.split("/") if p]
    ad = parca[-1] if parca else baslik
    if ad.lower().startswith("readme") and len(parca) >= 2:
        ad = parca[-2]
    ad = re.sub(r'\.md$', '', ad, flags=re.I).lower()
    return re.sub(r'[^a-z0-9çğıöşü]+', '-', ad).strip('-') or "is"


def _ad(baslik, anahtar):
    if "/" in baslik or baslik.lower().endswith(".md"):   # başlık bir dosya yoluysa okunur ada çevir
        return anahtar.replace("-", " ").capitalize()
    return re.sub(r'\s*\(.*?\)\s*$', '', baslik).strip() or baslik


def oku(yol):
    isler, simdiki = [], None
    for satir in Path(yol).read_text(encoding="utf-8", errors="replace").splitlines():
        m = re.match(r'^##\s+(.+?)\s*$', satir)
        if m:
            simdiki = {"baslik": m.group(1), "alanlar": {}}
            isler.append(simdiki)
            continue
        m = re.match(r'^-\s*([^:]{2,12}):\s*(.+)$', satir)
        if m and simdiki is not None:
            simdiki["alanlar"][m.group(1).strip().lower()] = m.group(2).strip()
    sonuc, gorulen = [], set()
    for i in isler:
        a = i["alanlar"]
        anahtar = _anahtar(a.get("not", ""), i["baslik"])
        while anahtar in gorulen:
            anahtar += "-2"
        gorulen.add(anahtar)
        sonuc.append({"anahtar": anahtar, "ad": _ad(i["baslik"], anahtar), "durum": a.get("durum", ""),
                      "siradaki": a.get("sıradaki", ""), "ozet": a.get("özet", ""), "kapsam": a.get("kapsam", "")})
    return sonuc
