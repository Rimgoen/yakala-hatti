"""TikTok fotoğraf gönderisi: tanıma, sayfadaki veriden slayt adresleri, slaytların resme dizilmesi, hat ve istem.
Ağ, yt-dlp, ffmpeg ve model gerektirmez (hepsi taklit). Örnek sayfa uydurmadır: testler/ornek/tiktok_foto.html"""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import analiz  # noqa: E402
from yakala import slayt  # noqa: E402

analiz.adres_coz = lambda host: ["93.184.216.34"]  # Testler ağa çıkmaz: ad çözümü taklit (genel bir adres)

SAYFA = (Path(__file__).resolve().parent / "ornek" / "tiktok_foto.html").read_text(encoding="utf-8")
FOTO = "https://www.tiktok.com/@ornek_hesap/photo/7000000000000000001"
VIDEO = "https://www.tiktok.com/@ornek_hesap/video/7000000000000000002"
AJAN_ANALIZ = ("## Ne anlatıyor\n- Üç araç.\n\n## Görüntüde ne var\n- Slayt 1: Araç bir\n\n## Kısa özet\nNe: Üç araç.")


ACIK = mock.patch.object(slayt, "foto_acik", return_value=True)


def sahte_calistir(sayfa=SAYFA):
    """yt-dlp yerine sayfa dökümü ve bilgi, ffmpeg yerine küçük dosya bırakır."""
    def calistir(komut, adim, sure=900, cwd=None):
        if komut[0] == "yt-dlp":
            (Path(cwd) / "1_https.dump").write_text(sayfa, encoding="utf-8")
            return json.dumps({"description": "Üç küçük araç", "uploader": "ornek_hesap", "duration": 21, "track": "ses", "title": "Üç"})
        if komut[0] == "ffmpeg":
            Path(komut[-1]).write_bytes(b"jpg")
        return AJAN_ANALIZ
    return calistir


def cevap(veri=b"\xff\xd8jpg"):
    c = mock.MagicMock()
    c.__enter__.return_value.read.return_value = veri
    return c


class Tanima(unittest.TestCase):
    def test_foto_adresi_aga_cikmadan_taninir_video_degismez(self):
        with ACIK, mock.patch.object(slayt, "denetli_ac", side_effect=AssertionError("ağa çıkmamalı")):
            self.assertEqual(slayt.foto_gonderisi(FOTO + "?_r=1"), ("ornek_hesap", "7000000000000000001"))
            self.assertIsNone(slayt.foto_gonderisi(VIDEO))
            self.assertIsNone(slayt.foto_gonderisi("https://www.youtube.com/watch?v=abc"))
            self.assertIsNone(slayt.foto_gonderisi("https://tiktok.com.kotu.example/@a/photo/1"))

    def test_kisa_baglanti_yonlendirmeyle_cozulur_cozulemezse_video_sayilir(self):
        for son, beklenen in ((FOTO, ("ornek_hesap", "7000000000000000001")), (VIDEO, None)):
            c = mock.MagicMock()
            c.__enter__.return_value.geturl.return_value = son
            with ACIK, mock.patch.object(slayt, "denetli_ac", return_value=c):
                self.assertEqual(slayt.foto_gonderisi("https://vt.tiktok.com/ZSornek/"), beklenen)
        with ACIK, mock.patch.object(slayt, "denetli_ac", side_effect=OSError("ağ yok")):
            self.assertIsNone(slayt.foto_gonderisi("https://vt.tiktok.com/ZSornek/"))

    def test_izin_verilen_siteler(self):
        for host, tiktok, gorsel in (("vt.tiktok.com", True, False), ("tiktok.com", True, False), ("tiktok.com.kotu.example", False, False),
                                     ("p16.tiktokcdn-us.com", False, True), ("kotutiktokcdn.com", False, False)):
            self.assertEqual((slayt._tiktok_sitesi(host), slayt._gorsel_sunucusu(host)), (tiktok, gorsel), host)

    def test_ayar_yoksa_ya_da_kapaliysa_video_sayilir(self):
        for deger in (False, None):
            with mock.patch.object(slayt, "ayar_oku", side_effect=lambda ad, v: v if deger is None else deger):
                self.assertIsNone(slayt.foto_gonderisi(FOTO))


class Sayfa(unittest.TestCase):
    def test_kayitli_ornek_sayfadan_slaytlar_yalniz_tiktok_sunucusu(self):
        aciklama, adresler = slayt.sayfadaki_slaytlar(SAYFA)
        self.assertEqual(aciklama, "Üç küçük araç #ornek")
        self.assertEqual(adresler, ["https://p16-ornek.tiktokcdn.com/slayt-1.jpeg?x=1",
                                    "https://p16-ornek.tiktokcdn-us.com/slayt-2.jpeg",
                                    "https://p16-ornek.tiktokcdn-eu.com/slayt-3.jpeg", None])  # dördüncünün adresi yabancı

    def test_bozuk_ya_da_video_sayfasi_bos_doner(self):
        for html in ("", None, "<html></html>", SAYFA.replace("imagePost", "baska"),
                     '<script id="__UNIVERSAL_DATA_FOR_REHYDRATION__">{bozuk</script>'):
            self.assertEqual(slayt.sayfadaki_slaytlar(html), ("", []))

    def test_ayristirilamayan_adres_okumayi_dusurmez(self):
        _, adresler = slayt.sayfadaki_slaytlar(SAYFA.replace("https://p16-ornek.tiktokcdn-us.com/slayt-2.jpeg", "https://["))
        self.assertEqual([bool(a) for a in adresler], [True, False, True, False])

    def test_slayt_komutu(self):
        tek, cift = slayt.slayt_komutu(["a"], "f.jpg"), slayt.slayt_komutu(["a", "b"], "f.jpg")
        self.assertIn("-vf", tek)
        self.assertIn("[a][b]hstack=inputs=2[o]", cift[cift.index("-filter_complex") + 1])
        self.assertEqual((tek.count("-i"), cift.count("-i"), cift[-1]), (1, 2, "f.jpg"))


class Oku(unittest.TestCase):
    def oku(self, sayfa=SAYFA, indir=None):
        d = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(d.cleanup)
        with mock.patch.object(slayt, "calistir", side_effect=sahte_calistir(sayfa)), \
                mock.patch.object(slayt, "denetli_ac", **(indir or {"return_value": cevap()})) as ac:
            sonuc = slayt.foto_oku(("ornek_hesap", "7000000000000000001"), Path(d.name))
        return (*sonuc, ac, Path(d.name))

    def test_slaytlar_ikiser_ikiser_dizilir_ve_metin_sirayi_soyler(self):
        metin, bilgi, pano, ac, klasor = self.oku()
        self.assertEqual(pano, klasor / "foto.jpg")
        self.assertTrue((klasor / "foto2.jpg").is_file())
        self.assertIn("foto.jpg: slayt 1 ve 2 · foto2.jpg: slayt 3", metin)
        self.assertIn("4 slayt, 3 tanesi okundu", metin)
        self.assertEqual((bilgi["_slayt"], bilgi["uploader"]), (2, "ornek_hesap"))
        self.assertEqual(bilgi["_slayt_eksik"], "4 slaytın 3 tanesi okundu")  # adresi kullanılamayan slayt sayıdan düşmez
        self.assertEqual(ac.call_args_list[0][0][1]["Referer"], "https://www.tiktok.com/")
        self.assertFalse((klasor / "sayfa").exists())

    def test_hepsi_okunursa_eksik_denmez(self):
        metin, bilgi, pano, _, _ = self.oku(sayfa=SAYFA.replace("tiktokcdn.com.kotu.example", "p16-ornek.tiktokcdn.com"))
        self.assertIn("4 slayt, 4 tanesi okundu", metin)
        self.assertEqual(analiz.yeterli_mi("foto", metin, bilgi, 0, pano), (True, ""))

    def test_slayt_inmezse_aciklamayla_surer_ve_eksik_der(self):
        metin, bilgi, pano, _, _ = self.oku(indir={"side_effect": [cevap(), OSError("403"), cevap()]})
        self.assertEqual(analiz.yeterli_mi("foto", metin, bilgi, 0, pano), (False, "4 slaytın 2 tanesi okundu"))
        metin, bilgi, pano, _, _ = self.oku(sayfa="<html></html>")
        self.assertIsNone(pano)
        self.assertIn("Açıklama: Üç küçük araç", metin)
        self.assertFalse(analiz.yeterli_mi("foto", metin, bilgi, 0, pano)[0])

    def test_toplam_boyut_asilirsa_kalani_okunmadi_sayilir(self):
        for toplam, beklenen in ((5, (1, "4 slaytın 1 tanesi okundu")), (6, (2, "4 slaytın 1 tanesi okundu")), (4, (1, "4 slaytın 0 tanesi okundu"))):
            with mock.patch.object(slayt, "SLAYT_TOPLAM", toplam):  # örnek slayt 5 bayt; reddedilen de sayılır
                metin, bilgi, _, ac, _ = self.oku()
            self.assertEqual((ac.call_count, bilgi["_slayt_eksik"]), beklenen, toplam)

    def test_hicbir_sey_cikmazsa_hata(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d, \
                mock.patch.object(slayt, "calistir", return_value='{"description": ""}'):
            with self.assertRaises(analiz.Hata) as h:
                slayt.foto_oku(("a", "1"), Path(d))
        self.assertEqual(h.exception.adim, "slayt")


class Hat(unittest.TestCase):
    def isle(self, url):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d, ACIK, \
                mock.patch.object(analiz, "siniflandirma_acik", return_value=True), \
                mock.patch.object(analiz, "is_klasoru", return_value=Path(d)), \
                mock.patch.object(analiz, "yorum_kipi", return_value="ajan"), \
                mock.patch.object(analiz, "dogrulama_acik", return_value=False), \
                mock.patch.object(analiz, "calistir", side_effect=sahte_calistir()) as calistir, \
                mock.patch.object(analiz, "indir", return_value=(Path(d) / "video.mp4", {"uploader": "h", "duration": 9})) as indir, \
                mock.patch.object(analiz, "video_oku", return_value=("döküm " * 50, 9, None)), \
                mock.patch.object(slayt, "denetli_ac", return_value=cevap()), mock.patch("builtins.print"):
            return analiz.isle(url, kuru=True), calistir, indir

    def test_foto_gonderisi_slayt_istemiyle_gider_indirme_cagrilmaz(self):
        sonuc, calistir, indir = self.isle(FOTO)
        self.assertEqual((sonuc["ok"], sonuc["tur"]), (True, "foto"))
        indir.assert_not_called()
        komut = calistir.call_args[0][0]
        istem = komut[komut.index("-p") + 1]
        for parca in ("foto.jpg, foto2.jpg", "Slayt 1: ", "kaydırmalı bir fotoğraf gönderisinden"):
            self.assertIn(parca, istem)
        self.assertNotIn("tweetten", istem)
        self.assertNotIn("videoya göre", istem)
        self.assertEqual(komut[komut.index("--max-turns") + 1], "10")  # resim başına bir okuma payı

    def test_video_baglantisi_eskisi_gibi(self):
        sonuc, calistir, indir = self.isle(VIDEO)
        self.assertEqual(sonuc["tur"], "video")
        indir.assert_called_once()
        komut = calistir.call_args[0][0]
        self.assertEqual(komut[komut.index("--max-turns") + 1], "8")


if __name__ == "__main__":
    unittest.main()
