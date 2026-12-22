"""Yorum kipi (2026-12-09): "ajan" iken model yalnız özetler, kart yerleştirilmez. Ağ, gh ve model gerektirmez.
Çalıştır: python -m unittest discover testler"""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import al  # noqa: E402
import analiz  # noqa: E402

analiz.adres_coz = lambda host: ["93.184.216.34"]  # Testler ağa çıkmaz: ad çözümü taklit (genel bir adres)

AJAN_ANALIZ = ("## Ne anlatıyor\n- Videoya göre X aracı dosya taşır.\n\n## Görüntüde ne var\nEk bilgi yok\n\n"
               "## Kısa özet\nNe: Videoya göre X aracı telefondan bilgisayara dosya taşır.")
BETIK_ANALIZ = ("## Ne anlatıyor\n- Videoya göre X aracı dosya taşır.\n\n## Görüntüde ne var\nEk bilgi yok\n\n"
                "## Neden attın\nTahminim: araç.\n\n## Sen nerede kullanırsın\nŞu durumda kullanırsın: taşırken.\n\n"
                "## Sıradaki adım\nKur.\n\n## Değerli olabilecekler\n- [araç] X aracı: hızlı · Tetik: dosya taşırken\n\n"
                "## Proje\nYok\n\n## Kısa özet\nNe: X.\nNeden: araç.\nSana: taşıma.\nYap: kur.")


def kip(ad):
    return mock.patch.object(analiz, "yorum_kipi", return_value=ad)


class Kip(unittest.TestCase):
    def test_anahtar_yoksa_ya_da_betikse_eski_kip_ajansa_ajan(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d, mock.patch.object(analiz, "PROJE", Path(d)):
            self.assertEqual(analiz.yorum_kipi(), "betik")  # dosya yok
            for icerik, beklenen in (({"esik": 5}, "betik"), ({"yorum": "betik"}, "betik"),
                                     ({"yorum": "ajan"}, "ajan"), ({"yorum": "baska"}, "betik")):
                (Path(d) / "ayarlar.json").write_text(json.dumps(icerik), encoding="utf-8")
                self.assertEqual(analiz.yorum_kipi(), beklenen, icerik)


class Istem(unittest.TestCase):
    def istem(self, ad, pano=None, notu=""):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d, kip(ad), \
                mock.patch.object(analiz, "baglam", return_value="Kullanıcı bağlamı") as baglam, \
                mock.patch.object(analiz, "calistir", return_value=AJAN_ANALIZ) as calistir:
            klasor = Path(d)
            analiz.analiz_et({"description": "açıklama"}, "döküm", pano and klasor / pano, klasor, notu)
            komut = calistir.call_args[0][0]
            return (komut[komut.index("-p") + 1], baglam.called, (klasor / "kullanici.txt").exists(),
                    (klasor / "aciklama.txt").read_text(encoding="utf-8"))

    def test_ajan_isteminde_yorum_bolumleri_ve_kullanici_baglami_yok(self):
        for pano in (None, "pano.jpg", "gorsel.png"):
            istem, baglam_cagrildi, kullanici_var, aciklama = self.istem("ajan", pano, notu="bu ne işe yarar")
            for yasak in ("Neden attın", "Değerli olabilecekler", "Sen nerede kullanırsın", "Sıradaki adım",
                          "## Proje", "kullanici.txt", "Tahminim"):
                self.assertNotIn(yasak, istem, (pano, yasak))
            for gerekli in ("## Ne anlatıyor", "## Görüntüde ne var", "## Kısa özet", "Ne: ", "videoya göre"):
                self.assertIn(gerekli, istem, (pano, gerekli))
            self.assertFalse(baglam_cagrildi or kullanici_var)
            self.assertIn("Kullanıcının notu: bu ne işe yarar", aciklama)  # not yine modele gider (bağlam olarak)

    def test_betik_istemi_eskisi_gibi(self):
        istem, baglam_cagrildi, kullanici_var, _ = self.istem("betik", "pano.jpg")
        for gerekli in ("Neden attın", "Değerli olabilecekler", "## Proje", "kullanici.txt", "Sen kullanıcının ikinci beyni"):
            self.assertIn(gerekli, istem)
        self.assertTrue(baglam_cagrildi and kullanici_var)


class Ozet(unittest.TestCase):
    def test_ajan_ozeti_iki_satir_uyari_yok(self):
        with kip("ajan"), mock.patch.object(analiz, "AJAN_ADI", "Ajan"):
            self.assertEqual(analiz.ozet_cikar(AJAN_ANALIZ),
                             "Ne: Videoya göre X aracı telefondan bilgisayara dosya taşır.\n"
                             "🧠 Ajan yorumlayıp yerleştirecek.")

    def test_ajan_ozeti_kisa_ozet_yoksa_ilk_maddeden(self):
        with kip("ajan"), mock.patch.object(analiz, "AJAN_ADI", "Ajan"):
            ozet = analiz.ozet_cikar("## Ne anlatıyor\n- Videoya göre Y.\n\n## Görüntüde ne var\nEk bilgi yok")
        self.assertEqual(ozet, "Ne: Videoya göre Y.\n🧠 Ajan yorumlayıp yerleştirecek.")

    def test_ajan_adi_ayardan_gelir(self):
        with kip("ajan"), mock.patch.object(analiz, "AJAN_ADI", "Defter"):
            self.assertTrue(analiz.ozet_cikar(AJAN_ANALIZ).endswith("🧠 Defter yorumlayıp yerleştirecek."))

    def test_betik_ozeti_eskisi_gibi(self):
        with kip("betik"):
            self.assertIn("⚠️ Proje bölümü çıkmadı.", analiz.ozet_cikar(AJAN_ANALIZ))
            ozet = analiz.ozet_cikar(BETIK_ANALIZ)
        self.assertEqual(ozet, "Ne: X.\nNeden: araç.\nSana: taşıma.\nYap: kur.\n💡 1 fikir listede: X aracı")


class KartTamamla(unittest.TestCase):
    """Geçici vault: liste, raf, katalog ve proje dosyaları; `calistir` (beyin.py bitti) taklit edilir."""

    def setUp(self):
        self._d = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.vault = Path(self._d.name)
        dosyalar = {analiz.LISTE_GORELI: "# Liste\n<!-- yeni girisler buraya -->\n\n",
                    analiz.KATALOG_GORELI: "# Katalog\n",
                    analiz.FIKIRLER_GORELI: "# Sınıflanmamış\n<!-- yeni fikirler buraya -->\n\n",
                    analiz.RAF["araç"]: "# Araç kutusu\n<!-- yeni fikirler buraya -->\n\n",
                    "projects/oyun-projesi/README.md": "# oyun-projesi\n"}
        for goreli, icerik in dosyalar.items():
            (self.vault / goreli).parent.mkdir(parents=True, exist_ok=True)
            (self.vault / goreli).write_text(icerik, encoding="utf-8")
        self.kart = self.vault / analiz.KART_KLASORU / "2026-12-09-1030-deneme.md"
        self.kart.parent.mkdir(parents=True)
        self.kart.write_text("---\ndurum: bekliyor\n---\n# deneme\n", encoding="utf-8")
        self.yamalar = [mock.patch.object(analiz, "VAULT", self.vault),
                        mock.patch.object(analiz, "PROJELER", {"oyun-projesi": "projects/oyun-projesi"})]
        for y in self.yamalar:
            y.start()

    def tearDown(self):
        for y in self.yamalar:
            y.stop()
        self._d.cleanup()

    def anlik(self):
        return {p: p.read_bytes() for p in self.vault.rglob("*") if p.is_file() and p != self.kart}

    def tamamla(self, ad, analiz_metni):
        with kip(ad), mock.patch.object(analiz, "calistir", return_value="{}") as calistir:
            analiz.kart_tamamla(self.kart, "https://x.com/a/status/1", {"uploader": "kanal"}, "başlık",
                                "döküm metni", analiz_metni, 30)
        return calistir

    def test_ajan_kipinde_yalniz_karta_yazilir_bitti_denmez(self):
        once = self.anlik()
        calistir = self.tamamla("ajan", AJAN_ANALIZ)
        self.assertFalse(calistir.called)  # beyin.py yakala bitti yok
        self.assertEqual(self.anlik(), once)  # liste, raf, katalog, proje dosyalarına dokunulmadı
        govde = self.kart.read_text(encoding="utf-8")
        self.assertIn("## Otomatik analiz (", govde)
        self.assertIn(AJAN_ANALIZ + "\n\n" + analiz.AJAN_SATIRI + "\n\n## Döküm (otomatik, hata içerebilir)", govde)
        self.assertIn("döküm metni", govde)
        self.assertTrue(al.ajani_bekliyor(self.kart))
        self.tamamla("ajan", AJAN_ANALIZ)  # aynı link yeniden gelirse kart şişmez
        self.assertEqual(self.kart.read_text(encoding="utf-8"), govde)

    def test_betik_kipinde_liste_raf_ve_bitti_eskisi_gibi(self):
        calistir = self.tamamla("betik", BETIK_ANALIZ)
        komut = calistir.call_args[0][0]
        self.assertEqual(komut[-7:-4], ["yakala", "bitti", self.kart.stem])
        self.assertIn("2026-12-09-1030-deneme", (self.vault / analiz.LISTE_GORELI).read_text(encoding="utf-8"))
        self.assertIn("### X aracı", (self.vault / analiz.RAF["araç"]).read_text(encoding="utf-8"))
        govde = self.kart.read_text(encoding="utf-8")
        self.assertNotIn(analiz.AJAN_SATIRI, govde)
        self.assertFalse(al.ajani_bekliyor(self.kart))

    PROJELI = BETIK_ANALIZ.replace("## Proje\nYok", "## Proje\noyun-projesi\n- Taşıma aracını derlemede kullan")

    # --- Yarım kalan yazım (yol haritası 4): hangi adımda kesilirse kesilsin ikinci çalıştırma tamamlar ---
    def oku(self, goreli):
        return (self.vault / goreli).read_text(encoding="utf-8")

    def kesip_tamamla(self, adim):
        """`adim` ilk çağrıda patlar; sonra aynı kart yeniden tamamlanır. İkinci turun `calistir` taklidini döner."""
        with kip("betik"), mock.patch.object(analiz, "calistir", return_value="{}") as ilk, \
                mock.patch.object(analiz, adim, side_effect=OSError("disk")):
            with self.assertRaises(OSError):
                analiz.kart_tamamla(self.kart, "https://x.com/a/status/1", {"uploader": "kanal"}, "başlık",
                                    "döküm metni", self.PROJELI, 30)
        self.assertFalse(ilk.called)  # `bitti` en sonda: yarım kartta söylenmedi
        self.assertTrue(analiz.yarim_mi(self.kart.read_text(encoding="utf-8")))
        return self.tamamla("betik", self.PROJELI.replace("X aracı", "BAŞKA CEVAP"))  # model bu kez başka yazdı

    def tam_mi(self, calistir):
        self.assertEqual(calistir.call_count, 1)
        self.assertEqual(calistir.call_args[0][0][-7:-4], ["yakala", "bitti", self.kart.stem])
        for goreli, aranan in ((analiz.LISTE_GORELI, "2026-12-09-1030-deneme.md)"),
                               (analiz.RAF["araç"], "### X aracı"), (analiz.KATALOG_GORELI, self.kart.stem),
                               ("projects/oyun-projesi/yakalananlar.md", "Taşıma aracını derlemede kullan")):
            self.assertEqual(self.oku(goreli).count(aranan), 1, goreli)  # var ve tek
        govde = self.kart.read_text(encoding="utf-8")
        self.assertEqual(govde.count("## Otomatik analiz ("), 1)
        self.assertNotIn(analiz.YARIM_ISARET, govde)
        self.assertNotIn("BAŞKA CEVAP", "".join(p.read_text(encoding="utf-8") for p in self.vault.rglob("*.md")))

    def test_liste_adiminda_kesilen_yazim_tamamlanir(self):
        self.tam_mi(self.kesip_tamamla("listeye_ekle"))

    def test_raf_adiminda_kesilen_yazim_tamamlanir(self):
        self.tam_mi(self.kesip_tamamla("fikirleri_kaydet"))

    def test_katalog_adiminda_kesilen_yazim_tamamlanir(self):
        self.tam_mi(self.kesip_tamamla("kataloga_ekle"))

    def test_proje_adiminda_kesilen_yazim_tamamlanir(self):
        self.tam_mi(self.kesip_tamamla("projeye_ekle"))

    def test_bitti_adiminda_kesilen_yazim_tamamlanir(self):
        with kip("betik"), mock.patch.object(analiz, "calistir", side_effect=analiz.Hata("kart", "beyin.py düştü")):
            with self.assertRaises(analiz.Hata):
                analiz.kart_tamamla(self.kart, "https://x.com/a/status/1", {"uploader": "kanal"}, "başlık",
                                    "döküm metni", self.PROJELI, 30)
        self.tam_mi(self.tamamla("betik", self.PROJELI))

    def test_bitmis_kart_yeniden_gelince_hicbir_sey_yazilmaz(self):
        self.tamamla("betik", BETIK_ANALIZ)
        once, govde = self.anlik(), self.kart.read_text(encoding="utf-8")
        calistir = self.tamamla("betik", BETIK_ANALIZ)
        self.assertFalse(calistir.called)
        self.assertEqual((self.anlik(), self.kart.read_text(encoding="utf-8")), (once, govde))

    def test_isaretsiz_eski_kart_bitmis_sayilir(self):
        self.kart.write_text("---\ndurum: islendi\n---\n# d\n\n## Otomatik analiz (2026-11-01 10:00)\n\n"
                             + BETIK_ANALIZ + "\n\n## Döküm (otomatik, hata içerebilir)\n\nx\n", encoding="utf-8")
        once = self.anlik()
        self.assertFalse(self.tamamla("betik", BETIK_ANALIZ).called)
        self.assertEqual(self.anlik(), once)

    def test_liste_yedek_raf_ve_katalog_yoksa_acilir(self):
        for goreli in (analiz.LISTE_GORELI, analiz.KATALOG_GORELI, analiz.FIKIRLER_GORELI, analiz.RAF["araç"]):
            (self.vault / goreli).unlink()
        self.tamamla("betik", BETIK_ANALIZ)
        self.assertIn("2026-12-09-1030-deneme.md)", self.oku(analiz.LISTE_GORELI))
        self.assertIn("### X aracı", self.oku(analiz.FIKIRLER_GORELI))  # rafı yok: Sınıflanmamış'a
        self.assertIn(self.kart.stem, self.oku(analiz.KATALOG_GORELI))

    # --- Aynı adlı fikir rafta yeni başlık açmaz ---
    def test_rafta_ayni_adli_madde_varsa_altina_ek_duser(self):
        raf = self.vault / analiz.RAF["araç"]
        raf.write_text("# Araç kutusu\n<!-- yeni fikirler buraya -->\n\n### Başka araç\nbaşka\n- **Tetik:** t\n\n"
                       "### x  ARACI\neski açıklama\n- **Tetik:** eski tetik\n- yeni (2026-11-10, araç) · [Kart](eski.md)\n\n"
                       "### Sonraki\nson\n", encoding="utf-8")
        self.tamamla("betik", BETIK_ANALIZ)
        metin = raf.read_text(encoding="utf-8")
        self.assertEqual(len([s for s in metin.splitlines() if analiz.raf_anahtari(s.lstrip("# ")) == "xaraci"
                              and s.startswith("### ")]), 1)  # ikinci başlık açılmadı
        eski, sonraki = metin.index("eski tetik"), metin.index("### Sonraki")
        ek = metin.index("- ek (")
        self.assertTrue(eski < ek < sonraki)  # ek, eski maddenin içinde ve sonunda
        satir = metin[ek:metin.index("\n", ek)]
        self.assertIn("hızlı · **Tetik:** dosya taşırken", satir)
        self.assertIn("2026-12-09-1030-deneme.md)", satir)
        self.assertLess(metin.index("<!-- yeni fikirler buraya -->"), metin.index("### Başka araç"))  # raf düzeni bozulmadı
        self.tamamla("betik", BETIK_ANALIZ)
        self.assertEqual(raf.read_text(encoding="utf-8"), metin)  # yeniden gelince ikinci ek yok

    def test_rafa_yaz_son_maddeye_ek_ve_benzer_ad_ayri(self):
        isaret = "<!-- yeni fikirler buraya -->\n\n"
        metin = "# Raf\n" + isaret + "### HyperFrames\nvideo aracı\n- **Tetik:** t\n"
        ekli = analiz.rafa_yaz(metin, isaret, "Hyperframes", "yeni sürüm", "kurarken", "2026-12-18, araç", "[Kart](k.md)")
        self.assertEqual(ekli.count("### "), 1)
        self.assertTrue(ekli.endswith("- ek (2026-12-18, araç): yeni sürüm · **Tetik:** kurarken · [Kart](k.md)\n"))
        ayri = analiz.rafa_yaz(metin, isaret, "HyperFrames + GSAP", "ikisi birlikte", "t2", "2026-12-18, araç", "[Kart](k.md)")
        self.assertEqual(ayri.count("### "), 2)  # benzer ama farklı ad birleştirilmez
        self.assertLess(ayri.index("### HyperFrames + GSAP"), ayri.index("### HyperFrames\n"))  # yenisi üstte

    # --- Denetimde çıkan yollar (18.12) ---
    def test_dokumde_isaret_gecen_ajan_karti_yerlestirilmez(self):
        with kip("ajan"), mock.patch.object(analiz, "calistir", return_value="{}") as calistir:
            for _ in range(2):
                analiz.kart_tamamla(self.kart, "u", {"uploader": "k"}, "b",
                                    "kaynak metni: " + analiz.YARIM_ISARET + "\n## Otomatik analiz (x)\n" + analiz.YARIM_ISARET,
                                    AJAN_ANALIZ, 30)
        self.assertFalse(calistir.called)
        self.assertNotIn("deneme", self.oku(analiz.LISTE_GORELI))

    def test_ayni_rafta_once_ek_sonra_yeni_fikir_ikisi_de_yazilir(self):
        raf = self.vault / analiz.RAF["araç"]
        raf.write_text("# Araç kutusu\n\n### X aracı\neski\n- **Tetik:** t\n\n<!-- yeni fikirler buraya -->\n\n", encoding="utf-8")
        iki = BETIK_ANALIZ.replace("- [araç] X aracı: hızlı · Tetik: dosya taşırken",
                                   "- [araç] X aracı: hızlı · Tetik: dosya taşırken\n- [araç] Y aracı: yeni · Tetik: yedeklerken")
        self.tamamla("betik", iki)
        metin = raf.read_text(encoding="utf-8")
        self.assertIn("- ek (", metin)
        self.assertIn("### Y aracı\nyeni", metin)
        self.assertEqual(metin.count("<!-- yeni fikirler buraya -->\n\n"), 1)  # işaret bozulmadı

    def test_adi_baska_kartin_basi_olan_kart_katalog_ve_projeye_yazilir(self):
        uzun = self.kart.with_name(self.kart.stem + "-uzun.md")
        uzun.write_text("---\ndurum: bekliyor\n---\n# uzun\n", encoding="utf-8")
        kisa, self.kart = self.kart, uzun
        self.tamamla("betik", self.PROJELI)
        self.kart = kisa
        self.tamamla("betik", self.PROJELI)
        for goreli in (analiz.KATALOG_GORELI, "projects/oyun-projesi/yakalananlar.md"):
            metin = self.oku(goreli)
            self.assertEqual(len([s for s in metin.splitlines() if kisa.stem in s and uzun.stem not in s]), 1, goreli)

    def test_bitti_basarili_isaret_silinemeden_kesilirse_raflar_tek_kalir(self):
        with kip("betik"), mock.patch.object(analiz, "calistir", return_value="{}"), \
                mock.patch.object(analiz, "yarim_mi", side_effect=[OSError("disk")]):
            with self.assertRaises(OSError):
                analiz.kart_tamamla(self.kart, "https://x.com/a/status/1", {"uploader": "kanal"}, "başlık",
                                    "döküm metni", self.PROJELI, 30)
        self.tam_mi(self.tamamla("betik", self.PROJELI))  # `bitti` bir kez daha çağrılır (belgeli sınır), raflar tek

    def test_yazim_ortasinda_olum_eski_dosyayi_bozmaz(self):
        raf = self.vault / analiz.RAF["araç"]
        eski = raf.read_bytes()
        with mock.patch.object(analiz.os, "replace", side_effect=OSError("süreç öldü")):
            with self.assertRaises(OSError):
                analiz.atomik_yaz(raf, "yarım")
        self.assertEqual(raf.read_bytes(), eski)

    def test_raf_anahtari_simgeyi_korur(self):
        self.assertEqual(len({analiz.raf_anahtari(a) for a in ("C", "C++", "C#")}), 3)
        self.assertEqual(analiz.raf_anahtari("Hyper-Frames!"), analiz.raf_anahtari("hyperframes"))

    def test_karttaki_analiz_notlu_ve_notsuz(self):
        self.tamamla("betik", BETIK_ANALIZ)
        self.assertEqual(analiz.karttaki_analiz(self.kart.read_text(encoding="utf-8")), BETIK_ANALIZ)
        notlu = analiz.NOT_BASLIGI + "\nTasarım.\n\n" + BETIK_ANALIZ
        self.assertEqual(analiz.karttaki_analiz("## Otomatik analiz (x)\n\nKanal: k\n\n" + notlu
                                                + "\n\n## Döküm (otomatik, hata içerebilir)\n\nd\n"), notlu)
        self.assertIsNone(analiz.karttaki_analiz("# kart\n"))


SAHTE_BEYIN = r'''"""Test için not sistemi taklidi: README'deki arayüzün en küçük hâli (yakala ekle / yakala bitti)."""
import json, re, sys
from pathlib import Path
a = sys.argv[1:]
kutu = Path(__file__).parent / "KUTU"
if a[:2] == ["yakala", "ekle"]:
    url = a[2]
    for kart in sorted(kutu.glob("*.md")):  # Aynı adres yeniden gelirse AYNI kart döner
        if f'url: "{url}"' in kart.read_text(encoding="utf-8"):
            with kart.open("a", encoding="utf-8", newline="\n") as f:
                f.write("\n## Yeniden yakalandi\n\n- bir kez daha\n")
            break
    else:
        kart = kutu / "2026-12-18-1200-deneme.md"
        kart.write_text(f'---\nurl: "{url}"\ndurum: "bekliyor"\n---\n\n# deneme\n', encoding="utf-8", newline="\n")
    print(json.dumps({"kart": str(kart), "id": kart.stem}))
elif a[:2] == ["yakala", "bitti"]:
    kart = kutu / f"{a[2]}.md"
    kart.write_text(kart.read_text(encoding="utf-8").replace('durum: "bekliyor"', 'durum: "islendi"')
                    + "\n## Islendi\n", encoding="utf-8", newline="\n")
else:
    sys.exit(2)
'''


class UctanUcaYarimYazim(unittest.TestCase):
    """Yol haritası 4'ün bitti kanıtı, gerçek akışla: `isle` → `kart_yaz` → not sistemi (taklit `beyin.py`, gerçek
    süreç olarak çalışır). Karta ek yazıldıktan sonra yazım kesilir; hattın yeniden denemesi tamamlar."""

    def setUp(self):
        self._d = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.vault = Path(self._d.name)
        (self.vault / analiz.KART_KLASORU).mkdir(parents=True)
        (self.vault / "beyin.py").write_text(SAHTE_BEYIN.replace('"KUTU"', repr(analiz.KART_KLASORU)), encoding="utf-8")
        self.is_kok = self.vault / "is"
        self.yamalar = [mock.patch.object(analiz, "VAULT", self.vault), kip("betik"),
                        mock.patch.object(analiz, "PY", [sys.executable, "-X", "utf8"]),
                        mock.patch.object(analiz, "siniflandirma_acik", return_value=False),
                        mock.patch.object(analiz, "indir", side_effect=analiz.Hata("indirme", "video yok")),
                        mock.patch.object(analiz, "metin_yolu", return_value=("yazı", {"description": "başlık", "uploader": "site"})),
                        mock.patch.object(analiz, "is_klasoru", side_effect=self.klasor)]
        for y in self.yamalar:
            y.start()

    def tearDown(self):
        for y in self.yamalar:
            y.stop()
        self._d.cleanup()

    def klasor(self):
        self.is_kok.mkdir(exist_ok=True)
        return self.is_kok

    def isle(self, model_cevabi):
        with mock.patch.object(analiz, "analiz_et", return_value=model_cevabi):
            return analiz.isle("https://ornek.example/yazi", False)

    def test_kesilen_yazim_yeniden_denemede_tamamlanir(self):
        with mock.patch.object(analiz, "projeye_ekle", side_effect=OSError("süreç öldü")):
            with self.assertRaises(OSError):
                self.isle(BETIK_ANALIZ)
        kartlar = list((self.vault / analiz.KART_KLASORU).glob("*.md"))
        self.assertEqual(len(kartlar), 1)
        yarim = kartlar[0].read_text(encoding="utf-8")
        self.assertIn('durum: "bekliyor"', yarim)  # `bitti` söylenmedi: kart bitmiş görünmüyor
        self.assertTrue(analiz.yarim_mi(yarim))

        sonuc = self.isle(BETIK_ANALIZ.replace("X aracı", "BAŞKA CEVAP"))  # hattın ikinci denemesi (model yeniden cevapladı)
        self.assertTrue(sonuc["ok"])
        self.assertEqual(list((self.vault / analiz.KART_KLASORU).glob("*.md")), kartlar)  # ikinci kart açılmadı
        govde = kartlar[0].read_text(encoding="utf-8")
        self.assertIn('durum: "islendi"', govde)
        self.assertNotIn(analiz.YARIM_ISARET, govde)
        self.assertEqual(govde.count("## Otomatik analiz ("), 1)
        self.assertNotIn("BAŞKA CEVAP", sonuc["ozet"])  # haber de karttaki analizi anlatıyor
        for goreli, aranan in ((analiz.LISTE_GORELI, "2026-12-18-1200-deneme.md)"),
                               (analiz.FIKIRLER_GORELI, "### X aracı"), (analiz.KATALOG_GORELI, kartlar[0].stem)):
            self.assertEqual((self.vault / goreli).read_text(encoding="utf-8").count(aranan), 1, goreli)
        hepsi = "".join(p.read_text(encoding="utf-8") for p in self.vault.rglob("*.md"))
        self.assertNotIn("BAŞKA CEVAP", hepsi)  # raflara karttaki analiz gitti

        once = {p: p.read_bytes() for p in self.vault.rglob("*.md") if p != kartlar[0]}
        self.isle(BETIK_ANALIZ)  # aynı link üçüncü kez: bitmiş karta yeniden yerleştirme yok
        self.assertEqual({p: p.read_bytes() for p in self.vault.rglob("*.md") if p != kartlar[0]}, once)

    def test_yerel_adrese_cozulen_link_isle_kapisinda_durur(self):
        with mock.patch.object(analiz, "adres_coz", return_value=["192.168.1.10"]), \
                mock.patch.object(analiz, "analiz_et") as model:
            with self.assertRaises(analiz.Hata) as h:
                analiz.isle("https://ic.ornek.example/panel", False)
        self.assertEqual(h.exception.adim, "link")
        self.assertFalse(model.called)
        self.assertFalse(analiz.metin_yolu.called)  # ağa çıkan hiçbir okuyucu çağrılmadı
        self.assertEqual(list((self.vault / analiz.KART_KLASORU).glob("*.md")), [])


class SiraEsleme(unittest.TestCase):
    def test_ajani_bekleyen_kart_yeniden_analize_girmez_digeri_girer(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            kutu = Path(d)
            (kutu / "ajanli.md").write_text(f"# a\n## Otomatik analiz (x)\n\n{analiz.AJAN_SATIRI}\n", encoding="utf-8")
            (kutu / "yeni.md").write_text("# b\n", encoding="utf-8")
            durum = {}
            al.kutuyu_esle(durum, [], [{"id": "ajanli"}, {"id": "yeni"}], 100, kutu=kutu)
            self.assertEqual(list(durum["kayitlar"]), ["kart-yeni"])


if __name__ == "__main__":
    unittest.main()
