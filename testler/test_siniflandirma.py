"""Sınıflandırma (2026-12-17): tür bulma, yeterlilik, GitHub/tweet metni, Chrome okuyucu, istem ve kart.
Ağ, gh, Chrome ve model gerektirmez (hepsi taklit). Çalıştır: python -m unittest discover testler"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import analiz  # noqa: E402

analiz.adres_coz = lambda host: ["93.184.216.34"]  # Testler ağa çıkmaz: ad çözümü taklit (genel bir adres)

AJAN_ANALIZ = ("## Ne anlatıyor\n- Depo sürücü kurar.\n\n## Görüntüde ne var\nGörüntü yok\n\n"
               "## Kısa özet\nNe: Depo sürücü kurar.")


class Siniflandir(unittest.TestCase):
    def test_turler(self):
        ornekler = {
            "https://github.com/ornek-kurulus/ornek-depo": "github",
            "https://github.com/ornek-kurulus/ornek-depo/tree/main/src": "github",
            "https://github.com/ornek-kurulus": "github",
            "https://github.com/orgs/ornek-kurulus/repositories": "github",
            "https://github.com/features/copilot": "site",
            "https://github.com/topics/ai": "site",
            "https://gist.github.com/a/123": "site",
            "https://x.com/ornek_hesap/status/1234567890": "tweet",
            "https://twitter.com/ornek_hesap/status/1234567890?s=46": "tweet",
            "https://mobile.twitter.com/ornek_hesap/status/1234567890": "tweet",
            "https://x.com/ornek_hesap": "site",
            "https://www.youtube.com/watch?v=abc": "video",
            "https://youtu.be/abc": "video",
            "https://www.tiktok.com/@a/video/1": "video",
            "https://www.instagram.com/reel/abc/": "video",
            "https://www.instagram.com/p/abc/": "video",  # önce indir, inmezse metin (eski davranış)
            "https://ornek-tasarim.example": "site",
            "https://example.com/blog/yazi": "site",
        }
        for url, tur in ornekler.items():
            self.assertEqual(analiz.siniflandir(url), tur, url)

    def test_github_parca(self):
        self.assertEqual(analiz.github_parca("https://github.com/a-b/c.d.git"), ("a-b", "c.d"))
        self.assertEqual(analiz.github_parca("https://github.com/orgs/acme/people"), ("acme", None))
        self.assertIsNone(analiz.github_parca("https://github.com/"))
        self.assertIsNone(analiz.github_parca("https://github.com/a;rm/x"))


class Ayar(unittest.TestCase):
    def test_anahtar_yoksa_kapali_ortam_acar(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d, mock.patch.object(analiz, "PROJE", Path(d)):
            with mock.patch.dict(os.environ, {}, clear=False):
                os.environ.pop("YAKALA_SINIFLANDIRMA", None)
                self.assertFalse(analiz.siniflandirma_acik())  # ayarlar.json yok
                (Path(d) / "ayarlar.json").write_text(json.dumps({"siniflandirma": False}), encoding="utf-8")
                self.assertFalse(analiz.siniflandirma_acik())
                (Path(d) / "ayarlar.json").write_text(json.dumps({"siniflandirma": True}), encoding="utf-8")
                self.assertTrue(analiz.siniflandirma_acik())
            with mock.patch.dict(os.environ, {"YAKALA_SINIFLANDIRMA": "1"}):
                (Path(d) / "ayarlar.json").write_text(json.dumps({"esik": 5}), encoding="utf-8")
                self.assertTrue(analiz.siniflandirma_acik())


class Yeterlilik(unittest.TestCase):
    def test_video(self):
        self.assertFalse(analiz.yeterli_mi("video", "kısa", {}, 0, None)[0])
        self.assertTrue(analiz.yeterli_mi("video", "kısa", {}, 30, Path("pano.jpg"))[0])
        self.assertTrue(analiz.yeterli_mi("video", "x" * 250, {}, 0, None)[0])

    def test_metin_turleri(self):
        for tur in ("site", "tweet", "github"):
            yeter, neden = analiz.yeterli_mi(tur, "giriş için tıkla", {}, 0, None)
            self.assertFalse(yeter)
            self.assertIn("görüntü yok", neden)
            self.assertTrue(analiz.yeterli_mi(tur, "az", {}, 0, Path("site.png"))[0])
            self.assertTrue(analiz.yeterli_mi(tur, "x" * 300, {}, 0, None)[0])

    def test_model_metni_uyari_ve_site_notu(self):
        m = analiz.model_metni("site", "Oyna", {"_site_notu": analiz.CANVAS_NOTU}, "metin 4 karakter, görüntü yok")
        self.assertTrue(m.startswith("> ⚠️ Eksik okundu (site): metin 4 karakter, görüntü yok. Yorum bu sınırla yapılmalı."))
        self.assertIn(analiz.CANVAS_NOTU, m)
        self.assertTrue(m.endswith("Oyna"))
        self.assertEqual(analiz.model_metni("site", "Oyna", {}, None), "Oyna")


REPO = {"full_name": "nv/drv", "description": "Sürücü kurucu", "stargazers_count": 1234, "forks_count": 5,
        "open_issues_count": 2, "pushed_at": "2026-12-10T10:00:00Z", "created_at": "2025-01-01T00:00:00Z",
        "archived": False, "license": {"spdx_id": "MIT"}, "topics": ["nvidia", "windows"], "default_branch": "main",
        "language": "C++", "owner": {"login": "nv"}}
COMMITLER = [{"commit": {"message": "Düzeltme: kurulum\n\nayrıntı", "author": {"date": "2026-12-09T01:00:00Z"}}}]
SURUMLER = [{"name": "v1.2 Kış", "tag_name": "v1.2", "published_at": "2026-12-01T00:00:00Z"}]


class GitHub(unittest.TestCase):
    def test_metin_birlestirme(self):
        m = analiz.github_metni(REPO, "# drv\nKurar.", COMMITLER, SURUMLER, "2026-12-17")
        self.assertTrue(m.startswith("Depo bilgileri (GitHub API, 2026-12-17)"))
        for parca in ("Yıldız: 1234", "Son push: 2026-12-10", "Arşivli: hayır", "Lisans: MIT", "Konular: nvidia, windows",
                      "Ana dal: main", "- 2026-12-09 · Düzeltme: kurulum", "- v1.2 Kış (v1.2) · 2026-12-01", "README:\n# drv"):
            self.assertIn(parca, m)
        self.assertNotIn("ayrıntı", m)

    def test_eksik_veri_ve_readme_siniri(self):
        m = analiz.github_metni({"full_name": "a/b", "archived": True}, "x" * 50000, None, {"message": "Not Found"},
                                "2026-12-17", sinir=1000)
        self.assertIn("Arşivli: evet", m)
        self.assertIn("- (okunamadı)", m)
        self.assertIn("- (sürüm yok)", m)
        self.assertLessEqual(len(m), 1000)

    def test_hesap_ilk_10_yildiza_gore(self):
        depolar = [{"name": f"d{i}", "stargazers_count": i} for i in range(15)]
        m = analiz.github_hesap_metni({"login": "acme", "type": "Organization"}, depolar, "2026-12-17")
        satirlar = [s for s in m.splitlines() if s.startswith("- d")]
        self.assertEqual(len(satirlar), 10)
        self.assertTrue(satirlar[0].startswith("- d14 ★14"))

    def test_oku_gh_ile(self):
        cevaplar = {"repos/nv/drv": REPO, "repos/nv/drv/readme": "# drv", "repos/nv/drv/commits?per_page=5": COMMITLER,
                    "repos/nv/drv/releases?per_page=3": SURUMLER}
        with mock.patch.object(analiz, "github_api", side_effect=lambda yol, ham=False: cevaplar.get(yol)):
            metin, bilgi, pano = analiz.github_oku("https://github.com/nv/drv")
        self.assertIsNone(pano)
        self.assertIn("Yıldız: 1234", metin)
        self.assertEqual(bilgi["description"], "nv/drv: Sürücü kurucu")

    def test_okunamazsa_hata(self):
        with mock.patch.object(analiz, "github_api", return_value=None):
            with self.assertRaises(analiz.Hata):
                analiz.github_oku("https://github.com/nv/yok")

    def test_gh_duserse_urllib(self):
        r = subprocess.CompletedProcess([], 1, "", "gh: Not Found")
        cevap = mock.MagicMock()
        cevap.__enter__.return_value.read.return_value = json.dumps(REPO).encode()
        with mock.patch.object(analiz.subprocess, "run", return_value=r), \
                mock.patch("urllib.request.urlopen", return_value=cevap) as urlopen:
            self.assertEqual(analiz.github_api("repos/nv/drv")["full_name"], "nv/drv")
        self.assertEqual(urlopen.call_args[0][0].full_url, "https://api.github.com/repos/nv/drv")


TWEET = {"text": "Bakın https://t.co/x", "author": {"name": "Ali", "screen_name": "ali"}, "created_at": "Mon",
         "likes": 10, "retweets": 2, "replies": 1, "views": 500,
         "raw_text": {"facets": [{"type": "url", "replacement": "https://github.com/nv/drv"}]},
         "quote": {"text": "Asıl iddia burada https://example.com/yazi.", "author": {"screen_name": "veli"}},
         "article": {"title": "Uzun yazı", "content": {"blocks": [{"text": "Birinci paragraf"}]}}}


class Tweet(unittest.TestCase):
    def test_metin_ve_baglantilar(self):
        self.assertEqual(analiz.tweet_baglantilari(TWEET), ["https://github.com/nv/drv", "https://example.com/yazi"])
        m = analiz.tweet_metni(TWEET)
        for parca in ("@ali", "Beğeni: 10", "Alıntıladığı tweet (@veli", "Asıl iddia burada", "Başlık: Uzun yazı",
                      "Birinci paragraf", "Bağlantılar: https://github.com/nv/drv"):
            self.assertIn(parca, m)

    def test_derin_okuma_iki_baglanti(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d, \
                mock.patch.object(analiz, "tweet_verisi", return_value=TWEET), \
                mock.patch.object(analiz, "github_oku", return_value=("Depo bilgileri X", {}, None)) as gh, \
                mock.patch.object(analiz, "site_oku", return_value=("Sayfa metni", {}, None)) as site, \
                mock.patch.object(analiz, "indir") as indir:
            metin, bilgi, pano = analiz.tweet_oku("https://x.com/ali/status/1", Path(d), kuru=True)
        indir.assert_not_called()  # videosuz tweet indirilmez
        gh.assert_called_once_with("https://github.com/nv/drv", kisa=True)
        self.assertTrue(site.call_args.kwargs["kisa"])
        self.assertIn("## Bağlantılı kaynak 1 (https://github.com/nv/drv, github)\nDepo bilgileri X", metin)
        self.assertIn("## Bağlantılı kaynak 2 (https://example.com/yazi, site)\nSayfa metni", metin)
        self.assertEqual(bilgi["uploader"], "@ali")


class Site(unittest.TestCase):
    DOM = ("<html><head><title>Re Machines</title><style>.a{}</style></head><body><script>var x=1</script>"
           "<div>Oyna</div><canvas id=c></canvas><noscript>JS aç</noscript></body></html>")

    def test_gorunur_metin(self):
        metin, baslik = analiz.gorunur_metin(self.DOM)
        self.assertEqual((metin, baslik), ("Oyna", "Re Machines"))

    def test_chrome_canvas_ve_ekran_goruntusu(self):
        def sahte_run(komut, **_):
            self.assertIn("--headless=new", komut)
            self.assertIn("--no-sandbox", komut)
            self.assertIn("--virtual-time-budget=8000", komut)
            ekran = next((k for k in komut if k.startswith("--screenshot=")), None)
            if ekran:
                Path(ekran.split("=", 1)[1]).write_bytes(b"\x89PNG")
                return subprocess.CompletedProcess(komut, 0, b"", b"")
            self.assertIn("--dump-dom", komut)
            return subprocess.CompletedProcess(komut, 0, self.DOM, "")
        # Boru yolu (17.12) düşmüş sayılır: eski komut satırı yolu sınanır
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d, mock.patch.object(analiz.subprocess, "run", side_effect=sahte_run), \
                mock.patch.object(analiz, "_boru_ile_oku", return_value=None), \
                mock.patch.object(analiz, "metin_yolu") as metin_yolu:
            metin, bilgi, png = analiz.site_oku("https://ornek-tasarim.example", Path(d), kuru=True)
            self.assertEqual(png, Path(d) / "site.png")
        metin_yolu.assert_not_called()  # kuru kipte vault'a kart düşmesin
        self.assertEqual(bilgi["_site_notu"], analiz.CANVAS_NOTU)
        self.assertIn("Oyna", metin)
        self.assertEqual(bilgi["description"], "Re Machines")

    def test_metin_yolu_duserse_chrome_ile_surer(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d, \
                mock.patch.object(analiz, "metin_yolu", side_effect=analiz.Hata("metin", "izin yok")), \
                mock.patch.object(analiz, "chrome_oku", return_value=("Uzun sayfa " * 50, "<div>", None, "B")):
            metin, bilgi, png = analiz.site_oku("https://ornek.com", Path(d), kuru=False)
        self.assertIn("Uzun sayfa", metin)
        self.assertNotIn("_site_notu", bilgi)

    def test_hicbir_sey_yoksa_hata(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d, mock.patch.object(analiz, "chrome_oku", return_value=("", "", None, "")):
            with self.assertRaises(analiz.Hata):
                analiz.site_oku("https://ornek.com", Path(d), kuru=True)


class IstemVeKart(unittest.TestCase):
    def test_istemde_tur_satiri_yalniz_tur_verilince(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d, mock.patch.object(analiz, "yorum_kipi", return_value="ajan"), \
                mock.patch.object(analiz, "calistir", return_value=AJAN_ANALIZ) as calistir:
            analiz.analiz_et({"description": ""}, "metin", None, Path(d), tur="github")
            istem = calistir.call_args[0][0][2]
            self.assertTrue(istem.startswith("Kaynak türü: github. Bu türde şunlara bak: ne yapar, kimin için"))
            analiz.analiz_et({"description": ""}, "metin", None, Path(d))
            self.assertNotIn("Kaynak türü", calistir.call_args[0][0][2])

    def test_site_png_istemi(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d, mock.patch.object(analiz, "yorum_kipi", return_value="ajan"), \
                mock.patch.object(analiz, "calistir", return_value=AJAN_ANALIZ) as calistir:
            analiz.analiz_et({"description": ""}, "metin", Path(d) / "site.png", Path(d), tur="site")
        self.assertIn("site.png (sayfanın tarayıcıda", calistir.call_args[0][0][2])

    def test_kart_tur_ust_bilgide_ve_eksik_satiri(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d, mock.patch.object(analiz, "yorum_kipi", return_value="ajan"):
            kart = Path(d) / "k.md"
            kart.write_text("---\nurl: https://ornek-tasarim.example\nbaslik: x\n---\n\n# x\n", encoding="utf-8")
            analiz.kart_tamamla(kart, "https://ornek-tasarim.example", {"uploader": "ornek-tasarim.example", "_araclar": "headless Chrome"},
                                "x", "Oyna", AJAN_ANALIZ, 0, tur="site", eksik="metin 4 karakter, görüntü yok")
            govde = kart.read_text(encoding="utf-8")
        self.assertIn("baslik: x\ntur: site\n---", govde)
        self.assertIn("> ⚠️ Eksik okundu (site): metin 4 karakter, görüntü yok. Yorum bu sınırla yapılmalı.", govde)
        self.assertIn("Kanal: ornek-tasarim.example · Araçlar: headless Chrome, claude -p", govde)
        self.assertNotIn("Süre: 0 sn", govde)

    def test_kart_tursuz_eski_bicim(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d, mock.patch.object(analiz, "yorum_kipi", return_value="ajan"):
            kart = Path(d) / "k.md"
            kart.write_text("---\nurl: u\n---\n", encoding="utf-8")
            analiz.kart_tamamla(kart, "u", {"uploader": "k"}, "x", "döküm", AJAN_ANALIZ, 12)
            govde = kart.read_text(encoding="utf-8")
        self.assertNotIn("tur:", govde)
        self.assertNotIn("Eksik okundu", govde)
        self.assertIn("Kanal: k · Süre: 12 sn · Araçlar: yt-dlp", govde)


class Isle(unittest.TestCase):
    def isle(self, acik, url="https://ornek-tasarim.example"):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d, \
                mock.patch.object(analiz, "siniflandirma_acik", return_value=acik), \
                mock.patch.object(analiz, "is_klasoru", return_value=Path(d)), \
                mock.patch.object(analiz, "yorum_kipi", return_value="ajan"), \
                mock.patch.object(analiz, "indir", side_effect=analiz.Hata("indirme", "video yok")) as indir, \
                mock.patch.object(analiz, "metin_yolu", return_value=("Sayfa " * 100, {"uploader": "h"})), \
                mock.patch.object(analiz, "chrome_oku", return_value=("Oyna", "<canvas>", None, "RM")), \
                mock.patch.object(analiz, "analiz_et", return_value=AJAN_ANALIZ) as analiz_et, \
                mock.patch("builtins.print"):
            sonuc = analiz.isle(url, kuru=True)
        return sonuc, indir, analiz_et

    def test_kapaliyken_eski_yol(self):
        sonuc, indir, analiz_et = self.isle(False)
        indir.assert_called_once()
        self.assertNotIn("tur", sonuc)
        self.assertNotIn("tur", analiz_et.call_args.kwargs)

    def test_acikken_site_yolu_ve_eksik(self):
        sonuc, indir, analiz_et = self.isle(True)
        indir.assert_not_called()
        self.assertEqual(sonuc["tur"], "site")
        self.assertEqual(analiz_et.call_args.kwargs["tur"], "site")
        modele = analiz_et.call_args[0][1]
        self.assertTrue(modele.startswith("> ⚠️ Eksik okundu (site)"))
        self.assertIn(analiz.CANVAS_NOTU, modele)
        self.assertIn("eksik", sonuc)
        self.assertTrue(sonuc["ozet"].startswith("> ⚠️ Eksik okundu (site)"))


if __name__ == "__main__":
    unittest.main()
