"""Yakala v2, ikinci dilim (bilgi kartı, dizin, 'bizde var mı' araması). Ağ ve gerçek model gerektirmez."""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

KOK = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(KOK))
from v2 import bilgi, bul, dizin, isle, sindir  # noqa: E402
from testler.test_v2 import IYI_KART, KAPSAM, SAHTE  # noqa: E402

KATEGORILER = bilgi.kategorileri_oku(bilgi.KATEGORI_YOLU)  # depodaki örnek liste (yerel ayardan bağımsız)
KAT = {k["anahtar"] for k in KATEGORILER}
METINLER = {"ne": "Güçlü bir makineyi saatlik kiralarsın, iş bitince kapatırsın.", "fiyat": "Saatlik 0,34-0,69 dolar arası.",
            "cozum_olur": "render laptopta saatler sürüyorsa; model laptopta açılmıyorsa", "cozum_olmaz": "", "dikkat": "Kapatmayı unutursan ücret yazar."}


def ornek(kimlik="2026-11-24-1750-kiralik", **degisen):
    ust = {"id": kimlik, "ad": "Kiralık ekran kartı", "tur": "arac", "ne": "Güçlü ekran kartlı makineyi saatlik kiralama hizmeti.",
           "durumlar": ["guc-yetmeyince"], "isler": ["mobil-oyun"], "tetik": ["render çok uzun sürüyor", "bellek yetmiyor", "ekran kartı yine gitti"],
           "bedel": "ucretli", "bedel_notu": "0,34-0,69 dolar/saat", "dogrulama": "dogrulandi",
           "dogrulama_notu": "Sağlayıcının fiyat sayfasına baktım: saatlik fiyat tablosu duruyor.",
           "bakilan": ["https://ornek.invalid/fiyat"], "kaynak_tarihi": "2026-11-24", "son_bakildi": "2026-11-30",
           "tazelik": "cabuk-eskir", "bagli": [], "gecerli": "evet", "kategori_onerisi": ""}
    ust.update(degisen)
    return ust


class Ortam(unittest.TestCase):
    def setUp(self):
        self.gecici = tempfile.TemporaryDirectory(prefix=".gecici-", dir=KOK / "testler", ignore_cleanup_errors=True)
        self.kok = Path(self.gecici.name)
        self.bilgi = self.kok / "bilgi"
        (self.bilgi / "kartlar").mkdir(parents=True)
        (self.kok / "kaynak").mkdir()
        (self.kok / "kapsam.md").write_text(KAPSAM, encoding="utf-8")
        self.sayac = self.kok / "sayac.txt"
        self._eski = {k: os.environ.get(k) for k in ("YAKALA_V2_BILGI_MODEL", "SAHTE_KIP", "SAHTE_SAYAC")}
        os.environ["YAKALA_V2_BILGI_MODEL"] = SAHTE
        os.environ["SAHTE_SAYAC"] = str(self.sayac)
        os.environ.pop("SAHTE_KIP", None)
        yama = mock.patch.object(bilgi, "kategori_dosyasi", return_value=bilgi.KATEGORI_YOLU)  # yerel ayardan bağımsız
        yama.start()
        self.addCleanup(yama.stop)

    def tearDown(self):
        for k, v in self._eski.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self.gecici.cleanup()

    def kart(self, **degisen):
        ust = ornek(**degisen)
        return bilgi.yaz(self.bilgi / "kartlar", ust, bilgi.govde_kur(ust, METINLER, KATEGORILER, {}))

    def uret(self):
        return dizin.uret(self.bilgi / "kartlar", self.bilgi, self.kok / "kapsam.md")

    def kaynak(self, adet=1):
        for i in range(adet):
            (self.kok / "kaynak" / f"2026-11-28-05{i:02d}-kart-{i}.md").write_text(IYI_KART.replace("{gun}", "28"), encoding="utf-8")

    def isle(self, **ek):
        return isle.calistir(self.kok / "kaynak", self.kok / "kapsam.md", self.bilgi, bugun="2026-11-30", gunluk=lambda *_: None, **ek)

    def cagri(self):
        return len(self.sayac.read_text()) if self.sayac.exists() else 0


class KartBicimi(Ortam):
    def test_yaz_oku_ayni_kart(self):
        yol = self.kart()
        ust, govde, hata = bilgi.oku(yol)
        self.assertEqual(hata, "")
        self.assertEqual(ust, ornek())
        self.assertEqual(bilgi.denetle(ust, govde, KAT, {"mobil-oyun", "pano"}), [])
        self.assertTrue(govde.startswith("Kiralık ekran kartı · kategori: bilgisayarın gücü yetmeyince"))

    def test_alani_eksik_kart_kusurludur(self):
        for alan in ("durumlar", "tetik", "dogrulama_notu", "son_bakildi", "gecerli"):
            ust = ornek()
            del ust[alan]
            self.assertTrue(any(alan in k for k in bilgi.denetle(ust, "- Ne: x", KAT)), alan)

    def test_durumsuz_kart_olmaz(self):
        self.assertTrue(any("en az 1" in k for k in bilgi.denetle(ornek(durumlar=[]), "x", KAT)))

    def test_listede_olmayan_kategori_reddedilir(self):
        kusur = bilgi.denetle(ornek(durumlar=["guc-yetmeyince", "uydurma-kategori"]), "x", KAT)
        self.assertTrue(any("uydurma-kategori" in k and "kategori listesinde yok" in k for k in kusur))

    def test_listede_olmayan_is_reddedilir(self):
        self.assertTrue(any("iş listesinde yok" in k for k in bilgi.denetle(ornek(isler=["olmayan-is"]), "x", KAT, {"mobil-oyun"})))

    def test_hukum_sozu_yakalanir_ama_benzer_sozcuk_takilmaz(self):
        self.assertEqual(bilgi.yasak_sozler("Bilgi hâlâ geçerli; kurmadan önce fiyatı geçen aya göre değişmiş, geçiş kolay."), [])
        self.assertEqual(bilgi.yasak_sozler("Pahalı, şimdilik GEÇ. Gerek yok."), ["geç", "gerek yok"])
        ust = ornek()
        govde = bilgi.govde_kur(ust, dict(METINLER, dikkat="Pahalı; kurma."), KATEGORILER, {})
        self.assertTrue(any("hüküm sözü" in k for k in bilgi.denetle(ust, govde, KAT)))

    def test_govdede_baglanti_ve_dosya_adi_olmaz(self):
        ust = ornek()
        govde = bilgi.govde_kur(ust, dict(METINLER, dikkat="Ayrıntı https://ornek.invalid ve kes.py içinde."), KATEGORILER, {})
        self.assertTrue(any("teknik iz" in k for k in bilgi.denetle(ust, govde, KAT)))

    def test_dogrulandi_diyen_kart_adres_gostermeli(self):
        self.assertTrue(any("bakılan adres yok" in k for k in bilgi.denetle(ornek(bakilan=[]), "x", KAT)))
        ust = ornek(bakilan=[], dogrulama="kaynagin-sozu")
        self.assertEqual(bilgi.denetle(ust, bilgi.govde_kur(ust, METINLER, KATEGORILER, {}), KAT), [])

    def test_gecersiz_kart_neden_ve_tarih_ister(self):
        self.assertTrue(any("neden ve tarih" in k for k in bilgi.denetle(ornek(gecerli="hayir"), "x", KAT)))


class Dizin(Ortam):
    def test_iki_uretim_bayt_bayt_ayni_ve_elle_eklenen_satir_kaybolur(self):
        self.kart()
        self.kart(kimlik="2026-11-28-0525-ses", ad="Ses efekti skill'i", durumlar=["oyuna-malzeme", "ucuza-uretim"], isler=["mobil-oyun", "pano"])
        self.uret()
        dosyalar = [self.bilgi / "dizin.md", self.bilgi / "isler" / "mobil-oyun.md", self.bilgi / "isler" / "pano.md"]
        ilk = [d.read_bytes() for d in dosyalar]
        self.assertTrue(all(b.decode("utf-8").startswith("Bu dosya üretilir; değiştirmek için kartı düzelt") for b in ilk))
        with dosyalar[0].open("a", encoding="utf-8") as f:
            f.write("- Araya sıkıştırılan kayıt · bu kalmamalı\n")
        self.uret()
        self.assertEqual([d.read_bytes() for d in dosyalar], ilk)
        self.assertNotIn("Araya sıkıştırılan", dosyalar[0].read_text(encoding="utf-8"))

    def test_gecersiz_kart_dizine_ve_is_gorunumune_girmez_dosyasi_durur(self):
        self.kart()
        yol = self.kart(kimlik="2026-11-20-0100-eski", ad="Kapanan servis", gecerli="hayir", gecersiz_neden="servis kapandı", gecersiz_tarih="2026-11-30")
        s = self.uret()
        self.assertEqual((s["giren"], s["gecersiz"]), (1, 1))
        metin = (self.bilgi / "dizin.md").read_text(encoding="utf-8") + (self.bilgi / "isler" / "mobil-oyun.md").read_text(encoding="utf-8")
        self.assertNotIn("Kapanan servis", metin)
        self.assertIn("Kiralık ekran kartı", metin)
        self.assertTrue(yol.exists())
        cevap = bul.cevap_kur("kapanan servis", self.bilgi, "2026-11-30")
        self.assertTrue(cevap.startswith(bul.BULAMADIM))
        self.assertNotIn("Kapanan servis", cevap)

    def test_kusurlu_kart_dizine_girmez_sonda_listelenir(self):
        self.kart()
        ust = ornek(kimlik="2026-11-21-0100-eksik")
        del ust["tetik"]
        (self.bilgi / "kartlar" / "2026-11-21-0100-eksik.md").write_text(bilgi.metne_cevir(ust, "- Ne: x"), encoding="utf-8")
        (self.bilgi / "kartlar" / "bozuk.md").write_text("üst bilgi yok", encoding="utf-8")
        s = self.uret()
        self.assertEqual(s["giren"], 1)
        self.assertEqual(len(s["kusurlu"]), 2)
        metin = (self.bilgi / "dizin.md").read_text(encoding="utf-8")
        self.assertIn("Dizine giremeyen kartlar", metin)
        self.assertIn("'tetik' alanı eksik", metin)
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(dizin.main(["--bilgi", str(self.bilgi), "--kapsam", str(self.kok / "kapsam.md")]), 1)

    def test_satir_220_karakteri_gecmez_ve_tek_satirdir(self):
        uzun = "2026-11-24-1750-" + "cok-uzun-bir-dosya-adi-" * 4 + "son"
        self.kart(kimlik=uzun, ne="Bu açıklama dizin satırına sığmayacak kadar uzun bir cümledir; kelime sınırında kısaltılmalı, ortadan değil.",
                  ad="Kiralık ekran kartı uzunca bir ad",
                  isler=["mobil-oyun", "pano"])
        self.uret()
        for dosya in (self.bilgi / "dizin.md", self.bilgi / "isler" / "mobil-oyun.md"):
            satirlar = [x for x in dosya.read_text(encoding="utf-8").splitlines() if x.startswith("- Kiralık")]
            self.assertEqual(len(satirlar), 1)
            self.assertLessEqual(len(satirlar[0]), 220)
            self.assertIn("/" + bilgi.dosya_adi(uzun) + ".md", satirlar[0])
            self.assertLessEqual(len(bilgi.dosya_adi(uzun)), 40)
            self.assertIn("doğrulandı 30.11.2026", satirlar[0])

    def test_bastaki_kategori_listesi_sayi_ve_ornek_soz_verir(self):
        self.kart()
        self.uret()
        metin = (self.bilgi / "dizin.md").read_text(encoding="utf-8")
        self.assertIn("- [guc-yetmeyince] bilgisayarın gücü yetmeyince (1 kart):", metin)
        self.assertIn("- [okul-gunluk] ders çalışırken ve günlük hayatta (0 kart):", metin)
        self.assertIn('"render çok uzun sürüyor"', metin)

    def test_karti_kalmayan_isin_gorunumu_kalkar_elle_yazilan_dosya_kalmaz_silinmez(self):
        self.kart(isler=["pano"])
        self.uret()
        self.assertTrue((self.bilgi / "isler" / "pano.md").exists())
        (self.bilgi / "isler" / "notlarim.md").write_text("Kullanıcının kendi notu", encoding="utf-8")
        self.kart(isler=[])
        self.uret()
        self.assertFalse((self.bilgi / "isler" / "pano.md").exists())
        self.assertTrue((self.bilgi / "isler" / "notlarim.md").exists())   # üretilmemiş dosyaya dokunulmaz


class Arama(Ortam):
    def setUp(self):
        super().setUp()
        self.kart()
        self.kart(kimlik="2026-11-28-0525-ses", ad="Ses efekti skill'i", ne="Videoya ve oyuna hazır ses efekti ekleyen eklenti.",
                  durumlar=["oyuna-malzeme"], isler=["mobil-oyun"], tetik=["oyunda ses yok", "ayak sesi lazım", "videoya ses efekti koy"],
                  tazelik="yavas-eskir", dogrulama="kaynagin-sozu", bakilan=[])

    def test_bulunamayan_soru_hukum_vermez_kategori_listesini_basar(self):
        # Denetim 3: kelime araması "bizde yok" hükmü vermez; "sözle bulamadım" der, kategorileri basar, hükmü kategoriye bakana bırakır.
        cevap = bul.cevap_kur("kedi maması", self.bilgi, "2026-11-30")
        satirlar = cevap.splitlines()
        self.assertTrue(satirlar[0].startswith("Sözle bulamadım."))
        self.assertFalse(satirlar[0].startswith("Bizde yok"))
        self.assertIn("- [guc-yetmeyince] ", cevap)
        self.assertIn("(1 kart)", cevap)
        self.assertIn("python3 -m v2.bul --kategori <anahtar>", cevap)
        self.assertEqual(satirlar[-1], "Hiçbiri uymuyorsa: Bizde yok. Saha araştırması yap; bulduğunu bilgi kartı olarak ekle.")
        cikti = io.StringIO()
        with contextlib.redirect_stdout(cikti):
            kod = bul.main(["kedi", "maması", "--bilgi", str(self.bilgi)])
        self.assertEqual((kod, cikti.getvalue()), (0, cevap))

    def test_hic_kart_yoksa_tam_cumleyi_basar(self):
        for d in (self.bilgi / "kartlar").glob("*.md"):
            d.unlink()
        self.assertEqual(bul.cevap_kur("kedi maması", self.bilgi, "2026-11-30"), "Bizde yok. Saha araştırması yap; bulduğunu bilgi kartı olarak ekle.\n")

    def test_zayif_eslesme_eslesmeyen_sozu_ve_kategorileri_gosterir(self):
        cevap = bul.cevap_kur("bellek kartı nereden alınır", self.bilgi, "2026-11-30")
        self.assertTrue(cevap.startswith("Bizde var"), cevap)   # iki söz tutuyor, ikisi tutmuyor: zayıf eşleşme
        self.assertIn("eşleşmeyen: ", cevap)
        self.assertIn(bul.ZAYIF, cevap)
        self.assertTrue(cevap.rstrip().endswith(bul.YOK))
        guclu = bul.cevap_kur("render çok uzun sürüyor", self.bilgi, "2026-11-30")
        self.assertNotIn(bul.ZAYIF, guclu)

    def test_kategori_kartlari_listelenir(self):
        metin, kod = bul.kategori_kartlari("oyuna-malzeme", self.bilgi)
        self.assertEqual(kod, 0)
        self.assertIn("- Ses efekti skill'i · ", metin)
        self.assertNotIn("Kiralık ekran kartı", metin)
        self.assertEqual(bul.kategori_kartlari("boyle-kategori-yok", self.bilgi)[1], 2)
        self.assertIn("bu kategoride kart yok", bul.kategori_kartlari("gelir-fikri", self.bilgi)[0])

    def test_ikinci_bulgu_aramada_bulunur(self):
        # Denetim 4: kaynağın asıl konusu dışındaki bulgu ('ayrica') kartta durur ve sözle aranınca kartı getirir.
        self.assertTrue(bul.cevap_kur("ekran kaydına adım etiketi koymak", self.bilgi, "2026-11-30").count("adım etiketli") == 0)
        self.kart(kimlik="2026-11-27-0100-sunum", ad="Sunum hazırlama aracı", ne="Metinden sunum çıkaran araç.", durumlar=["okul-gunluk"], isler=[],
                  tetik=["sunum hazırlamam lazım", "slayt yetişmiyor", "ödev sunumu var"], ayrica=["adım etiketli ekran kaydı biçimi"])
        cevap = bul.cevap_kur("ekran kaydına adım etiketi koymak", self.bilgi, "2026-11-30")
        self.assertIn("Sunum hazırlama aracı", cevap.splitlines()[1])
        self.assertIn("bu kaynakta ayrıca: adım etiketli ekran kaydı biçimi", cevap)
        _, govde, _ = bilgi.oku(self.bilgi / "kartlar" / "2026-11-27-0100-sunum.md")
        self.assertIn("- Bu kaynakta ayrıca: adım etiketli ekran kaydı biçimi.", govde)

    def test_ek_ve_buyuk_harf_farkina_dayanikli(self):
        for soru in ("EKRAN KARTIM yetmiyor", "renderlar çok uzun sürdü", "Belleğim YETMEDİ", "İŞİM render"):
            cevap = bul.cevap_kur(soru, self.bilgi, "2026-11-30")
            self.assertTrue(cevap.splitlines()[1].startswith("1. Kiralık ekran kartı"), soru + "\n" + cevap)

    def test_en_iyi_eslesme_ustte_ve_dizin_satiri_basilir(self):
        cevap = bul.cevap_kur("slime için ses lazım", self.bilgi, "2026-11-30")
        self.assertTrue(cevap.splitlines()[1].startswith("1. Ses efekti skill'i · "))
        self.assertIn("kartlar/2026-11-28-0525-ses.md", cevap)
        self.assertIn("uyarı: doğrulanmadı: yalnız kaynağın sözü", cevap)

    def test_tazelik_uyarisi_gun_sayisiyla(self):
        cevap = bul.cevap_kur("render çok uzun sürüyor", self.bilgi, "2027-01-03")
        self.assertIn("uyarı: fiyat ve sürüm bilgisi 34 günlük, kullanmadan önce yeniden bak", cevap)
        self.assertIn("bugün bakıldı", bul.cevap_kur("render çok uzun sürüyor", self.bilgi, "2026-11-30"))

    def test_yalniz_dolgu_soz_ya_da_bos_soru(self):
        self.assertEqual(bul.cevap_kur("bir şey lazım", self.bilgi, "2026-11-30"), bul.YOK + "\n")
        self.assertEqual(bul.cevap_kur("", self.bilgi, "2026-11-30"), bul.YOK + "\n")

    def test_en_cok_bes_kart(self):
        for i in range(8):
            self.kart(kimlik=f"2026-11-25-010{i}-kopya")
        self.assertEqual(sum(1 for x in bul.cevap_kur("render uzun sürüyor", self.bilgi, "2026-11-30").splitlines() if x[:1].isdigit()), 5)


class Kosu(Ortam):
    def test_arac_akisi_yoksa_modelin_actim_beyani_kabul_edilmez(self):
        self.kaynak(1)
        self.isle()  # sahte model akışsız düz cevap verir; "doğrulandı" der ve bir adres yazar
        ust, _, _ = bilgi.oku(self.bilgi / "kartlar" / "2026-11-28-0500-kart-0.md")
        self.assertEqual((ust["dogrulama"], ust["bakilan"]), ("kaynagin-sozu", []))
        self.assertEqual(ust["aramada_gorulen"], ["https://ornek.invalid/fiyat"])
        self.assertIn("araç akışı yok", ust["dogrulama_notu"])

    def test_kart_yazilir_kayit_bulgunun_nereye_gittigini_soyler(self):
        os.environ["SAHTE_KIP"] = "bilgi-akis-sayfa"
        self.kaynak(2)
        kosu = self.isle()
        self.assertEqual(len(list((self.bilgi / "kartlar").glob("*.md"))), 2)
        self.assertEqual(self.cagri(), 2)
        ust, govde, hata = bilgi.oku(self.bilgi / "kartlar" / "2026-11-28-0500-kart-0.md")
        self.assertEqual((hata, ust["kaynak_tarihi"], ust["son_bakildi"], ust["gecerli"]), ("", "2026-11-28", "2026-11-30", "evet"))
        self.assertIn("- Fiyat (30.11'de bakıldı):", govde)
        kayit = (self.bilgi / "kayit.md").read_text(encoding="utf-8")
        self.assertIn("2 bilgi kartı yazıldı", kayit)
        self.assertIn("Mobil oyun için işe yarayabilecek 2 bulgu eklendi: Kiralık ekran kartı; Kiralık ekran kartı.", kayit)
        self.assertIn("2 doğrulandı, 0 kısmen doğrulandı, 0 kaynağın sözü kaldı, 0 çürütüldü.", kayit)
        telegram = (self.bilgi / "telegram.txt").read_text(encoding="utf-8")
        self.assertLessEqual(len(telegram), 3500)
        self.assertIn("Mobil oyun için işe yarayabilecek 2 bulgu eklendi", telegram)
        for metin in (kayit, telegram):
            self.assertNotRegex(metin, r"https?://|\.md|2026-11-28-05")
        self.assertTrue((self.bilgi / "dizin.md").exists() and (self.bilgi / "isler" / "mobil-oyun.md").exists())
        self.assertEqual(kosu["toplam_cagri"], 2)

    def test_karti_olan_yeniden_sorulmaz(self):
        self.kaynak(1)
        self.isle()
        self.isle()
        self.assertEqual(self.cagri(), 1)
        self.assertIn("kartı zaten vardı", (self.bilgi / "kayit.md").read_text(encoding="utf-8"))

    def test_listede_olmayan_kategori_oneriye_tasinir_duzeltme_cagrisi_yapilir(self):
        self.kaynak(1)
        os.environ["SAHTE_KIP"] = "bilgi-yanlis-kategori"
        kosu = self.isle()
        self.assertEqual(self.cagri(), 2)   # ilk cevap + aramasız düzeltme
        ust, _, _ = bilgi.oku(self.bilgi / "kartlar" / "2026-11-28-0500-kart-0.md")
        self.assertTrue(set(ust["durumlar"]) <= KAT)
        self.assertEqual(kosu["islenemeyen"], [])

    def test_gecerli_kategorinin_yanindaki_uydurma_kategori_oneri_olur_liste_buyumez(self):
        self.kaynak(1)
        os.environ["SAHTE_KIP"] = "bilgi-karma-kategori"
        once = bilgi.KATEGORI_YOLU.read_bytes()
        kosu = self.isle()
        ust, _, _ = bilgi.oku(self.bilgi / "kartlar" / "2026-11-28-0500-kart-0.md")
        self.assertEqual(len(ust["durumlar"]), 1)
        self.assertEqual(ust["kategori_onerisi"], "uydurma-kategori")
        self.assertEqual(kosu["kategori_onerileri"], [{"ad": "Kiralık ekran kartı", "oneri": "uydurma-kategori"}])
        self.assertIn("- Kiralık ekran kartı: uydurma-kategori", (self.bilgi / "kayit.md").read_text(encoding="utf-8"))
        self.assertEqual(bilgi.KATEGORI_YOLU.read_bytes(), once)

    def test_hep_yanlis_kategori_veren_model_kart_yazamaz(self):
        self.kaynak(1)
        os.environ["SAHTE_KIP"] = "bilgi-hep-yanlis-kategori"
        kosu = self.isle()
        self.assertEqual(self.cagri(), 2)
        self.assertEqual(list((self.bilgi / "kartlar").glob("*.md")), [])
        self.assertIn("en az 1", kosu["islenemeyen"][0]["neden"])
        self.assertIn("İşlenemedi:", (self.bilgi / "kayit.md").read_text(encoding="utf-8"))

    def test_hukum_sozu_yazan_cevap_duzelttirilir(self):
        self.kaynak(1)
        os.environ["SAHTE_KIP"] = "bilgi-hukum"
        self.isle()
        self.assertEqual(self.cagri(), 2)
        _, govde, _ = bilgi.oku(self.bilgi / "kartlar" / "2026-11-28-0500-kart-0.md")
        self.assertEqual(bilgi.yasak_sozler(govde), [])

    def test_adres_gostermeyen_dogrulama_kaynagin_sozune_iner(self):
        self.kaynak(1)
        os.environ["SAHTE_KIP"] = "bilgi-adressiz"
        self.isle()
        ust, govde, _ = bilgi.oku(self.bilgi / "kartlar" / "2026-11-28-0500-kart-0.md")
        self.assertEqual(ust["dogrulama"], "kaynagin-sozu")
        self.assertIn("Fiyat (kaynağın sözü, bakılamadı)", govde)

    def test_internet_araci_kullanmadan_dogrulandi_diyen_cevap_kaynagin_sozune_iner(self):
        self.kaynak(1)
        os.environ["SAHTE_KIP"] = "bilgi-zarf-aramasiz"
        kosu = self.isle()
        ust, _, _ = bilgi.oku(self.bilgi / "kartlar" / "2026-11-28-0500-kart-0.md")
        self.assertEqual(ust["dogrulama"], "kaynagin-sozu")
        self.assertEqual(kosu["kartlar"][0]["olculer"][0]["adim"], 1)

    def test_akista_acilan_sayfa_koddan_sayilir_acilmayan_aramada_gorulene_gider(self):
        # Denetim 2: 'bakilan' modelin beyanı değil, akışta gerçekten açılan sayfalardır; açılamayan (403) sayılmaz.
        self.kaynak(1)
        os.environ["SAHTE_KIP"] = "bilgi-akis-sayfa"
        kosu = self.isle()
        ust, govde, _ = bilgi.oku(self.bilgi / "kartlar" / "2026-11-28-0500-kart-0.md")
        self.assertEqual(ust["dogrulama"], "dogrulandi")
        self.assertEqual(ust["bakilan"], ["https://ornek.invalid/fiyat"])
        self.assertEqual(ust["aramada_gorulen"], ["https://ornek.invalid/yalniz-aramada"])
        self.assertIn("doğrulandı; 1 sayfa açıldı, 1 adres yalnız arama sonucunda görüldü", govde)
        olcu = kosu["kartlar"][0]["olculer"][0]
        self.assertEqual((olcu["arama"], olcu["sayfa"], olcu["acilamayan"]), (1, 1, 1))
        self.assertIn("Kiralık ekran kartı: 1 sayfa açıldı, 1 adres yalnız aramada görüldü.", (self.bilgi / "kayit.md").read_text(encoding="utf-8"))

    def test_sayfa_acmadan_dogrulandi_diyen_kart_kaynagin_sozune_iner(self):
        # Denetim 2: arama özeti kaynak değildir.
        self.kaynak(1)
        os.environ["SAHTE_KIP"] = "bilgi-akis-yalniz-arama"
        self.isle()
        ust, govde, _ = bilgi.oku(self.bilgi / "kartlar" / "2026-11-28-0500-kart-0.md")
        self.assertEqual((ust["dogrulama"], ust["bakilan"]), ("kaynagin-sozu", []))
        self.assertEqual(len(ust["aramada_gorulen"]), 2)
        self.assertIn("hiçbir sayfa açılmadı, bilgi yalnız arama özetinden", ust["dogrulama_notu"])
        self.assertIn("kaynağın sözü; sayfa açılmadı, 2 adres yalnız arama sonucunda görüldü", govde)

    def test_iscide_fazla_arac_aciksa_kart_yazilmaz(self):
        # Denetim 1: işçide internet okuma dışında araç (komut çalıştırma, dosya yazma) açıksa kart yazılmaz, koşu arıza sayar.
        self.kaynak(1)
        os.environ["SAHTE_KIP"] = "bilgi-akis-fazla-arac"
        kosu = self.isle()
        self.assertEqual(list((self.bilgi / "kartlar").glob("*.md")), [])
        self.assertEqual(self.cagri(), 1)
        self.assertEqual(kosu["islenemeyen"][0]["neden"], "işçi komutu internet okuma dışında araç açıyor")
        self.assertIn("Bash", kosu["islenemeyen"][0]["ayrinti"])

    def test_ikinci_bulgular_karta_ve_kayda_yazilir(self):
        self.kaynak(1)
        os.environ["SAHTE_KIP"] = "bilgi-ayrica"
        self.isle()
        ust, govde, _ = bilgi.oku(self.bilgi / "kartlar" / "2026-11-28-0500-kart-0.md")
        self.assertEqual(len(ust["ayrica"]), 2)
        self.assertIn("- Bu kaynakta ayrıca: soruyla açılan kısa tanıtım videosu biçimi; altyazıyı kelime kelime boyayan kurgu.", govde)
        self.assertIn("Asıl konunun yanında kaydedilen ikinci bulgular", (self.bilgi / "kayit.md").read_text(encoding="utf-8"))

    def test_model_hatasi_kart_yazmaz_ariza_kodu_doner(self):
        self.kaynak(2)
        os.environ["SAHTE_KIP"] = "hata"
        with contextlib.redirect_stdout(io.StringIO()):
            kod = isle.main(["--kartlar", str(self.kok / "kaynak"), "--kapsam", str(self.kok / "kapsam.md"), "--cikti", str(self.bilgi)])
        self.assertEqual(kod, 3)
        self.assertEqual(list((self.bilgi / "kartlar").glob("*.md")), [])
        kayit = (self.bilgi / "kayit.md").read_text(encoding="utf-8")
        self.assertIn("2 tanesi işlenemedi", kayit)
        self.assertNotIn("usage limit", kayit)

    def test_bos_kaynak_kart_modele_gitmez(self):
        (self.kok / "kaynak" / "2026-11-28-0500-bos.md").write_text("", encoding="utf-8")
        kosu = self.isle()
        self.assertEqual(self.cagri(), 0)
        self.assertEqual(kosu["islenemeyen"][0]["neden"], "kart boş")

    def test_secim_oneki_tek_karta_uymazsa_girdi_hatasi(self):
        self.kaynak(2)
        with self.assertRaises(ValueError):
            self.isle(sec=["2026-11-28-05"])
        with self.assertRaises(ValueError):
            self.isle(sec=["olmayan"])

    def test_dun_geceki_sindirim_komutu_degismedi(self):
        ayar = sindir.ayar_oku()
        self.assertIn('--tools ""', ayar["model_komutu"])
        self.assertIn("WebSearch", ayar["bilgi_model_komutu"])

    def test_isci_komutu_araci_kisitlar(self):
        # Denetim 1: '--allowedTools' izin verir ama kısıtlamaz; kısıtlayan '--tools'. İkisi de olmalı, izinli araç listesi de ayarda.
        ayar = sindir.ayar_oku()
        self.assertIn('--tools "WebSearch,WebFetch"', ayar["bilgi_model_komutu"])
        self.assertEqual(sorted(ayar["bilgi_izinli_araclar"]), ["WebFetch", "WebSearch"])


class KategoriDosyasi(unittest.TestCase):
    """Kullanıcının kendi kategori listesi git dışında durur; yeri kökteki ayarlar.json'dadır."""

    def test_ayardaki_liste_okunur_yoksa_ornek_yanlis_yol_hata_verir(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            kok = Path(d)
            (kok / "v2").mkdir()
            ornek_yol = kok / "v2" / "kategoriler.json"
            ornek_yol.write_text(json.dumps({"kategoriler": [{"anahtar": "ornek"}]}), encoding="utf-8")
            (kok / "benim.json").write_text(json.dumps({"kategoriler": [{"anahtar": "benim"}]}), encoding="utf-8")
            with mock.patch.object(bilgi, "KATEGORI_YOLU", ornek_yol):
                self.assertEqual(bilgi.kategorileri_oku()[0]["anahtar"], "ornek")  # ayar dosyası yok
                for deger, beklenen in (("", "ornek"), ("benim.json", "benim"), (str(kok / "benim.json"), "benim")):
                    (kok / "ayarlar.json").write_text(json.dumps({"kategori_dosyasi": deger}), encoding="utf-8")
                    self.assertEqual(bilgi.kategorileri_oku()[0]["anahtar"], beklenen, deger)
                (kok / "ayarlar.json").write_text(json.dumps({"kategori_dosyasi": "yok.json"}), encoding="utf-8")
                with self.assertRaises(OSError):
                    bilgi.kategorileri_oku()


if __name__ == "__main__":
    unittest.main()
