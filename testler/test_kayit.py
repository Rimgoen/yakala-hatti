"""Kaydın hayatı (README, tasarım kuralları 1, 2, 3): ağ, gh ve model gerektirmez. Çalıştır: python -m unittest discover testler"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import al  # noqa: E402
import analiz  # noqa: E402

analiz.adres_coz = lambda host: ["93.184.216.34"]  # Testler ağa çıkmaz: ad çözümü taklit (genel bir adres)

SAAT = 3600


def kutu_kaydi(no, govde, etiket=False):
    return {"number": no, "body": govde, "created_at": "2026-11-18T20:00:00Z",
            "labels": [{"name": "hata"}] if etiket else []}


def yuk(hexli):
    return bytes.fromhex(hexli).decode("utf-8")


class Karar(unittest.TestCase):
    def test_esik_dolmadan_yeni_link_verilmez_dolunca_hepsi_verilir(self):
        k = {f"gh-{i}": {"durum": "bekliyor", "deneme": 0, "zaman": 1000 + i, "hex": "00"} for i in range(4)}
        self.assertEqual(al.karar(k, 1100, 5, 24 * SAAT), ([], []))
        k["gh-9"] = {"durum": "bekliyor", "deneme": 0, "zaman": 1050, "hex": "00"}
        verilen, _ = al.karar(k, 1100, 5, 24 * SAAT)
        self.assertEqual(len(verilen), 5)
        self.assertTrue(all(k[x]["durum"] == "isleniyor" for x in verilen))

    def test_en_eskisi_azami_sureyi_gecince_tek_link_de_verilir(self):
        k = {"gh-1": {"durum": "bekliyor", "deneme": 0, "zaman": 0, "hex": "00"}}
        self.assertEqual(al.karar(k, 24 * SAAT + 1, 5, 24 * SAAT)[0], ["gh-1"])

    def test_isleniyor_ikinci_turda_verilmez(self):  # kural 3
        k = {"gh-1": {"durum": "bekliyor", "deneme": 0, "zaman": 0, "hex": "00"}}
        self.assertEqual(al.karar(k, 10, 1, 24 * SAAT)[0], ["gh-1"])
        self.assertEqual(al.karar(k, 130, 1, 24 * SAAT)[0], [])

    def test_yeniden_deneme_esigi_beklemez_ama_saatini_bekler(self):  # kural 2
        k = {"gh-1": {"durum": "bekliyor", "deneme": 1, "zaman": 0, "sonraki": 5000, "hex": "00"}}
        self.assertEqual(al.karar(k, 4999, 5, 24 * SAAT)[0], [])
        self.assertEqual(al.karar(k, 5000, 5, 24 * SAAT)[0], ["gh-1"])

    def test_bayat_isleniyor_deneme_sayilir_ucuncude_birakilir(self):
        k = {"gh-1": {"durum": "isleniyor", "deneme": 0, "zaman": 0, "bas": 0, "hex": "00"}}
        al.karar(k, 2 * SAAT + 1, 5, 24 * SAAT)
        self.assertEqual((k["gh-1"]["durum"], k["gh-1"]["deneme"]), ("bekliyor", 1))
        k["gh-1"].update(durum="isleniyor", deneme=2, bas=0)
        _, birakilan = al.karar(k, 2 * SAAT + 1, 5, 24 * SAAT)
        self.assertEqual((birakilan, k["gh-1"]["durum"]), (["gh-1"], "birakildi"))


class KutuEsleme(unittest.TestCase):
    def test_yeni_kayit_kimligi_ve_notuyla_siraya_girer(self):
        d = {}
        red = al.kutuyu_esle(d, [kutu_kaydi(7, "https://x.com/a/status/1?s=09\nNot: bak buna")], [], 100)
        self.assertEqual(red, [])
        self.assertEqual(yuk(d["kayitlar"]["gh-7"]["hex"]), "https://x.com/a/status/1?s=09\nNot: bak buna\nKimlik: gh-7")

    def test_notlu_link_ayar_acikken_esigi_beklemez(self):
        d = {}
        al.kutuyu_esle(d, [kutu_kaydi(7, "https://x.com/a/status/1\nNot: bu ne işe yarar"), kutu_kaydi(8, "https://x.com/a/status/2")],
                       [], 100, notlu_acil=True)
        verilecek, _ = al.karar(d["kayitlar"], 100, 5, 86400 * 365 * 100)
        self.assertEqual(verilecek, ["gh-7"])  # notsuz link eşiği bekler
        self.assertEqual(d["kayitlar"]["gh-8"]["durum"], "bekliyor")

    def test_notlu_link_ayar_kapaliyken_esigi_bekler(self):
        d = {}
        al.kutuyu_esle(d, [kutu_kaydi(7, "https://x.com/a/status/1\nNot: bu ne işe yarar")], [], 100)
        self.assertEqual(al.karar(d["kayitlar"], 100, 5, 86400 * 365 * 100)[0], [])

    def test_linksiz_mesaj_reddedilir_ve_bir_daha_reddedilmez(self):
        d = {}
        self.assertEqual(len(al.kutuyu_esle(d, [kutu_kaydi(8, "selam")], [], 100)), 1)
        self.assertEqual(al.kutuyu_esle(d, [kutu_kaydi(8, "selam")], [], 200), [])

    def test_etiketli_kayit_atlanir_etiket_kalkinca_bastan_denenir(self):
        d = {"kayitlar": {"gh-9": {"durum": "birakildi", "deneme": 3, "etiket": True, "zaman": 0, "hex": "00"}}}
        al.kutuyu_esle(d, [kutu_kaydi(9, "https://x.com/a/status/1", etiket=True)], [], 100)
        self.assertEqual(d["kayitlar"]["gh-9"]["durum"], "birakildi")
        al.kutuyu_esle(d, [kutu_kaydi(9, "https://x.com/a/status/1")], [], 100)
        self.assertEqual((d["kayitlar"]["gh-9"]["durum"], d["kayitlar"]["gh-9"]["deneme"]), ("bekliyor", 0))

    def test_kutudan_elle_kapatilan_kayit_birakilir_isleniyor_birakilmaz(self):
        d = {"kayitlar": {"gh-1": {"durum": "bekliyor", "hex": "00"}, "gh-2": {"durum": "isleniyor", "hex": "00"}}}
        al.kutuyu_esle(d, [], [], 100)
        self.assertEqual(list(d["kayitlar"]), ["gh-2"])

    def test_birakilmis_link_yeniden_gonderilirse_yeni_kayit_islenir(self):
        d = {"kayitlar": {"gh-1": {"durum": "birakildi", "deneme": 3, "etiket": True, "zaman": 0,
                                   "hex": "https://a.example/v".encode().hex()}}}
        acik = [{"number": 1, "body": "https://a.example/v", "created_at": "2026-11-18T10:00:00Z", "labels": [{"name": "hata"}]},
                {"number": 2, "body": "https://a.example/v\nNot: yeniden dene", "created_at": "2026-11-18T11:00:00Z", "labels": []}]
        al.kutuyu_esle(d, acik, [], simdi=10**10)
        self.assertEqual((d["kayitlar"]["gh-1"]["durum"], d["kayitlar"]["gh-2"]["durum"], d["kapatilacak"]), ("birakildi", "bekliyor", []))

    def test_ayni_link_ikinci_kez_siraya_girmez_kopyasi_kapatilir(self):
        d = {}
        al.kutuyu_esle(d, [kutu_kaydi(1, "https://x.com/a/status/1"), kutu_kaydi(2, "https://x.com/a/status/1")],
                       [], 100)
        self.assertEqual((list(d["kayitlar"]), d["kapatilacak"]), (["gh-1"], ["gh-2"]))

    def test_masaustu_karti_ve_eski_kuyruk(self):
        d = {"kuyruk": [{"hex": "6162", "zaman": 5}]}
        al.kutuyu_esle(d, [], [{"id": "2026-11-18-k"}], 100)
        self.assertIn("kart-2026-11-18-k", d["kayitlar"])
        self.assertEqual(yuk(d["kayitlar"]["kart-2026-11-18-k"]["hex"]), "kart:2026-11-18-k\nKimlik: kart-2026-11-18-k")
        self.assertNotIn("kuyruk", d)
        eski = [x for x in d["kayitlar"] if x.startswith("eski-")]
        self.assertEqual(len(eski), 1)
        self.assertEqual(yuk(d["kayitlar"][eski[0]]["hex"]), f"ab\nKimlik: {eski[0]}")  # denetim 2: kimliksiz kalmasın

    def test_eski_kutu_goruntusu_yeni_etiketi_sifirlamaz(self):  # denetim 1: etiket okumadan sonra kondu
        d = {"kayitlar": {"gh-9": {"durum": "birakildi", "deneme": 3, "etiket": True, "etiket_zaman": 150,
                                   "zaman": 0, "hex": "00"}}}
        al.kutuyu_esle(d, [kutu_kaydi(9, "https://x.com/a/status/1")], [], 200, acik_zaman=100)
        self.assertEqual(d["kayitlar"]["gh-9"]["durum"], "birakildi")
        al.kutuyu_esle(d, [kutu_kaydi(9, "https://x.com/a/status/1")], [], 300, acik_zaman=250)
        self.assertEqual(d["kayitlar"]["gh-9"]["durum"], "bekliyor")

    def test_gh_sayfalari_birlestirilir(self):  # denetim 8
        self.assertEqual(al.sayfalari_birlestir('[{"a":1}]\n[{"a":2},{"a":3}]\n'), [{"a": 1}, {"a": 2}, {"a": 3}])
        self.assertEqual(al.sayfalari_birlestir("[]"), [])

    def test_sira_bekleyen_acil_kayit_esigi_beklemez(self):  # denetim 4
        k = {"gh-1": {"durum": "bekliyor", "deneme": 0, "acil": True, "sonraki": 50, "zaman": 40, "hex": "00"}}
        self.assertEqual(al.karar(k, 60, 5, 24 * SAAT)[0], ["gh-1"])


class DosyaBekleme(unittest.TestCase):  # K2: görsel PC'den SSH ile gelene kadar kart bekler
    def setUp(self):
        self.gecici = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.kutu = Path(self.gecici.name)
        (self.kutu / "dosyalar").mkdir()
        (self.kutu / "2026-11-19-0100-ekran.md").write_text("![[Inbox/Yakala/dosyalar/p.png]]\n", encoding="utf-8")
        self.olusma = al.dt.datetime(2026, 11, 19, 1, 0).timestamp()

    def tearDown(self):
        self.gecici.cleanup()

    def test_gorsel_yoksa_genc_kart_bekler_gelince_alinir(self):
        self.assertTrue(al.dosyasi_eksik("2026-11-19-0100-ekran", self.olusma + 600, self.kutu))
        (self.kutu / "dosyalar" / "p.png").write_bytes(b"x")
        self.assertFalse(al.dosyasi_eksik("2026-11-19-0100-ekran", self.olusma + 600, self.kutu))

    def test_alti_saatten_sonra_beklemez(self):
        self.assertFalse(al.dosyasi_eksik("2026-11-19-0100-ekran", self.olusma + 7 * SAAT, self.kutu))

    def test_dosyasiz_kart_ve_bekleyen_kart_siraya_girmez(self):
        self.assertFalse(al.dosyasi_eksik("yok", self.olusma, self.kutu))
        d = {}
        al.kutuyu_esle(d, [], [{"id": "a", "dosya_bekliyor": True}, {"id": "b"}], 100)
        self.assertEqual(list(d["kayitlar"]), ["kart-b"])


class SonucKaydi(unittest.TestCase):
    def setUp(self):
        self.gecici = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        yol = Path(self.gecici.name)
        self.eski = (analiz.DURUM, analiz.DurumKilidi.YOL, analiz.kutu, analiz.kutu_deposu, analiz.kutu_kapat)
        analiz.DURUM, analiz.DurumKilidi.YOL = yol / "durum.json", yol / "durum.kilit"
        self.cagrilar, self.basari = [], True
        analiz.kutu = lambda *a: self.cagrilar.append(a) or self.basari
        analiz.kutu_deposu = lambda: "R/kutu"
        analiz.durum_yaz({"kayitlar": {"gh-5": {"durum": "isleniyor", "deneme": 0, "zaman": 0, "hex": "ab"}}})

    def tearDown(self):
        analiz.DURUM, analiz.DurumKilidi.YOL, analiz.kutu, analiz.kutu_deposu, analiz.kutu_kapat = self.eski
        self.gecici.cleanup()

    def test_basari_kaydi_siler_ve_kutuyu_kapatir(self):  # kural 1
        analiz.sonucu_kaydet("gh-5", "ab", {"ok": True})
        d = analiz.durum_oku()
        self.assertEqual((d["kayitlar"], d["gorulen"], d["kapatilacak"]), ({}, ["gh-5"], []))
        self.assertIn("state=closed", self.cagrilar[0])

    def test_kapatmadan_once_olunse_kapatilacakta_kalir(self):  # denetim 6
        def ol(*_):  # süreç kutuyu kapatırken ölüyor
            raise SystemExit
        analiz.kutu_kapat = ol
        with self.assertRaises(SystemExit):
            analiz.sonucu_kaydet("gh-5", "ab", {"ok": True})
        self.assertEqual(analiz.durum_oku()["kapatilacak"], ["gh-5"])

    def test_kilit_beklemesi_deneme_yakmaz(self):  # denetim 4
        s = analiz.sonucu_kaydet("gh-5", "ab", {"ok": False, "adim": "kilit", "hata": "sıra"}, simdi=1000)
        k = analiz.durum_oku()["kayitlar"]["gh-5"]
        self.assertEqual((k["durum"], k["deneme"], k["acil"], k["sonraki"]), ("bekliyor", 0, True, 1000))
        self.assertIn("deneme sayılmadı", s["hata"])

    def test_analiz_baslayinca_bas_tazelenir(self):
        analiz.isleme_basladi("gh-5")
        self.assertGreater(analiz.durum_oku()["kayitlar"]["gh-5"]["bas"], 1000)

    def test_bozuk_durum_dosyasi_kenara_alinir(self):  # denetim 7
        analiz.DURUM.write_text("{yarım", encoding="utf-8")
        self.assertEqual(analiz.durum_oku(), {})
        self.assertEqual(len(list(analiz.DURUM.parent.glob("durum.json.bozuk-*"))), 1)

    def test_kapatilamazsa_sonraki_tura_kalir(self):
        self.basari = False
        analiz.sonucu_kaydet("gh-5", "ab", {"ok": True})
        self.assertEqual(analiz.durum_oku()["kapatilacak"], ["gh-5"])

    def test_hata_kutuyu_kapatmaz_uc_denemede_etiketler(self):  # kural 1, 2
        s = analiz.sonucu_kaydet("gh-5", "ab", {"ok": False, "hata": "indirme"}, simdi=1000)
        k = analiz.durum_oku()["kayitlar"]["gh-5"]
        self.assertEqual((k["durum"], k["deneme"], k["sonraki"]), ("bekliyor", 1, 1000 + SAAT))
        self.assertIn("deneme 1/3", s["hata"])
        self.assertEqual(self.cagrilar, [])
        analiz.sonucu_kaydet("gh-5", "ab", {"ok": False, "hata": "x"}, simdi=2000)
        self.assertEqual(analiz.durum_oku()["kayitlar"]["gh-5"]["sonraki"], 2000 + 6 * SAAT)
        s = analiz.sonucu_kaydet("gh-5", "ab", {"ok": False, "hata": "x"}, simdi=3000)
        k = analiz.durum_oku()["kayitlar"]["gh-5"]
        self.assertEqual((k["durum"], k["etiket"]), ("birakildi", True))
        self.assertIn("labels[]=hata", self.cagrilar[0])
        self.assertIn("artık denenmiyor", s["hata"])

    def test_durum_dosyasi_silinse_de_kayit_tutulur(self):
        analiz.DURUM.unlink()
        analiz.sonucu_kaydet("gh-5", "ab", {"ok": False, "hata": "x"}, simdi=1000)
        self.assertEqual(analiz.durum_oku()["kayitlar"]["gh-5"]["hex"], "ab")


class SilinenKart(unittest.TestCase):
    def test_dosyasi_silinen_kart_siradan_duser_isleneni_ve_duranı_korur(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as g:
            kutu = Path(g)
            (kutu / "duran.md").write_text("x", encoding="utf-8")
            d = {"kayitlar": {
                "kart-silinen": {"durum": "bekliyor", "deneme": 0, "zaman": 1, "hex": "00"},
                "kart-birakilan": {"durum": "birakildi", "deneme": 3, "zaman": 1, "hex": "00"},
                "kart-isleniyor": {"durum": "isleniyor", "deneme": 0, "zaman": 1, "bas": 1, "hex": "00"},
                "kart-duran": {"durum": "bekliyor", "deneme": 1, "zaman": 1, "hex": "00"},
            }}
            al.kutuyu_esle(d, [], [], 100, kutu=kutu)
            self.assertEqual(set(d["kayitlar"]), {"kart-isleniyor", "kart-duran"})


if __name__ == "__main__":
    unittest.main()
