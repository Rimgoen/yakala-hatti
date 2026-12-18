"""Tek komut: kart klasörü + kapsam dosyası girer; sindirim (JSON) ve rapor metni çıkar.
Örnek: python3 -m v2.calistir --kartlar ../veri/kartlar --kapsam ../veri/kapsamlar.md --cikti teslim
Yalnız --cikti klasörüne yazar; kartlara, kapsam dosyasına ve notlara dokunmaz.
Çıkış kodu: 0 rapor çıktı · 2 girdi hatası (klasör yok, kart yok, iş listesi boş) · 3 arıza (model kartların çoğunu sindiremedi)."""
import argparse
import json
import os
import sys
from pathlib import Path

from . import dosya, kapsam, kart, olcum, rapor, sindir


class GirdiHatasi(Exception):
    """Girdi eksik ya da yanlış (kart klasörü yok, iş listesi boş). Mesajı sade Türkçedir; rapor yerine o yazılır."""


def _yaz(yol, metin):
    """Önce geçici dosyaya, sonra yerine: yarıda kesilen koşu durum dosyasını bozmaz."""
    gecici = yol.with_name(yol.name + ".yeni")
    gecici.write_text(metin, encoding="utf-8")
    dosya.yerine_koy(gecici, yol)


def cikis_kodu(sonuc):
    """0: rapor çıktı. 3: arıza (modele giden kartların yarısından çoğu sindirilemedi). Girdi hatası 2'dir (main)."""
    giden, ariza = sonuc.get("modele_giden", 0), sonuc.get("model_arizasi", 0)
    return 3 if giden and ariza * 2 > giden else 0


def calistir(kartlar_yolu, kapsam_yolu, cikti, yakalananlar=None, son=None, gun=None, bitis=None,
             bastan=False, ayar_yolu=None, gunluk=print, onceki_kosu=None):
    ayar = sindir.ayar_oku(ayar_yolu)
    cikti = Path(cikti)
    cikti.mkdir(parents=True, exist_ok=True)
    ilk_satir, son_satir = ayar.get("rapor_ilk_satir", ""), ayar.get("rapor_son_satir", "")
    try:
        if not Path(kartlar_yolu).is_dir():
            raise GirdiHatasi("kart klasörü bulunamadı")
        if bitis and not kart.gecerli_tarih(bitis):
            raise GirdiHatasi("raporun son günü geçerli bir tarih değil")
        if not Path(kapsam_yolu).is_file():
            raise GirdiHatasi("iş listesi dosyası bulunamadı")
        isler = kapsam.oku(kapsam_yolu)
        if not isler:
            raise GirdiHatasi("iş listesi boş")
    except GirdiHatasi as e:   # arıza 'bir şey yok' gibi görünmesin: rapor yerine nedeni yazılır, durum dosyasına dokunulmaz
        _yaz(cikti / "telegram.txt", rapor.ariza_metni(str(e), ilk_satir, son_satir))
        raise
    kartlar = kart.klasor_oku(kartlar_yolu, int(ayar.get("kart_metin_siniri", 3300)))
    if son:
        kartlar = kartlar[-int(son):]
    json_yolu = cikti / "sindirim.json"
    onceki = None
    if json_yolu.exists() and not bastan:
        try:
            onceki = json.loads(json_yolu.read_text(encoding="utf-8"))
        except ValueError:
            dosya.yerine_koy(json_yolu, json_yolu.with_name("sindirim.bozuk.json"))   # bozuk durum silinmez, kenara alınır
            gunluk("Uyarı: eski sindirim.json okunamadı; sindirim.bozuk.json diye kenara alındı, kartlar yeniden sorulacak.")
    sonuc = sindir.sindir(kartlar, isler, ayar, onceki=onceki if isinstance(onceki, dict) else None, gunluk=gunluk)
    _yaz(json_yolu, json.dumps(sonuc, ensure_ascii=False, indent=1))
    metin = rapor.yaz(sonuc, gun=int(gun or ayar.get("rapor_gun", 3)), bitis=bitis,
                      sinir=int(ayar.get("rapor_karakter_siniri", 3500)), ilk_satir=ilk_satir, son_satir=son_satir)
    _yaz(cikti / "telegram.txt", metin)
    if yakalananlar:
        diger = json.loads(Path(onceki_kosu).read_text(encoding="utf-8")) if onceki_kosu else None
        _yaz(cikti / "olcum.md", olcum.yaz(sonuc, olcum.eski_atamalar(yakalananlar), ayar.get("bos_fiiller", []), diger=diger))
    gunluk(f"Bitti: {sonuc['kart_sayisi']} kart, {sonuc['sindirilen']} sindirildi, {sonuc['islenemeyen']} işlenemedi. "
           f"Rapor {len(metin)} karakter. Çıktı: {cikti}/")
    if sonuc["model_arizasi"]:
        gunluk(f"ARIZA: modele giden {sonuc['modele_giden']} karttan {sonuc['model_arizasi']} tanesi sindirilemedi "
               f"({sonuc['eski_sonucu_korunan']} kartın eski sonucu korundu). Ayrıntı sindirim.json içinde ('ayrinti').")
    return sonuc, metin


def main(argv=None):
    p = argparse.ArgumentParser(description="Yakala v2: sindirim ve sabah raporu (hiçbir nota yazmaz).")
    p.add_argument("--kartlar", required=True, help="kart klasörü (*.md)")
    p.add_argument("--kapsam", required=True, help="işlerin kapsam dosyası")
    p.add_argument("--cikti", required=True, help="çıktı klasörü: sindirim.json, telegram.txt, olcum.md")
    p.add_argument("--yakalananlar", help="bugünkü atama listeleri klasörü (verilirse olcum.md yazılır)")
    p.add_argument("--son", type=int, help="yalnız en yeni N kart (deneme için)")
    p.add_argument("--gun", type=int, help="rapor kaç günü kapsasın (varsayılan ayardan: 3)")
    p.add_argument("--bitis", help="raporun son günü, YYYY-AA-GG (varsayılan: en yeni kartın günü)")
    p.add_argument("--bastan", action="store_true", help="önceki sindirim.json'u kullanma, hepsini yeniden sor")
    p.add_argument("--ayar", help="ayar dosyası (varsayılan: v2/ayar.json)")
    p.add_argument("--onceki-kosu", help="başka bir koşunun sindirim.json'u; verilirse iki koşunun tutarlılığı olcum.md'ye yazılır")
    a = p.parse_args(argv)
    try:
        sonuc, _ = calistir(a.kartlar, a.kapsam, a.cikti, a.yakalananlar, a.son, a.gun, a.bitis, a.bastan, a.ayar, onceki_kosu=a.onceki_kosu)
    except GirdiHatasi as e:
        print(f"GİRDİ HATASI: {e}. Rapor üretilmedi; telegram.txt içine nedeni yazıldı.", file=sys.stderr)
        return 2
    if not sonuc["kart_sayisi"]:
        print("GİRDİ HATASI: kart klasöründe hiç kart yok.", file=sys.stderr)
        return 2
    return cikis_kodu(sonuc)


if __name__ == "__main__":
    sys.exit(main())
