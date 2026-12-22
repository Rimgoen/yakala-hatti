"""Sınıflandırmanın sınırları: site için ikinci ekran görüntüsü ve ölçüm, gizli
öğe süzme, tweetteki bağlantılı tweet/video, tweetin kendi görselleri, X makalesi biçimi, GitHub sayfalama.
Ağ, Chrome, ffmpeg ve model gerektirmez (hepsi taklit). Çalıştır: python -m unittest discover testler"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import analiz  # noqa: E402

analiz.adres_coz = lambda host: ["93.184.216.34"]  # Testler ağa çıkmaz: ad çözümü taklit (genel bir adres)

AJAN_ANALIZ = ("## Ne anlatıyor\n- Sayfa oyun.\n\n## Görüntüde ne var\nEk bilgi yok\n\n"
               "## Kısa özet\nNe: Sayfa oyun.")


class EkranKonumlari(unittest.TestCase):
    def test_kisa_sayfa_tek_goruntu(self):
        self.assertEqual(analiz.ek_ekran_konumlari(900, 2), [])  # canvas/oyun: kaydırma yok
        self.assertEqual(analiz.ek_ekran_konumlari(1350, 2), [])  # tam 1,5 ekran: yine tek
        self.assertEqual(analiz.ek_ekran_konumlari(0, 2), [])

    def test_uzun_sayfa_ortadan(self):
        self.assertEqual(analiz.ek_ekran_konumlari(5000, 2), [2050])  # ortası, ilk ekranla çakışmaz
        self.assertEqual(analiz.ek_ekran_konumlari(1500, 2), [600])  # sayfanın sonu (ikinci ekran sığmıyor)
        self.assertEqual(analiz.ek_ekran_konumlari(2000, 2), [900])  # en az ikinci ekran

    def test_ayarla_tek_ya_da_fazla(self):
        self.assertEqual(analiz.ek_ekran_konumlari(9000, 1), [])
        self.assertEqual(analiz.ek_ekran_konumlari(9000, 3), [2550, 5550])

    def test_site_ekran_ayari(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d, mock.patch.object(analiz, "PROJE", Path(d)):
            self.assertEqual(analiz.site_ekran_sayisi(), 2)  # ayar yok
            for deger, beklenen in ((1, 1), (9, 4), (0, 1), ("x", 2), (3, 3)):
                (Path(d) / "ayarlar.json").write_text(json.dumps({"site_ekran": deger}), encoding="utf-8")
                self.assertEqual(analiz.site_ekran_sayisi(), beklenen, deger)


@unittest.skipIf(os.name == "nt", "select() Windows'ta boruyu beklemez (yalnız soket); bu yol yalnız Linux "
                 "sunucuda kullanılır, Windows'ta analiz.py eski komut satırı yoluna düşer")
class ChromeBoruCercevesi(unittest.TestCase):
    """Boru protokolü: \\0 ile biten JSON; komutun cevabı beklenirken gelen olaylar kaydedilir."""

    def boru(self):
        cr = object.__new__(analiz._ChromeBoru)
        r_cevap, w_cevap = os.pipe()
        r_komut, w_komut = os.pipe()
        cr.r_cevap, cr.w_komut, cr.no, cr.tampon, cr.olaylar, cr.oturum = r_cevap, w_komut, 0, b"", [], "S1"
        self.addCleanup(lambda: [os.close(f) for f in (r_cevap, w_cevap, r_komut, w_komut)])
        return cr, w_cevap, r_komut

    def test_komut_olay_ve_cevap(self):
        cr, chrome_yazar, chrome_okur = self.boru()
        os.write(chrome_yazar, json.dumps({"method": "Page.loadEventFired"}).encode() + b"\0" +
                 json.dumps({"id": 1, "result": {"data": "QQ=="}}).encode() + b"\0")
        self.assertEqual(cr.komut("Page.captureScreenshot", format="png"), {"data": "QQ=="})
        self.assertIn("Page.loadEventFired", cr.olaylar)
        giden = json.loads(os.read(chrome_okur, 4096).rstrip(b"\0"))
        self.assertEqual(giden, {"id": 1, "method": "Page.captureScreenshot", "params": {"format": "png"},
                                 "sessionId": "S1"})

    def test_hata_ve_zaman_asimi(self):
        cr, chrome_yazar, _ = self.boru()
        os.write(chrome_yazar, json.dumps({"id": 1, "error": {"message": "yok"}}).encode() + b"\0")
        with self.assertRaises(RuntimeError):
            cr.komut("Page.navigate", url="https://a.com")
        with self.assertRaises(TimeoutError):
            cr.komut("Page.enable", sure=0.05)


class GizliOge(unittest.TestCase):
    DOM = ("<html><head><title>Site</title></head><body>"
           "<nav><a href=/>Ana sayfa</a><div hidden><a>Gizli menü</a><img src=x><br><div><p>İç içe gizli</p></div></div></nav>"
           "<div aria-hidden=\"true\">Ekran okuyucudan gizli</div>"
           "<div style=\"display: none\">Kapalı pencere</div>"
           "<div style=\"VISIBILITY:hidden;color:red\">Görünmez</div>"
           "<dialog><p>Çerez penceresi</p></dialog><dialog open><p>Açık pencere</p></dialog>"
           "<div aria-hidden=\"false\">Görünür A</div><p>Görünür<br>B</p><input type=hidden value=gizli>"
           "<main><h1>Başlık</h1><p>Asıl metin</p></main></body></html>")

    def test_gizliler_atilir(self):
        metin, baslik = analiz.gorunur_metin(self.DOM)
        self.assertEqual(baslik, "Site")
        for gizli in ("Gizli menü", "İç içe gizli", "Ekran okuyucudan", "Kapalı pencere", "Görünmez", "Çerez penceresi"):
            self.assertNotIn(gizli, metin)
        self.assertEqual(metin.splitlines(), ["Ana sayfa", "Açık pencere", "Görünür A", "Görünür", "B", "Başlık",
                                              "Asıl metin"])


class SiteOku(unittest.TestCase):
    def sahte_boru(self, yukseklik_goruntu):
        def boru(url, klasor, ekran):
            pngler = []
            for i in range(min(ekran, yukseklik_goruntu)):
                yol = klasor / ("site.png" if i == 0 else f"site{i + 1}.png")
                yol.write_bytes(b"\x89PNG")
                pngler.append(yol)
            return "<html><head><title>T</title></head><body><p>Uzun sayfa metni</p></body></html>", pngler
        return boru

    def test_uzun_sayfa_iki_goruntu_ve_olcum(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d, mock.patch.object(analiz, "site_ekran_sayisi", return_value=2), \
                mock.patch.object(analiz, "_boru_ile_oku", side_effect=self.sahte_boru(2)) as boru:
            metin, bilgi, png = analiz.site_oku("https://ornek.com", Path(d), kuru=True)
            self.assertEqual(png, Path(d) / "site.png")
            self.assertEqual(bilgi["_site_gorsel"], 2)
            self.assertEqual(boru.call_args[0][2], 2)
        self.assertIn("Uzun sayfa metni", metin)

    def test_kisa_okumada_tek_goruntu(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d, mock.patch.object(analiz, "site_ekran_sayisi", return_value=2), \
                mock.patch.object(analiz, "_boru_ile_oku", side_effect=self.sahte_boru(2)) as boru:
            _, bilgi, _ = analiz.site_oku("https://ornek.com", Path(d), kuru=True, kisa=True)
        self.assertEqual(boru.call_args[0][2], 1)  # tweetteki bağlantı: yalnız ilk ekran
        self.assertEqual(bilgi["_site_gorsel"], 1)

    def test_istem_ikinci_goruntuyu_anar(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d, mock.patch.object(analiz, "yorum_kipi", return_value="ajan"), \
                mock.patch.object(analiz, "calistir", return_value=AJAN_ANALIZ) as calistir:
            (Path(d) / "site.png").write_bytes(b"x")
            analiz.analiz_et({"description": ""}, "m", Path(d) / "site.png", Path(d), tur="site")
            self.assertNotIn("site2.png", calistir.call_args[0][0][2])
            (Path(d) / "site2.png").write_bytes(b"x")
            analiz.analiz_et({"description": ""}, "m", Path(d) / "site.png", Path(d), tur="site")
            self.assertIn("site2.png (aynı sayfanın aşağısından", calistir.call_args[0][0][2])

    def test_isle_sonucta_ve_kartta_olcum(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d, \
                mock.patch.object(analiz, "siniflandirma_acik", return_value=True), \
                mock.patch.object(analiz, "is_klasoru", return_value=Path(d)), \
                mock.patch.object(analiz, "site_ekran_sayisi", return_value=2), \
                mock.patch.object(analiz, "_boru_ile_oku", side_effect=self.sahte_boru(2)), \
                mock.patch.object(analiz, "metin_yolu", side_effect=analiz.Hata("metin", "taklit")), \
                mock.patch.object(analiz, "calistir", side_effect=AssertionError("dış komut çalışmamalı")), \
                mock.patch.object(analiz, "analiz_et", return_value=AJAN_ANALIZ) as analiz_et, \
                mock.patch.object(analiz, "kart_yaz", return_value=Path(d) / "k.md") as kart_yaz, \
                mock.patch("builtins.print"):
            sonuc = analiz.isle("https://ornek.com", kuru=False)
        self.assertEqual(sonuc["site_gorsel"], 2)
        modele = analiz_et.call_args[0][1]
        self.assertEqual(sonuc["model_karakter"], len(modele) + len("T"))  # metin + açıklama (başlık)
        self.assertEqual(kart_yaz.call_args[0][1]["_olcum"], f"Ölçüm: site_gorsel 2, modele ~{sonuc['model_karakter']} karakter")

    def test_kartta_olcum_satiri(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d, mock.patch.object(analiz, "yorum_kipi", return_value="ajan"):
            kart = Path(d) / "k.md"
            kart.write_text("---\nurl: u\n---\n", encoding="utf-8")
            analiz.kart_tamamla(kart, "u", {"uploader": "h", "_araclar": "headless Chrome", "_olcum": "Ölçüm: site_gorsel 2, "
                                "modele ~500 karakter"}, "x", "m", AJAN_ANALIZ, 0, tur="site")
            self.assertIn("Ölçüm: site_gorsel 2, modele ~500 karakter\n\n## Ne anlatıyor", kart.read_text(encoding="utf-8"))

    def test_olcum_saf(self):
        self.assertEqual(analiz.olcum_hesapla({"description": "abc"}, "x" * 10, notu=""), {"model_karakter": 13})
        o = analiz.olcum_hesapla({"description": "", "_site_gorsel": 1}, "x" * 40000)
        self.assertEqual(o, {"model_karakter": analiz.METIN_SINIRI, "site_gorsel": 1})


# fxtwitter'ın gerçek X makalesi biçimi (17.12'de gerçek bir makaleden kısaltıldı; hesap, kimlikler ve metin değiştirildi)
MAKALELI = {"id": "1900000000000000001", "text": "https://x.com/i/article/1900000000000000002",
            "author": {"name": "Örnek Hesap", "screen_name": "ornekhesap"},
            "raw_text": {"text": "https://t.co/abcDEF1234", "facets": [{"type": "url", "original": "https://t.co/abcDEF1234",
                                                                         "replacement": "https://x.com/i/article/1900000000000000002"}]},
            "article": {"id": "1900000000000000002", "title": "Kısa video üretiminde ilk deneyimler",
                        "preview_text": "Beş dakikanızı ayırın",
                        "cover_media": {"media_info": {"original_img_url": "https://pbs.twimg.com/media/HX7.jpg"}},
                        "content": {"blocks": [{"data": {}, "entityRanges": [], "key": "typ0", "type": "unstyled",
                                                "text": "Beş dakikanızı ayırın, ne öğrendiğimi anlatayım."},
                                               {"data": {}, "key": "typ1", "type": "header-two", "text": "Kısa dizi"},
                                               {"data": {}, "key": "typ2", "type": "atomic", "text": " "}]}}}


class Tweet(unittest.TestCase):
    def test_gercek_makale_bicimi(self):
        m = analiz.tweet_metni(MAKALELI)
        self.assertIn("Makale (X makalesi):\nBaşlık: Kısa video üretiminde", m)
        self.assertIn("Beş dakikanızı ayırın, ne öğrendiğimi anlatayım.\n### Kısa dizi", m)
        self.assertEqual(analiz.tweet_baglantilari(MAKALELI), [])  # makale bağlantısı ayrıca okunmaz

    MAKALE_GORSELLI = {"id": "9", "text": "oku", "quote": {"id": "8", "text": "makale", "article": {
        "title": "T", "content": {"blocks": [{"text": "gövde"}]},
        "cover_media": {"media_info": {"original_img_url": "https://pbs.twimg.com/media/K.jpg"}},
        "media_entities": [{"media_info": {"original_img_url": f"https://pbs.twimg.com/media/{a}.jpg"}} for a in "KABCDEFGHI"]
        + [{"media_info": {"original_img_url": "https://kotu.com/x.jpg"}}, {"media_info": None}, 5]}}}

    def test_makale_gorselleri_kapak_once_tekrarsiz_sinirli(self):
        g = analiz.makale_gorselleri(self.MAKALE_GORSELLI)
        self.assertEqual(g[:2], ["https://pbs.twimg.com/media/K.jpg?name=large", "https://pbs.twimg.com/media/A.jpg?name=large"])
        self.assertEqual(len(g), 8)
        self.assertFalse([x for x in g if "kotu" in x])
        self.assertEqual((analiz.makale_gorselleri({}), analiz.makale_gorselleri({"quote": None, "article": "x"})), ([], []))

    def test_makale_gorselleri_ayarla_modele_gider(self):
        for acik in (True, False):
            with mock.patch.object(analiz, "makale_gorsel_acik", return_value=acik):
                metin, bilgi, pano, y = self.tweet_oku(self.MAKALE_GORSELLI)
            adlar = [c.args[2] for c in y["fotolari_birlestir"].call_args_list if len(c.args) > 2]
            self.assertEqual(adlar, ["makale", "makale2"] if acik else [])
            self.assertEqual(pano.name if pano else None, "makale.jpg" if acik else None)
            self.assertEqual("X makalesinin görselleri" in metin, acik)
            if acik:
                with mock.patch.object(analiz, "yorum_kipi", return_value="ajan"), \
                        mock.patch.object(analiz, "calistir", return_value=AJAN_ANALIZ) as calistir:
                    analiz.analiz_et(bilgi, metin, pano, pano.parent, tur="tweet")
                istem = calistir.call_args[0][0][2]
                self.assertIn("makale.jpg (tweetteki X makalesinin görselleri", istem)
                self.assertIn("makale2.jpg", istem)
                self.assertNotIn("bir videodan", istem)

    def test_baglantilar_baska_tweet(self):
        t = {"id": "1", "text": "Şuna bak https://x.com/veli/status/77/photo/1 ve https://twitter.com/ali/status/1 "
                                "https://x.com/i/article/9 https://x.com/veli https://youtu.be/abc",
             "quote": {"id": "5", "text": "alıntı https://x.com/q/status/5"},
             "raw_text": {"facets": [{"type": "media", "replacement": "https://x.com/ali/status/1/photo/1"}]}}
        self.assertEqual(analiz.tweet_baglantilari(t), ["https://x.com/veli/status/77", "https://youtu.be/abc"])

    def test_fotolar(self):
        t = {"media": {"photos": [{"url": f"https://pbs.twimg.com/media/A{i}.jpg?name=orig"} for i in range(6)]
                       + [{"url": "https://kotu.com/x.jpg"}]}}
        f = analiz.tweet_fotolari(t)
        self.assertEqual(len(f), 4)
        self.assertEqual(f[0], "https://pbs.twimg.com/media/A0.jpg?name=large")
        self.assertEqual(analiz.tweet_fotolari({"media": {"photos": [{"url": "https://kotu.com/x.jpg"}]}}), [])
        self.assertEqual(analiz.tweet_fotolari({}), [])

    def test_foto_komutu(self):
        k1 = analiz.foto_komutu(["a.jpg"], "foto.jpg")
        self.assertIn("scale=w='min(1400,iw)':h='min(1400,ih)':force_original_aspect_ratio=decrease", k1)
        self.assertEqual(k1[-1], "foto.jpg")
        k2 = analiz.foto_komutu(["a", "b"], "f.jpg")
        self.assertIn("[v0][v1]hstack=inputs=2[o]", k2[k2.index("-filter_complex") + 1])
        k3 = analiz.foto_komutu(["a", "b", "c"], "f.jpg")
        self.assertIn("xstack=inputs=3:layout=0_0|700_0|0_700:fill=white[o]", k3[k3.index("-filter_complex") + 1])
        k4 = analiz.foto_komutu(["a", "b", "c", "d"], "f.jpg")
        suzgec = k4[k4.index("-filter_complex") + 1]
        self.assertIn("layout=0_0|700_0|0_700|700_700", suzgec)
        self.assertEqual(suzgec.count("scale=700:700:force_original_aspect_ratio=decrease"), 4)
        self.assertEqual(k4.count("-i"), 4)

    def test_fotolari_birlestir(self):
        cevap = mock.MagicMock()
        cevap.__enter__.return_value.read.return_value = b"\xff\xd8jpg"

        def sahte_calistir(komut, *_):
            Path(komut[-1]).write_bytes(b"jpg")
            return ""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d, mock.patch.object(analiz, "denetli_ac", return_value=cevap), \
                mock.patch.object(analiz, "calistir", side_effect=sahte_calistir) as calistir:
            self.assertEqual(analiz.fotolari_birlestir(["https://pbs.twimg.com/a?name=large"] * 2, Path(d)),
                             Path(d) / "foto.jpg")
            self.assertEqual(calistir.call_args[0][0].count("-i"), 2)
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d, mock.patch.object(analiz, "denetli_ac", side_effect=OSError("ağ yok")):
            self.assertIsNone(analiz.fotolari_birlestir(["https://pbs.twimg.com/a"], Path(d)))

    def tweet_oku(self, t, **ek):
        def sahte_video_oku(url, video, bilgi, klasor):
            (klasor / "pano.jpg").write_bytes(b"j")
            bilgi["_gemini"] = "gemini-4-neon"
            return "[00:00] merhaba", 42, klasor / "pano.jpg"

        def sahte_birlestir(adresler, klasor, ad="foto"):
            (klasor / f"{ad}.jpg").write_bytes(b"j")
            return klasor / f"{ad}.jpg"
        d = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(d.cleanup)
        yamalar = {"tweet_verisi": mock.Mock(side_effect=lambda u: t if u == "https://x.com/ali/status/1" else ek.get("t2")),
                   "indir": mock.Mock(return_value=(Path(d.name) / "video.mp4", {"title": "Bağlı video", "uploader": "kanal"})),
                   "video_oku": mock.Mock(side_effect=sahte_video_oku),
                   "fotolari_birlestir": mock.Mock(side_effect=sahte_birlestir),
                   "site_oku": mock.Mock(return_value=("Sayfa", {}, None)),
                   "github_oku": mock.Mock(return_value=("Depo", {}, None))}
        with mock.patch.multiple(analiz, **yamalar):
            metin, bilgi, pano = analiz.tweet_oku("https://x.com/ali/status/1", Path(d.name), kuru=True)
        return metin, bilgi, pano, yamalar

    def test_gorselli_tweet_foto_modele(self):
        t = {"id": "1", "text": "Bakın", "author": {"screen_name": "ali"},
             "media": {"photos": [{"url": "https://pbs.twimg.com/media/A.jpg?name=orig"}]}}
        metin, bilgi, pano, y = self.tweet_oku(t)
        self.assertEqual(pano.name, "foto.jpg")
        y["indir"].assert_not_called()
        y["fotolari_birlestir"].assert_called_once()
        self.assertIn("ffmpeg (tweet görselleri)", bilgi["_araclar"])
        self.assertIn("foto.jpg tweetin kendi görselleri: 1 tanesi", metin)

    def test_videolu_tweette_foto_ek(self):
        t = {"id": "1", "text": "Bakın", "author": {"screen_name": "ali"},
             "media": {"videos": [{"url": "v"}], "photos": [{"url": "https://pbs.twimg.com/media/A.jpg"}]}}
        metin, bilgi, pano, y = self.tweet_oku(t)
        self.assertEqual(pano.name, "pano.jpg")  # video kareleri ana pano, foto.jpg yanında
        y["indir"].assert_called_once_with("https://x.com/ali/status/1", mock.ANY)
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d, mock.patch.object(analiz, "yorum_kipi", return_value="ajan"), \
                mock.patch.object(analiz, "calistir", return_value=AJAN_ANALIZ) as calistir:
            (Path(d) / "foto.jpg").write_bytes(b"j")
            analiz.analiz_et({"description": ""}, "m", Path(d) / "pano.jpg", Path(d), tur="tweet")
        self.assertIn("foto.jpg (tweetin kendi görselleri", calistir.call_args[0][0][2])

    def test_bagli_video_bir_kez_okunur(self):
        t = {"id": "1", "text": "İzle https://youtu.be/abc https://www.tiktok.com/@a/video/2", "author": {"screen_name": "ali"}}
        metin, bilgi, pano, y = self.tweet_oku(t)
        y["indir"].assert_called_once_with("https://youtu.be/abc", mock.ANY)  # en çok 1 video
        self.assertEqual(pano.name, "pano.jpg")
        self.assertIn("## Bağlantılı kaynak 1 (https://youtu.be/abc, video)\nVideo: Bağlı video · Kanal: kanal · Süre: 42 sn", metin)
        self.assertIn("[00:00] merhaba", metin)
        self.assertIn("## Bağlantılı kaynak 2 (https://www.tiktok.com/@a/video/2, video)\n(video bağlantısı; derin okunmadı", metin)
        self.assertEqual(bilgi["_gemini"], "gemini-4-neon")
        self.assertIn("bağlantılı video", bilgi["_araclar"])

    def test_kendi_videosu_varsa_bagli_video_inmez(self):
        t = {"id": "1", "text": "İzle https://youtu.be/abc", "author": {"screen_name": "ali"}, "media": {"videos": [{}]}}
        metin, _, _, y = self.tweet_oku(t)
        self.assertEqual(y["indir"].call_count, 1)  # yalnız tweetin kendi videosu
        self.assertIn("tweette zaten bir video var", metin)

    def test_bagli_tweet_tek_seviye(self):
        t = {"id": "1", "text": "Bak https://x.com/veli/status/77", "author": {"screen_name": "ali"}}
        t2 = {"id": "77", "text": "Asıl iddia https://example.com/derin", "author": {"screen_name": "veli"}}
        metin, _, _, y = self.tweet_oku(t, t2=t2)
        self.assertIn("## Bağlantılı kaynak 1 (https://x.com/veli/status/77, tweet)\nTweet (fxtwitter API): ? @veli", metin)
        self.assertIn("Asıl iddia", metin)
        y["site_oku"].assert_not_called()  # bağlı tweetin bağlantısına inilmez
        metin, _, _, _ = self.tweet_oku(t, t2=None)
        self.assertIn("(okunamadı: fxtwitter okuyamadı)", metin)


class GitHubSayfalama(unittest.TestCase):
    def test_en_cok_uc_sayfa(self):
        istenen = []

        def api(yol, ham=False):
            istenen.append(yol)
            return [{"name": f"d{len(istenen)}-{i}", "stargazers_count": i} for i in range(100)]
        with mock.patch.object(analiz, "github_api", side_effect=api):
            depolar = analiz.github_depolari("acme")
        self.assertEqual(len(depolar), 300)
        self.assertEqual(istenen[-1], "users/acme/repos?per_page=100&type=owner&page=3")

    def test_eksik_sayfada_durur(self):
        cevaplar = [[{"name": "a"}] * 100, [{"name": "b"}] * 30]
        with mock.patch.object(analiz, "github_api", side_effect=lambda yol, ham=False: cevaplar.pop(0)) as api:
            self.assertEqual(len(analiz.github_depolari("acme")), 130)
        self.assertEqual(api.call_count, 2)
        with mock.patch.object(analiz, "github_api", return_value=None):
            self.assertEqual(analiz.github_depolari("acme"), [])

    def test_hesap_okuma_sayfali_listeyi_kullanir(self):
        def api(yol, ham=False):
            if yol == "users/acme":
                return {"login": "acme", "type": "Organization"}
            sayfa = int(yol.rsplit("=", 1)[1])
            return [{"name": f"s{sayfa}-{i}", "stargazers_count": sayfa * 1000 + i} for i in range(100 if sayfa < 3 else 5)]
        with mock.patch.object(analiz, "github_api", side_effect=api):
            metin, _, _ = analiz.github_oku("https://github.com/acme")
        self.assertIn("- s3-4 ★3004", metin)  # en yıldızlı depo üçüncü sayfadaydı


class AdresDenetimi(unittest.TestCase):
    """Çözülen adres denetimi: ağ yok, `adres_coz` taklit edilir."""

    def denetle(self, adresler):
        with mock.patch.object(analiz, "adres_coz", return_value=adresler):
            return analiz.adres_denetle("https://ic.ornek.example/sayfa")

    def test_genel_adres_gecer(self):
        self.assertEqual(self.denetle(["93.184.216.34", "2606:2800:220:1::1"]), "https://ic.ornek.example/sayfa")

    def test_yerel_ve_ozel_adresler_reddedilir(self):
        for adres in ("127.0.0.1", "10.0.0.5", "192.168.1.1", "172.16.4.2", "169.254.169.254", "0.0.0.0", "::1",
                      "fd00::1", "fe80::1%eth0", "::ffff:192.168.1.1", "100.64.0.1"):
            with self.assertRaises(analiz.Hata, msg=adres) as h:
                self.denetle([adres])
            self.assertEqual(h.exception.adim, "link")

    def test_cok_noktaya_yayin_ve_eski_site_local_reddedilir(self):
        for adres in ("224.0.0.1", "ff02::1", "fec0::1", "240.0.0.1"):
            with self.assertRaises(analiz.Hata, msg=adres):
                self.denetle([adres])

    def test_adreslerden_biri_ozelse_reddedilir(self):
        with self.assertRaises(analiz.Hata):
            self.denetle(["93.184.216.34", "10.0.0.5"])

    def test_cozulemeyen_ad_gecer(self):
        with mock.patch.object(analiz, "adres_coz", side_effect=OSError("çözülemedi")):
            self.assertEqual(analiz.adres_denetle("https://yok.ornek.example/"), "https://yok.ornek.example/")

    def test_kullanici_bilgisi_tasiyan_link_reddedilir_mesajda_parola_yok(self):
        with self.assertRaises(analiz.Hata) as h:
            analiz.link_temizle("https://demo:parola@ornek.example/yol")
        self.assertNotIn("parola", str(h.exception))
        with self.assertRaises(analiz.Hata) as h:  # https olmayanda da
            analiz.link_temizle("http://demo:parola@ornek.example/yol")
        self.assertNotIn("parola", str(h.exception))
        for kotu in ("https://demo:parola@ornek.example/@a", "https://demo:gizli parola@ornek.example/@a", "https://demo:pa/rola@ornek.example/@a",
                     "https://demo:par@ola@ornek.example/yol", "https://demo@ornek.example/", "https://demo:12/rola@ornek.example/",
                     "https://demo.x:12 parola@ornek.example/yol"):
            with mock.patch.object(analiz.sys, "argv", ["analiz.py", "--hex", (kotu + "\nNot: x").encode().hex()]):
                self.assertNotIn("demo", analiz._gelen_link())
            with self.assertRaises(analiz.Hata) as h:
                analiz.link_temizle(kotu)
            self.assertNotIn("rola", str(h.exception))
            self.assertNotIn("@", str(h.exception))
        for iyi in ("https://www.tiktok.com/@hesap/video/1", "https://ornek.example:443/@hesap", "https://ornek.example/a?b=c@d", "https://ornek.example bir yazı"):
            self.assertEqual(analiz.adres_gizle(iyi), iyi)
        self.assertTrue(analiz.link_temizle("https://www.tiktok.com/@hesap/video/1"))  # yoldaki @ serbest

    def test_denetli_ac_her_yonlendirmeyi_yeniden_denetler(self):
        izinli = lambda h: h.endswith("izinli.example")
        izleyici = analiz._DenetliYonlendirme(izinli)
        istek = analiz.urllib.request.Request("https://a.izinli.example/x")
        for hedef in ("http://a.izinli.example/y", "https://baska.example/y", "https://u:p@a.izinli.example/y"):
            self.assertIsNone(izleyici.redirect_request(istek, None, 302, "", {}, hedef), hedef)
        self.assertIsNotNone(izleyici.redirect_request(istek, None, 302, "", {}, "https://b.izinli.example/y"))
        with mock.patch.object(analiz, "adres_coz", return_value=["10.0.0.5"]):
            with self.assertRaises(analiz.Hata):
                izleyici.redirect_request(istek, None, 302, "", {}, "https://ic.izinli.example/y")
            with self.assertRaises(analiz.Hata):
                analiz.denetli_ac("https://ic.izinli.example/y", izinli=izinli)
        with self.assertRaises(analiz.Hata):
            analiz.denetli_ac("https://baska.example/y", izinli=izinli)

    def test_guvenli_link_once_yazimi_sonra_adresi_denetler(self):
        with mock.patch.object(analiz, "adres_coz", return_value=["10.0.0.5"]) as coz:
            with self.assertRaises(analiz.Hata):
                analiz.guvenli_link("http://ornek.example/")  # https değil: çözmeye gerek kalmadan düşer
            self.assertFalse(coz.called)
            with self.assertRaises(analiz.Hata):
                analiz.guvenli_link("https://ornek.example/")


class VideoSiniri(unittest.TestCase):
    def test_sinir_asimi_karari(self):
        self.assertIsNone(analiz.sinir_asimi(10_000_000, 600))
        self.assertIsNone(analiz.sinir_asimi(10_000_000, None))  # süre okunamadı: boyut sınırı yeter
        self.assertIn("MB", analiz.sinir_asimi(analiz.BOYUT_SINIRI + 1, 60))
        self.assertIn("dakika", analiz.sinir_asimi(10_000_000, analiz.SURE_SINIRI + 1))
        self.assertIsNone(analiz.sinir_asimi(analiz.BOYUT_SINIRI, analiz.SURE_SINIRI))  # sınırın kendisi geçer

    def indir(self, bilgi, olculen):
        """yt-dlp taklidi: süzgeç süreyi bilmediği için videoyu indirdi."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            klasor = Path(d)

            def sahte(komut, adim, sure=900, cwd=None):
                (klasor / "video.mp4").write_bytes(b"x" * 100)
                (klasor / "video.info.json").write_text(json.dumps(bilgi), encoding="utf-8")
                return ""
            with mock.patch.object(analiz, "calistir", side_effect=sahte), \
                    mock.patch.object(analiz, "video_suresi", return_value=olculen) as olc:
                try:
                    return analiz.indir("https://ornek.example/v", klasor)[1], olc.called, None
                except analiz.Hata as e:
                    return None, olc.called, (str(e), (klasor / "video.mp4").exists())

    def test_suresi_bilinmeyen_uzun_video_indirmeden_sonra_reddedilir(self):
        bilgi, olculdu, hata = self.indir({"title": "canlı yayın"}, analiz.SURE_SINIRI + 600)
        self.assertTrue(olculdu)
        self.assertIn("dakika", hata[0])
        self.assertFalse(hata[1])  # sınırı aşan dosya silindi

    def test_suresi_bilinen_kisa_video_gecer(self):
        bilgi, olculdu, hata = self.indir({"title": "kısa", "duration": 42}, 41.7)
        self.assertIsNone(hata)
        self.assertTrue(olculdu)  # bildirilen süreye güvenilmez, dosya da ölçülür
        self.assertEqual(bilgi["duration"], 42)

    def test_kisa_bildirilen_ama_uzun_olculen_video_reddedilir(self):
        _, _, hata = self.indir({"title": "yanlış bilgi", "duration": 42}, analiz.SURE_SINIRI + 600)
        self.assertIn("dakika", hata[0])

    def test_sure_hic_okunamazsa_video_gecer(self):
        self.assertIsNone(self.indir({"title": "?"}, None)[2])


if __name__ == "__main__":
    unittest.main()
