"""Geçmiş araması ve iş panosu: modelsiz benzerlik, süren işlerin sıradaki adımı, istemin yalnız açıkken değişmesi.
Ağ ve model yok. Kartlar uydurmadır."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import analiz  # noqa: E402
from yakala import gecmis  # noqa: E402

AJAN_ANALIZ = "## Ne anlatıyor\n- X\n\n## Kısa özet\nNe: X."
KART = """---
durum: "islendi"
baslik: "{baslik}"
url: "{url}"
---

## Otomatik analiz (2026-11-01 10:00)

## Ne anlatıyor
{ne}

## Kısa özet
Ne: {baslik}

## Döküm (otomatik, hata içerebilir)
GIZLI-DOKUM
"""


class Taban(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(d.cleanup)
        self.kok = Path(d.name)
        self.kartlar = self.kok / "Kartlar"
        self.kartlar.mkdir()
        ornekler = [("2026-11-01-1000-kare-yazi", "Kare motoruyla altyazı boyama", "https://a.example/1", "- Kareyazı aracı altyazıyı kelime kelime boyar, Remotion gerekmez"),
                    ("2026-11-02-1000-ekmek", "Evde ekşi maya ekmeği", "https://a.example/2", "- Hamur bir gece dolapta bekler"),
                    ("2026-11-03-1000-bisiklet", "Bisiklet zinciri temizliği", "https://a.example/3", "- Zincir sökülmeden fırçalanır")]
        ornekler += [(f"2026-11-1{i}-1000-dolgu{i}", f"Dolgu kartı {i}", f"https://b.example/{i}", f"- Konu{i} hakkında ayrıntı{i}") for i in range(8)]
        for ad, baslik, url, ne in ornekler:
            (self.kartlar / f"{ad}.md").write_text(KART.format(baslik=baslik, url=url, ne=ne), encoding="utf-8")
        (self.kartlar / "2026-11-20-1000-bekleyen.md").write_text("---\nbaslik: \"Kareyazı altyazı boyama\"\n---\n", encoding="utf-8")
        for ad, deger in (("VAULT", self.kok), ("KART_KLASORU", "Kartlar")):
            y = mock.patch.object(gecmis, ad, deger)
            y.start()
            self.addCleanup(y.stop)

    def ayar(self, **degerler):
        y = mock.patch.object(gecmis, "ayar_oku", side_effect=lambda ad, v: degerler.get(ad, v))
        y.start()
        self.addCleanup(y.stop)


class Benzerlik(Taban):
    def test_ilgili_kart_bulunur_ilgisiz_gelmez(self):
        k = gecmis.kartlari_oku()
        self.assertEqual(len(k), 11)  # analiz edilmemiş kart sayılmaz
        bulunan = gecmis.benzer_kartlar("Kareyazı ile altyazıları boyamak, Remotion olmadan", k)
        self.assertEqual([x["kimlik"] for _, x in bulunan], ["2026-11-01-1000-kare-yazi"])
        self.assertEqual(gecmis.benzer_kartlar("Uzayda yaşam belirtisi araştırması", k), [])
        self.assertEqual(gecmis.benzer_kartlar("", k), [])

    def test_tek_ortak_soz_ve_ayni_adres_yetmez(self):
        k = gecmis.kartlari_oku()
        self.assertEqual(gecmis.benzer_kartlar("altyazı kursu", k), [])
        soru = "Kareyazı altyazı Remotion boyama"
        self.assertEqual(gecmis.benzer_kartlar(soru, k, url="https://www.a.example/1?utm=x"), [])
        self.assertEqual(gecmis.benzer_kartlar(soru, k, kendi="2026-11-01-1000-kare-yazi"), [])
        self.assertEqual(len(gecmis.benzer_kartlar(soru, k, url="https://www.a.example/9")), 1)

    def test_kaynak_kimligi(self):
        ayni = [("https://www.youtube.com/watch?v=abcdef1&t=9s", "https://youtu.be/abcdef1?si=x"), ("https://youtube.com/shorts/abcdef1", "https://m.youtube.com/watch?v=abcdef1"),
                ("https://x.com/a/status/5?s=46", "https://twitter.com/b/status/5"), ("https://a.example/y?utm_source=x", "https://www.a.example/y/"),
                ("https://www.youtube-nocookie.com/embed/abcdef1", "https://youtu.be/abcdef1"), ("https://github.com/A/B", "https://github.com/a/b")]
        for a, b in ayni:
            self.assertEqual(gecmis.kaynak_kimligi(a), gecmis.kaynak_kimligi(b), a)
        for a, b in (("https://youtube.com/watch?v=abcdef1", "https://youtube.com/watch?v=abcdef2"), ("https://a.example/y?no=1", "https://a.example/y?no=2"),
                     ("https://a.example/A", "https://a.example/a"), ("https://github.com/x/y/blob/main/A", "https://github.com/x/y/blob/main/a")):
            self.assertNotEqual(gecmis.kaynak_kimligi(a), gecmis.kaynak_kimligi(b), a)
        self.assertEqual((gecmis.kaynak_kimligi(""), gecmis.kaynak_kimligi("https://[")), ("", ""))

    def test_metin_kapaliyken_bos_acikken_ozet_dokumsuz(self):
        bilgi = {"title": "Kareyazı ile altyazı boyama", "description": "Remotion gerekmiyor"}
        self.assertEqual(gecmis.gecmis_metni("https://c.example", bilgi, ""), "")  # ayar yok
        self.ayar(gecmis_ara=True)
        metin = gecmis.gecmis_metni("https://c.example", bilgi, "")
        self.assertIn("### 2026-11-01 · Kare motoruyla altyazı boyama", metin)
        self.assertNotIn("GIZLI-DOKUM", metin)


class IsPanosu(Taban):
    def test_yalniz_aktif_islerin_siradaki_satiri(self):
        for ad, ust in (("oyun", 'durum: aktif\nsiradaki: "Kayıt sınaması"'), ("blog", 'durum: bekliyor\nsiradaki: "Tema"'),
                        ("bos", "durum: aktif"), ("uzun", 'durum: aktif\nsiradaki: "' + "a" * 900 + '"')):
            (self.kok / "Projeler" / ad).mkdir(parents=True)
            (self.kok / "Projeler" / ad / "README.md").write_text(f"---\n{ust}\n---\nsiradaki: gövde\n", encoding="utf-8")
        self.assertEqual(gecmis.is_panosu(), "")  # ayar yok
        self.ayar(is_panosu=["Projeler/*/README.md"])
        satirlar = gecmis.is_panosu().splitlines()
        self.assertEqual(satirlar[0], "- oyun: Kayıt sınaması")
        self.assertEqual([s.split(":")[0] for s in satirlar], ["- oyun", "- uzun"])
        self.assertLessEqual(len(satirlar[1]), 270)

    def test_bozuk_ayar_hatti_durdurmaz(self):
        for deger in ("Projeler", None, 5, [None], ["/mutlak/yol/*"]):
            self.ayar(is_panosu=deger)
            self.assertEqual(gecmis.is_panosu(), "")


class Istem(Taban):
    def istem(self, kip, dosyalar, notu="", pano=None):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d, mock.patch.object(analiz, "yorum_kipi", return_value=kip), \
                mock.patch.object(analiz, "baglam", return_value="b"), \
                mock.patch.object(analiz, "calistir", return_value=AJAN_ANALIZ) as calistir:
            for ad in dosyalar:
                (Path(d) / ad).write_text("x", encoding="utf-8")
            analiz.analiz_et({"description": "a"}, "metin", pano and Path(d) / pano, Path(d), notu)
            komut = calistir.call_args[0][0]
            return komut[komut.index("-p") + 1], komut[komut.index("--max-turns") + 1]

    def test_dosya_yoksa_istem_eskisi_gibi(self):
        for notu, sayi in (("", "yalnız şu üç başlıkla"), ("bak", "tam olarak şu dört başlıkla")):
            istem, tur = self.istem("ajan", [], notu)
            self.assertIn(sayi, istem)
            for yasak in ("gecmis.txt", "isler.txt", "Bizde ne var", "Hangi işe değer", "eski kart"):
                self.assertNotIn(yasak, istem)
            self.assertEqual(tur, "8")

    def test_dosya_varsa_bolum_acilir_basliklar_sirali(self):
        for kip in ("ajan", "betik"):
            istem, tur = self.istem(kip, ["gecmis.txt", "isler.txt"], pano="pano.jpg")
            self.assertLess(istem.index("## Görüntüde ne var"), istem.index("## Bizde ne var"))
            self.assertLess(istem.index("## Bizde ne var"), istem.index("## Hangi işe değer"))
            self.assertLess(istem.index("## Hangi işe değer"), istem.index("## Kısa özet"))
            self.assertEqual(tur, "10")
        self.assertIn("yalnız şu beş başlıkla", self.istem("ajan", ["gecmis.txt", "isler.txt"])[0])
        self.assertIn("tam olarak şu beş başlıkla", self.istem("ajan", ["gecmis.txt"], "not")[0])


if __name__ == "__main__":
    unittest.main()
