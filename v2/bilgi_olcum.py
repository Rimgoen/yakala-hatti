"""Bilgi dilimi için ölçüm dosyasını (olcum.md) kurar: koşu ölçüsü, süre tahmini, dizin kanıtı, arama sınaması, hüküm sözü sayımı.
Örnek: python3 -m v2.bilgi_olcum --bilgi teslim/bilgi --kapsam ../veri/kapsamlar.md --sorular teslim/bilgi/arama-sorulari.json
Model çağırmaz. Hüküm vermez; sayar ve çıktıyı aynen koyar. Dizini yeniden üretir (kanıt için), başka hiçbir şeye dokunmaz."""
import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

from . import bilgi, bul, dizin

TERIMLER = ["README", "SSH", "API", "bash", "token", "repo", "depo", "skill", "terminal", "WSL", "lisans", "binaural", "CUDA"]


def _say(olculer, alan):
    """İlk (aramalı) çağrının ölçüsü; akış yoksa '?'. 'araclar' için araç adları."""
    d = olculer[0].get(alan) if olculer else None
    if d is None:
        return "?"
    return ", ".join(d) if isinstance(d, list) else str(d)


def _ozet(klasor):
    """dizin.md ve isler/*.md için sha256 (dosya adı sırasıyla)."""
    dosyalar = [klasor / "dizin.md"] + sorted((klasor / "isler").glob("*.md"))
    return {str(d.relative_to(klasor)): hashlib.sha256(d.read_bytes()).hexdigest()[:16] for d in dosyalar}


def kur(bilgi_klasoru, kapsam_yolu, sorular, kaba_sayim=None, haftalik=36, hepsi=205, bugun=None):
    k = Path(bilgi_klasoru)
    kategoriler = bilgi.kategorileri_oku()
    kosu = json.loads((k / "kosu.json").read_text(encoding="utf-8")) if (k / "kosu.json").exists() else {"kartlar": []}
    okunan = bilgi.klasor_oku(k / "kartlar", kategoriler)
    s = ["# Ölçüm: Yakala v2, ikinci dilim (bilgi kartı, dizin, arama)", "",
         "Bu dosyayı `python3 -m v2.bilgi_olcum` kurar; sayılar ölçümdür, yorum yoktur. Hüküm denetçinindir.", ""]

    # 1. kart başına süre ve çağrı
    s += ["## 1. Kart başına süre ve model çağrısı", "",
          "| Kart | Sonuç | Süre (sn) | Model çağrısı | İşçide açık araç | Arama (kod saydı) | Açılan sayfa (kod saydı) | Açılamayan sayfa | Modelin bildirdiği arama+sayfa | Liste fiyatı karşılığı ($) |",
          "|---|---|---|---|---|---|---|---|---|---|"]
    adresler = {o["ust"]["id"]: len(o["ust"].get("bakilan", [])) for o in okunan if not o["kusurlar"]}
    sureler, ucretler, cagrilar = [], [], []
    for x in kosu["kartlar"]:
        olculer = x.get("olculer", [])
        adim = olculer[0].get("adim") if olculer else None
        ucret = sum(o.get("ucret_usd") or 0 for o in olculer)
        sureler.append(x["sure_sn"]); ucretler.append(ucret); cagrilar.append(x["cagri"])
        s.append(f"| {x.get('ad', x['id'])} | {'yazıldı' if x['durum'] == 'yazilacak' else 'işlenemedi'} | {x['sure_sn']:.0f} | {x['cagri']} | "
                 f"{_say(olculer, 'araclar')} | {_say(olculer, 'arama')} | {_say(olculer, 'sayfa')} | {_say(olculer, 'acilamayan')} | "
                 f"{x.get('model_arama_sayisi') if x.get('model_arama_sayisi') is not None else '?'} | {ucret:.2f} |")
    if sureler:
        n = len(sureler)
        ort, ort_ucret, paralel = sum(sureler) / n, sum(ucretler) / n, 4
        s += ["", f"Toplam: {n} kart, {sum(cagrilar)} model çağrısı, duvar saati {kosu.get('toplam_sure_sn', 0):.0f} sn (4 kart yan yana). "
              f"Kart başına ortalama {ort:.0f} sn ve {sum(cagrilar) / n:.1f} çağrı; en uzun kart {max(sureler):.0f} sn. "
              f"Liste fiyatı karşılığı toplam {sum(ucretler):.2f} $, kart başına {ort_ucret:.2f} $ (abonelikte para değil limit harcar).",
              "", "Arama ve açılan sayfa sayısı işçinin adım adım akışından KODLA sayılır (ilk çağrı; ikinci çağrı aramasız düzeltmedir). "
              "'Açılan sayfa': hata dönmeyen sayfa açma. Sınırı: giriş ya da ödeme duvarı dönen sayfa da 'açıldı' sayılır; içerik geldi mi kod bilemez. "
              "'İşçide açık araç' koşunun başında işçinin bildirdiği araç listesidir; internet okuma dışında araç varsa kart yazılmaz. "
              "'?' : komut akış vermedi (sayılamadı).",
              "", "### Kaba süre tahmini (bu koşunun ortalamasından; tahmindir)", "",
              "| Kart sayısı | Model çağrısı | Süre (4 yan yana) | Süre (tek tek) | Liste fiyatı karşılığı |", "|---|---|---|---|---|"]
        for ad, adet in ((f"{haftalik} (bir hafta)", haftalik), (f"{hepsi} (hepsi)", hepsi)):
            s.append(f"| {ad} | ~{adet * sum(cagrilar) / n:.0f} | ~{adet * ort / paralel / 60:.0f} dk | ~{adet * ort / 60:.0f} dk | ~{adet * ort_ucret:.0f} $ |")
        s += ["", "Tahminin dayanağı yalnız bu 7 kart; uzun videolu ya da çok iddialı kartlarda süre artabilir, limit dolarsa koşu yarıda kalır."]

    # 2. kartlar: alanlar, durum, hüküm sözü
    s += ["", "## 2. Kartlar: alan denetimi, durum sayısı, hüküm sözü sayımı", "",
          "| Kart dosyası | Alan denetimi | Durum (kategori) | İş | Doğrulama | Bakılan adres | Gövdede hüküm sözü | Gövdede teknik iz |", "|---|---|---|---|---|---|---|---|"]
    toplam_yasak = 0
    terim_sayisi = {}
    for o in okunan:
        u = o["ust"]
        yasak = bilgi.yasak_sozler(o["govde"])
        toplam_yasak += len(yasak)
        for t in TERIMLER:
            adet = len(re.findall(rf'(?<![A-Za-zçğıöşü]){re.escape(t)}', o["govde"]))
            if adet:
                terim_sayisi[t] = terim_sayisi.get(t, 0) + adet
        s.append(f"| {o['yol'].name} | {'geçti' if not o['kusurlar'] else 'KUSUR: ' + '; '.join(o['kusurlar'])} | {', '.join(u.get('durumlar', []))} | "
                 f"{', '.join(u.get('isler', [])) or '—'} | {u.get('dogrulama', '?')} | {len(u.get('bakilan', []))} | "
                 f"{', '.join(yasak) or '0'} | {', '.join(bilgi.teknik_izler(o['govde'])) or '0'} |")
    s += ["", f"Sayım (betik): {len(okunan)} kart dosyası; alan denetiminden geçen {sum(1 for o in okunan if not o['kusurlar'])}; "
          f"en az bir durumu olan {sum(1 for o in okunan if o['ust'].get('durumlar'))}; gövdelerde hüküm sözü toplamı {toplam_yasak}. "
          f"Aranan hüküm sözleri: {', '.join(bilgi.YASAK_HUKUMLER)}.",
          "Gövdelerde geçen teknik terimler (yasak değil, bilgi için sayıldı): "
          + (", ".join(f"{t} {a}" for t, a in sorted(terim_sayisi.items(), key=lambda x: -x[1])) or "yok") + "."]

    # 3. dizin kanıtı
    dizin.uret(k / "kartlar", k, kapsam_yolu)
    ilk = _ozet(k)
    dizin.uret(k / "kartlar", k, kapsam_yolu)
    ikinci = _ozet(k)
    elle = "- Elle sıkıştırılmış kayıt · bu satır kartlarda yok"
    with (k / "dizin.md").open("a", encoding="utf-8") as f:
        f.write(elle + "\n")
    bozuk = _ozet(k)
    dizin.uret(k / "kartlar", k, kapsam_yolu)
    ucuncu = _ozet(k)
    dizin_metni = (k / "dizin.md").read_text(encoding="utf-8")
    kart_satirlari = [x for x in dizin_metni.splitlines() if x.startswith("- ") and "kartlar/" in x]
    is_satirlari = [x for d in sorted((k / "isler").glob("*.md")) for x in d.read_text(encoding="utf-8").splitlines() if x.startswith("- ")]
    s += ["", "## 3. Dizin: üretim kanıtı", "",
          "| Adım | dizin.md ve isler/*.md özetleri (sha256, ilk 16) |", "|---|---|",
          f"| 1. üretim | {ilk} |", f"| 2. üretim | {ikinci} |",
          f"| dizin.md sonuna elle satır eklendi | dizin.md: {bozuk['dizin.md']} |", f"| 3. üretim | {ucuncu} |", "",
          f"- İki üretim bayt bayt aynı mı: **{'evet' if ilk == ikinci else 'HAYIR'}**.",
          f"- Elle eklenen satır yeniden üretimde kayboldu mu: **{'evet' if elle not in dizin_metni and ucuncu == ilk else 'HAYIR'}** "
          f"(eklenince özet değişti: {'evet' if bozuk != ilk else 'hayır'}; üretimden sonra ilk özete döndü: {'evet' if ucuncu == ilk else 'hayır'}).",
          f"- İlk satır: \"{dizin_metni.splitlines()[0]}\"",
          f"- Dizinde kart satırı {len(kart_satirlari)} (bir kart her durumunun altında bir kez görünür), en uzunu {max(map(len, kart_satirlari), default=0)} karakter (sınır 220); "
          f"'ne' açıklaması kısaltılan satır {sum(1 for x in kart_satirlari if '…' in x)}.",
          f"- İş görünümleri: {', '.join(sorted(ilk)[1:]) or 'yok'}; satır {len(is_satirlari)}, en uzunu {max(map(len, is_satirlari), default=0)} karakter; kısaltılan {sum(1 for x in is_satirlari if '…' in x)}."]

    # 4. arama
    s += ["", "## 4. Arama: 'bizde var mı'", ""]
    dosya = {o["ust"]["id"]: o["yol"].name for o in okunan if not o["kusurlar"]}
    for baslik, liste in sorular:
        s += [f"### {baslik}", "", "| Söz | Beklenen | Sonuç | Sıra |", "|---|---|---|---|"]
        ayrinti = []
        for soz, beklenen in liste:
            cevap = bul.cevap_kur(soz, k, bugun)
            if beklenen is None:
                kart_dondu = cevap.startswith("Bizde var")   # kart dönmedi: ya tam 'Bizde yok' ya da 'Sözle bulamadım' + kategori listesi
                nasil = "tam 'Bizde yok' cümlesi" if cevap == bul.YOK + "\n" else "'Sözle bulamadım' + kategori listesi; 'Bizde yok' son satırda koşullu"
                s.append(f"| \"{soz}\" | kart dönmemeli | {'TUTMADI (kart döndü)' if kart_dondu else 'kart dönmedi (' + nasil + ')'} | - |")
            else:
                hedef = [d for i, d in dosya.items() if i.startswith(beklenen)]
                satirlar = [x for x in cevap.splitlines() if re.match(r'^\d+\. ', x)]
                sira = next((no for no, x in enumerate(satirlar, 1) if hedef and hedef[0] in x), None)
                s.append(f"| \"{soz}\" | {hedef[0] if hedef else beklenen + ' (kartı yok)'} | "
                         f"{'ilk 3te' if sira and sira <= 3 else ('ilk 3te DEĞİL' if sira else 'BULUNAMADI')} | {sira or '-'} |")
            ayrinti += [f"$ python3 -m v2.bul \"{soz}\"", cevap.rstrip("\n"), ""]
        s += ["", "```", *ayrinti[:-1], "```", ""]

    # 5. kategori listesi
    s += ["## 5. Kategori listesi", "", f"{len(kategoriler)} kategori (sınır 15). Bu koşuda kart sayısı ve 98 kart için kaba sayım:", ""]
    kaba = json.loads(Path(kaba_sayim).read_text(encoding="utf-8")) if kaba_sayim else None
    s += ["| Kategori | Bu koşuda kart | 98 karttan kaba sayım |", "|---|---|---|"]
    for kat in kategoriler:
        n = sum(1 for o in okunan if not o["kusurlar"] and kat["anahtar"] in o["ust"]["durumlar"])
        s.append(f"| {kat['ad']} | {n} | {sum(1 for v in kaba['atama'].values() if v == kat['anahtar']) if kaba else '?'} |")
    if kaba:
        s += ["", f"Kaba sayım toplamı: {len(kaba['atama'])} kart ({kaba.get('not', '')})"]
    oneriler = kosu.get("kategori_onerileri", [])
    s += ["", "Bu koşuda modelin kategori önerisi: " + ("; ".join(f"{o['ad']}: {o['oneri']}" for o in oneriler) if oneriler else "yok") + "."]
    return "\n".join(s) + "\n"


def main(argv=None):
    p = argparse.ArgumentParser(description="Yakala v2: bilgi dilimi ölçüm dosyası.")
    p.add_argument("--bilgi", required=True)
    p.add_argument("--kapsam", required=True)
    p.add_argument("--sorular", required=True, help='JSON: [["başlık", [["söz", "beklenen kart id öneki ya da null"], ...]], ...]')
    p.add_argument("--kaba-sayim", help='JSON: {"not": "...", "atama": {"kart id": "kategori anahtarı"}}')
    p.add_argument("--bugun")
    a = p.parse_args(argv)
    sorular = json.loads(Path(a.sorular).read_text(encoding="utf-8"))
    metin = kur(a.bilgi, a.kapsam, sorular, a.kaba_sayim, bugun=a.bugun)
    (Path(a.bilgi) / "olcum.md").write_text(metin, encoding="utf-8")
    print(f"olcum.md yazıldı ({len(metin)} karakter).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
