"""Sunucu bekçisinin kararı (tasarım kuralı 7): ağ gerektirmez."""
import datetime as dt
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import bekci  # noqa: E402

SIMDI = dt.datetime(2026, 11, 19, 12, 0).timestamp()


def iso(dakika_once):
    return (dt.datetime.fromtimestamp(SIMDI) - dt.timedelta(minutes=dakika_once)).isoformat(timespec="seconds")


def kayit(no, saat_once, etiket=False):
    olusma = dt.datetime.fromtimestamp(SIMDI, dt.timezone.utc) - dt.timedelta(hours=saat_once)
    return {"number": no, "created_at": olusma.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "labels": [{"name": "hata"}] if etiket else []}


class Bekci(unittest.TestCase):
    def test_her_sey_yolundaysa_sessiz(self):
        _, s = bekci.degerlendir({}, SIMDI, iso(2), [kayit(1, 3)], None, {})
        self.assertEqual(s, [])

    def test_kalp_durunca_bir_kez_uyarir_duzelince_bir_kez_soyler(self):
        d, s = bekci.degerlendir({}, SIMDI, iso(15), [], None, {})
        self.assertEqual(len(s), 1)
        self.assertIn("durmuş", s[0])
        d, s = bekci.degerlendir(d, SIMDI, iso(30), [], None, {})
        self.assertEqual(s, [])
        d, s = bekci.degerlendir(d, SIMDI, iso(1), [], None, {})
        self.assertEqual(s, ["✅ Yakala yeniden tur atıyor."])

    def test_kalp_hic_yoksa_da_uyarir(self):
        _, s = bekci.degerlendir({}, SIMDI, None, [], None, {})
        self.assertIn("son tur: hiç", s[0])

    def test_eski_etiketsiz_kayit_uyarir_etiketli_saymaz(self):
        _, s = bekci.degerlendir({}, SIMDI, iso(1), [kayit(7, 40, etiket=True), kayit(8, 5)], None, {})
        self.assertEqual(s, [])
        d, s = bekci.degerlendir({}, SIMDI, iso(1), [kayit(9, 27)], None,
                                 {"gh-9": {"durum": "bekliyor", "deneme": 2}})
        self.assertIn("#9 27 saattir", s[0])
        self.assertIn("deneme 2/3", s[0])
        d, s = bekci.degerlendir(d, SIMDI, iso(1), [], None, {})
        self.assertEqual(s, ["✅ Yakala kutusunda 26 saatten eski link kalmadı."])

    def test_kutu_uc_tur_okunamazsa_bir_kez_uyarir(self):
        d, s = bekci.degerlendir({}, SIMDI, iso(1), None, "HTTPError 401", {})
        self.assertEqual(s, [])
        d, s = bekci.degerlendir(d, SIMDI, iso(1), None, "HTTPError 401", {})
        self.assertEqual(s, [])
        d, s = bekci.degerlendir(d, SIMDI, iso(1), None, "HTTPError 401", {})
        self.assertIn("okuyamıyor (HTTPError 401)", s[0])
        d, s = bekci.degerlendir(d, SIMDI, iso(1), None, "HTTPError 401", {})
        self.assertEqual(s, [])
        d, s = bekci.degerlendir(d, SIMDI, iso(1), [], None, {})
        self.assertEqual(s, ["✅ Yakala kutusu yeniden okunuyor."])

    def test_iki_tur_okunamayip_duzelirse_sessiz(self):
        d, _ = bekci.degerlendir({}, SIMDI, iso(1), None, "URLError", {})
        d, _ = bekci.degerlendir(d, SIMDI, iso(1), None, "URLError", {})
        d, s = bekci.degerlendir(d, SIMDI, iso(1), [], None, {})
        self.assertEqual(s, [])

    def test_kutu_dene_gecici_hatada_yeniden_dener(self):
        cagri = []
        def oku():
            cagri.append(1)
            if len(cagri) < 3:
                raise TimeoutError("timed out")
            return ["tamam"]
        self.assertEqual(bekci.kutu_dene(oku, deneme=3, bekle=0), ["tamam"])
        self.assertEqual(len(cagri), 3)

    def test_kutu_dene_hep_hata_verirse_son_hatayi_yukari_cikarir(self):
        def oku():
            raise TimeoutError("timed out")
        with self.assertRaises(TimeoutError):
            bekci.kutu_dene(oku, deneme=2, bekle=0)

    def test_okunamayan_kutuda_eski_kutu_uyarisi_korunur(self):
        d, _ = bekci.degerlendir({}, SIMDI, iso(1), [kayit(9, 30)], None, {})
        d, s = bekci.degerlendir(d, SIMDI, iso(1), None, "x", {})
        self.assertTrue(d["kutu"])
        self.assertEqual(s, [])


class TelefonHalkasi(unittest.TestCase):
    """Dördüncü ölçü: kutuya N gündür yeni kayıt düşmedi. Varsayılan kapalı."""

    def son(self, gun_once):
        return (dt.datetime.fromtimestamp(SIMDI, dt.timezone.utc) - dt.timedelta(days=gun_once)).strftime("%Y-%m-%dT%H:%M:%SZ")

    def karar(self, onceki, gun_once, sessiz_gun, kutu=()):
        return bekci.degerlendir(onceki, SIMDI, iso(2), list(kutu), None, {},
                                 None if gun_once is None else self.son(gun_once), sessiz_gun)

    def test_olcu_kapaliyken_ne_kadar_sessiz_olursa_olsun_susar(self):
        for esik in (0, None, -1):
            d, s = self.karar({}, 90, esik)
            self.assertEqual((s, d.get("sessiz")), ([], None))
        d, s = bekci.degerlendir({}, SIMDI, iso(2), [], None, {})  # eski çağrı biçimi (iki yeni argüman yok)
        self.assertEqual(s, [])

    def test_esik_asilinca_bir_kez_uyarir_link_gelince_bir_kez_soyler(self):
        d, s = self.karar({}, 5, 3)
        self.assertEqual(len(s), 1)
        self.assertIn("5 gündür yeni link düşmedi", s[0])
        self.assertIn(self.son(5)[:10], s[0])
        d, s = self.karar(d, 6, 3)
        self.assertEqual(s, [])  # süren sessizlikte yeniden yazmaz
        d, s = self.karar(d, 0.01, 3)
        self.assertEqual(s, ["✅ Yakala kutusuna yeniden link düşüyor."])
        self.assertEqual(self.karar(d, 0.02, 3)[1], [])

    def test_esigin_altinda_ve_tam_esikte_susar(self):
        self.assertEqual(self.karar({}, 2, 3)[1], [])
        self.assertEqual(self.karar({}, 3, 3)[1], [])

    def test_son_kayit_bilinmiyorsa_hukum_yok_eski_durum_korunur(self):
        d, s = self.karar({"sessiz": True}, None, 3)
        self.assertEqual((s, d["sessiz"]), ([], True))
        self.assertEqual(self.karar({}, None, 3)[1], [])  # kutu hiç kullanılmamış

    def test_olcu_kapatilinca_eski_uyari_durumu_silinir(self):
        d, s = self.karar({"sessiz": True}, 9, 0)
        self.assertEqual((s, "sessiz" in d), ([], False))

    def test_kutu_okunamazsa_bu_olcu_de_hukum_vermez(self):
        d, s = bekci.degerlendir({}, SIMDI, iso(2), None, "URLError", {}, self.son(30), 3)
        self.assertEqual((s, d.get("sessiz")), ([], None))

    def test_diger_olculerle_birlikte_calisir(self):
        d, s = self.karar({}, 5, 3, kutu=[kayit(7, 120)])
        self.assertEqual(len(s), 2)  # takılan kayıt + sessiz telefon


class Hatirlatma(unittest.TestCase):
    """Süren arızada yineleme (ayar bekci_hatirlat_saat); 0 iken eski davranış: tek uyarı."""

    def tur(self, d, saat, kutu=(), kontrol=None, hatirlat=6, **ek):
        simdi = SIMDI + saat * 3600
        son = dt.datetime.fromtimestamp(simdi - 60).isoformat(timespec="seconds") if kontrol is None else kontrol
        return bekci.degerlendir(d, simdi, son, kutu if kutu is None else list(kutu), "HTTPError 401", {}, hatirlat_saat=hatirlat, **ek)

    def test_kapaliyken_yinelenmez_ve_durum_alani_eklenmez(self):
        d, s = self.tur({}, 0, kontrol=iso(60), hatirlat=0)
        self.assertEqual((len(s), d), (1, {"kalp": True, "okuma_hata": 0}))
        for saat in (6, 48, 500):
            d, s = self.tur(d, saat, kontrol=iso(60), hatirlat=0)
            self.assertEqual(s, [])

    def test_kalp_suresi_dolunca_yinelenir_duzelince_sayac_silinir(self):
        d, s = self.tur({}, 0, kontrol=iso(60))
        self.assertEqual(len(s), 1)
        d, s = self.tur(d, 5.9, kontrol=iso(60))
        self.assertEqual(s, [])
        d, s = self.tur(d, 6, kontrol=iso(60))
        self.assertTrue(s[0].startswith("🔁 Hâlâ sürüyor. ⚠️ Yakala durmuş"))
        d, s = self.tur(d, 6.25, kontrol=iso(60))
        self.assertEqual(s, [])
        d, s = self.tur(d, 7)
        self.assertEqual(s, ["✅ Yakala yeniden tur atıyor."])
        self.assertNotIn("kalp_zaman", d)

    def test_kutu_yasi_okunamama_ve_sessizlik_de_yinelenir(self):
        d, s = self.tur({}, 0, [kayit(9, 30)])
        d, s = self.tur(d, 7, [kayit(9, 30)])
        self.assertIn("🔁 Hâlâ sürüyor. ⚠️ Yakala takıldı: kutudaki #9", s[0])
        d = {}
        for saat, beklenen in ((0, 0), (0.25, 0), (0.5, 1), (3, 0), (6.5, 1)):
            d, s = self.tur(d, saat, None)
            self.assertEqual(len(s), beklenen, saat)
        eski = (dt.datetime.fromtimestamp(SIMDI, dt.timezone.utc) - dt.timedelta(days=9)).strftime("%Y-%m-%dT%H:%M:%SZ")
        d, s = self.tur({}, 0, son_gelen=eski, sessiz_gun=7)
        d, s = self.tur(d, 6, son_gelen=eski, sessiz_gun=7)
        self.assertIn("🔁 Hâlâ sürüyor. 📵", s[0])

    def test_ariza_surerken_acilirsa_sayac_o_an_baslar(self):
        d, s = self.tur({"kalp": True}, 0, kontrol=iso(60))
        self.assertEqual(s, [])
        d, s = self.tur(d, 6, kontrol=iso(60))
        self.assertEqual(len(s), 1)


if __name__ == "__main__":
    unittest.main()
