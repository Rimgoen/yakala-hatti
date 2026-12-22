"""Yakala v2 (sindirim ve rapor): ağ ve gerçek model gerektirmez; model yerine testler/v2_sahte_model.py koşar."""
import json
import os
import shlex
import sys
import tempfile
import unittest
from pathlib import Path

KOK = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(KOK))
from v2 import calistir, kapsam, kart, olcum, rapor, sindir  # noqa: E402

# Komut POSIX kurallarıyla bölünür (shlex.split): Windows'ta ters eğik çizgi yenmesin diye yollar '/' ile ve tırnaklı verilir.
SAHTE = shlex.join([Path(sys.executable).as_posix(), (KOK / "testler" / "v2_sahte_model.py").as_posix()])
KAPSAM = """# İşler

## Mobil oyun (pasif gelir)
- not: projects/mobil-oyun/README.md
- durum: aktif
- sıradaki: ilk video çekimleri

## projects/pano/README.md
- not: projects/pano/README.md
- durum: bekliyor
- sıradaki: ajan ağacı
"""
IYI_KART = """---
tur: "yakala"
baslik: "Post by @biri on X"
url: "https://x.com/biri/status/1900000000000000003"
yakalandi: "2026-11-{gun}T05:25:25+03:00"
---

# Post by @biri on X

## Neden

Telefondan paylaşıldı, otomatik analiz edildi.

## Otomatik analiz (2026-11-{gun} 05:25)

Kanal: x.com · Süre: 0 sn

## Ne anlatıyor
- Videoya göre: bir araç sahneyi çizip video modeline veriyor. Bağlantı: https://ornek.invalid/x

## Proje
mobil-oyun

## Döküm (otomatik, hata içerebilir)

Bir araç buldum, test ediyorum.
"""


class Ortam(unittest.TestCase):
    def setUp(self):
        self.gecici = tempfile.TemporaryDirectory(prefix=".gecici-", dir=KOK / "testler", ignore_cleanup_errors=True)   # proje klasörünün dışına yazma; Windows'ta virüs tarayıcısı ya da dizinleyici dosyayı tutarsa silme hatası sınamayı düşürmesin
        self.kok = Path(self.gecici.name)
        (self.kok / "kartlar").mkdir()
        (self.kok / "kapsam.md").write_text(KAPSAM, encoding="utf-8")
        self.sayac = self.kok / "sayac.txt"
        self._eski = {k: os.environ.get(k) for k in ("YAKALA_V2_MODEL", "SAHTE_KIP", "SAHTE_SAYAC", "SAHTE_EK")}
        os.environ["YAKALA_V2_MODEL"] = SAHTE
        os.environ["SAHTE_SAYAC"] = str(self.sayac)
        os.environ.pop("SAHTE_KIP", None)
        os.environ.pop("SAHTE_EK", None)

    def tearDown(self):
        for k, v in self._eski.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self.gecici.cleanup()

    def kart_yaz(self, ad, icerik):
        yol = self.kok / "kartlar" / ad
        if isinstance(icerik, bytes):
            yol.write_bytes(icerik)
        else:
            yol.write_text(icerik, encoding="utf-8")

    def iyi_kartlar(self, adet, gun="28"):
        for i in range(adet):
            self.kart_yaz(f"2026-11-{gun}-05{i:02d}-kart-{i}.md", IYI_KART.replace("{gun}", gun))

    def kos(self, **ek):
        return calistir.calistir(self.kok / "kartlar", self.kok / "kapsam.md", self.kok / "cikti", gunluk=lambda *_: None, **ek)

    def cagri(self):
        return len(self.sayac.read_text()) if self.sayac.exists() else 0


class KartVeKapsam(Ortam):
    def test_bos_kart_modele_gitmez_nedeni_yazilir(self):
        self.kart_yaz("2026-11-28-0500-bos.md", "")
        self.kart_yaz("2026-11-28-0501-bosluk.md", "  \n\n ")
        s, _ = self.kos()
        self.assertEqual([x["durum"] for x in s["sonuclar"]], ["islenemedi", "islenemedi"])
        self.assertIn("boş", s["sonuclar"][0]["neden"])
        self.assertEqual(self.cagri(), 0)

    def test_bozuk_kart_calismayi_durdurmaz(self):
        self.kart_yaz("2026-11-28-0500-ikili.md", b"\x00\x01\x02\xff\xfe" * 300)
        self.kart_yaz("2026-11-28-0501-yarim.md", '---\nbaslik: "yarım kalmış\nurl: \n\n# başlık yok, bölüm yok')
        self.kart_yaz("2026-11-28-0502-hatali.md", '---\nbaslik: "https://example.invalid/x"\nhata: "ValueError: DNS"\n---\n\n# x\n\n## Neden\n\nTelefondan paylaşıldı, otomatik analiz edildi.\n')
        self.iyi_kartlar(1)
        s, _ = self.kos()
        durum = {x["kart"]: x for x in s["sonuclar"]}
        self.assertEqual(len(durum), 4)
        self.assertEqual(durum["2026-11-28-0500-ikili"]["durum"], "islenemedi")
        self.assertIn("bozuk", durum["2026-11-28-0500-ikili"]["neden"])
        self.assertEqual(durum["2026-11-28-0501-yarim"]["durum"], "islenemedi")
        self.assertIn("kaynak açılamamış", durum["2026-11-28-0502-hatali"]["neden"])
        self.assertEqual(durum["2026-11-28-0500-kart-0"]["durum"], "sindirildi")

    def test_eski_hattin_proje_atamasi_ve_baglanti_modele_gitmez(self):
        self.iyi_kartlar(1)
        k = kart.klasor_oku(self.kok / "kartlar")[0]
        self.assertTrue(k["islenebilir"])
        self.assertNotIn("mobil-oyun", k["metin"].lower())
        self.assertNotIn("http", k["metin"])
        self.assertEqual(k["tarih"], "2026-11-28")

    def test_kapsam_anahtar_ve_ad(self):
        isler = kapsam.oku(self.kok / "kapsam.md")
        self.assertEqual([i["anahtar"] for i in isler], ["mobil-oyun", "pano"])
        self.assertEqual([i["ad"] for i in isler], ["Mobil oyun", "Pano"])


class Sindirim(Ortam):
    def test_her_kartin_bir_sonucu_var_ve_gruplanir(self):
        self.iyi_kartlar(23)
        s, _ = self.kos()
        self.assertEqual(s["kart_sayisi"], 23)
        self.assertEqual(s["sindirilen"], 23)
        self.assertEqual(self.cagri(), 3)          # 10 + 10 + 3
        self.assertTrue(all(x["is"] == "mobil-oyun" and x["satir"] for x in s["sonuclar"]))

    def test_hicbir_ise_girmeyen_kart(self):
        os.environ["SAHTE_KIP"] = "yok"
        self.iyi_kartlar(2)
        s, metin = self.kos()
        self.assertTrue(all(x["is"] == "yok" and x["neden_yok"] and not x["satir"] for x in s["sonuclar"]))
        self.assertIn("HİÇBİR İŞE GİRMEYEN (2)", metin)
        self.assertIn("Hiçbir işin kapsamına girmiyor.", metin)

    def test_model_hata_verirse_kartlar_islenemedi_olur_rapor_yine_cikar(self):
        os.environ["SAHTE_KIP"] = "hata"
        self.iyi_kartlar(3)
        s, metin = self.kos()
        self.assertEqual(s["islenemeyen"], 3)
        self.assertTrue(all("model hata verdi" in x["neden"] for x in s["sonuclar"]))
        self.assertEqual(self.cagri(), 2)          # iki deneme, sonra dur
        self.assertIn("sindirilemedi: model cevap vermedi", metin)   # arıza, 'bir şey yok' gibi görünmez
        self.assertIn("Bu bir arıza", metin)
        self.assertNotIn("0 tanesi bir işine giriyor", metin)
        self.assertNotIn("usage limit", metin)     # teknik hata metni kullanıcıya gitmez
        self.assertNotIn("kod 1", metin)
        self.assertIn("usage limit", s["sonuclar"][0]["ayrinti"])   # ama dökümde durur
        self.assertEqual(calistir.cikis_kodu(s), 3)
        self.assertTrue((self.kok / "cikti" / "sindirim.json").exists())

    def test_model_cop_ya_da_bos_cevap_verirse(self):
        self.iyi_kartlar(2)
        for kip, beklenen in (("cop", "liste yok"), ("bos", "boş cevap")):
            os.environ["SAHTE_KIP"] = kip
            s, _ = self.kos(bastan=True)
            self.assertEqual(s["islenemeyen"], 2, kip)
            self.assertIn(beklenen, s["sonuclar"][0]["neden"], kip)

    def test_model_komutu_yoksa(self):
        os.environ["YAKALA_V2_MODEL"] = "/olmayan/komut -p"
        self.iyi_kartlar(1)
        s, _ = self.kos()
        self.assertIn("model komutu çalışmadı", s["sonuclar"][0]["neden"])

    def test_model_zaman_asimi(self):
        os.environ["SAHTE_KIP"] = "yavas"
        ayar = sindir.ayar_oku()
        ayar["model_zaman_asimi_sn"] = 1
        (self.kok / "ayar.json").write_text(json.dumps(ayar), encoding="utf-8")
        self.iyi_kartlar(1)
        s, _ = self.kos(ayar_yolu=self.kok / "ayar.json")
        self.assertIn("cevap vermedi", s["sonuclar"][0]["neden"])

    def test_model_bir_karti_atlarsa_yalniz_o_yeniden_sorulur(self):
        os.environ["SAHTE_KIP"] = "eksik"
        self.iyi_kartlar(3)
        s, _ = self.kos()
        self.assertEqual(s["sindirilen"], 2)       # her çağrıda sonuncuyu atlar: 3→2 geldi, 1 kaldı→0 geldi
        self.assertEqual(s["islenemeyen"], 1)
        self.assertIn("cevap vermedi", [x for x in s["sonuclar"] if x["durum"] == "islenemedi"][0]["neden"])

    def test_tanimayan_is_adi_kabul_edilmez(self):
        os.environ["SAHTE_KIP"] = "yanlis-is"
        self.iyi_kartlar(1)
        s, _ = self.kos()
        self.assertEqual(s["sonuclar"][0]["durum"], "islenemedi")
        self.assertIn("tanınmayan iş", s["sonuclar"][0]["neden"])

    def test_model_tuhaf_bicimli_cevap_verirse_cokmez(self):
        os.environ["SAHTE_KIP"] = "tuhaf"
        self.iyi_kartlar(3)
        s, metin = self.kos()
        self.assertEqual((s["kart_sayisi"], s["islenemeyen"]), (3, 3))
        self.assertTrue(all(x["neden"] for x in s["sonuclar"]))
        self.assertIn("Bu bir arıza", metin)

    def test_grupta_beklenmeyen_hata_kosuyu_dusurmez(self):
        self.iyi_kartlar(2)
        asil = sindir.grubu_sindir
        sindir.grubu_sindir = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("patladı"))
        try:
            s, _ = self.kos()
        finally:
            sindir.grubu_sindir = asil
        self.assertEqual(s["islenemeyen"], 2)
        self.assertIn("beklenmeyen hata", s["sonuclar"][0]["neden"])

    def test_ikinci_kosu_ayni_kartlari_yeniden_sormaz_hatalilari_sorar(self):
        self.iyi_kartlar(2)
        self.kos()
        self.assertEqual(self.cagri(), 1)
        self.kos()
        self.assertEqual(self.cagri(), 1)          # hazır sonuç kullanıldı
        self.kart_yaz("2026-11-29-0500-yeni.md", IYI_KART.replace("{gun}", "29"))
        s, _ = self.kos()
        self.assertEqual(self.cagri(), 2)          # yalnız yeni kart için
        self.assertEqual(s["sindirilen"], 3)

    def test_kartlara_ve_kapsama_yazmaz(self):
        self.iyi_kartlar(2)
        once = {y.name: (y.read_bytes(), y.stat().st_mtime_ns) for y in (self.kok / "kartlar").iterdir()}
        kapsam_once = (self.kok / "kapsam.md").read_bytes()
        self.kos()
        sonra = {y.name: (y.read_bytes(), y.stat().st_mtime_ns) for y in (self.kok / "kartlar").iterdir()}
        self.assertEqual(once, sonra)
        self.assertEqual(kapsam_once, (self.kok / "kapsam.md").read_bytes())

    def _ana(self, *ek):
        return calistir.main(["--kartlar", str(self.kok / "kartlar"), "--kapsam", str(self.kok / "kapsam.md"),
                              "--cikti", str(self.kok / "cikti")] + list(ek))

    def test_cikis_kodu_ariza_ile_bir_sey_yoku_ayirir(self):
        import contextlib, io
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(self._ana(), 2)                       # klasörde hiç kart yok
            self.iyi_kartlar(2)
            self.assertEqual(self._ana(), 0)                       # sağlıklı koşu
            self.assertEqual(calistir.main(["--kartlar", "/olmayan/klasor", "--kapsam", str(self.kok / "kapsam.md"),
                                            "--cikti", str(self.kok / "cikti2")]), 2)
            metin = (self.kok / "cikti2" / "telegram.txt").read_text(encoding="utf-8")
            self.assertIn("Sabah raporu çıkmadı: kart klasörü bulunamadı", metin)
            self.assertFalse((self.kok / "cikti2" / "sindirim.json").exists())
            (self.kok / "bos.md").write_text("iş yok\n", encoding="utf-8")
            self.assertEqual(calistir.main(["--kartlar", str(self.kok / "kartlar"), "--kapsam", str(self.kok / "bos.md"),
                                            "--cikti", str(self.kok / "cikti3")]), 2)
            os.environ["SAHTE_KIP"] = "hata"
            self.assertEqual(self._ana("--bastan", "--cikti", str(self.kok / "cikti4")), 3)   # model arızası

    def test_kapsam_degisince_kartlar_yeniden_sorulmaz(self):
        self.iyi_kartlar(3)
        self.kos()
        self.assertEqual(self.cagri(), 1)
        (self.kok / "kapsam.md").write_text(KAPSAM.replace("ilk video çekimleri", "ilk video kurgusu"), encoding="utf-8")
        s, _ = self.kos()
        self.assertEqual(self.cagri(), 1)          # kart bir kez sindirilir
        self.assertEqual(s["sindirilen"], 3)

    def test_isi_listeden_kalkan_kart_yeniden_sorulur(self):
        self.iyi_kartlar(2)
        self.kos()
        (self.kok / "kapsam.md").write_text(KAPSAM.replace("Mobil oyun (pasif gelir)", "Başka iş").replace("projects/mobil-oyun/README.md", "projects/baska/README.md"), encoding="utf-8")
        s, _ = self.kos()
        self.assertEqual(self.cagri(), 2)
        self.assertTrue(all(x["is"] == "baska" for x in s["sonuclar"]))

    def test_model_arizasi_eski_iyi_sonucu_silmez(self):
        self.iyi_kartlar(3)
        ilk, _ = self.kos()
        yol = self.kok / "kartlar" / "2026-11-28-0500-kart-0.md"
        yol.write_text(yol.read_text(encoding="utf-8").replace("bir araç sahneyi", "başka bir araç sahneyi"), encoding="utf-8")
        os.environ["SAHTE_KIP"] = "hata"
        s, metin = self.kos()
        self.assertEqual((s["sindirilen"], s["islenemeyen"]), (3, 0))   # eski sonuç korundu
        self.assertEqual((s["model_arizasi"], s["eski_sonucu_korunan"]), (1, 1))
        self.assertTrue(s["sonuclar"][0]["bayat"])
        self.assertEqual(s["sonuclar"][0]["satir"], ilk["sonuclar"][0]["satir"])
        self.assertEqual(calistir.cikis_kodu(s), 3)                  # yine de arıza diye haber verir
        os.environ.pop("SAHTE_KIP")
        s, _ = self.kos()                                            # model düzelince yalnız o kart yeniden sorulur
        self.assertNotIn("bayat", s["sonuclar"][0])
        self.assertEqual(s["model_arizasi"], 0)

    def test_son_n_ile_kosu_durumu_kucultmez(self):
        self.iyi_kartlar(6)
        self.kos()
        s, _ = self.kos(son=2)
        self.assertEqual((s["kart_sayisi"], len(s["saklanan"])), (2, 4))
        s, _ = self.kos()
        self.assertEqual(self.cagri(), 1)          # 6 kartın hiçbiri yeniden sorulmadı
        self.assertEqual((s["kart_sayisi"], s["sindirilen"], len(s["saklanan"])), (6, 6, 0))

    def test_bozuk_durum_dosyasi_silinmez_kenara_alinir(self):
        self.iyi_kartlar(1)
        (self.kok / "cikti").mkdir()
        (self.kok / "cikti" / "sindirim.json").write_text("{yarım", encoding="utf-8")
        s, _ = self.kos()
        self.assertEqual(s["sindirilen"], 1)
        self.assertTrue((self.kok / "cikti" / "sindirim.bozuk.json").exists())

    def test_kanit_isaretini_kod_verir_model_degil(self):
        self.iyi_kartlar(1)
        self.kart_yaz("2026-11-28-0600-dogrulanmis.md", IYI_KART.replace("{gun}", "28").replace(
            "## Proje", "## Asistan kaynağa indi (2026-11-28)\n\nDepoyu açtım, README'yi okudum: araç gerçekten var ve ücretsiz.\n\n## Proje"))
        os.environ["SAHTE_KIP"] = "kanit-iddiasi"      # model her karta 'kanitli' dese de
        s, metin = self.kos()
        self.assertEqual([x["kanit"] for x in s["sonuclar"]], ["yalniz-soz", "kanitli"])
        self.assertEqual(metin.count("(kanıtlı)"), 1)
        self.assertIn("Kanıtlı: kartta kaynağına inilip doğrulandığı yazıyor.", metin)

    def test_kullanicinin_engelleri_modele_gider_proje_atamasi_gitmez(self):
        self.kart_yaz("2026-11-28-0500-engelli.md", IYI_KART.replace("{gun}", "28").replace(
            "## Proje", "## Sen nerede kullanırsın\nÖnce engeller:\n- Google Ultra aboneliğin yok; şu an senin için pahalı.\n\n## Proje"))
        k = kart.klasor_oku(self.kok / "kartlar")[0]
        self.assertIn("aboneliğin yok", k["metin"])
        self.assertNotIn("mobil-oyun", k["metin"].lower())
        self.assertIn("ENGEL", sindir.istem([(1, k)], sindir.hedefler(kapsam.oku(self.kok / "kapsam.md"), sindir.ayar_oku())))

    def test_gecersiz_tarihli_kart_raporu_dusurmez(self):
        self.iyi_kartlar(2)
        self.kart_yaz("gecersiz-tarih.md", IYI_KART.replace("2026-11-{gun}T", "2026-11-31T").replace("{gun}", "28"))
        self.kart_yaz("2026-11-31-0500-dosya-adi-da-gecersiz.md", IYI_KART.replace("2026-11-{gun}T", "2026-13-45T").replace("{gun}", "28"))
        s, metin = self.kos()
        self.assertEqual(s["sindirilen"], 4)
        self.assertEqual(sorted(x["tarih"] for x in s["sonuclar"]), ["", "", "2026-11-28", "2026-11-28"])
        self.assertIn("28 Kasım: 2 şey yakaladın", metin)
        self.assertIn("Tarihi okunamayan 2 kart bu rapora girmedi.", metin)
        with self.assertRaises(calistir.GirdiHatasi):
            self.kos(bitis="2026-11-31")

    def test_hic_kart_yoksa(self):
        s, metin = self.kos()
        self.assertEqual(s["kart_sayisi"], 0)
        self.assertEqual(self.cagri(), 0)
        self.assertIn("kart yok", metin)


class Rapor(Ortam):
    ILK = "Yakala v2 denemesi bitti."
    SON = "Bu bir deneme; hiçbir nota yazılmadı, hiçbir şey kurulmadı."

    def test_3500_karakter_siniri_60_kartta_da_tutar(self):
        os.environ["SAHTE_EK"] = "Bu satır bilerek çok uzun tutuldu ki sınır zorlansın; " * 3
        self.iyi_kartlar(60)
        s, metin = self.kos()
        self.assertEqual(s["sindirilen"], 60)
        self.assertLessEqual(len(metin), 3500)
        self.assertTrue(metin.startswith(self.ILK))
        self.assertTrue(metin.endswith(self.SON))
        self.assertIn("gerisi yalnız adıyla", metin)   # sığmayanlar adıyla söylenir, sessizce düşmez
        self.assertNotIn("…", metin)               # hiçbir adım cümlenin ortasında kesilmez

    def test_kart_cogalinca_en_yeniler_tam_gerisi_adiyla_kesik_cumle_yok(self):
        os.environ["SAHTE_EK"] = "Bitince elinde iki klip ve bir karar notu olsun, sonra sıradaki adıma geç."
        self.iyi_kartlar(20, gun="27")
        self.iyi_kartlar(20, gun="28")
        self.iyi_kartlar(13, gun="29")
        s, _ = self.kos()
        for x in s["sonuclar"]:
            x["kisa_ad"] = "Ad " + x["kart"][8:15].replace("-", " ")     # ör. 'Ad 29 0512': gün ve sıra adından okunur
        metin = rapor.yaz(s, sinir=3500, ilk_satir=self.ILK, son_satir=self.SON)
        self.assertLessEqual(len(metin), 3500)
        tam = [x for x in metin.splitlines() if x.startswith("• Ad ") and ": Aracı kur" in x]
        self.assertGreaterEqual(len(tam), 5)
        self.assertLess(len(tam), 53)
        self.assertTrue(all(x.endswith("sıradaki adıma geç. (denenmedi)") for x in tam))   # hiçbiri yarıda kesilmedi
        self.assertNotIn("…", metin)
        beklenen = sorted((x["kisa_ad"] for x in s["sonuclar"]), reverse=True)[:len(tam)]
        self.assertEqual([x[2:].split(":")[0] for x in tam], beklenen)   # tam yazılanlar en yeni kartlar, yeniden eskiye
        self.assertIn(f"en yeni {len(tam)} tanesinin adımı aşağıda", metin)
        self.assertIn("• Ayrıca, yalnız adıyla: Ad ", metin)
        self.assertEqual(metin.count("Ad 2"), 53)   # 53 kartın hepsi ya adımıyla ya adıyla görünüyor

    def test_cok_dar_sinirda_bile_sabit_satirlar_korunur(self):
        self.iyi_kartlar(40)
        s, _ = self.kos()
        for sinir in (300, 600, 1200):
            metin = rapor.yaz(s, sinir=sinir, ilk_satir=self.ILK, son_satir=self.SON)
            self.assertLessEqual(len(metin), sinir)
            self.assertTrue(metin.startswith(self.ILK) and metin.endswith(self.SON))

    def test_duz_metin_yol_baglanti_ve_kimlik_yok(self):
        os.environ["SAHTE_EK"] = "Ayrıntı projects/mobil-oyun/README.md içinde, **kalın** `kod` https://ornek.invalid/a kimlik 1900000000000000003 | tablo"
        self.iyi_kartlar(2)
        _, metin = self.kos()
        for yasak in ("README.md", "projects/", "http", "1900000000000000003", "**", "`", "|", "#", "2026-11-28-05"):
            self.assertNotIn(yasak, metin)

    def test_yalniz_son_3_gun_ve_ise_gore_gruplu(self):
        self.iyi_kartlar(2, gun="20")
        self.iyi_kartlar(1, gun="27")
        self.iyi_kartlar(2, gun="29")
        _, metin = self.kos()
        self.assertIn("27-29 Kasım: 3 şey yakaladın, 3 tanesi bir işine giriyor", metin)
        self.assertIn("MOBİL OYUN (3)", metin)
        self.assertNotIn("Hiçbirini yapma", metin)

    def test_sade_gundelik_kesirleri_bozmaz(self):
        self.assertEqual(rapor.sade("sonucu A/B defterine yaz, 7/24 çalışsın"), "sonucu A/B defterine yaz, 7/24 çalışsın")

    def test_sade_urun_adini_dosya_sanmaz(self):
        self.assertEqual(rapor.sade("three.js ile 3D sahne, Node.js 22 ve v0.8.0 sürümü"), "three.js ile 3D sahne, Node.js 22 ve v0.8.0 sürümü")
        self.assertEqual(rapor.sade("notu AGENTS.md dosyasına yaz"), "notu dosyasına yaz")


class Olcum(Ortam):
    def test_eski_atama_ile_karsilastirma_ve_bos_fiil(self):
        liste = self.kok / "yakalananlar"
        liste.mkdir()
        (liste / "mobil-oyun.md").write_text(
            "---\nproject: mobil-oyun\n---\n\n### 2026-11-28 · x\n- Eski satır · Tetik: bir gün\n"
            "- [Kaynak](https://x.invalid) · [[Inbox/Yakala/2026-11-28-0500-kart-0|Kart]]\n\n"
            "### 2026-11-01 · eski\n- Çok eski · Tetik: yok\n- [Kaynak](https://x.invalid) · [[Inbox/Yakala/2026-11-01-eski|Kart]]\n", encoding="utf-8")
        (liste / "video-projesi.md").write_text(
            "---\nproject: video-projesi\n---\n\n### 2026-11-28 · y\n- Başka satır · Tetik: bir gün\n"
            "- [Kaynak](https://x.invalid) · [[Inbox/Yakala/2026-11-28-0501-kart-1|Kart]]\n", encoding="utf-8")
        self.iyi_kartlar(2)
        s, _ = self.kos(yakalananlar=liste)
        o = olcum.olc(s, olcum.eski_atamalar(liste), ["incele", "bak"])
        self.assertEqual((len(o["ayni"]), len(o["farkli"]), o["liste_disi"]), (1, 1, 1))
        self.assertTrue((self.kok / "cikti" / "olcum.md").exists())

    def test_bos_fiil_basta_ve_sonda(self):
        f = ["incele", "değerlendir", "göz at", "bak"]
        self.assertEqual(olcum.bos_fiil("İncele ve karar ver", f), (True, False))
        self.assertEqual(olcum.bos_fiil("Repoyu aç, README'yi inceleyin.", f), (False, True))
        self.assertEqual(olcum.bos_fiil("Videoya bir göz at", f), (False, True))
        self.assertEqual(olcum.bos_fiil("Aracı kur, tek sahne çiz, sonucu yaz", f), (False, False))
        self.assertEqual(olcum.bos_fiil("Bakım notunu yaz", f), (False, False))


if __name__ == "__main__":
    unittest.main()
