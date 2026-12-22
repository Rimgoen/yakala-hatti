"""Okuma paketi: ikinci deneme kaynağı baştan okumaz. Ağ, model ve not sistemi gerekmez (taklit)."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import analiz  # noqa: E402
from yakala import paket  # noqa: E402

analiz.adres_coz = lambda host: ["93.184.216.34"]  # Testler ağa çıkmaz: ad çözümü taklit (genel bir adres)

ANALIZ = "## Ne anlatıyor\n- X.\n\n## Kısa özet\nNe: X."
URL = "https://youtu.be/abc"


class Paket(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(d.cleanup)
        self.kok, self.no = Path(d.name), 0
        yama = mock.patch.object(paket, "PAKET_KLASORU", self.kok / "okuma")
        yama.start()
        self.addCleanup(yama.stop)

    def klasor(self):
        self.no += 1
        (self.kok / f"is{self.no}").mkdir()
        return self.kok / f"is{self.no}"

    def isle(self, model, acik=True, kuru=False, indir=None):
        """Bir deneme. (sonuç ya da Hata, indir çağrısı, video_oku çağrısı, modele giden dosyalar)"""
        gorulen = {}

        def indir_(url, klasor):
            (klasor / "video.mp4").write_bytes(b"v" * 10)
            return klasor / "video.mp4", {"title": "Başlık", "description": "açıklama", "uploader": "h", "duration": 9, "formats": [1]}

        def video_oku(url, video, bilgi, klasor):
            (klasor / "pano.jpg").write_bytes(b"kare")
            (klasor / "gemini.txt").write_text("paket", encoding="utf-8")
            bilgi["_gemini"] = "gemini (api)"
            return "döküm " * 50, 9, klasor / "pano.jpg"

        def analiz_et(bilgi, metin, pano, klasor, notu="", tur=None):
            gorulen.update(bilgi=dict(bilgi), metin=metin, pano=pano.read_bytes() if pano else None,
                           dosyalar={p.name for p in klasor.iterdir()})
            if isinstance(model, Exception):
                raise model
            return model
        with mock.patch.object(analiz, "paket_acik", return_value=acik), mock.patch.object(analiz, "siniflandirma_acik", return_value=True), \
                mock.patch.object(analiz, "is_klasoru", side_effect=self.klasor), mock.patch.object(analiz, "yorum_kipi", return_value="ajan"), \
                mock.patch.object(analiz, "indir", side_effect=indir or indir_) as ind, \
                mock.patch.object(analiz, "metin_yolu", return_value=("sayfa " * 60, {"description": "d", "uploader": "h"})), \
                mock.patch.object(analiz, "video_oku", side_effect=video_oku) as oku, \
                mock.patch.object(analiz, "analiz_et", side_effect=analiz_et), \
                mock.patch.object(analiz, "gemini_dustu_bildir"), mock.patch("builtins.print"), \
                mock.patch.object(analiz, "kart_yaz", return_value=self.kok / "kart.md"):
            try:
                sonuc = analiz.isle(URL, kuru)
            except analiz.Hata as e:
                sonuc = e
            return sonuc, ind.call_count, oku.call_count, gorulen

    def test_ikinci_denemede_indirme_cagrilmaz_ayni_girdi_gider_sonra_silinir(self):
        sonuc, indirme, okuma, ilk = self.isle(analiz.Hata("analiz", "limit doldu"))
        self.assertIsInstance(sonuc, analiz.Hata)
        self.assertEqual((indirme, okuma), (1, 1))
        kayit = next((self.kok / "okuma").iterdir())
        self.assertEqual({p.name for p in kayit.iterdir()}, {"paket.json", "pano.jpg", "gemini.txt"})  # video saklanmaz
        sonuc, indirme, okuma, ikinci = self.isle(ANALIZ)
        self.assertEqual((sonuc["ok"], sonuc["tur"], indirme, okuma), (True, "video", 0, 0))
        self.assertEqual((ikinci["metin"], ikinci["pano"]), (ilk["metin"], ilk["pano"]))
        self.assertIn("gemini.txt", ikinci["dosyalar"])
        self.assertEqual(ikinci["bilgi"]["_gemini"], "gemini (api)")
        self.assertEqual(list((self.kok / "okuma").iterdir()), [])
        self.assertEqual(self.isle(ANALIZ)[1], 1)  # paket silindi: yeniden atılan link baştan okunur

    def test_kapaliyken_ve_kuru_kipte_paket_yok(self):
        for secenek in ({"acik": False}, {"kuru": True}):
            self.isle(analiz.Hata("analiz", "limit"), **secenek)
            self.assertFalse((self.kok / "okuma").exists())
        self.assertEqual(self.isle(ANALIZ, acik=False)[1], 1)

    def test_inmeyen_video_saklanmaz_yeniden_denenir(self):
        dusen = analiz.Hata("indirme", "ağ")
        self.isle(analiz.Hata("analiz", "limit"), indir=dusen)
        self.assertFalse((self.kok / "okuma").exists())
        self.assertEqual(self.isle(ANALIZ)[1], 1)

    def test_bayat_ve_bozuk_paket_kullanilmaz(self):
        k = self.klasor()
        (k / "pano.jpg").write_bytes(b"x")
        self.assertTrue(paket.paketi_kaydet(URL, k, "video", "m", {"title": "t"}, 1, k / "pano.jpg"))
        self.assertIsNotNone(paket.paketi_yukle(URL, self.klasor()))
        yer = next((self.kok / "okuma").iterdir())
        an = (yer / "paket.json").stat().st_mtime
        self.assertIsNone(paket.paketi_yukle(URL + "2", self.klasor()))
        self.assertTrue(yer.exists())
        self.assertIsNone(paket.paketi_yukle(URL, self.klasor(), simdi=an + 25 * 3600))
        self.assertFalse(yer.exists())  # bayat paket kullanılmaz, silinir
        paket.paketi_kaydet(URL, k, "video", "m", {"title": "t"}, 1, k / "pano.jpg")
        paket.bayat_paketleri_sil(simdi=an + 25 * 3600)
        self.assertFalse(yer.exists())

    def test_bozuk_paket_is_klasorunu_kirletmez_ve_silinir(self):
        k = self.klasor()
        for ad in ("foto.jpg", "pano.jpg"):
            (k / ad).write_bytes(b"resim")

        def bilgisiz(yer):
            veri = json.loads((yer / "paket.json").read_text(encoding="utf-8"))
            (yer / "paket.json").write_text(json.dumps({**veri, "bilgi": None}), encoding="utf-8")

        def eski_surum(yer):
            veri = json.loads((yer / "paket.json").read_text(encoding="utf-8"))
            veri.pop("surum")
            (yer / "paket.json").write_text(json.dumps(veri), encoding="utf-8")
        for boz in (lambda y: (y / "pano.jpg").unlink(), lambda y: (y / "pano.jpg").write_bytes(b"r"), bilgisiz, eski_surum,
                    lambda y: (y / "paket.json").write_text("{bozuk", encoding="utf-8")):
            self.assertTrue(paket.paketi_kaydet(URL, k, "video", "m", {"title": "t"}, 1, k / "pano.jpg"))
            yer = next((self.kok / "okuma").iterdir())
            boz(yer)
            hedef = self.klasor()
            self.assertIsNone(paket.paketi_yukle(URL, hedef))
            self.assertEqual((list(hedef.iterdir()), yer.exists()), ([], False))

    def test_tasima_yarida_kalirsa_gecen_dosya_geri_alinir(self):
        k = self.klasor()
        for ad in ("foto.jpg", "pano.jpg"):
            (k / ad).write_bytes(b"resim")
        self.assertTrue(paket.paketi_kaydet(URL, k, "video", "m", {"title": "t"}, 1, k / "pano.jpg"))
        hedef, asil, sira = self.klasor(), paket.os.replace, []

        def replace(a, b):
            sira.append(a)
            if len(sira) == 2:
                raise OSError("disk doldu")
            return asil(a, b)
        with mock.patch.object(paket.os, "replace", side_effect=replace):
            self.assertIsNone(paket.paketi_yukle(URL, hedef))
        self.assertEqual((len(sira), list(hedef.iterdir())), (2, []))

    def test_ara_dosyalar_ve_dev_paket_saklanmaz(self):
        k = self.klasor()
        for ad in ("foto.jpg", "foto2.jpg", "foto_1.jpg", "slayt_3.jpg", "makale2_4.jpg", "video.webm", "ses.wav", "metin.txt"):
            (k / ad).write_bytes(b"x")
        paket.paketi_kaydet(URL, k, "foto", "m", {}, 0, k / "foto.jpg")
        yer = next((self.kok / "okuma").iterdir())
        self.assertEqual({p.name for p in yer.iterdir()}, {"foto.jpg", "foto2.jpg", "metin.txt", "paket.json"})
        with mock.patch.object(paket, "PAKET_BOYUT", 2):
            self.assertFalse(paket.paketi_kaydet(URL + "3", k, "foto", "m", {}, 0, k / "foto.jpg"))


if __name__ == "__main__":
    unittest.main()
