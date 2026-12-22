"""Yardımcı araçlar: denetim.py'nin akış kapısı ve görsel taşıyıcının haber kararı. Ağ ve ssh gerektirmez."""
import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

KOK = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(KOK))
import denetim  # noqa: E402
import gorsel_gonder  # noqa: E402
from yakala import ortak  # noqa: E402


class AkisKapisi(unittest.TestCase):
    def kapi(self, degistir):
        akis = json.loads((KOK / "akis.json").read_text(encoding="utf-8"))
        akis = degistir(copy.deepcopy(akis)) or akis
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            for ad in ("al.py", "analiz.py", "bildir.py"):
                (Path(d) / ad).write_text("", encoding="utf-8")
            (Path(d) / "akis.json").write_text(json.dumps(akis), encoding="utf-8")
            with mock.patch.object(denetim, "KOK", Path(d)):
                return denetim.kapi_akis()[0]

    @staticmethod
    def ilk(akis):
        return akis[0] if isinstance(akis, list) else akis

    def komutla(self, metin):
        def degistir(akis):
            dugum = next(n for n in self.ilk(akis)["nodes"] if "bildir.py" in str((n.get("parameters") or {}).get("command")))
            dugum["parameters"]["command"] = metin
            return akis
        return self.kapi(degistir)

    def test_gercek_akis_gecer_linux_yolu_da_gecer(self):
        self.assertEqual(self.kapi(lambda a: a), [])
        self.assertEqual(self.komutla("=.venv/bin/python bildir.py {{ $json.hex }}"), [])

    def test_eklenmis_ya_da_ciplak_komut_kalir(self):
        for kotu in ("=.venv/bin/python bildir.py {{ $json.hex }} && rm -rf x", "=curl x; .venv/bin/python bildir.py {{ $json.hex }}",
                     "=.venv/bin/python bildir.py {{ $json.url }}", "=.venv/bin/python bildir.py"):
            self.assertTrue(any("beklenmeyen komut" in k for k in self.komutla(kotu)), kotu)

    def test_kopuk_ya_da_sirasi_degismis_zincir_kalir(self):
        def kopar(akis):
            self.ilk(akis)["connections"].pop("Linkleri ayır")
            return akis

        def atla(akis):
            b = self.ilk(akis)["connections"]
            b["Linkleri ayır"] = b["Videoyu analiz et"]
            return akis

        def degis(akis, x="ntfy'dan yeni linkleri al", y="Videoyu analiz et"):  # hem bağlantıda hem ekranda yer değiştirmiş; JSON listesi aynı
            a = self.ilk(akis)
            ad = lambda n: {x: y, y: x}.get(n, n)
            for kaynak in a["connections"].values():
                for cikis in kaynak["main"]:
                    for h in cikis:
                        h["node"] = ad(h["node"])
            a["connections"] = {ad(k): v for k, v in a["connections"].items()}
            d = {n["name"]: n for n in a["nodes"]}
            d[x]["position"], d[y]["position"] = d[y]["position"], d[x]["position"]
            return akis

        def kod_degis(akis):
            return degis(akis, "Linkleri ayır", "Sonucu mesaja çevir")

        def yan_dal(akis):
            self.ilk(akis)["connections"]["Linkleri ayır"]["main"][0].append({"node": "Telegram'a haber ver", "type": "main", "index": 0})
            return akis
        for bozan in (kopar, atla, degis, kod_degis, yan_dal):
            self.assertIn("düğümler beklenen sırayla tek zincir değil", self.kapi(bozan), bozan.__name__)

    def test_ikinci_akis_ve_yabanci_dugum_turu_kalir(self):
        self.assertIn("2 akış var", self.kapi(lambda a: [self.ilk(a), self.ilk(a)])[0])

        def tur(akis):
            next(n for n in self.ilk(akis)["nodes"] if n["type"].endswith("code"))["type"] = "n8n-nodes-base.httpRequest"
            return akis
        self.assertTrue(any("beklenmeyen düğüm türü" in k for k in self.kapi(tur)))


class KomutHatasi(unittest.TestCase):
    def test_neden_error_satirindan_okunur_yoksa_son_satir(self):
        for hata, cikti, beklenen in (("ERROR: [youtube] x: Sign in", "Downloading player JSON", "ERROR: [youtube] x: Sign in"),
                                      ("no stdin data received", "limit doldu", "limit doldu"), ("", "", "çıkış kodu 1")):
            sonuc = mock.Mock(returncode=1, stderr=hata, stdout=cikti)
            with mock.patch("yakala.ortak.subprocess.run", return_value=sonuc), self.assertRaises(ortak.Hata) as h:
                ortak.calistir(["x"], "indirme")
            self.assertEqual(str(h.exception), beklenen)


class TasiyiciHaberi(unittest.TestCase):
    def test_haber_sureye_bakar_tur_sayisina_degil(self):
        d, metin = gorsel_gonder.haber_karari({}, "ağ yok", 1000)
        self.assertEqual((metin, d["hata_bas"]), (None, 1000))
        for an in (1060, 1120, 1180, 1000 + 1799):  # sık çalışsa da 30 dakika dolmadan haber yok
            d, metin = gorsel_gonder.haber_karari(d, "ağ yok", an)
            self.assertIsNone(metin)
        d, metin = gorsel_gonder.haber_karari(d, "ağ yok", 1000 + 1800)
        self.assertIn("30 dakikadır çalışamıyor: ağ yok", metin)

    def test_haber_yazilamadiysa_yeniden_denenir_yazildiysa_susar(self):
        d = {"hata_bas": 0, "hata_sayac": 5, "haber": False}
        self.assertIsNotNone(gorsel_gonder.haber_karari(d, "ağ yok", 9999)[1])
        self.assertIsNone(gorsel_gonder.haber_karari({**d, "haber": True}, "ağ yok", 9999)[1])
        yeni, metin = gorsel_gonder.haber_karari({**d, "haber": True}, "", 9999)
        self.assertEqual((metin, yeni["hata_bas"]), ("Yakala görsel taşıyıcı: düzeldi.", None))

    def test_hedef_yoksa_bildirildi_sayilmaz(self):
        with mock.patch.object(gorsel_gonder, "_G", {}), mock.patch.object(gorsel_gonder.subprocess, "run") as run:
            self.assertFalse(gorsel_gonder.haber("deneme"))
            run.assert_not_called()

    def test_klasor_yoksa_sessizce_basarili_donmez(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d, mock.patch("builtins.print"), \
                mock.patch.object(gorsel_gonder, "YEREL", Path(d) / "yok"), mock.patch.object(gorsel_gonder, "DURUM", Path(d) / "durum.json"), \
                mock.patch.object(sys, "argv", ["gorsel_gonder.py"]):
            self.assertEqual(gorsel_gonder.main(), 1)
            self.assertIn("kart klasörü yok", json.loads((Path(d) / "durum.json").read_text(encoding="utf-8"))["son_hata"])


if __name__ == "__main__":
    unittest.main()
