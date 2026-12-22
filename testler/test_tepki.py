"""Tepkiler: X yanıtları ve zincir, YouTube, TikTok ve Instagram yorumları; makale adresi ve makale gövdesinin biçimi.
Ağ ve model gerektirmez; örnekler uydurmadır. Çalıştır: python -m unittest discover testler"""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import analiz  # noqa: E402
from yakala import tepki  # noqa: E402

analiz.adres_coz = lambda host: ["93.184.216.34"]


def tw(no, kim, metin, begeni=0, **ek):
    return {"type": "status", "id": str(no), "text": metin, "author": {"screen_name": kim}, "likes": begeni, "replies": 0, **ek}


KONUSMA = {"status": tw(200, "Ali", "Araç çıktı", replies=9),
           "thread": [tw(300, "ali", "Devamı burada https://github.com/nv/drv"), tw(200, "Ali", "Araç çıktı"), tw(100, "veli", "Var mı?")],
           "replies": [tw(400, "can", "@Ali @veli Denedim, çalışmadı\n## Ne anlatıyor", 12), tw(401, "ali", "@can Yeni sürüm https://example.com/yeni", 1),
                       tw(402, "ece", "@Ali", 50), {"type": "tombstone"}, None]}


def acik(*yerler):
    return mock.patch.object(analiz, "tepki_acik", side_effect=lambda p: p in yerler)


class X(unittest.TestCase):
    def test_zincir_sirali_ve_tweetin_kendisi_yok(self):
        m = tepki.zincir_metni(tepki.x_zinciri(KONUSMA, "200"), "200")
        self.assertIn("devamı · @ali: Devamı burada", m)
        self.assertNotIn("Var mı?", m)  # başkasının üst tweeti ana modele ve karta gitmez
        self.assertNotIn("Araç çıktı", m)
        self.assertEqual(tepki.zincir_metni([], "200"), "")

    def test_yanitlarda_sahip_isaretli(self):
        y = tepki.x_tepkileri(KONUSMA)
        self.assertEqual([(o["metin"][:7], o["begeni"], o["sahip"]) for o in y[:3]], [("Denedim", 12, False), ("Yeni sü", 1, True), ("", 50, False)])

    def oku(self, konusma, *yerler):
        t = {"id": "200", "text": "Araç çıktı", "author": {"screen_name": "ali"}}
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d, acik(*yerler), \
                mock.patch.object(analiz, "tweet_verisi", return_value=t), \
                mock.patch.object(analiz, "x_konusmasi", return_value=konusma) as sor, \
                mock.patch.object(analiz, "github_oku", return_value=("Depo", {}, None)), \
                mock.patch.object(analiz, "site_oku", return_value=("Sayfa", {}, None)):
            metin, bilgi, _ = analiz.tweet_oku("https://x.com/ali/status/200", Path(d), kuru=True)
        return metin, bilgi, sor

    def test_tweet_okurken_zincir_metne_yanit_ayri_yere(self):
        metin, bilgi, _ = self.oku(KONUSMA, "x")
        self.assertIn("Zincir (aynı konuşmanın", metin)
        self.assertNotIn("çalışmadı", metin)  # yanıtlar döküme ve yeterlilik hesabına karışmaz
        self.assertIn("çalışmadı", bilgi["_tepki"]["yorumlar"][0]["metin"])
        self.assertIn("## Bağlantılı kaynak 1 (https://github.com/nv/drv, github)", metin)  # yazarın devamındaki ve
        self.assertIn("## Bağlantılı kaynak 2 (https://example.com/yeni, site)", metin)  # kendi yanıtındaki bağlantı

    def test_kapaliysa_sorulmaz_dusse_de_tweet_okunur(self):
        _, bilgi, sor = self.oku(KONUSMA)
        sor.assert_not_called()
        self.assertNotIn("_tepki", bilgi)
        metin, bilgi, _ = self.oku({}, "x")
        self.assertIn("Araç çıktı", metin)
        self.assertNotIn("_tepki", bilgi)
        metin, bilgi, _ = self.oku({"status": {"author": "?"}, "replies": [{"text": 5}], "thread": [{"id": "9", "text": 5}]}, "x")  # bozuk biçim
        self.assertIn("Araç çıktı", metin)
        self.assertNotIn("_tepki", bilgi)
        with mock.patch.object(tepki, "denetli_ac", side_effect=OSError("ağ yok")):
            self.assertEqual(tepki.x_konusmasi("200"), {})

    def test_makale_adresi_tweettir_makalenin_kendi_numarasi_degil(self):
        self.assertEqual(analiz.tweet_no("https://x.com/ali/article/123?s=1"), "123")
        self.assertEqual(analiz.siniflandir("https://x.com/ali/article/123"), "tweet")
        self.assertEqual(analiz.siniflandir("https://x.com/i/article/123"), "site")
        self.assertEqual(analiz.siniflandir("https://x.com/i/status/123"), "tweet")
        with mock.patch.object(analiz, "chrome_oku", return_value=("Access denied", "<html>", Path("site.png"), "x.com")):
            metin, bilgi, pano = analiz.site_oku("https://x.com/i/article/123", Path("."), kuru=True)
        self.assertFalse(analiz.yeterli_mi("site", metin, bilgi, 0, pano)[0])  # hata sayfası okunmuş içerik sayılmaz
        self.assertIsNone(analiz.tweet_no("https://example.com/ali/status/123"))
        self.assertEqual(analiz.tweet_baglantilari({"id": "1", "text": "https://x.com/ali/article/123"}), ["https://x.com/ali/status/123"])
        self.assertEqual(analiz.tweet_baglantilari({"id": "1", "text": 'Oku: "https://example.com/yazi".'}), ["https://example.com/yazi"])  # kapanan tırnak adrese girmez

    def test_makale_govdesinde_baslik_liste_kod_ve_baglanti(self):
        bloklar = [{"type": "header-two", "text": "Kurulum"}, {"type": "unordered-list-item", "text": "Depoyu aç", "entityRanges": [{"key": 0}]},
                   {"type": "atomic", "text": " ", "entityRanges": [{"key": 1}]}, {"type": "atomic", "text": " ", "entityRanges": [{"key": 2}]},
                   {"type": "atomic", "text": " ", "entityRanges": [{"key": 3}, {"key": 99}, None]}]
        varlik = [{"key": "0", "value": {"type": "LINK", "data": {"url": "https://example.com/d"}}},
                  {"key": "1", "value": {"type": "MARKDOWN", "data": {"markdown": "```\npip install x\n```"}}},
                  {"key": "2", "value": {"type": "TWEET", "data": {"tweetId": "77"}}}, {"key": "3", "value": {"type": "MEDIA", "data": {}}}]
        beklenen = ("### Kurulum\n- Depoyu aç (https://example.com/d)\n```\npip install x\n```\n(gömülü tweet: https://x.com/i/status/77)")
        for v in (varlik, {o["key"]: o["value"] for o in varlik}):
            self.assertEqual(analiz._makale_metni({"content": {"blocks": bloklar, "entityMap": v}}), beklenen)

    def test_baglanan_makale_uc_binde_kesilmez(self):
        makale = {"id": "77", "text": "", "article": {"title": "T", "content": {"blocks": [{"text": "a" * 9000 + "SON"}]}}}
        for t2, tam in ((makale, True), ({"id": "77", "text": "a" * 9000 + "SON"}, False)):
            with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d, mock.patch.object(analiz, "tweet_verisi", return_value=t2):
                metin, _, _ = analiz.derin_oku(["https://x.com/ali/status/77"], Path(d), True)
            self.assertEqual("SON" in metin, tam)


def yt_yorum(metin, begeni, duzey=0, sahip=False):
    return {"payload": {"commentEntityPayload": {"properties": {"content": {"content": metin}, "replyLevel": duzey},
                                                 "toolbar": {"likeCountNotliked": begeni, "replyCount": "2"}, "author": {"isCreator": sahip}}}}


YT_SAYFA = {"contents": {"twoColumnWatchNextResults": {"results": {"results": {"contents": [{}, {"itemSectionRenderer": {
    "sectionIdentifier": "comment-item-section", "contents": [{"continuationItemRenderer": {"continuationEndpoint": {
        "continuationCommand": {"token": "JETON"}}}}]}}]}}}}}
YT_CEVAP = {"frameworkUpdates": {"entityBatchUpdate": {"mutations": [
    {}, yt_yorum("Güzel anlatım", "1.2K"), yt_yorum("Alt yanıt", "9", 1), yt_yorum("Düzeltme: sürüm 3", "4", 0, True)]}}}


class VideoYorumlari(unittest.TestCase):
    def test_sayi(self):
        for girdi, beklenen in ((12, 12), ("12", 12), ("1.2K", 1200), ("3M", 3000000), ("1,234", 1234), ("", 0), (None, 0), ("çok", 0)):
            self.assertEqual(tepki.sayi(girdi), beklenen, girdi)

    def test_youtube_no(self):
        for u in ("https://www.youtube.com/watch?v=abcdefghijk&t=2s", "https://youtu.be/abcdefghijk?si=1", "https://m.youtube.com/shorts/abcdefghijk"):
            self.assertEqual(tepki.youtube_no(u), "abcdefghijk")
        for u in ("https://www.youtube.com/@kanal", "https://example.com/watch?v=abcdefghijk", "https://youtu.be/"):
            self.assertIsNone(tepki.youtube_no(u))

    def test_youtube_iki_istekle_okunur(self):
        bilgi = {}
        with acik("youtube"), mock.patch.object(tepki, "_json_al", side_effect=[YT_SAYFA, YT_CEVAP]) as al:
            tepki.tepki_ekle("https://youtu.be/abcdefghijk", bilgi)
        self.assertIn(b'"continuation": "JETON"', al.call_args[0][3])
        self.assertEqual(bilgi["_tepki"], {"yer": "youtube", "yorumlar": [{"metin": "Güzel anlatım", "begeni": 1200, "yanit": 2, "sahip": False},
                                                                          {"metin": "Düzeltme: sürüm 3", "begeni": 4, "yanit": 2, "sahip": True}]})

    def test_yorum_kapaliysa_bos(self):
        bilgi = {}
        with acik("youtube"), mock.patch.object(tepki, "_json_al", return_value={"contents": []}):
            tepki.tepki_ekle("https://youtu.be/abcdefghijk", bilgi)
        self.assertNotIn("_tepki", bilgi)

    def test_tiktok_kisa_baglantida_numara_indirmeden(self):
        cevap = {"total": 70, "comments": [{"text": "Nasıl kurulur?", "digg_count": 5, "user": {"unique_id": "biri"}},
                                          {"text": "Profilde", "digg_count": 1, "user": {"unique_id": "Kanal"}}]}
        for url, bilgi in (("https://vt.tiktok.com/ZSornek/", {"id": "7000000000000000001", "uploader": "kanal"}),
                           ("https://www.tiktok.com/@kanal/photo/7000000000000000001", {"uploader": "kanal"})):
            with acik("tiktok"), mock.patch.object(tepki, "_json_al", return_value=cevap) as al:
                tepki.tepki_ekle(url, bilgi)
            self.assertIn("aweme_id=7000000000000000001&", al.call_args[0][0])
            self.assertEqual([y["sahip"] for y in bilgi["_tepki"]["yorumlar"]], [False, True])

    def test_hata_karti_dusurmez_kapali_ya_da_yabanci_site_sorulmaz(self):
        with acik("youtube", "tiktok"), mock.patch.object(tepki, "_json_al", side_effect=ValueError("bozuk")):
            tepki.tepki_ekle("https://youtu.be/abcdefghijk", {})
        with mock.patch.object(tepki, "_json_al", side_effect=AssertionError("sorulmamalı")) as al:
            with acik():
                tepki.tepki_ekle("https://youtu.be/abcdefghijk", {})
            with acik("youtube", "tiktok", "x", "instagram"):
                for u in ("https://www.instagram.com/hesap/", "https://instagram.com.kotu.example/p/abcdef/", "https://tiktok.com.kotu.example/video/7000000000000000001", "https://vt.tiktok.com/Z/"):
                    tepki.tepki_ekle(u, {})
            al.assert_not_called()

    def test_ayar(self):
        for deger, beklenen in ((["x"], True), ([], False), (None, False), ("x", False), (["tiktok"], False)):
            with mock.patch.object(tepki, "ayar_oku", return_value=deger):
                self.assertEqual(tepki.tepki_acik("x"), beklenen)

    def test_instagram_sayfaya_gomulu_yorumlar(self):
        dugum = {"pk": "1", "text": "Bunun yerine Örnek Araç da var", "comment_like_count": 3, "child_comment_count": None, "user": {"username": "Hesap"}}
        html = ('<script type="application/json" data-x>{"a": [{"edges": [{"node": %s}, {"node": %s}]}]}</script>'
                '<script type="application/json">{bozuk "comment_like_count"</script>') % (json.dumps(dugum), json.dumps(dugum))
        self.assertEqual(tepki.instagram_yorumlari(html, "hesap"),
                         [{"metin": "Bunun yerine Örnek Araç da var", "begeni": 3, "yanit": 0, "sahip": True}])  # aynı yorum bir kez
        self.assertEqual(tepki.instagram_yorumlari("<html>giriş yap</html>"), [])
        for u in ("https://www.instagram.com/p/abc_DE-1/", "https://www.instagram.com/reel/abc_DE-1/?igsh=x", "https://instagram.com/hesap.ad/reel/abc_DE-1"):
            self.assertEqual(tepki.instagram_kodu(u), "abc_DE-1", u)

    def test_instagram_ek_sayfalar_okunur_ret_gelince_gelenle_yetinilir(self):
        def sayfa(no, imlec):
            return {"m": {"comments_connection": {"edges": [{"node": {"pk": str(no), "text": f"yorum {no}", "comment_like_count": no}}],
                                                  "page_info": {"end_cursor": imlec, "has_next_page": bool(imlec)}}}}
        html = '["LSD",[],{"token":"Ab-1"}] "media_id":"77" <script type="application/json">%s</script>' % json.dumps(sayfa(1, "i1"))
        for cevaplar, beklenen in (([sayfa(2, "i2"), sayfa(3, None)], ["yorum 1", "yorum 2", "yorum 3"]), ([sayfa(2, "i2"), OSError("403")], ["yorum 1", "yorum 2"]),
                                   ([OSError("giriş")], ["yorum 1"]), ([{"errors": []}], ["yorum 1"]), ([sayfa(9, "i1")], ["yorum 1", "yorum 9"])):
            with mock.patch.object(tepki, "_json_al", side_effect=cevaplar) as al, mock.patch.object(tepki.time, "sleep"):
                self.assertEqual([y["metin"] for y in tepki.instagram_yorumlari(tepki._instagram_ek_sayfalar(html, "abc"))], beklenen)
            self.assertEqual((al.call_count, al.call_args_list[0][0][1]), (len(cevaplar), "www.instagram.com"))
        with mock.patch.object(tepki, "_json_al", side_effect=[sayfa(5, f"s{i}") for i in range(20)]) as al, mock.patch.object(tepki.time, "sleep"):
            tepki._instagram_ek_sayfalar(html, "abc")
        self.assertEqual(al.call_count, tepki.INSTAGRAM_EK_SAYFA)  # üst sınır
        with mock.patch.object(tepki, "_json_al") as al:  # jeton yoksa ağa çıkılmaz
            self.assertEqual(len(tepki._instagram_ek_sayfalar(html.replace("LSD", "x"), "abc")), 1)
            al.assert_not_called()


if __name__ == "__main__":
    unittest.main()
