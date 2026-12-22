"""Durum: durum.json (oku, atomik yaz, kilit) ve analiz sonucunun kayda işlenmesi (README, tasarım kuralları 1, 2, 9)."""
import json
import os
import time

from yakala.ortak import Hata
from yakala.ayar import PROJE
from yakala.kutu import kutu_deposu, kutu_etiketle, kutu_kapat


class Kilit:
    """Aynı anda tek analiz: n8n üst üste tetiklerse sıradaki bekler, CPU boğulmaz."""
    YOL = PROJE / "analiz.kilit"

    def __enter__(self):
        bitis = time.time() + 1800
        while True:
            try:
                self.fd = os.open(self.YOL, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                return self
            except FileExistsError:
                try:
                    yas = time.time() - self.YOL.stat().st_mtime
                except FileNotFoundError:  # Tam o anda bırakıldı: yeniden dene
                    continue
                if yas > 3600:  # Yarıda ölmüş eski kilit
                    self.YOL.unlink(missing_ok=True)
                elif time.time() > bitis:
                    raise Hata("kilit", "30 dakikadır sıra gelmedi")
                else:
                    time.sleep(5)

    def __exit__(self, *_):
        os.close(self.fd)
        self.YOL.unlink(missing_ok=True)


# --- Kaydın hayatı (README, tasarım kuralları 1, 2, 3, 9) -------------------------------------------
# durum.json → "kayitlar": {kimlik: {durum: bekliyor|isleniyor|birakildi, deneme, zaman, sonraki, bas, hex, etiket}}
# Kimlik: telefondan gelen "gh-<kutu no>", bilgisayardan gelen "kart-<kart id>". Asıl doğru dışarıdadır (açık kutu
# kaydı, `bekliyor` kart); durum.json silinse link kaybolmaz, yalnız deneme sayıları sıfırlanır.
DURUM = PROJE / "durum.json"
KIMLIK_ISARET = "\nKimlik: "  # Kimlik hex yükünün son satırında taşınır (kural 5: komut satırına yalnız hex)
AZAMI_DENEME = 3
BEKLEMELER = [3600, 6 * 3600]  # 2. deneme 1 saat, 3. deneme 6 saat sonra
BAYAT_SANIYE = 2 * 3600  # 2 saatten eski `isleniyor` çökme sayılır


class DurumKilidi:
    """al.py ile analiz.py durum.json'a aynı kilitle yazar (kısa tutulur; ağ işi kilit dışında yapılır)."""
    YOL = PROJE / "durum.kilit"

    def __enter__(self):
        bitis = time.time() + 120
        while True:
            try:
                self.fd = os.open(self.YOL, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                return self
            except FileExistsError:
                try:
                    if time.time() - self.YOL.stat().st_mtime > 300:  # Yarıda ölmüş kilit
                        self.YOL.unlink(missing_ok=True)
                        continue
                except FileNotFoundError:
                    continue
                if time.time() > bitis:
                    raise Hata("durum", "durum kilidi 2 dakikadır açılmadı")
                time.sleep(0.5)

    def __exit__(self, *_):
        os.close(self.fd)
        self.YOL.unlink(missing_ok=True)


def durum_oku():
    try:
        return json.loads(DURUM.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except ValueError:  # Bozuk dosya hattı durdurmasın: kenara alınır, asıl doğru dışarıda (kutu, kartlar)
        DURUM.replace(DURUM.with_name(f"{DURUM.name}.bozuk-{int(time.time())}"))
        return {}


def durum_yaz(durum):
    """Atomik: yarıda kesilse (elektrik dahil) eski dosya bozulmadan kalır."""
    gecici = DURUM.with_name(DURUM.name + ".yeni")
    with open(gecici, "w", encoding="utf-8") as f:
        f.write(json.dumps(durum, ensure_ascii=False, indent=1))
        f.flush()
        os.fsync(f.fileno())
    os.replace(gecici, DURUM)


def isleme_basladi(kimlik):
    """Analiz sırası gelince `bas` tazelenir: partide sıra beklemek bayat (2 saat) sayılmasın."""
    if not kimlik:
        return
    with DurumKilidi():
        durum = durum_oku()
        if kimlik in durum.get("kayitlar", {}):
            durum["kayitlar"][kimlik]["bas"] = time.time()
            durum_yaz(durum)


def sonucu_kaydet(kimlik, hexli, sonuc, simdi=None):
    """Analiz bitince: başarıda kayıt silinir ve kutu kapanır; hatada deneme artar ya da kayıt bırakılır."""
    simdi = simdi or time.time()
    depo = kutu_deposu() if kimlik.startswith("gh-") else None
    with DurumKilidi():
        durum = durum_oku()
        kayitlar = durum.setdefault("kayitlar", {})
        k = kayitlar.get(kimlik) or {"zaman": simdi, "hex": hexli, "deneme": 0}
        if sonuc.get("ok"):
            kayitlar.pop(kimlik, None)
            gorulen = durum.setdefault("gorulen", [])
            if kimlik not in gorulen:
                gorulen.append(kimlik)
            if depo:  # Kapatma ağ işi; arada ölürsek al.py kapatır (kayıt açık ama görülmüş kalmasın)
                durum.setdefault("kapatilacak", []).append(kimlik)
        elif sonuc.get("adim") == "kilit":  # Sıra bekledi, analiz hiç başlamadı: deneme yanmaz, sonraki turda
            k.update(durum="bekliyor", sonraki=simdi, acil=True)
            kayitlar[kimlik] = k
        else:
            k["deneme"] = k.get("deneme", 0) + 1
            if k["deneme"] >= AZAMI_DENEME:
                k["durum"] = "birakildi"
            else:
                k["durum"], k["sonraki"] = "bekliyor", simdi + BEKLEMELER[k["deneme"] - 1]
            kayitlar[kimlik] = k
        durum_yaz(durum)
    if sonuc.get("ok"):
        if depo and kutu_kapat(depo, kimlik):
            with DurumKilidi():
                durum = durum_oku()
                durum["kapatilacak"] = [x for x in durum.get("kapatilacak", []) if x != kimlik]
                durum_yaz(durum)
        return sonuc
    if k["durum"] == "bekliyor" and k.get("acil") and k.get("sonraki") == simdi:
        sonuc["hata"] = f"{sonuc.get('hata', '')} · deneme sayılmadı, bir sonraki turda yeniden denenecek"
        return sonuc
    if k["durum"] == "birakildi":
        etiket = bool(depo) and kutu_etiketle(depo, kimlik)
        with DurumKilidi():
            durum = durum_oku()
            if kimlik in durum.get("kayitlar", {}):
                durum["kayitlar"][kimlik].update(etiket=etiket, etiket_zaman=time.time())
            durum_yaz(durum)
        yer = ("kutuda 'hata' etiketiyle duruyor; yeniden denemek için etiketi kaldır" if etiket
               else "kutuda açık duruyor" if depo else "kart vault'ta 'bekliyor' duruyor")
        sonuc["hata"] = f"{sonuc.get('hata', '')} · {AZAMI_DENEME} deneme bitti, artık denenmiyor ({yer})"
    else:
        sonuc["hata"] = (f"{sonuc.get('hata', '')} · deneme {k['deneme']}/{AZAMI_DENEME}, "
                         f"{BEKLEMELER[k['deneme'] - 1] // 3600} saat sonra yeniden denenecek")
    return sonuc
