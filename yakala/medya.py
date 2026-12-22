"""Medya: bağlantı denetimi, video indirme, altyazı ve ses dökümü, kareler; video yoksa düz metin yolu."""
import ipaddress
import json
import math
import re
import socket
import subprocess
import urllib.request
import wave
from pathlib import Path
from urllib.parse import urlsplit

from yakala.ortak import Hata, adres_gizle, calistir
from yakala.ayar import BOYUT_SINIRI, KARE_SAYISI, KART_KLASORU, METIN_SINIRI, MODEL, PY, SURE_SINIRI, VAULT


def link_temizle(url):
    p = urlsplit(url.strip())
    host = (p.hostname or "").lower().removeprefix("www.").removeprefix("m.").removeprefix("vm.").removeprefix("vt.")
    if "@" in p.netloc:  # https://ad:parola@site: gizli bilgi karta, modele ve Telegram'a yazılmasın (mesajda da gösterilmez)
        raise Hata("link", f"kullanıcı bilgisi taşıyan link kabul edilmez: {host}")
    if p.scheme != "https" or not host or "." not in host or host.endswith((".local", ".internal", ".lan")) \
            or re.fullmatch(r"[0-9.]+", host) or ":" in host:  # Yerel ağ ve çıplak IP'ye gitme
        raise Hata("link", f"desteklenmeyen link: {adres_gizle(url)[:120]}")
    if "instagram.com" in host:  # takip parametrelerini at (igsh, psln...)
        return f"https://www.instagram.com{p.path}"
    return p.geturl()


def adres_coz(host):
    """Alan adının çözüldüğü IP'ler (metin). Testlerde taklit edilir; çözülemezse OSError."""
    return sorted({b[4][0] for b in socket.getaddrinfo(host, 443, proto=socket.IPPROTO_TCP)})


def adres_denetle(url):
    """Alan adı yerel ya da özel bir adrese çözülüyorsa Hata: `link_temizle` yalnız yazımı görür, `ic.ornek.com`
    192.168.1.1'e çözülebilir. Çözülemeyen ad geçer (okuma zaten kendi hatasını verir). Sınırı: okuyucular
    (yt-dlp, Chrome, GitHub API) adı kendileri yeniden çözer ve yönlendirmeyi izler; bu bakış ilk adresi görür,
    yönlendirmenin son hedefini ve iki çözüm arasında değişen adı (DNS rebinding) görmez."""
    host = (urlsplit(url).hostname or "").lower()
    try:
        adresler = adres_coz(host)
    except (OSError, UnicodeError):
        return url
    for a in adresler:
        try:
            ip = ipaddress.ip_address(a.split("%")[0])
        except ValueError:
            continue
        if getattr(ip, "ipv4_mapped", None):
            ip = ip.ipv4_mapped
        # özel ağ, loopback, link-local (169.254: bulut üst veri adresi), ayrılmış bloklar; çok noktaya yayın ve
        # eski site-local IPv6 bazı Python sürümlerinde "genel" sayıldığı için ayrıca sorulur
        if (not ip.is_global or ip.is_multicast or ip.is_reserved or ip.is_unspecified
                or getattr(ip, "is_site_local", False)):
            raise Hata("link", f"yerel ya da özel adrese çözülen link: {host}")
    return url


class _DenetliYonlendirme(urllib.request.HTTPRedirectHandler):
    """Her yönlendirmede yeniden: https mi, izinli site mi, yerel adrese mi çözülüyor. Değilse izlenmez."""

    def __init__(self, izinli):
        self.izinli = izinli

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        p = urlsplit(newurl)
        if p.scheme != "https" or "@" in p.netloc or not self.izinli((p.hostname or "").lower()):
            return None  # urllib bunu HTTPError'a çevirir
        adres_denetle(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def denetli_ac(adres, basliklar=None, sure=30, izinli=lambda host: True, veri=None):
    """Hattın kendi indirmeleri (görsel, slayt, PDF, kısa bağlantı) için urlopen: ilk adres ve her yönlendirme denetlenir."""
    if urlsplit(adres).scheme != "https" or not izinli((urlsplit(adres).hostname or "").lower()):
        raise Hata("link", f"izin verilmeyen adres: {urlsplit(adres).hostname}")
    istek = urllib.request.Request(adres_denetle(adres), data=veri, headers=basliklar or {"User-Agent": "yakala"})
    return urllib.request.build_opener(_DenetliYonlendirme(izinli)).open(istek, timeout=sure)


def guvenli_link(url):
    """Ağa çıkmadan önceki kapı: yazım denetimi + çözülen adres denetimi."""
    return adres_denetle(link_temizle(url))


def sinir_asimi(boyut, sure):
    """İndirilen videonun sınır dışı kalma nedeni ya da None. yt-dlp'nin ön süzgeci boyutu ve süreyi önceden
    bilmediği yayınlarda işlemez (`duration<=?` bilinmeyeni geçirir); bu bakış inen dosyaya yapılır."""
    if boyut > BOYUT_SINIRI:
        return f"video {boyut / 1e6:.0f} MB, sınır {BOYUT_SINIRI / 1e6:.0f} MB"
    if sure and sure > SURE_SINIRI:
        return f"video {sure / 60:.0f} dakika, sınır {SURE_SINIRI // 60} dakika"
    return None


def video_suresi(video):
    """ffprobe ile saniye; okunamazsa None (süre bilinmiyor sayılır, boyut sınırı yine geçerli)."""
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(video)],
                           capture_output=True, text=True, errors="replace", timeout=60, stdin=subprocess.DEVNULL)
        return float(r.stdout.strip())
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None


def indir(url, klasor):
    # 720p tavan (16.12): en yüksek kalite 20 dk'lık videoda 500M'yi aşıyor, yt-dlp de dosyayı sessizce atlıyordu;
    # Whisper, kareler ve Gemini için 720p yeter.
    calistir(["yt-dlp", "--no-playlist", "--no-warnings", "--write-info-json", "--max-filesize", f"{BOYUT_SINIRI // 1_000_000}M",
              "-f", "bv*[height<=720]+ba/b[height<=720]/bv*+ba/b", "-S", "res:720",
              "--match-filter", f"duration<=?{SURE_SINIRI}", "-o", "video.%(ext)s", url], "indirme", 600, klasor)
    videolar = [f for f in klasor.glob("video.*") if f.suffix not in (".json", ".part")]
    if not videolar:
        raise Hata("indirme", "video dosyası oluşmadı (uzun video filtresi ya da giriş gerekmiş olabilir)")
    bilgi = json.loads((klasor / "video.info.json").read_text(encoding="utf-8"))
    # Kaynağın bildirdiği süreyle dosyadan ölçülenin büyüğü: bildirilen süre yanlış ya da eksik olabilir
    asim = sinir_asimi(videolar[0].stat().st_size, max(bilgi.get("duration") or 0, video_suresi(videolar[0]) or 0))
    if asim:  # Sınırı aşan dosya dökülmez, modele gitmez; iş klasörüyle birlikte silinir
        videolar[0].unlink(missing_ok=True)
        raise Hata("indirme", asim)
    return videolar[0], bilgi


def sesi_yaz(video, klasor):
    wav = klasor / "ses.wav"
    r = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(video), "-vn", "-ac", "1",
                        "-ar", "16000", str(wav)], capture_output=True, text=True, errors="replace")
    if r.returncode != 0 or not wav.exists():
        return "", 0.0  # Sessiz video hata değil; görüntüden devam edilir
    import numpy as np
    from faster_whisper import WhisperModel
    with wave.open(str(wav), "rb") as w:
        dizi = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768
    sure = len(dizi) / 16000
    if sure < 0.5:
        return "", sure
    try:
        model = WhisperModel(MODEL, device="cpu", compute_type="int8")
        parcalar, _ = model.transcribe(dizi, vad_filter=True, beam_size=5)
        metin = "\n".join(f"[{int(p.start // 60):02d}:{int(p.start % 60):02d}] {p.text.strip()}" for p in parcalar)
    except Exception as e:
        raise Hata("ses", str(e)[:300])
    return metin, sure


def kare_sayisi(sure):
    """Kısa videoda (reel) her 3 sn'de bir kare: kurgu ritmi görünsün. Uzunda 20. Pano başına 10 kare, okunurluk aynı kalır."""
    sure = sure or 60
    if sure <= 120:
        return min(30, max(KARE_SAYISI, math.ceil(sure / 3)))
    return 2 * KARE_SAYISI


def kareler(video, sure, klasor):
    """Sabit aralıkla kare alır, 10'arlı panolara dizer: pano.jpg, varsa pano2.jpg, pano3.jpg.
    Ekran kayıtlı videoda sahne algılama çalışmıyor."""
    toplam = kare_sayisi(sure)
    aralik = max(2.0, (sure or 60) / toplam)
    gerekli = math.ceil(toplam / KARE_SAYISI)
    sutun, satir = 5, math.ceil(KARE_SAYISI / 5)
    calistir(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(video), "-vf",
              f"fps=1/{aralik:.2f},scale=480:-2,tile={sutun}x{satir}", "-frames:v", str(gerekli), "-q:v", "4",
              "-strict", "unofficial", str(klasor / "pano%d.jpg")], "kare", 300)
    ilk = klasor / "pano1.jpg"
    if not ilk.exists():
        raise Hata("kare", "pano oluşmadı")
    pano = klasor / "pano.jpg"
    ilk.rename(pano)  # İlk pano eski adıyla kalır; ikinci ve üçüncü pano2.jpg, pano3.jpg
    return pano, aralik


def altyazi(url, bilgi, klasor):
    """YouTube'da elle yazılmış altyazı varsa onu kullanır: Whisper'dan çok daha hızlı, terimlerde daha doğru.
    Otomatik altyazı kullanılmaz (Türkçede kalitesi düşük); yoksa None döner, Whisper devam eder."""
    if "youtube" not in (bilgi.get("extractor") or "").lower():
        return None
    elle = bilgi.get("subtitles") or {}
    dil = next((d for d in ("tr", "en") if any(k.split("-")[0] == d for k in elle)), None)
    if not dil:
        return None
    try:
        calistir(["yt-dlp", "--no-playlist", "--no-warnings", "--skip-download", "--write-subs", "--sub-langs",
                  f"{dil}.*", "--sub-format", "vtt", "-o", "alt.%(ext)s", url], "altyazı", 120, klasor)
    except Hata:
        return None
    vtt = next(iter(klasor.glob("alt*.vtt")), None)
    if not vtt:
        return None
    satirlar, onceki, zaman = [], None, None
    for satir in vtt.read_text(encoding="utf-8", errors="replace").splitlines():
        m = re.match(r"(?:(\d+):)?(\d\d):(\d\d)\.\d+ -->", satir)
        if m:
            s = int(m.group(1) or 0) * 3600 + int(m.group(2)) * 60 + int(m.group(3))
            zaman = f"[{s // 60:02d}:{s % 60:02d}]"
            continue
        temiz = re.sub(r"<[^>]+>", "", satir).strip()
        if (not temiz or temiz == "WEBVTT" or temiz.isdigit() or temiz == onceki
                or temiz.startswith(("Kind:", "Language:", "NOTE"))):
            continue
        satirlar.append(f"{zaman} {temiz}" if zaman else temiz)
        onceki, zaman = temiz, None
    return "\n".join(satirlar) or None


ACIK_YONTEM = {"defuddle", "http", "yt-dlp-altyazi"}  # not sistemi aracının girişsiz, herkese açık sayfadan okuma yolları


def acik_sayfadan_mi(kart):
    """Kartın üst bilgisindeki `yontem` metnin herkese açık sayfadan çekildiğini söylüyor mu? Araç, tarayıcıdan yakalanmış sayfayı ya
    da seçili metni de (giriş yapılmış sayfa, e-posta) döndürebilir; bilinmeyen yöntem özel sayılır."""
    try:
        ust = kart.read_text(encoding="utf-8", errors="replace").split("\n---", 1)[0]
    except OSError:
        return False
    m = re.search(r'^yontem: *"?([\w-]+)"? *$', ust, re.M)
    return bool(m) and m.group(1) in ACIK_YONTEM


def metin_yolu(url):
    """Video yoksa (yazılı tweet, makale): Beyin'in kendi çıkarıcısı. (metin, bilgi) döner."""
    beyin = [*PY, str(VAULT / "beyin.py"), "yakala"]
    veri = json.loads(calistir(beyin + ["ekle", url, "--neden", "Telefondan paylaşıldı, otomatik analiz edildi.",
                                        "--arac", "telefon"], "kart", 120, VAULT))
    kart_id = veri.get("id") or Path(veri.get("kart") or veri.get("yol") or veri.get("path") or "").stem
    calistir(beyin + ["isle", kart_id, "--ses-yok", "--tekrar"], "metin", 300, VAULT)
    ham = VAULT / KART_KLASORU / ".ham" / f"{kart_id}.md"
    if not ham.exists():
        raise Hata("metin", "sayfanın metni alınamadı (giriş gerekiyor ya da site izin vermiyor olabilir)")
    metin = ham.read_text(encoding="utf-8", errors="replace").strip()
    # Ham dosyanın üst bilgisi ve uyarı bloğu metne karışmasın: Yalnız kaynak işaretleri arasını al
    parca = re.search(r"<!-- yakala-kaynak:\w+:baslangic -->(.*?)<!-- yakala-kaynak:\w+:bitis -->", metin, re.S)
    if parca:
        metin = parca.group(1).strip()
    if len(metin) < 40:
        raise Hata("metin", "sayfadan anlamlı metin çıkmadı")
    bilgi = {"description": metin[:200], "uploader": urlsplit(url).hostname}
    if not acik_sayfadan_mi(VAULT / KART_KLASORU / f"{kart_id}.md"):
        bilgi["_ozel_metin"] = True  # Doğrulama işçisine hiçbir parçası gitmez
    return metin[:METIN_SINIRI], bilgi


VIDEO_ALANLARI = ("youtube.com", "youtu.be", "tiktok.com", "instagram.com/reel", "instagram.com/p/", "vimeo.com")


def video_platformu(url):
    return any(a in (url or "") for a in VIDEO_ALANLARI)
