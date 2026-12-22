"""Bekleyen linkleri sıraya alır; sırası gelenleri hex olarak n8n'e verir. Kutuyu KAPATMAZ (README, tasarım kuralı 1).

n8n çıktısı: {"linkler": ["<hex>", ...], "bekleyen": 3, "reddedilen": ["..."]}
Kaynaklar: GitHub kutusundaki açık kayıtlar (telefon) ve vault'ta `bekliyor` duran kartlar (Ctrl+Alt+B).
Her biri durum.json "kayitlar" içinde kimliğiyle izlenir (bekliyor → isleniyor → silinir | bekliyor | birakildi);
kaydı kapatan ve deneme sayısını artıran analiz.py'dir (`sonucu_kaydet`).

Toplu analiz: yeni linkler `esik` (varsayılan 5) birikince ya da en eskisi `azami_saat` (varsayılan 24) bekleyince
verilir. Süre sınırı olmasa az link atılan bir günde son linkler sonsuza kadar bekler (sessiz ölüm). Yeniden
denemeler (1 saat, 6 saat) eşiği beklemez. Link komut satırına yalnız hex olarak çıkar (kural 5).
"""
import datetime as dt  # noqa: F401  (al.dt: testler)
import json
import subprocess
import sys
import time
from pathlib import Path

from yakala.ayar import ayar_hepsi
from yakala.kutu import (DOSYA_BEKLEME_SAAT, ajani_bekliyor, dosyasi_eksik, github_mesajlari, kutu_etiketle, kutu_kapat,
    masaustu_kartlari, sayfalari_birlestir)
from yakala.durum import AZAMI_DENEME, DurumKilidi, durum_oku, durum_yaz
from yakala.sira import karar, kutuyu_esle, mesaj_yuku

PROJE = Path(__file__).resolve().parent


def bildir(metin):
    subprocess.run([sys.executable, str(PROJE / "bildir.py"), metin.encode("utf-8").hex()], timeout=90,
                   capture_output=True)  # Çıktısı bizim JSON'umuza karışırsa n8n okuyamaz


def main():
    ayar = ayar_hepsi()
    esik = int(ayar.get("esik", 5))
    azami_saniye = float(ayar.get("azami_saat", 24)) * 3600
    depo = ayar.get("github_kutu")
    acik_zaman = time.time()
    acik = github_mesajlari(depo) if depo else []  # Ağ işleri kilit dışında
    simdi = time.time()
    kartlar = [dict(k, dosya_bekliyor=dosyasi_eksik(k["id"], simdi)) for k in masaustu_kartlari()]
    with DurumKilidi():
        durum = durum_oku()
        reddedilen = kutuyu_esle(durum, acik, kartlar, simdi, acik_zaman, notlu_acil=bool(ayar.get("notlu_beklemez")))
        verilecek, birakilan = karar(durum["kayitlar"], simdi, esik, azami_saniye)
        linkler = [durum["kayitlar"][x]["hex"] for x in verilecek]
        kapatilacak = list(durum["kapatilacak"])
        # Bırakılıp etiketi konamamış kayıtlar her turda yeniden etiketlenir (yoksa sıfırlama yolu kalmaz)
        etiketlenecek = [x for x, k in durum["kayitlar"].items()
                         if x.startswith("gh-") and k.get("durum") == "birakildi" and not k.get("etiket")]
        bekleyen = sum(1 for k in durum["kayitlar"].values() if k.get("durum") == "bekliyor")
        durum["gorulen"] = durum["gorulen"][-300:]
        durum["son_kontrol"] = time.strftime("%Y-%m-%dT%H:%M:%S")  # Kalp atışı: bekçi buna bakabilir
        durum_yaz(durum)
    sonuc = {"linkler": linkler, "bekleyen": bekleyen, "reddedilen": [m for _, m in reddedilen]}
    try:  # Buradan sonraki hata linkleri düşürmesin: onlar zaten `isleniyor` yazıldı
        kapandi = [x for x in kapatilacak if kutu_kapat(depo, x)]  # Başarıdan sonra kapatılamamış kayıtlar
        etiket = {x: kutu_etiketle(depo, x) for x, _ in reddedilen}
        etiket.update({x: kutu_etiketle(depo, x) for x in etiketlenecek})
        if kapandi or etiketlenecek:
            with DurumKilidi():
                durum = durum_oku()
                durum["kapatilacak"] = [x for x in durum.get("kapatilacak", []) if x not in kapandi]
                for x in etiketlenecek:
                    if etiket.get(x) and x in durum.get("kayitlar", {}):
                        durum["kayitlar"][x].update(etiket=True, etiket_zaman=time.time())
                durum_yaz(durum)
        satirlar = [f"• {m}  ({'kutuda hata etiketiyle' if etiket.get(x) else 'kutuda açık'})" for x, m in reddedilen]
        satirlar += [f"• {x}: analiz {AZAMI_DENEME} kez 2 saatte bitmedi, artık denenmiyor" for x in birakilan]
        if satirlar:  # Reddedilen ya da bırakılan link sessizce kaybolmasın
            bildir("⚠️ Yakala bunları işleyemedi:\n" + "\n".join(satirlar))
    except Exception as e:
        sonuc["tur_hatasi"] = f"{type(e).__name__}: {e}"[:200]
    return sonuc


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    try:
        print(json.dumps(main(), ensure_ascii=False))
    except Exception as e:  # Ağ kopması normaldir, bir sonraki turda yeniden denenir
        print(json.dumps({"linkler": [], "bekleyen": None, "reddedilen": [],
                          "ag_hatasi": f"{type(e).__name__}: {e}"[:200]}, ensure_ascii=False))
