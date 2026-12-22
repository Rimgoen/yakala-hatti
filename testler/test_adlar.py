"""Dökümdeki özel adların düzeltilmesi: doğru ad düzelir, benzer ama farklı sözcük değişmez. Model ve ağ yok."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import analiz  # noqa: E402
from yakala import adlar, gemini  # noqa: E402

KAYNAK = ("HyperFrames ile videoyu kodla yapmak\nBu videoda Anthropic ekibinin ElevenLabs ve Blender kullanımını anlatıyorum. "
          "Claude ile UltraCode modunu açtık. https://ornek.example/BaskaAd #YapayZeka @KanalAdi")


class Duzeltme(unittest.TestCase):
    def test_yanlis_duyulan_ad_duzelir_ek_korunur(self):
        for dokum, beklenen in (
                ("[00:01] Bugün hiper freyms ile başlıyoruz.", "[00:01] Bugün HyperFrames ile başlıyoruz."),
                ("hyper frames'i kurduk", "HyperFrames'i kurduk"),
                ("antropik ekibi eleven labs kullanıyor", "Anthropic ekibi ElevenLabs kullanıyor"),
                ("blendır'ı açtık, ultra kod da var", "Blender'ı açtık, UltraCode da var")):
            self.assertEqual(adlar.adlari_duzelt(dokum, KAYNAK)[0], beklenen)

    def test_benzer_ama_farkli_sozcuk_degismez(self):
        for dokum in ("cloud üzerinde çalışıyor", "bilindir ki öyle", "hiper aktif çerçeve", "HyperFrames zaten doğru",
                      "yapay zeka ve kanal adı", "Blender AI diye bir şey", "başka ad", "ekip kullandı"):
            self.assertEqual(adlar.adlari_duzelt(dokum, KAYNAK), (dokum, []), dokum)

    def test_gercek_dokumlerde_gorulen_yanlis_eslesmeler(self):
        for dokum, kaynak in (("oyun stüdyosu kurduk", "Bu depo Studios adıyla geçiyor"), ("bu short so iyi", "Kanalda Shorts yayınlıyoruz"),
                              ("Blender AI ile", "Yeni araçla Blender sahnesi yaptık"), ("download the free pack now", "FreePik ile görsel")):
            self.assertEqual(adlar.adlari_duzelt(dokum, kaynak)[1], [], dokum)

    def test_her_sozcugu_buyuk_baslikta_yalniz_kesin_adlar(self):
        kesin, olasi = adlar.ozel_adlar("Binlerce Saat Kullandım Ama OpenClaw Bambaşka")
        self.assertEqual((kesin, olasi), (["OpenClaw"], []))

    def test_bos_ve_adsiz_kaynak(self):
        self.assertEqual(adlar.adlari_duzelt("metin", ""), ("metin", []))
        self.assertEqual(adlar.adlari_duzelt("", KAYNAK), ("", []))


class Baglanti(unittest.TestCase):
    def oku(self, acik, altyazi=None):
        bilgi = {"title": "HyperFrames denemesi", "description": ""}
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d, mock.patch.object(gemini, "altyazi", return_value=altyazi), \
                mock.patch.object(gemini, "sesi_yaz", return_value=("hiper freyms kurduk", 9)), \
                mock.patch.object(gemini, "kareler", return_value=(None, 3)), \
                mock.patch.object(gemini, "gemini_paketi", return_value=("", "kapalı")), \
                mock.patch.object(adlar, "ayar_oku", return_value=acik):
            return gemini.video_oku("https://youtu.be/a", Path(d) / "v.mp4", bilgi, Path(d))[0], bilgi

    def test_kapaliyken_dokum_oldugu_gibi_acikken_duzelir_ve_karta_yazilir(self):
        metin, bilgi = self.oku(False)
        self.assertEqual((metin, bilgi.get("_adlar")), ("hiper freyms kurduk", None))
        metin, bilgi = self.oku(True)
        self.assertEqual((metin, bilgi["_adlar"]), ("HyperFrames kurduk", "hiper freyms → HyperFrames"))
        self.assertEqual(self.oku(True, altyazi="hiper freyms kurduk")[0], "hiper freyms kurduk")  # elle altyazı

    def test_karttaki_satir(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d, mock.patch.object(analiz, "yorum_kipi", return_value="ajan"):
            kart = Path(d) / "k.md"
            kart.write_text("---\nid: k\n---\n", encoding="utf-8")
            analiz.kart_tamamla(kart, "https://a.example", {"uploader": "h", "_adlar": "a → B"}, "b", "döküm", "## Ne anlatıyor\n- x", 9)
            self.assertIn("Dökümde düzeltilen adlar (başlık ve açıklamaya göre): a → B", kart.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
