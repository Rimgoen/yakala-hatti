"""Gemini ham veri paketi: videoyu izleyen ikinci model (API birincil, komut satırı aracı yedek). Düşerse hat eski yolla sürer."""
import json
import os
import subprocess
import time
from pathlib import Path

from yakala.ayar import AYAR, ayar_oku, gemini_acik
from yakala.adlar import dokumu_duzelt
from yakala.medya import altyazi, kareler, sesi_yaz

# Gemini ham veri paketi (2026-12-07): video Gemini'ye verilir (birincil: Gemini API; yedek: başka bir makinedeki
# Gemini komut satırı aracı "agy"), Gemini görüntü+sesi izleyip yorumsuz bir paket yazar (ekran yazıları aynen, sahneler,
# ses, ilk 3 sn). Claude kartı Whisper dökümü + kareler + açıklama + bu paketle yazar. Karşılaştırma ölçümünde Gemini
# küçük ekran yazısında eski hattan doğru çıktı; ama söylenmemiş adı alıntıya koyabiliyor, o yüzden ek kaynak, tek
# kaynak değil. Hata, zaman aşımı ya da kota dolunca sessizce eski hatta düşer (kartta "Gemini: yok (neden)" yazar).
# Kapatmak: ayarlar.json "gemini": false.
GEMINI_ISTEM = """Bu klasördeki {ad} dosyasını doğrudan izle: görüntüyü ve sesi birlikte işle. Başka araç kullanma (ffmpeg, whisper, altyazı indirme YOK). Dosyayı açamıyorsan bunu yaz ve dur.

Görevin yorum yapmak değil, başka bir modele (Claude) HAM VERİ PAKETİ hazırlamak. Claude videoyu göremeyecek; yalnız senin yazdığını okuyacak. Bu yüzden eksiksiz ve dürüst ol. Türkçe yaz, şu başlıklarla:

## KONUŞMA
Konuşma varsa zaman damgalı (MM:SS) döküm, söylendiği dilde aynen. Yalnız duyduğunu yaz; ekranda görüp duymadığın adı konuşmaya koyma. Konuşma yoksa "konuşma yok".
## EKRAN YAZILARI
Ekranda okunan her anlamlı yazı, zaman damgasıyla, aynen (başlık, kart, kod, komut, link, rakam). Okuyamadığın ya da emin olmadığın harf/rakamı [?] ile işaretle; tahminle tamamlama.
## SAHNELER
Zaman damgalı sahne listesi: ne görünüyor, ne oluyor, geçiş/kurgu tekniği (kesme, zoom, animasyon, ekran kaydı, yüz kamerası).
## SES
Müzik (var/yok, türü, ne zaman), efektler, ses tonu ve tempo.
## İLK 3 SANİYE (HOOK)
İlk 3 saniyede tam olarak ne görünüyor ve ne duyuluyor.
## EMİN OLMADIKLARIM
Emin olmadığın her şey, nedeniyle.

Kural: Videoda olmayan hiçbir şeyi yazma. Çelişki ya da tutarsızlık gördüğünü düşünürsen yalnız gördüğün iki şeyi aynen yaz ve "doğrulanmalı" de; yorum ekleme."""
# RECITATION (16.12): Google, yayımlanmış bir konuşmayı aynen yazdırmayı reddedip boş cevap döndürüyor (bir röportaj videosunda görüldü).
# Döküm zaten Whisper/altyazıdan geliyor; o zaman KONUŞMA bölümü kendi cümleleriyle içerik akışı olarak istenir.
GEMINI_KONUSMA_AYNEN = """Konuşma varsa zaman damgalı (MM:SS) döküm, söylendiği dilde aynen. Yalnız duyduğunu yaz; ekranda görüp duymadığın adı konuşmaya koyma. Konuşma yoksa "konuşma yok"."""
GEMINI_KONUSMA_OZET = """Konuşmanın dökümü ayrıca Whisper'dan geliyor; aynen alıntı YAZMA. Bunun yerine zaman damgalı (MM:SS) kısa içerik akışı yaz: kim konuşuyor, hangi konuya geçiyor, kendi cümlelerinle birer satır. Ekranda görüp duymadığın adı konuşmaya koyma. Konuşma yoksa "konuşma yok"."""
assert GEMINI_KONUSMA_AYNEN in GEMINI_ISTEM
GEMINI_ISTEM_OZET = GEMINI_ISTEM.replace(GEMINI_KONUSMA_AYNEN, GEMINI_KONUSMA_OZET)
AGY_MEDYA_SINIRI = 17_000_000  # agy isteği en çok 25.165.824 bayt medya taşır (ölçüm 16.12); base64 + istem payı
GEMINI_KISA = "gemini-4-neon-medium"      # agy yedek (kısa ve uzun video aynı model)
GEMINI_UZUN = "gemini-4-neon-medium"      # agy yedek
GEMINI_API_KISA = "gemini-4-neon"         # Gemini API (tüm videolar aynı model)
GEMINI_API_UZUN = "gemini-4-neon"         # Gemini API
GEMINI_SURE = 600


def _gemini_api_anahtari():
    """GEMINI_API_KEY: önce ortam değişkeni, sonra YAKALA_GEMINI_ENV ile verilen .env dosyası (asla loglamaz)."""
    k = os.environ.get("GEMINI_API_KEY", "").strip()
    if k:
        return k
    env_p = Path(os.environ.get("YAKALA_GEMINI_ENV") or AYAR.get("gemini_env") or "~/.config/yakala/gemini.env").expanduser()
    if env_p.is_file():
        try:
            for line in env_p.read_text(encoding="utf-8", errors="ignore").splitlines():
                if line.startswith("GEMINI_API_KEY="):
                    v = line.split("=", 1)[1].strip().strip('"').strip("'")
                    if v:
                        return v
        except OSError:
            pass
    return ""


def _gemini_api_paketi(video, sure, klasor):
    """Gemini Files API + generateContent (ücretli katman; harcama sınırı Google tarafında konur)."""
    import mimetypes, urllib.request, urllib.error

    key = _gemini_api_anahtari()
    if not key:
        return "", "yok (api: GEMINI_API_KEY eksik)"
    vpath = Path(video)
    ad = "video" + vpath.suffix.lower()
    mime = mimetypes.guess_type(str(vpath))[0] or "video/mp4"
    size = vpath.stat().st_size
    model = GEMINI_API_KISA if (sure or 0) <= 180 else GEMINI_API_UZUN
    istem = GEMINI_ISTEM.format(ad=ad)
    file_name = ""
    try:
        # 1. Resumable upload başlat
        meta = json.dumps({"file": {"display_name": ad}}).encode("utf-8")
        req_start = urllib.request.Request(
            "https://generativelanguage.googleapis.com/upload/v1beta/files",
            data=meta,
            headers={
                "x-goog-api-key": key,
                "X-Goog-Upload-Protocol": "resumable",
                "X-Goog-Upload-Command": "start",
                "X-Goog-Upload-Header-Content-Length": str(size),
                "X-Goog-Upload-Header-Content-Type": mime,
                "Content-Type": "application/json",
            },
            method="POST",
        )
        with urllib.request.urlopen(req_start, timeout=60) as resp:
            upload_url = resp.headers.get("X-Goog-Upload-URL") or resp.headers.get("x-goog-upload-url")
        if not upload_url:
            return "", f"yok ({model} api: upload url boş)"

        # 2. Dosya baytlarını yükle
        data = vpath.read_bytes()
        req_up = urllib.request.Request(
            upload_url,
            data=data,
            headers={
                "Content-Length": str(size),
                "X-Goog-Upload-Offset": "0",
                "X-Goog-Upload-Command": "upload, finalize",
            },
            method="POST",
        )
        with urllib.request.urlopen(req_up, timeout=300) as resp:
            finfo = json.loads(resp.read().decode("utf-8")).get("file", {})
        file_name = finfo.get("name", "")
        file_uri = finfo.get("uri", "")
        state = finfo.get("state", "")
        if not file_name or not file_uri:
            return "", f"yok ({model} api: dosya bilgisi eksik)"

        # 3. Dosya ACTIVE olana kadar bekle
        deadline = time.time() + 180
        while state == "PROCESSING" and time.time() < deadline:
            time.sleep(2)
            req_st = urllib.request.Request(
                f"https://generativelanguage.googleapis.com/v1beta/{file_name}",
                headers={"x-goog-api-key": key},
                method="GET",
            )
            with urllib.request.urlopen(req_st, timeout=30) as resp:
                st_obj = json.loads(resp.read().decode("utf-8"))
            state = st_obj.get("state", "")
        if state != "ACTIVE":
            return "", f"yok ({model} api: dosya durumu {state})"

        # 4. generateContent: önce aynen döküm istemi; RECITATION ya da boş cevapta özet istemi; geçici hatada bir kez daha
        def uret(metin):
            body = json.dumps({"contents": [{"parts": [
                {"fileData": {"mimeType": mime, "fileUri": file_uri}}, {"text": metin}]}]}).encode("utf-8")
            req_gen = urllib.request.Request(
                f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                data=body, headers={"x-goog-api-key": key, "Content-Type": "application/json"}, method="POST")
            with urllib.request.urlopen(req_gen, timeout=GEMINI_SURE) as resp:
                res = json.loads(resp.read().decode("utf-8"))
            aday = (res.get("candidates") or [{}])[0]
            parts = aday.get("content", {}).get("parts", [])
            neden = aday.get("finishReason") or (res.get("promptFeedback") or {}).get("blockReason") or "?"
            return "".join(p.get("text", "") for p in parts if not p.get("thought")).strip(), neden

        notlar = []
        for deneme, metin in enumerate((istem, GEMINI_ISTEM_OZET.format(ad=ad))):
            for tekrar in range(2):
                try:
                    paket, neden = uret(metin)
                    break
                except urllib.error.HTTPError as e:
                    if e.code not in (429, 500, 502, 503, 504) or tekrar:
                        raise
                except (urllib.error.URLError, TimeoutError, OSError):
                    if tekrar:
                        raise
                time.sleep(30)
            if "## KONUŞMA" in paket:
                paket = paket[paket.index("## KONUŞMA"):]
                (klasor / "gemini.txt").write_text(paket[:40000], encoding="utf-8")
                return paket, f"{model} (api{', özet istemi' if deneme else ''})"
            notlar.append(f"{neden}: {paket[:60]}".strip())
        return "", f"yok ({model} api: beklenen başlık yok; " + " / ".join(notlar) + ")"
    except urllib.error.HTTPError as e:
        err_txt = ""
        try:
            err_txt = e.read().decode("utf-8", errors="ignore")[:120]
        except Exception:
            pass
        return "", f"yok ({model} api HTTP {e.code}: {err_txt})"
    except Exception as e:
        return "", f"yok ({model} api: {str(e)[:120]})"
    finally:
        if file_name and key:
            try:
                req_del = urllib.request.Request(
                    f"https://generativelanguage.googleapis.com/v1beta/{file_name}",
                    headers={"x-goog-api-key": key},
                    method="DELETE",
                )
                urllib.request.urlopen(req_del, timeout=20).close()
            except Exception:
                pass


def agy_icin_kucult(video, sure, klasor):
    """agy en çok ~24 MB medya taşır: büyük videoyu bit hızını süreye göre ayarlayıp sığdırır (ölçüm 16.12)."""
    video = Path(video)
    if video.stat().st_size <= AGY_MEDYA_SINIRI:
        return video
    sure = sure or 600
    toplam = AGY_MEDYA_SINIRI * 8 * 0.9 / sure  # bit/sn
    ses = 32_000
    gor = max(int(toplam - ses), 40_000)
    hedef = klasor / "agy.mp4"
    r = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(video),
                        "-vf", "scale=-2:360", "-r", "8", "-c:v", "libx264", "-preset", "veryfast",
                        "-b:v", str(gor), "-maxrate", str(gor), "-bufsize", str(gor * 2),
                        "-c:a", "aac", "-b:a", str(ses), "-ac", "1", str(hedef)],
                       capture_output=True, text=True, errors="replace", timeout=900)
    if r.returncode != 0 or not hedef.exists():
        raise OSError("küçültme: " + (r.stderr or "")[-100:])
    if hedef.stat().st_size > AGY_MEDYA_SINIRI * 1.4:
        raise OSError(f"küçültme yetmedi: {hedef.stat().st_size // 1_000_000} MB")
    return hedef


def _gemini_agy_paketi(video, sure, klasor):
    """Yedek: videoyu ssh ile ayardaki makineye (ayarlar.json "gemini_agy": {"ssh_hedef", "komut"}) taşır, orada
    Gemini komut satırı aracını (agy) çalıştırır. Ayar yoksa denemez."""
    agy = AYAR.get("gemini_agy") or {}
    hedef, arac = agy.get("ssh_hedef"), agy.get("komut", "agy")
    if not hedef:
        return "", "yok (agy yedeği ayarlı değil)"
    uzak = f"cikti/yakala/{klasor.name}-{int(time.time())}"
    ad = "video" + Path(video).suffix.lower()
    model = GEMINI_KISA if (sure or 0) <= 180 else GEMINI_UZUN
    istem = GEMINI_ISTEM.format(ad=ad)
    try:
        video = agy_icin_kucult(video, sure, klasor)
        ad = "video" + Path(video).suffix.lower()
        istem = GEMINI_ISTEM_OZET.format(ad=ad)  # Yedek tek atış: RECITATION'a takılmayan istem
        subprocess.run(["ssh", "-o", "ConnectTimeout=10", "-o", "BatchMode=yes", hedef, f"mkdir -p ~/{uzak}"],
                       check=True, capture_output=True, timeout=30)
        subprocess.run(["scp", "-q", "-o", "BatchMode=yes", str(video), f"{hedef}:{uzak}/{ad}"],
                       check=True, capture_output=True, timeout=180)
        uzak_komut = (f"cd ~/{uzak} && timeout {GEMINI_SURE} {arac} --model {model} --mode plan "
                      f"-p \"$(cat)\" < /dev/stdin")
        r = subprocess.run(["ssh", "-o", "BatchMode=yes", hedef, uzak_komut], input=istem, capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=GEMINI_SURE + 60)
        paket = r.stdout.strip()
        if r.returncode != 0 or "## KONUŞMA" not in paket:
            return "", f"yok ({model}, çıkış {r.returncode}: {(r.stderr or paket).strip()[:120]})"
        paket = paket[paket.index("## KONUŞMA"):]
        (klasor / "gemini.txt").write_text(paket[:40000], encoding="utf-8")
        return paket, model
    except (OSError, subprocess.SubprocessError) as e:
        return "", f"yok ({model}: {str(e)[:120]})"
    finally:
        try:
            subprocess.run(["ssh", "-o", "BatchMode=yes", hedef, f"rm -rf ~/{uzak}"], capture_output=True, timeout=30)
        except (OSError, subprocess.SubprocessError):
            pass


def gemini_paketi(video, sure, klasor):
    """(paket, durum). Hiçbir zaman hata fırlatmaz: önce Gemini API, düşerse agy yedeği."""
    if os.name == "nt" or not gemini_acik():
        return "", "kapalı"
    kaynak = ayar_oku("gemini_kaynak", "api")
    if kaynak == "agy":
        return _gemini_agy_paketi(video, sure, klasor)
    paket, durum = _gemini_api_paketi(video, sure, klasor)
    if paket:
        return paket, durum
    # API başarısızsa (tavan/kota/ağ) sessizce agy yedeğine düş
    paket2, durum2 = _gemini_agy_paketi(video, sure, klasor)
    if paket2:
        return paket2, f"{durum2} (api yedek)"
    return "", f"{durum} | {durum2}"


def video_oku(url, video, bilgi, klasor):
    """İnmiş videodan (metin, sure, pano): altyazı ya da Whisper, kareler, Gemini paketi. Eski video yolunun aynısı."""
    metin = altyazi(url, bilgi, klasor)
    if metin:
        sure = bilgi.get("duration") or 0
    else:
        metin, sure = sesi_yaz(video, klasor)
        metin = dokumu_duzelt(metin, bilgi)  # Elle yazılmış altyazıya dokunulmaz, yalnız ses dökümüne
    pano, _ = kareler(video, sure or bilgi.get("duration") or 60, klasor)
    _, gemini_durum = gemini_paketi(video, sure or bilgi.get("duration") or 0, klasor)
    bilgi["_gemini"] = gemini_durum
    return metin, sure, pano
