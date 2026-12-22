"""Doğrulama işçisi: iddia seçimi (gizli bilgi dışarı çıkmaz), etiketi kodun vermesi, hattın düşmemesi. Ağ ve model yok."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import analiz  # noqa: E402
from yakala import dogrula  # noqa: E402

ANALIZ = "## Ne anlatıyor\n- X\n\n## Kısa özet\nNe: Videoya göre Kareyazı aracı altyazıyı kendisi boyuyor.\n"
KAYNAK = "https://www.ornek.example/gonderi/1?utm=9"
RESMI = "https://kareyazi.example/belge"


def akis(acilan=(RESMI,), sonuc="dogrulandi", araclar=("WebFetch", "WebSearch"), hata=(), icerik="Belge metni"):
    o = [{"type": "system", "subtype": "init", "tools": list(araclar)}]
    for i, a in enumerate([*acilan, *hata]):
        o.append({"type": "assistant", "message": {"content": [{"type": "tool_use", "id": f"s{i}", "name": "WebFetch", "input": {"url": a}}]}})
        o.append({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": f"s{i}", "is_error": a in hata, "content": icerik}]}})
    o.append({"type": "result", "is_error": False, "result": "Sonuç: " + json.dumps({"sonuc": sonuc, "not": "Belge bunu yazıyor."})})
    return "\n".join(json.dumps(x) for x in o)


class Etiket(unittest.TestCase):
    def test_sayfa_acildiysa_modelin_sonucu(self):
        for sonuc, etiket in (("dogrulandi", "doğrulandı"), ("kismen", "kısmen doğrulandı"), ("curutuldu", "çürütüldü"), ("bulunamadi", "kaynağın sözü")):
            self.assertEqual(dogrula.sonucu_etiketle(akis(sonuc=sonuc), KAYNAK), (etiket, [RESMI], "Belge bunu yazıyor."))

    def test_sayfa_acilmadiysa_model_ne_derse_desin_kaynagin_sozu(self):
        for a in (akis(acilan=()), akis(acilan=(), hata=(RESMI,)), akis(acilan=("https://ornek.example/gonderi/1",))):
            self.assertEqual(dogrula.sonucu_etiketle(a, KAYNAK)[:2], ("kaynağın sözü", []))

    def test_ayni_paylasim_sitesi_kanit_sayilmaz_baska_depo_sayilir(self):
        uzun = "https://www.tiktok.com/@a/video/1?_r=1"
        self.assertEqual(dogrula.sonucu_etiketle(akis(acilan=(uzun,)), "https://vt.tiktok.com/ZS1/")[:2], ("kaynağın sözü", []))
        self.assertEqual(dogrula.sonucu_etiketle(akis(acilan=(uzun, RESMI)), "https://vt.tiktok.com/ZS1/")[1], [RESMI])
        depo = "https://github.com/kurum/belgeler"
        self.assertEqual(dogrula.sonucu_etiketle(akis(acilan=(depo,)), "https://github.com/a/b")[1], [depo])

    def test_icerik_gelmediyse_sayfa_acilmis_sayilmaz(self):
        for icerik in ("", "  ", "HTTP 302 Found", "HTTP 404", "HTTP/1.1 404 Not Found", "HTTP/2 503", "Error: 403 Forbidden",
                       "Request failed with status code 404", "404 Not Found", "REDIRECT DETECTED: The URL redirects to a different host.", [], [{"type": "text", "text": ""}], None):
            self.assertEqual(dogrula.sonucu_etiketle(akis(icerik=icerik), KAYNAK)[0], "kaynağın sözü", repr(icerik))
        self.assertEqual(dogrula.sonucu_etiketle(akis(icerik=[{"type": "text", "text": "Belge"}]), KAYNAK)[0], "doğrulandı")

    def test_fazla_arac_ya_da_akissiz_cevap_kullanilmaz(self):
        for a in (akis(araclar=("WebFetch", "WebSearch", "Bash")), '{"sonuc": "dogrulandi"}', "düz metin", ""):
            self.assertEqual(dogrula.sonucu_etiketle(a, KAYNAK)[0], "kaynağın sözü", a[:40])


class Iddia(unittest.TestCase):
    def test_analiz_yalniz_kaynagi_gorduyse_ne_satiri(self):
        self.assertEqual(dogrula.iddia_sec(ANALIZ, {"title": "T"}, False), "Videoya göre Kareyazı aracı altyazıyı kendisi boyuyor.")
        self.assertEqual(dogrula.iddia_sec("## Ne anlatıyor\n- X", {"title": "Başlık"}, False), "Başlık")

    def test_analiz_kisisel_bir_sey_gorduyse_yalniz_kaynagin_kendi_sozu(self):
        a = "## Kısa özet\nNe: Gizli müşteri Orion için teklif.\n"  # başka sözlerle yazılmış gizli bilgi de çıkmamalı
        self.assertEqual(dogrula.iddia_sec(a, {"title": "Kareyazı", "description": "Altyazı boyar"}, True), "Kareyazı. Altyazı boyar")
        self.assertEqual(dogrula.iddia_sec(a, {"title": "Uzun açı…", "description": "Uzun açıklama"}, True), "Uzun açıklama")

    def test_iddiadaki_adresin_sorgusu_da_cikmaz_yalniz_adresse_iddia_yok(self):
        for adres in ("https://ornek.example/p?q=GIZLI#frag", "HTTPS://ornek.example/p?q=GIZLI#frag"):
            self.assertEqual(dogrula.iddia_sec("", {"description": adres}, True), "", adres)
        self.assertEqual(dogrula.iddia_sec("", {"title": "Araç", "description": "bkz. https://ornek.example/p?q=GIZLI#f ayrıntı"}, True),
                         "Araç. bkz. https://ornek.example/p ayrıntı")
        self.assertEqual(dogrula.iddia_sec("## Kısa özet\nNe: Araç https://ornek.example/p?q=GIZLI adresinde.", {}, False),
                         "Araç https://ornek.example/p adresinde.")

    def test_adresten_yalniz_site_ve_yol(self):
        for url, beklenen in (("https://demo:gizli@ornek.example/yol?xyz=42#p", "https://ornek.example/yol"),
                              ("https://ornek.example/a\"b c\nuy", "https://ornek.example/abcuy"), ("https://[", "(yok)"), ("", "(yok)"), (None, "(yok)")):
            self.assertEqual(dogrula.disari_giden_adres(url), beklenen)


class YakalananIcerik(unittest.TestCase):
    """Not sistemi aracı, tarayıcıdan yakalanmış sayfayı ya da seçili e-postayı da "sayfa metni" diye verebilir."""

    def oku(self, ust):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            kutu = Path(d) / analiz.KART_KLASORU
            (kutu / ".ham").mkdir(parents=True)
            (kutu / "k1.md").write_text(ust, encoding="utf-8")
            (kutu / ".ham" / "k1.md").write_text("Gizli e-posta: teklif tutarı ve müşteri adı burada yazıyor.", encoding="utf-8")
            with mock.patch.object(analiz, "VAULT", Path(d)), mock.patch.object(analiz, "calistir", return_value='{"id": "k1"}'):
                return analiz.metin_yolu("https://posta.example/u/0")[1]

    def test_yontem_acik_degilse_ya_da_bilinmiyorsa_ozel_sayilir(self):
        for yontem in ("defuddle", "http", "yt-dlp-altyazi"):
            self.assertNotIn("_ozel_metin", self.oku(f'---\nyontem: "{yontem}"\n---\n'), yontem)
        for ust in ('---\nyontem: "secim"\n---\n', '---\nyontem: "web-clipper"\n---\n', "---\nurl: x\n---\n", "",
                    '---\nurl: x\n---\nyontem: "defuddle"\n'):  # gövdedeki satır üst bilgi yerine geçmez
            self.assertTrue(self.oku(ust).get("_ozel_metin"), ust)

    def test_ozel_metinde_isci_hic_cagrilmaz(self):
        for notu in ("", "not"):
            with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d, mock.patch.object(dogrula, "ayar_oku", return_value=True), \
                    mock.patch.object(dogrula, "yorum_kipi", return_value="ajan"), mock.patch.object(dogrula, "calistir") as c:
                bolum = dogrula.dogrula(KAYNAK, ANALIZ, {"description": "Gizli e-posta", "_ozel_metin": True}, Path(d), notu)
            c.assert_not_called()
            self.assertIn("Etiket: kaynağın sözü · açılan sayfa: 0\nyoklanmadı", bolum)


class Hat(unittest.TestCase):
    def dogrula(self, cikti, acik=True, dosyalar=(), notu="", gorsel=None, kip="ajan"):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d, mock.patch.object(dogrula, "ayar_oku", return_value=acik), \
                mock.patch.object(dogrula, "yorum_kipi", return_value=kip), \
                mock.patch.object(dogrula, "calistir", side_effect=cikti if isinstance(cikti, Exception) else [cikti]) as c:
            for ad in dosyalar:
                (Path(d) / ad).write_text("- gizli-proje: Sunucu şifresini değiştir", encoding="utf-8")
            return dogrula.dogrula(KAYNAK, ANALIZ, {"title": "Kaynağın başlığı", "description": ""}, Path(d), notu, gorsel), c

    def test_bolum_ve_telegram_satiri(self):
        bolum, c = self.dogrula(akis())
        self.assertEqual(bolum, f"## Doğrulama\nEtiket: doğrulandı · açılan sayfa: 1 ({RESMI})\n"
                         "Yoklanan cümle: «Videoya göre Kareyazı aracı altyazıyı kendisi boyuyor.»\nBelge bunu yazıyor.")
        self.assertEqual(dogrula.etiket_satiri(bolum), "\n🔎 doğrulandı (1 sayfa açıldı)")
        self.assertEqual(dogrula.etiket_satiri(""), "")

    def test_isciye_yalniz_iddia_ve_adres_gider_araclar_kisitli(self):
        _, c = self.dogrula(akis())
        komut, _, _, klasor = c.call_args[0]
        self.assertIn("Kareyazı aracı altyazıyı", " ".join(komut))
        for ek in ({"dosyalar": ["isler.txt"]}, {"dosyalar": ["gecmis.txt"]}, {"dosyalar": ["kullanici.txt"]}, {"notu": "gizli-proje için"},
                   {"dosyalar": ["gorsel.png"]}, {"gorsel": "ekran.png"}, {"kip": "betik"}):
            hepsi = " ".join(self.dogrula(akis(), **ek)[1].call_args[0][0])
            self.assertIn("Kaynağın başlığı", hepsi)
            for yasak in ("Kareyazı aracı", "gizli-proje", "şifresini", "utm=9"):
                self.assertNotIn(yasak, hepsi, ek)
        for bayrak in ("--tools", "--allowedTools"):
            self.assertEqual(komut[komut.index(bayrak) + 1], "WebFetch,WebSearch")
        self.assertIn("yakala-dogrula-", str(klasor))  # iş klasöründe değil, boş klasörde koşar

    def test_isci_duserse_kart_yine_yazilir_kapaliyken_cagri_yok(self):
        bolum, _ = self.dogrula(analiz.Hata("doğrulama", "limit doldu"))
        self.assertIn("Etiket: kaynağın sözü · açılan sayfa: 0\n", bolum)
        self.assertIn("\ndoğrulama çalışmadı: limit doldu", bolum)
        bozuk = akis(acilan=("https://[",))
        self.assertIn("Etiket: kaynağın sözü", self.dogrula(bozuk)[0])
        for hata in (ValueError("bozuk"), KeyError("x"), UnicodeDecodeError("utf-8", b"", 0, 1, "x")):
            self.assertIn("doğrulama çalışmadı", self.dogrula(hata)[0])
        for yer in ("kisisel_mi", "iddia_sec", "dogrulama_acik"):  # hazırlık adımı da düşebilir (dosya izni, bozuk ayar)
            with mock.patch.object(dogrula, yer, side_effect=PermissionError("izin yok")):
                self.assertIn("doğrulama çalışmadı: izin yok", self.dogrula(akis())[0])
        bolum, c = self.dogrula(akis(), acik=False)
        self.assertEqual(bolum, "")
        c.assert_not_called()

    def test_telegram_etiketi_karttaki_analizden_okunur(self):
        """Yarım kalan yazımda kartta ilk denemenin analizi durur; haber yeni denemenin etiketini söylememeli. Kart hiç
        okunamazsa etiket söylenmez."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            kart = Path(d) / "k.md"
            kart.write_text("## Otomatik analiz (x)\n\n" + ANALIZ + "\n## Doğrulama\nEtiket: kaynağın sözü · açılan sayfa: 0\nyok\n\n## Döküm (otomatik)\n", encoding="utf-8")
            (Path(d) / "is").mkdir()
            with mock.patch.object(analiz, "is_klasoru", return_value=Path(d) / "is"), mock.patch.object(analiz, "adres_coz", return_value=["93.184.216.34"]), \
                    mock.patch.object(analiz, "kaynagi_oku", return_value=("site", "m" * 400, {"uploader": "h"}, 0, None)), \
                    mock.patch.object(analiz, "analiz_et", return_value=ANALIZ), mock.patch.object(analiz, "yorum_kipi", return_value="ajan"), \
                    mock.patch.object(analiz, "dogrulama_acik", return_value=True), mock.patch.object(dogrula, "calistir", return_value=akis()), \
                    mock.patch.object(analiz, "kart_yaz", return_value=kart):
                ozet = analiz.isle(KAYNAK, kuru=False)["ozet"]
                kart.unlink()
                (Path(d) / "is").mkdir(exist_ok=True)
                self.assertNotIn("🔎", analiz.isle(KAYNAK, kuru=False)["ozet"])
        self.assertIn("🔎 kaynağın sözü (0 sayfa açıldı)", ozet)

    def test_ozet_bolumu_karismaz(self):
        with mock.patch.object(analiz, "yorum_kipi", return_value="ajan"):
            self.assertNotIn("Doğrulama", analiz.ozet_cikar(ANALIZ + "\n## Doğrulama\nEtiket: x"))


if __name__ == "__main__":
    unittest.main()
