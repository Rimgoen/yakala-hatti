"""Sıra: hangi kayıt şimdi işe alınır (saf karar) ve dış doğrunun durum.json'a yansıtılması. Ağ yok."""
import datetime as dt
import re

from yakala.ortak import Hata, adres_gizle
from yakala.ayar import KART_KLASORU, VAULT
from yakala.kutu import ajani_bekliyor, kutu
from yakala.durum import AZAMI_DENEME, BAYAT_SANIYE, BEKLEMELER, KIMLIK_ISARET
from yakala.medya import link_temizle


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


def kutuyu_esle(durum, acik, kartlar, simdi, acik_zaman=None, kutu=None, notlu_acil=False):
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
    # Üç denemesi bitip bırakılmış link sırada sayılmaz: yeniden gönderilirse yeni kayıt olarak işlenir, kopya diye kapatılmaz
    sirada = {bytes.fromhex(k["hex"]).decode("utf-8", "replace").split("\n")[0] for k in kayitlar.values()
              if k.get("durum") != "birakildi"}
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
            reddedilen.append((kimlik, adres_gizle(metin)[:100]))
            continue
        if url in sirada:  # Aynı link iki kez analiz edilmesin (notlu ya da notsuz): kopyası kutudan çıkar
            gorulen.append(kimlik)
            kapatilacak.append(kimlik)
            continue
        sirada.add(url)
        zaman = dt.datetime.fromisoformat(kayit["created_at"].replace("Z", "+00:00")).timestamp()
        kayitlar[kimlik] = {"durum": "bekliyor", "deneme": 0, "zaman": zaman,
                            "hex": (yuk + KIMLIK_ISARET + kimlik).encode("utf-8").hex()}
        if notlu_acil and "\nNot: " in yuk:  # Not yazılmış link eşiği beklemez (ayar "notlu_beklemez"): soru sorulduysa cevap gecikmesin
            kayitlar[kimlik]["acil"] = True
    for kart in kartlar:  # Ctrl+Alt+B ile bilgisayardan yakalananlar da aynı sıraya girer
        kimlik = "kart-" + kart["id"]
        if kimlik not in kayitlar and kimlik not in gorulen and not kart.get("dosya_bekliyor") \
                and not ajani_bekliyor(kutu / f"{kart['id']}.md"):
            kayitlar[kimlik] = {"durum": "bekliyor", "deneme": 0, "zaman": simdi,
                                "hex": (f"kart:{kart['id']}" + KIMLIK_ISARET + kimlik).encode("utf-8").hex()}
    return reddedilen
