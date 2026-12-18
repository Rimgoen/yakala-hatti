"""Bekleyen linkleri sıraya alır; sırası gelenleri hex olarak n8n'e verir. Kutuyu KAPATMAZ (README, tasarım kuralı 1).

n8n çıktısı: {"linkler": ["<hex>", ...], "bekleyen": 3, "reddedilen": ["..."]}
Kaynaklar: GitHub kutusundaki açık kayıtlar (telefon) ve vault'ta `bekliyor` duran kartlar (Ctrl+Alt+B).
Her biri durum.json "kayitlar" içinde kimliğiyle izlenir (bekliyor → isleniyor → silinir | bekliyor | birakildi);
kaydı kapatan ve deneme sayısını artıran analiz.py'dir (`sonucu_kaydet`).

Toplu analiz: yeni linkler `esik` (varsayılan 5) birikince ya da en eskisi `azami_saat` (varsayılan 24) bekleyince
verilir. Süre sınırı olmasa az link atılan bir günde son linkler sonsuza kadar bekler (sessiz ölüm). Yeniden
denemeler (1 saat, 6 saat) eşiği beklemez. Link komut satırına yalnız hex olarak çıkar (kural 5).
"""
import datetime as dt
import json
import re
import subprocess
import sys
import time
from pathlib import Path

from analiz import (AJAN_SATIRI, AZAMI_DENEME, BAYAT_SANIYE, BEKLEMELER, KART_KLASORU, KIMLIK_ISARET, PY, VAULT,
                    DurumKilidi, Hata, ayar_hepsi, durum_oku, durum_yaz, kutu_etiketle, kutu_kapat, link_temizle)

PROJE = Path(__file__).resolve().parent


def github_mesajlari(depo):
    """Bekleme kutusundaki açık kayıtlar. GitHub'da süresiz durur: Bilgisayar haftalarca kapalı kalsa da link kaybolmaz."""
    r = subprocess.run(["gh", "api", "--paginate", f"repos/{depo}/issues?state=open&per_page=100&sort=created&direction=asc"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
    if r.returncode != 0:  # Hata yukarı çıkar: Kalp atışı yazılmaz, bekçi haber verir (ör. gh oturumu düştüyse)
        raise RuntimeError("gh: " + (r.stderr or "").strip()[:150])
    return sayfalari_birlestir(r.stdout)


def sayfalari_birlestir(metin):
    """`gh api --paginate` (sunucudaki 2.45'te --slurp yok) sayfaları art arda JSON dizileri olarak basar."""
    cozucu, kayitlar, i = json.JSONDecoder(), [], 0
    while i < len(metin):
        if metin[i].isspace():
            i += 1
            continue
        parca, i = cozucu.raw_decode(metin, i)
        kayitlar += parca
    return kayitlar


def masaustu_kartlari():
    """Vault'ta bekleyen ve analiz edilmemiş yakala kartları (telefon kartları analizle birlikte kapanır)."""
    r = subprocess.run([*PY, str(VAULT / "beyin.py"), "yakala", "liste", "--durum", "bekliyor"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60, cwd=VAULT)
    if r.returncode != 0:
        raise RuntimeError("yakala liste: " + (r.stderr or "").strip()[:150])
    return json.loads(r.stdout).get("kartlar", [])


DOSYA_BEKLEME_SAAT = 6  # K2: Ctrl+Alt+B görseli git'e girmez, PC bekçisi SSH ile gönderir (30 dk); en çok bu kadar beklenir


def dosyasi_eksik(kart_id, simdi, kutu=None):
    """Kartın andığı dosya (ekran görüntüsü, PDF) bu makinede yoksa ve kart 6 saatten gençse True: bu tur alma.

    6 saatten sonra yine alınır (dosyasız işlenir ya da deneme sınırına takılır, Telegram'a yazar): sessiz bekleme yok."""
    kutu = kutu or (VAULT / KART_KLASORU)
    try:
        govde = (kutu / f"{kart_id}.md").read_text(encoding="utf-8")
    except OSError:
        return False
    adlar = re.findall(r"\[\[[^\]]*?dosyalar/([^\]/\\|]+)", govde)
    if not adlar or all((kutu / "dosyalar" / ad).is_file() for ad in adlar):
        return False
    try:
        yas = simdi - dt.datetime.strptime(kart_id[:15], "%Y-%m-%d-%H%M").timestamp()
    except ValueError:
        return False
    return yas < DOSYA_BEKLEME_SAAT * 3600


def ajani_bekliyor(yol):
    """Analizi yazılmış, yorumu ayrı ajana bırakılmış kart (2026-12-09): `bekliyor` durur ama yeniden analize girmez.

    Telefon kartı da analizden sonra `bekliyor` kaldığı için bu bakış olmasa `kart-` olarak ikinci kez analiz edilirdi."""
    try:
        return AJAN_SATIRI in yol.read_text(encoding="utf-8")
    except OSError:
        return False


def mesaj_yuku(metin):
    """Kutu kaydının gövdesinden hex'e gidecek metin (link + varsa kullanıcının notu). Link yoksa Hata."""
    bul = re.search(r"https://\S+", metin or "")
    if not bul:
        raise Hata("link", "link yok")
    url = link_temizle(bul.group(0))
    # "Yakala + Not" kısayolu linkin altına "Not: ..." yazar (2026-11-10). Yalnız bu etiket okunur:
    # Uygulamaların linke eklediği tanıtım yazısı kullanıcının notu sanılmasın.
    not_bul = re.search(r"^\s*Not:\s*(.+)", (metin or "")[bul.end():], re.M | re.S | re.I)
    notu = re.sub(r"\s+", " ", not_bul.group(1)).strip()[:500] if not_bul else ""
    return url, url + (f"\nNot: {notu}" if notu else "")


def karar(kayitlar, simdi, esik, azami_saniye):
    """Saf karar (tasarım kuralı 4): hangi kayıtlar şimdi işe alınır. `kayitlar`ı yerinde günceller.

    Döner: (verilecek kimlikler, 2 saatte bitmediği için üçüncü denemesi de yanmış bırakılan kimlikler)."""
    birakilan = []
    for kimlik, k in kayitlar.items():  # Çökmüş analiz: 2 saatten eski `isleniyor` bir başarısız deneme sayılır
        if k.get("durum") == "isleniyor" and simdi - k.get("bas", simdi) > BAYAT_SANIYE:
            k["deneme"] = k.get("deneme", 0) + 1
            if k["deneme"] >= AZAMI_DENEME:
                k["durum"] = "birakildi"
                birakilan.append(kimlik)
            else:
                k["durum"], k["sonraki"] = "bekliyor", simdi + BEKLEMELER[k["deneme"] - 1]
    bekleyen = sorted((kimlik for kimlik, k in kayitlar.items() if k.get("durum") == "bekliyor"),
                      key=lambda kimlik: kayitlar[kimlik].get("zaman", 0))
    # Yeniden deneme ve sıra bekleyip hiç başlamamış (`acil`) kayıt eşiği beklemez, yalnız saatini bekler.
    eski = [x for x in bekleyen if kayitlar[x].get("deneme", 0) > 0 or kayitlar[x].get("acil")]
    tekrar = [x for x in eski if kayitlar[x].get("sonraki", 0) <= simdi]
    yeni = [x for x in bekleyen if x not in eski]
    verilecek = list(tekrar)
    if yeni and (len(yeni) >= esik or simdi - min(kayitlar[x].get("zaman", simdi) for x in yeni) >= azami_saniye):
        verilecek += yeni
    for kimlik in verilecek:
        kayitlar[kimlik]["durum"], kayitlar[kimlik]["bas"] = "isleniyor", simdi
    return verilecek, birakilan


def kutuyu_esle(durum, acik, kartlar, simdi, acik_zaman=None, kutu=None):
    """Dış doğruyu (açık kutu kayıtları, bekleyen kartlar) durum.json'a yansıtır. Döner: reddedilen [(kimlik, metin)].

    `acik_zaman`: kutunun okunduğu an. Etiket bundan sonra konduysa okunan görüntü eskidir, sıfırlama yapılmaz."""
    acik_zaman = simdi if acik_zaman is None else acik_zaman
    kayitlar = durum.setdefault("kayitlar", {})
    gorulen = durum.setdefault("gorulen", [])
    kapatilacak = durum.setdefault("kapatilacak", [])
    for i, eski in enumerate(durum.pop("kuyruk", []) or []):  # 18.11 öncesi düz kuyruk: bir kez taşınır, kimlik kazanır
        kimlik = f"eski-{int(simdi)}-{i}"
        metin = bytes.fromhex(eski["hex"]).decode("utf-8", "replace").partition(KIMLIK_ISARET)[0]
        kayitlar[kimlik] = {"durum": "bekliyor", "deneme": 0, "zaman": eski.get("zaman", simdi),
                            "hex": (metin + KIMLIK_ISARET + kimlik).encode("utf-8").hex()}
    acik_no = {f"gh-{k['number']}": k for k in acik}
    for kimlik in [x for x, k in kayitlar.items() if x.startswith("gh-") and x not in acik_no
                   and k.get("durum") != "isleniyor"]:
        del kayitlar[kimlik]  # Kutudan elle kapatılmış: artık beklenmez
    kutu = kutu or (VAULT / KART_KLASORU)
    for kimlik in [x for x, k in kayitlar.items() if x.startswith("kart-") and k.get("durum") != "isleniyor"
                   and not (kutu / f"{x[len('kart-'):]}.md").exists()]:
        del kayitlar[kimlik]  # Kart vault'tan silinmiş (22.11): yoksa 3 kez boşuna denenip Telegram'a "bırakıldı" yazardı
    reddedilen = []
    sirada = {bytes.fromhex(k["hex"]).decode("utf-8", "replace").split("\n")[0] for k in kayitlar.values()}
    for kimlik, kayit in acik_no.items():
        etiketli = any(e.get("name") == "hata" for e in kayit.get("labels") or [])
        if kimlik in kapatilacak:
            continue
        if kimlik in kayitlar:
            k = kayitlar[kimlik]
            if (k.get("durum") == "birakildi" and k.get("etiket") and not etiketli
                    and k.get("etiket_zaman", 0) < acik_zaman):  # Kullanıcı etiketi kaldırdı: baştan dene
                k.update(durum="bekliyor", deneme=0, etiket=False)
                for alan in ("sonraki", "etiket_zaman", "acil"):
                    k.pop(alan, None)
            continue
        if etiketli or kimlik in gorulen:
            continue
        metin = kayit.get("body") or kayit.get("title") or ""
        try:
            url, yuk = mesaj_yuku(metin)
        except Hata:
            gorulen.append(kimlik)
            reddedilen.append((kimlik, metin[:100]))
            continue
        if url in sirada:  # Aynı link iki kez analiz edilmesin (notlu ya da notsuz): kopyası kutudan çıkar
            gorulen.append(kimlik)
            kapatilacak.append(kimlik)
            continue
        sirada.add(url)
        zaman = dt.datetime.fromisoformat(kayit["created_at"].replace("Z", "+00:00")).timestamp()
        kayitlar[kimlik] = {"durum": "bekliyor", "deneme": 0, "zaman": zaman,
                            "hex": (yuk + KIMLIK_ISARET + kimlik).encode("utf-8").hex()}
    for kart in kartlar:  # Ctrl+Alt+B ile bilgisayardan yakalananlar da aynı sıraya girer
        kimlik = "kart-" + kart["id"]
        if kimlik not in kayitlar and kimlik not in gorulen and not kart.get("dosya_bekliyor") \
                and not ajani_bekliyor(kutu / f"{kart['id']}.md"):
            kayitlar[kimlik] = {"durum": "bekliyor", "deneme": 0, "zaman": simdi,
                                "hex": (f"kart:{kart['id']}" + KIMLIK_ISARET + kimlik).encode("utf-8").hex()}
    return reddedilen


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
        reddedilen = kutuyu_esle(durum, acik, kartlar, simdi, acik_zaman)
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
