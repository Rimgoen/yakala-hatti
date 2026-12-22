"""Dizin üretici: bilgi kartlarından dizin.md ve isler/<iş>.md çıkarır. Model çağırmaz.
Örnek: python3 -m v2.dizin --bilgi teslim/bilgi --kapsam ../veri/kapsamlar.md
Dizin elle düzenlenmez: her üretimde baştan yazılır (elle eklenen satır kaybolur); iki üretim bayt bayt aynıdır.
Çıkış kodu: 0 bitti · 1 bitti ama kusurlu kart var (dizine girmedi, dizinin sonunda listelenir) · 2 girdi hatası."""
import argparse
import os
import sys
from pathlib import Path

from . import bilgi, dosya, kapsam

ILK_SATIR = "Bu dosya üretilir; değiştirmek için kartı düzelt. Elle eklenen satır bir sonraki üretimde silinir."
SATIR_SINIRI = 220
KISA_DOGRULAMA = {"dogrulandi": "doğrulandı", "kismen": "kısmen doğru", "kaynagin-sozu": "kaynağın sözü", "curutuldu": "çürütüldü"}


def _kisalt(metin, sinir):
    if len(metin) <= sinir:
        return metin
    return metin[:max(1, sinir - 1)].rsplit(" ", 1)[0].rstrip(" ,;:·") + "…"


def satir(ust, kart_yolu, orta):
    """Kart başına TEK satır, en çok 220 karakter: ad · ne · (işler ya da durumlar) · doğrulama ve son bakılan gün · kart dosyası.
    Sığmazsa yalnız 'ne' kısaltılır (kelime sınırında, … ile); ad, doğrulama ve dosya yolu hiç kesilmez."""
    dogrulama = KISA_DOGRULAMA.get(ust["dogrulama"], ust["dogrulama"])
    son = f"{orta} · {dogrulama} {bilgi.gun_yaz(ust['son_bakildi'], yil=True)} · {kart_yolu}"
    bas = f"- {ust['ad']} · "
    kalan = SATIR_SINIRI - len(bas) - len(" · ") - len(son)
    if kalan < 12:   # çok uzun dosya adı ya da iş listesi: orta kısmı da kısalt
        son = f"{_kisalt(orta, 30)} · {dogrulama} {bilgi.gun_yaz(ust['son_bakildi'], yil=True)} · {kart_yolu}"
        kalan = max(12, SATIR_SINIRI - len(bas) - len(" · ") - len(son))
    return f"{bas}{_kisalt(ust['ne'], kalan)} · {son}"


def _sirala(kartlar):
    return sorted(kartlar, key=lambda u: u["id"], reverse=True)   # dosya adı tarihle başlar: en yeni üstte


def dizin_satiri(ust, kart_on_eki, dosya=None):
    """dosya: kartın dosya adı (verilmezse id'den türetilir)."""
    isler = ", ".join(ust["isler"]) if ust["isler"] else "—"
    return satir(ust, f"{kart_on_eki}/{dosya or bilgi.dosya_adi(ust['id']) + '.md'}", isler)


def kur(kartlar, kategoriler, isler, kart_on_eki, kusurlu=(), dosyalar=None):
    """(dizin metni, {iş anahtarı: metin}). kartlar: geçerli kartların üst bilgileri. dosyalar: {id: dosya adı}."""
    dosyalar = dosyalar or {}
    gecerli = [u for u in kartlar if u["gecerli"] == "evet"]
    gecersiz = len(kartlar) - len(gecerli)
    s = [ILK_SATIR, "", "# Bilgi dizini", "",
         f"{len(gecerli)} geçerli kart" + (f" ({gecersiz} kart artık geçerli olmadığı için dizinde yok; dosyası duruyor)" if gecersiz else "") + ".",
         "Kullanım: önce aşağıdaki kategori listesinden içinde bulunduğun DURUMA uyanı seç, sonra o başlığın altındaki satırlara bak; "
         "ayrıntı kart dosyasında. Sözle aramak için: `python3 -m v2.bul \"render çok uzun sürüyor\"`. "
         "Söz araması \"bulamadım\" derse bu \"bizde yok\" demek değildir (yalnız kelime köküne bakar): kategoriye bak. "
         "Kategorilerin hiçbiri uymuyorsa bizde yok demektir: saha araştırması yap; bulduğunu bilgi kartı olarak ekle.",
         "Satır biçimi: ad · ne · işler (— ise şu an bir işe bağlı değil) · doğrulama ve son bakılan gün · kart dosyası", "",
         "## Kategoriler"]
    for k in kategoriler:
        n = sum(1 for u in gecerli if k["anahtar"] in u["durumlar"])
        sozler = ", ".join(f'"{x}"' for x in k.get("ornek_sozler", []))
        s.append(f"- [{k['anahtar']}] {k['ad']} ({n} kart): {k['tanim']}" + (f" Örnek sözler: {sozler}." if sozler else ""))
    for k in kategoriler:
        ilgili = _sirala([u for u in gecerli if k["anahtar"] in u["durumlar"]])
        if not ilgili:
            continue
        s += ["", f"## [{k['anahtar']}] {k['ad']}"]
        s += [dizin_satiri(u, kart_on_eki, dosyalar.get(u["id"])) for u in ilgili]
    if kusurlu:
        s += ["", "## Dizine giremeyen kartlar (kartı düzelt, sonra dizini yeniden üret)"]
        s += [f"- {ad}: {'; '.join(k)}" for ad, k in sorted(kusurlu)]
    is_metinleri = {}
    for i in isler:
        ilgili = _sirala([u for u in gecerli if i["anahtar"] in u["isler"]])
        if not ilgili:
            continue
        m = [ILK_SATIR, "", f"# {i['ad']} için işe yarayabilecekler", "",
             f"{len(ilgili)} kart. Satır biçimi: ad · ne · [hangi durumda: kategori anahtarı, tanımı dizinin başında] · doğrulama ve son bakılan gün · kart dosyası", ""]
        for u in ilgili:
            durum = "[" + ", ".join(u["durumlar"]) + "]"   # kategori anahtarı: kısa; tanımı dizin.md'nin başında
            m.append(satir(u, f"../{kart_on_eki}/{dosyalar.get(u['id']) or bilgi.dosya_adi(u['id']) + '.md'}", _kisalt(durum, 70)))
        is_metinleri[i["anahtar"]] = "\n".join(m) + "\n"
    return "\n".join(s) + "\n", is_metinleri


def _yaz(yol, metin):
    gecici = yol.with_name(yol.name + ".yeni")
    gecici.write_bytes(metin.encode("utf-8"))
    dosya.yerine_koy(gecici, yol)


def uret(kart_klasoru, cikti, kapsam_yolu=None, kategoriler=None):
    """Kartları okur, dizin.md ve isler/*.md yazar. Dönen: {'giren', 'gecersiz', 'kusurlu': [(dosya, kusurlar)], 'isler': [...]}."""
    kart_klasoru, cikti = Path(kart_klasoru), Path(cikti)
    kategoriler = kategoriler or bilgi.kategorileri_oku()
    isler = kapsam.oku(kapsam_yolu) if kapsam_yolu else []
    okunan = bilgi.klasor_oku(kart_klasoru, kategoriler, {i["anahtar"] for i in isler} if isler else None)
    iyi = [k["ust"] for k in okunan if not k["kusurlar"]]
    kusurlu = [(k["yol"].name, k["kusurlar"]) for k in okunan if k["kusurlar"]]
    if not isler:   # kapsam dosyası verilmediyse iş adları anahtarın kendisi
        isler = [{"anahtar": a, "ad": a} for a in sorted({i for u in iyi for i in u["isler"]})]
    on_ek = os.path.relpath(kart_klasoru, cikti).replace(os.sep, "/")
    metin, is_metinleri = kur(iyi, kategoriler, isler, on_ek, kusurlu, {k["ust"]["id"]: k["yol"].name for k in okunan if not k["kusurlar"]})
    cikti.mkdir(parents=True, exist_ok=True)
    _yaz(cikti / "dizin.md", metin)
    is_klasoru = cikti / "isler"
    is_klasoru.mkdir(exist_ok=True)
    for eski in sorted(is_klasoru.glob("*.md")):   # artık kartı kalmayan işin görünümü kalkar (yalnız üretilmiş dosyalar)
        if eski.stem not in is_metinleri:
            try:
                uretilmis = eski.read_text(encoding="utf-8").startswith(ILK_SATIR)
            except (OSError, UnicodeDecodeError):
                uretilmis = False
            if uretilmis:
                eski.unlink()
    for anahtar, m in is_metinleri.items():
        _yaz(is_klasoru / f"{anahtar}.md", m)
    return {"giren": sum(1 for u in iyi if u["gecerli"] == "evet"), "gecersiz": sum(1 for u in iyi if u["gecerli"] != "evet"),
            "kusurlu": kusurlu, "isler": sorted(is_metinleri)}


def main(argv=None):
    p = argparse.ArgumentParser(description="Yakala v2: bilgi kartlarından dizin ve iş görünümleri üretir.")
    p.add_argument("--bilgi", required=True, help="bilgi klasörü (içinde kartlar/); dizin.md ve isler/ buraya yazılır")
    p.add_argument("--kapsam", help="işlerin kapsam dosyası (iş adları ve iş denetimi için)")
    a = p.parse_args(argv)
    kok = Path(a.bilgi)
    if not (kok / "kartlar").is_dir():
        print("GİRDİ HATASI: bilgi klasöründe 'kartlar' yok.", file=sys.stderr)
        return 2
    if a.kapsam and not Path(a.kapsam).is_file():
        print("GİRDİ HATASI: iş listesi dosyası bulunamadı.", file=sys.stderr)
        return 2
    s = uret(kok / "kartlar", kok, a.kapsam)
    print(f"Dizin üretildi: {s['giren']} kart dizinde, {s['gecersiz']} geçersiz kart dizin dışında, "
          f"{len(s['kusurlu'])} kusurlu kart; iş görünümü: {', '.join(s['isler']) or 'yok'}.")
    for ad, kusurlar in s["kusurlu"]:
        print(f"  KUSURLU: {ad}: {'; '.join(kusurlar)}", file=sys.stderr)
    return 1 if s["kusurlu"] else 0


if __name__ == "__main__":
    sys.exit(main())
