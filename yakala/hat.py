"""Hat: bir bağlantının ya da bilgisayar kartının baştan sona işlenmesi (oku, analiz et, yaz)."""
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

from yakala.ortak import Hata, calistir, is_klasoru
from yakala.ayar import KART_KLASORU, PROJE, PY, VAULT, siniflandirma_acik
from yakala.kutu import kutu
from yakala.medya import adres_denetle, guvenli_link, indir, link_temizle, metin_yolu, video_platformu
from yakala.belge import pdf_acik, pdf_baglantisi, pdf_oku
from yakala.dogrula import dogrula, etiket_satiri
from yakala.gecmis import baglam_dosyalari_yaz
from yakala.gemini import gemini_paketi, video_oku
from yakala.okuyucu import siniflandir, ture_gore_oku
from yakala.paket import bayat_paketleri_sil, paket_acik, paketi_kaydet, paketi_sil, paketi_yukle
from yakala.elek import oneri_bolumu, onerisiz
from yakala.tepki import tepki_ekle
from yakala.slayt import foto_gonderisi, foto_oku
from yakala.model import analiz_et, eksik_satiri, model_metni, olcum_hesapla, olcum_satiri, yeterli_mi
from yakala.yaz import kart_tamamla, kart_yaz, karttaki_analiz, ozet_cikar

GORSEL_UZANTILARI = {".png", ".jpg", ".jpeg", ".webp", ".gif"}


def isle_kart(kart_id, kuru):
    """Bilgisayardan (Ctrl+Alt+B) yakalanan kart: Linki varsa link gibi, görseli varsa görsel, yoksa metin olarak işlenir."""
    if not re.fullmatch(r"[\w-]+", kart_id):
        raise Hata("kart", f"geçersiz kart: {kart_id[:60]}")
    kutu = VAULT / KART_KLASORU
    kart = kutu / f"{kart_id}.md"
    if not kart.exists():
        raise Hata("kart", f"kart bulunamadı: {kart_id}")
    govde = kart.read_text(encoding="utf-8")
    alan = lambda ad: (re.search(rf'^{ad}: "?(.*?)"?$', govde, re.M) or [None, ""])[1]
    url, baslik = alan("url"), alan("baslik") or kart_id
    bol = lambda ad: (re.search(rf"^## {ad}\n+(.*?)(?=^## |\Z)", govde, re.M | re.S) or [None, ""])[1].strip()
    neden = "" if bol("Neden").startswith("_(not yok)") else bol("Neden")
    gorsel = next((kutu / "dosyalar" / ad for ad in re.findall(r"\[\[[^\]]*?dosyalar/([^\]/\\]+)\]\]", govde)
                   if (kutu / "dosyalar" / ad).suffix.lower() in GORSEL_UZANTILARI and (kutu / "dosyalar" / ad).is_file()), None)
    if url and url != "null":
        return isle(link_temizle(url), kuru, gorsel, neden)
    metin = "\n".join(p for p in (neden, bol("Secim")) if p)
    bas = time.time()
    klasor = is_klasoru()
    try:
        pano = None
        if gorsel:
            pano = klasor / f"gorsel{gorsel.suffix.lower()}"
            shutil.copyfile(gorsel, pano)
        if not pano and len(metin) < 10:  # PDF gibi dosyalar: Beyin'in kendi çıkarıcısı
            calistir([*PY, str(VAULT / "beyin.py"), "yakala", "isle", kart_id, "--ses-yok"], "metin", 300, VAULT)
            ham = kutu / ".ham" / f"{kart_id}.md"
            metin = ham.read_text(encoding="utf-8", errors="replace") if ham.exists() else metin
        if not pano and not metin:
            raise Hata("metin", "kartta işlenecek içerik yok")
        bilgi = {"description": metin[:300], "uploader": "Bilgisayar"}
        baglam_dosyalari_yaz("", {"title": baslik}, metin, klasor, kendi=kart_id)
        analiz = analiz_et(bilgi, metin, pano, klasor)
        if kuru:
            print(analiz)
        else:
            kart_tamamla(kart, None, bilgi, baslik, metin, analiz, 0)
        ozet = ozet_cikar(onerisiz(analiz))
        return {"ok": True, "url": baslik, "kart": None if kuru else str(kart), "kanal": "Bilgisayar",
                "saniye": int(time.time() - bas), "ozet": ozet}
    finally:
        shutil.rmtree(klasor, ignore_errors=True)


def gemini_dustu_bildir(url, kart, durum):
    """Gemini videoyu izleyemediyse Telegram'a tek satır. Bildirim düşerse hat sürer."""
    try:
        ad = Path(kart).stem if kart else url
        metin = (f"⚠️ Yakala: Gemini videoyu izleyemedi, kart Gemini'siz yazıldı.\n• {ad}\n• Neden: {durum[:300]}\n"
                 f"Yeniden: analiz.py gemini-ekle {Path(kart).stem if kart else '<kart>'}")
        subprocess.run([sys.executable, str(PROJE / "bildir.py"), metin.encode("utf-8").hex()], timeout=90,
                       capture_output=True)
    except Exception:
        pass


def gemini_ekle(kart_id):
    """Gemini'siz yazılmış karta sonradan Gemini paketi ekler (analiz ve yorum yerinde kalır; 16.12)."""
    kart = VAULT / KART_KLASORU / f"{Path(kart_id).stem}.md"
    if not kart.exists():
        raise Hata("kart", f"kart bulunamadı: {kart_id}")
    govde = kart.read_text(encoding="utf-8")
    if "## Gemini paketi" in govde:
        return {"ok": True, "kart": str(kart), "not": "zaten var"}
    url = (re.search(r'^url: "?(.*?)"?$', govde, re.M) or [None, ""])[1]
    if not url or url == "null":
        raise Hata("kart", "kartta link yok")
    klasor = is_klasoru()
    try:
        video, bilgi = indir(guvenli_link(url), klasor)
        paket, durum = gemini_paketi(video, bilgi.get("duration") or 0, klasor)
        if not paket:
            raise Hata("gemini", durum)
        ek = (f"\n## Gemini paketi (sonradan, {time.strftime('%Y-%m-%d %H:%M')})\n\n"
              f"Gemini: {durum}. Videoyu Gemini izledi; yorumsuz ham veri.\n\n{paket}\n")
        with kart.open("a", encoding="utf-8", newline="\n") as f:
            f.write(ek)
        return {"ok": True, "kart": str(kart), "gemini": durum}
    finally:
        shutil.rmtree(klasor, ignore_errors=True)


def kaynagi_oku(url, klasor, kuru, gorsel=None):
    """(tür, metin, bilgi, süre, ana görüntü). Sınıflandırma açıkken github/tweet/site kendi okuyucusuyla okunur; video eski
    yoldan. Video yoksa bilgisayardan gelen sayfa görüntüsü kullanılır."""
    tur = siniflandir(url) if siniflandirma_acik() else None
    gonderi = foto_gonderisi(url) if tur == "video" else None
    if gonderi:  # TikTok fotoğraf gönderisi: video değil, slaytlar
        tur, sure = "foto", 0
        metin, bilgi, pano = foto_oku(gonderi, klasor)
    elif tur == "site" and pdf_acik() and pdf_baglantisi(url):
        tur, sure = "pdf", 0
        metin, bilgi, pano = pdf_oku(url, klasor)
    elif tur in ("github", "tweet", "site"):
        metin, bilgi, sure, pano = ture_gore_oku(tur, url, klasor, kuru, gorsel)
    else:
        try:
            video, bilgi = indir(url, klasor)
        except Hata as video_hatasi:
            try:
                metin, bilgi = metin_yolu(url)
            except Hata as e:
                if not gorsel:
                    raise Hata(e.adim, f"{e} | video denemesi: {video_hatasi}")
                metin, bilgi = "", {"description": "", "uploader": "Bilgisayar"}
            sure, pano = 0, None
            if video_platformu(url):  # Video linkiydi ama inmedi: Gemini izleyemedi, sessiz kalmasın (16.12)
                bilgi["_gemini"] = f"yok (video indirilemedi: {str(video_hatasi)[:100]})"
            if gorsel:
                pano = klasor / f"gorsel{Path(gorsel).suffix.lower()}"
                shutil.copyfile(gorsel, pano)
        else:
            metin, sure, pano = video_oku(url, video, bilgi, klasor)
    return tur, metin, bilgi, sure, pano


def saklanabilir(tur, bilgi, eksik):
    """Eksik okunan ya da video yerine sayfa metnine düşen okuma saklanmaz: yeniden deneme kaynağı yeniden yoklasın."""
    return not eksik and not str(bilgi.get("_gemini", "")).startswith("yok (video indirilemedi")


def isle(url, kuru, gorsel=None, notu=""):
    """Oku, analiz et, yaz. Sayfa okunamasa da analiz bilgisayardan gelen görüntüyle sürer. Okuma paketi açıksa yarıda kalan
    denemenin okuması saklanır, sonraki deneme oradan sürer."""
    bas = time.time()
    adres_denetle(url)  # Tek kapı: telefon (--hex), bilgisayar kartı ve elle çağrı buradan geçer; ağa çıkmadan önce
    paketli = paket_acik() and not kuru
    klasor = is_klasoru()
    try:
        if paketli:
            bayat_paketleri_sil()
        kayitli = paketi_yukle(url, klasor, gorsel) if paketli else None
        tur, metin, bilgi, sure, pano = kayitli or kaynagi_oku(url, klasor, kuru, gorsel)
        if not kayitli:
            tepki_ekle(url, bilgi)
        eksik, olcum = None, {}
        if tur:
            yeter, neden = yeterli_mi(tur, metin, bilgi, sure, pano)
            eksik = None if yeter else neden
            modele = model_metni(tur, metin, bilgi, eksik)
            olcum = olcum_hesapla(bilgi, modele, notu)
            bilgi["_olcum"] = olcum_satiri(olcum)
        else:
            modele = metin
        if paketli and not kayitli and saklanabilir(tur, bilgi, eksik):
            paketi_kaydet(url, klasor, tur, metin, bilgi, sure, pano, gorsel)
        baglam_dosyalari_yaz(url, bilgi, metin, klasor)
        analiz = analiz_et(bilgi, modele, pano, klasor, notu, **({"tur": tur} if tur else {}))
        dogrulama = "" if eksik else dogrula(url, analiz, bilgi, klasor, notu, gorsel)  # Eksik okunanın iddiası yoklanmaz
        if dogrulama:
            analiz = f"{analiz}\n\n{dogrulama}"
        oneriler = oneri_bolumu(bilgi, analiz)  # Yorumlar: ana model görmez, karta yalnız süzülen ad ve özetler girer
        if oneriler:
            analiz = f"{analiz}\n\n{oneriler}"
        etiket = etiket_satiri(analiz)
        if kuru:
            if tur:
                gorseller = sorted(p.name for p in klasor.glob("*") if p.suffix in (".png", ".jpg") and
                                   (p.stem in ("site", "foto") or re.fullmatch(r"(site|foto)\d+|(pano|makale)\d*", p.stem)))
                print(f"Tür: {tur} · Araçlar: {bilgi.get('_araclar') or 'eski yol'} · Görüntü: {pano.name if pano else 'yok'}"
                      f" · Metin: {len(metin or '')} karakter · Klasördeki görseller: {', '.join(gorseller) or 'yok'}"
                      f" · {bilgi['_olcum']}" + (f"\n{eksik_satiri(tur, eksik)}" if eksik else "")
                      + (f"\nNot: {bilgi['_site_notu']}" if bilgi.get("_site_notu") else ""))
            print(analiz)
            kart = None
        else:
            kart = kart_yaz(url, bilgi, metin, analiz, sure, notu, tur=tur, eksik=eksik)
            # Yarım kalan yazım tamamlandıysa kartta ilk denemenin analizi durur: haber de onu anlatsın
            try:
                analiz = karttaki_analiz(kart.read_text(encoding="utf-8")) or analiz
                etiket = etiket_satiri(analiz)
            except OSError:
                etiket = ""  # Kart okunamadıysa özet bu denemenin analiziyle gider, etiket hiç söylenmez
            if paketli:
                paketi_sil(url, gorsel)
        ozet = ozet_cikar(onerisiz(analiz)) + etiket
        if eksik:
            ozet = eksik_satiri(tur, eksik) + "\n" + ozet
        if not kuru and str(bilgi.get("_gemini", "")).startswith("yok"):
            gemini_dustu_bildir(url, kart, bilgi["_gemini"])
        sonuc = {"ok": True, "url": url, "kart": str(kart) if kart else None, "kanal": bilgi.get("uploader"),
                 "saniye": int(time.time() - bas), "ozet": ozet}
        if tur:  # Yeni alanlar yalnız sınıflandırma açıkken (n8n eski alanları okur)
            sonuc["tur"] = tur
            sonuc.update(olcum)
        if eksik:
            sonuc["eksik"] = eksik
        return sonuc
    finally:
        shutil.rmtree(klasor, ignore_errors=True)
