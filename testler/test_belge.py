"""PDF bağlantısı: tanıma, indirme sınırları, metin ve yeterlilik, hat. Ağ ve model yok (taklit). Örnek belge uydurmadır:
testler/ornek/belge.pdf. Gerçek çözümleme sınaması pypdf kuruluysa koşar, değilse atlanır."""
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import analiz  # noqa: E402
from yakala import belge  # noqa: E402

analiz.adres_coz = lambda host: ["93.184.216.34"]  # Testler ağa çıkmaz: ad çözümü taklit (genel bir adres)

ORNEK = Path(__file__).resolve().parent / "ornek" / "belge.pdf"
URL = "https://ornek.example/rapor.PDF?x=1"
COZUM = {"sayfa": 12, "okunan": 3, "baslik": "Örnek rapor", "yazar": "A. Yazar", "metin": "[sayfa 1]\n" + "Ölçüm yapıldı. " * 40}


class PdfOkuma(unittest.TestCase):
    def indir(self, veri):
        cevap = mock.MagicMock()
        cevap.__enter__.return_value.read.return_value = veri
        return mock.patch.object(belge, "denetli_ac", return_value=cevap)

    def test_tanima(self):
        for url, beklenen in ((URL, True), ("https://arxiv.org/pdf/2501.00001v2", True), ("https://arxiv.org/abs/2501.00001", False),
                              ("https://ornek.example/pdf/", False), ("https://ornek.example/a.pdf.html", False)):
            self.assertEqual(belge.pdf_baglantisi(url), beklenen, url)

    def test_pdf_olmayan_buyuk_ve_inmeyen_dosya_hata(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            for veri, parca in ((b"<html>giris yap</html>", "PDF değil"), (b"%PDF-1.4" + b"x" * 200, "sınırını aşıyor")):
                with self.indir(veri), mock.patch.object(belge, "PDF_BOYUT", 100), self.assertRaises(analiz.Hata) as h:
                    belge.pdf_indir(URL, Path(d) / "b.pdf")
                self.assertIn(parca, str(h.exception))
            with mock.patch.object(belge, "denetli_ac", side_effect=OSError("404")), self.assertRaises(analiz.Hata) as h:
                belge.pdf_indir(URL, Path(d) / "b.pdf")
            self.assertEqual(h.exception.adim, "pdf")

    def test_metin_ve_yeterlilik(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d, self.indir(b"%PDF-1.4 x"), \
                mock.patch.object(belge, "calistir", return_value=json.dumps(COZUM)):
            metin, bilgi, pano = belge.pdf_oku(URL, Path(d))
            self.assertEqual(list(Path(d).iterdir()), [])  # dosyanın kendisi modele gitmez
        self.assertIn("12 sayfa, ilk 3 sayfasının metni okundu", metin)
        self.assertEqual((bilgi["title"], bilgi["uploader"], pano), ("Örnek rapor", "ornek.example", None))
        self.assertTrue(analiz.yeterli_mi("pdf", metin, bilgi, 0, None)[0])
        yeter, neden = analiz.yeterli_mi("pdf", metin, {"_belge_karakter": 12}, 0, None)
        self.assertEqual((yeter, neden), (False, "PDF'ten 12 karakter yazı çıktı (taranmış belge olabilir)"))

    def test_hat_ayarla_pdf_turune_gecer_kapaliyken_site(self):
        for acik, beklenen in ((True, "pdf"), (False, "site")):
            with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d, mock.patch.object(analiz, "siniflandirma_acik", return_value=True), \
                    mock.patch.object(analiz, "is_klasoru", return_value=Path(d)), mock.patch.object(analiz, "pdf_acik", return_value=acik), \
                    mock.patch.object(analiz, "pdf_oku", return_value=("x" * 400, {"uploader": "h", "_belge_karakter": 400}, None)) as pdf, \
                    mock.patch.object(analiz, "site_oku", return_value=("Sayfa " * 100, {"uploader": "h", "_araclar": "c"}, None)), \
                    mock.patch.object(analiz, "calistir", return_value="## Ne anlatıyor\n- X") as calistir, mock.patch("builtins.print"):
                self.assertEqual(analiz.isle(URL, kuru=True)["tur"], beklenen)
                self.assertEqual(pdf.called, acik)
                komut = calistir.call_args[0][0]
                self.assertEqual("PDF belgesinden" in komut[komut.index("-p") + 1], acik)

    @unittest.skipUnless(importlib.util.find_spec("pypdf"), "pypdf kurulu değil (requirements.txt); hattın kendisi onu ister")
    def test_ornek_belge_gercekten_cozulur(self):
        veri = belge.pdf_coz(ORNEK)
        self.assertEqual((veri["sayfa"], veri["okunan"], veri["baslik"], veri["yazar"]), (2, 2, "Kucuk ornek", "Ornek Yazar"))
        self.assertIn("Madde 8", veri["metin"])
        self.assertIn("[sayfa 2]\nIkinci sayfanin tek satiri.", veri["metin"])
        self.assertEqual(belge.pdf_coz(ORNEK, sayfa_siniri=1)["okunan"], 1)
        self.assertEqual(len(belge.pdf_coz(ORNEK, sinir=50)["metin"]), 50)  # tek sayfalık dev metin de kesilir


if __name__ == "__main__":
    unittest.main()
