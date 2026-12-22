"""Tepkiler: paylaşımın altındaki izleyici yorumları (YouTube, TikTok, Instagram) ve X'te yanıtlar ile zincir. Girişsiz, herkese açık
uçlardan okunur; hesap ve çerez kullanılmaz. Yorumlar kaynağın kendisi değildir: dökümden ayrı durur, "yeterli okundu mu"
hesabına girmez. X dışındaki uçlar belgelenmemiştir, bir gün kapanabilir: hiçbir hata kartı düşürmez, yorum okunmamış olur.
(Koddaki "yorum" sözü asistanın yorumu için kullanılıyor; karışmasın diye bu parçanın adı "tepki".)"""
import json
import re
import time
from urllib.parse import parse_qs, urlencode, urlsplit

from yakala.ayar import ayar_oku
from yakala.medya import denetli_ac

TEPKI_SAYISI = 30  # TikTok'tan istenen yorum
INSTAGRAM_EK_SAYFA = 5  # Sayfaya gömülü ilk 12 yorumdan sonra istenen sayfa (her biri 24 kadar yorum)
INSTAGRAM_SURESI = 60  # saniye; dolunca yeni sayfa istenmez
# Instagram'ın girişsiz gönderi sayfasının kendi "devamını getir" sorgusu; Instagram numarayı değiştirirse yalnız ilk sayfa okunur
INSTAGRAM_SORGU = "29066632289630283"
CEVAP_SINIRI = 8_000_000  # bayt
TARAYICI = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/142.0 Safari/537.36"


def tepki_acik(platform):
    """ayarlar.json "tepki_oku": okunacak yerlerin listesi (["x", "youtube", "tiktok", "instagram"]). Yoksa hepsi kapalı."""
    liste = ayar_oku("tepki_oku", [])
    return isinstance(liste, list) and platform in liste


def _json_al(adres, host, basliklar=None, veri=None):
    with denetli_ac(adres, {"User-Agent": TARAYICI, **(basliklar or {})}, 30, lambda h: h == host, veri) as cevap:
        return json.loads(cevap.read(CEVAP_SINIRI).decode("utf-8", errors="replace"))


def _sozluk(x):
    return x if isinstance(x, dict) else {}


def _liste(x):
    return [o for o in x if isinstance(o, dict)] if isinstance(x, list) else []


def sayi(x):
    """Saf: 12, "12", "1.2K", "3M" → tam sayı; anlaşılmayan 0."""
    m = re.fullmatch(r"([\d.,]+)\s*([KMB]?)", str(x if x is not None else "").strip(), re.I)
    if not m:
        return 0
    try:
        if m.group(2):
            return int(float(m.group(1).replace(",", ".")) * {"K": 1e3, "M": 1e6, "B": 1e9}[m.group(2).upper()])
        return int(re.sub(r"[.,]", "", m.group(1)))
    except ValueError:
        return 0


# --- X ----------------------------------------------------------------------------------------------------
def x_konusmasi(no):
    """fxtwitter'ın konuşma ucu: tweet, zincir ve en çok beğenilen yanıtlar. Olmazsa boş sözlük."""
    try:
        return _sozluk(_json_al(f"https://api.fxtwitter.com/2/conversation/{int(no)}?ranking_mode=likes", "api.fxtwitter.com",
                                {"User-Agent": "yakala"}))
    except Exception:
        return {}


def _yazar(t):
    return str(_sozluk(t.get("author")).get("screen_name") or "").lower()


ZINCIR_SINIRI = 6000  # karakter: uzun zincir makalenin ve bağlantıların yerini yemesin


def x_zinciri(konusma, no):
    """Saf: yakalanan tweetin yazarının aynı konuşmadaki öbür tweetleri, eskiden yeniye. Başkasının tweeti girmez: zincir ana modele
    ve karta ham gider, kartı okuyan ajanı kandıracak bir söz taşıyabilir. Yazar bilinmiyorsa zincir yok. Bozuk öğe atlanır."""
    sahip = _yazar(_sozluk(konusma.get("status")))
    zincir = [t for t in _liste(konusma.get("thread")) if sahip and _yazar(t) == sahip and str(t.get("id")) != str(no)
              and re.fullmatch(r"[0-9]{1,25}", str(t.get("id"))) and isinstance(t.get("text"), (str, type(None)))]
    return sorted(zincir, key=lambda t: int(t["id"]))


def zincir_metni(zincir, no):
    """Saf: zincirin modele giden metni, en çok ZINCIR_SINIRI karakter; "" = zincir yok."""
    satirlar = [f"- {'önceki' if int(t['id']) < int(no) else 'devamı'} · @{_sozluk(t.get('author')).get('screen_name') or '?'}: "
                f"{(t.get('text') or '(metin yok)').strip()}" for t in zincir]
    if not satirlar:
        return ""
    metin = "\n\nZincir (aynı konuşmanın yazara ait öbür tweetleri, eskiden yeniye):\n" + "\n".join(satirlar)
    son = f"\n(zincir burada kesildi: toplam {len(metin)} karakter)"
    return metin if len(metin) <= ZINCIR_SINIRI else metin[:ZINCIR_SINIRI - len(son)] + son


def x_tepkileri(konusma):
    """Saf: yanıtlar. Yazarın kendi yanıtları işaretlenir; metni bozuk yanıt atlanır, öbürleri kalır."""
    tweet = _sozluk(konusma.get("status"))
    sahip = _yazar(tweet)
    return [{"metin": re.sub(r"^(@\w{1,15}(\s+|$))+", "", t.get("text") or ""), "begeni": sayi(t.get("likes")), "yanit": sayi(t.get("replies")),
             "sahip": bool(sahip) and _yazar(t) == sahip} for t in _liste(konusma.get("replies"))
            if isinstance(t.get("text"), (str, type(None)))]


def sahibin_yanitlari(konusma):
    """Saf: yazarın kendi tweetinin altına yazdıkları ("bağlantı ilk yorumda"). Zincirin yazara ait halkaları da girer."""
    sahip = _yazar(_sozluk(konusma.get("status")))
    return [t for t in _liste(konusma.get("thread")) + _liste(konusma.get("replies")) if sahip and _yazar(t) == sahip]


# --- YouTube ----------------------------------------------------------------------------------------------
def youtube_no(url):
    p = urlsplit(url)
    host = (p.hostname or "").removeprefix("www.").removeprefix("m.")
    parcalar = [x for x in p.path.split("/") if x]
    if host == "youtu.be":
        no = parcalar[0] if parcalar else ""
    elif host == "youtube.com":
        no = parcalar[1] if len(parcalar) > 1 and parcalar[0] in ("shorts", "live", "embed") else (parse_qs(p.query).get("v") or [""])[0]
    else:
        return None
    return no if re.fullmatch(r"[\w-]{11}", no) else None


def youtube_jetonu(sayfa):
    """Saf: izleme sayfasının cevabından yorum bölümünün devam jetonu; yorum kapalıysa None."""
    icerik = sayfa
    for ad in ("contents", "twoColumnWatchNextResults", "results", "results"):
        icerik = _sozluk(_sozluk(icerik).get(ad))
    for oge in _liste(icerik.get("contents")):
        bolum = _sozluk(oge.get("itemSectionRenderer"))
        if bolum.get("sectionIdentifier") == "comment-item-section":
            for x in _liste(bolum.get("contents")):
                komut = _sozluk(_sozluk(_sozluk(x.get("continuationItemRenderer")).get("continuationEndpoint")).get("continuationCommand"))
                if komut.get("token"):
                    return komut["token"]
    return None


def youtube_yorumlari(cevap):
    """Saf: yorum cevabından üst düzey yorumlar, YouTube'un "en iyi" sırasıyla."""
    sonuc = []
    for m in _liste(_sozluk(_sozluk(cevap.get("frameworkUpdates")).get("entityBatchUpdate")).get("mutations")):
        y = _sozluk(_sozluk(m.get("payload")).get("commentEntityPayload"))
        ozellik, arac = _sozluk(y.get("properties")), _sozluk(y.get("toolbar"))
        if y and not ozellik.get("replyLevel"):
            sonuc.append({"metin": _sozluk(ozellik.get("content")).get("content") or "", "begeni": sayi(arac.get("likeCountNotliked")),
                          "yanit": sayi(arac.get("replyCount")), "sahip": _sozluk(y.get("author")).get("isCreator") is True})
    return sonuc


def _youtube_oku(no):
    def sor(govde):
        baglam = {"context": {"client": {"clientName": "WEB", "clientVersion": "2.20261215.01.00", "hl": "en", "gl": "US"}}}
        return _sozluk(_json_al("https://www.youtube.com/youtubei/v1/next?prettyPrint=false", "www.youtube.com",
                                {"Content-Type": "application/json"}, json.dumps({**baglam, **govde}).encode()))
    jeton = youtube_jetonu(sor({"videoId": no}))
    return youtube_yorumlari(sor({"continuation": jeton})) if jeton else []


# --- TikTok -----------------------------------------------------------------------------------------------
def tiktok_yorumlari(cevap, sahip=""):
    """Saf: yorumlar."""
    return [{"metin": y.get("text") or "", "begeni": sayi(y.get("digg_count")), "yanit": sayi(y.get("reply_comment_total")),
             "sahip": bool(sahip) and str(_sozluk(y.get("user")).get("unique_id") or "").lower() == sahip.lower()}
            for y in _liste(cevap.get("comments"))]


def _tiktok_oku(no, sahip):
    return tiktok_yorumlari(_sozluk(_json_al(
        f"https://www.tiktok.com/api/comment/list/?aid=1988&aweme_id={no}&count={TEPKI_SAYISI}&cursor=0", "www.tiktok.com",
        {"Referer": "https://www.tiktok.com/"})), sahip)


# --- Instagram --------------------------------------------------------------------------------------------
def instagram_kodu(url):
    p = urlsplit(url)
    m = re.match(r"/(?:[\w.]+/)?(?:p|reel|reels|tv)/([\w-]{5,40})", p.path)
    return m.group(1) if m and (p.hostname or "").lower().removeprefix("www.") == "instagram.com" else None


def _bul(x, ad):
    """Saf: iç içe veride adı verilen alanın bütün değerleri."""
    if isinstance(x, dict):
        if ad in x:
            yield x[ad]
        for v in x.values():
            yield from _bul(v, ad)
    elif isinstance(x, list):
        for v in x:
            yield from _bul(v, ad)


def _yorum_dugumleri(x):
    if isinstance(x, dict):
        if "comment_like_count" in x and "text" in x:
            yield x
        for v in x.values():
            yield from _yorum_dugumleri(v)
    elif isinstance(x, list):
        for v in x:
            yield from _yorum_dugumleri(v)


def _gomulu_veriler(html):
    for ham in re.findall(r'<script type="application/json"[^>]*>(.*?)</script>', html or "", re.S):
        if "comment_like_count" in ham:
            try:
                yield json.loads(ham)
            except (ValueError, RecursionError):
                continue


def instagram_yorumlari(veriler, sahip=""):
    """Saf: gönderi sayfasına gömülü veriden (html) ya da çözülmüş cevaplardan (liste) yorumlar; aynı yorum bir kez."""
    sonuc, gorulen = [], set()
    for veri in _gomulu_veriler(veriler) if isinstance(veriler, str) else veriler:
        for y in _yorum_dugumleri(veri):
            kimlik = y.get("pk") or y.get("id") or id(y)
            if kimlik in gorulen:
                continue
            gorulen.add(kimlik)
            kim = str(_sozluk(y.get("user")).get("username") or "").lower()
            sonuc.append({"metin": y.get("text") or "", "begeni": sayi(y.get("comment_like_count")), "yanit": sayi(y.get("child_comment_count")),
                          "sahip": bool(sahip) and kim == sahip.lower()})
    return sonuc


def instagram_devami(veri):
    """Saf: sonraki yorum sayfasının imleci; yoksa None. Sayfada başka listelerin imleci de olabilir, yalnız yorum bağlantısına bakılır."""
    for b in _bul(veri, "comments_connection"):
        sayfa = _sozluk(_sozluk(b).get("page_info"))
        if sayfa.get("has_next_page") and isinstance(sayfa.get("end_cursor"), str):
            return sayfa["end_cursor"]
    return None


def _instagram_ek_sayfalar(html, kod):
    """İlk sayfa en yeni yorumlardır; beğenilenler çoğu zaman eskilerdedir. Sayfanın girişsiz ziyaretçiye açık kendi sorgusuyla en çok
    INSTAGRAM_EK_SAYFA sayfa daha okunur. Ret, giriş duvarı ya da biçim değişikliğinde durur; o ana kadar gelenle yetinilir."""
    veriler = list(_gomulu_veriler(html))
    try:
        jeton = re.search(r'\["LSD",\[\],\{"token":"([\w-]+)"', html).group(1)
        medya = re.search(r'"media_id":"(\d+)"', html).group(1)
        imlec = next((i for i in map(instagram_devami, veriler) if i), None)
        son = time.monotonic() + INSTAGRAM_SURESI
        for _ in range(INSTAGRAM_EK_SAYFA):
            if not imlec or time.monotonic() > son:
                break
            govde = urlencode({"lsd": jeton, "doc_id": INSTAGRAM_SORGU, "variables": json.dumps({"after": imlec, "first": 24, "media_id": medya})})
            cevap = _json_al("https://www.instagram.com/api/graphql", "www.instagram.com", {
                "Content-Type": "application/x-www-form-urlencoded", "X-FB-LSD": jeton, "Origin": "https://www.instagram.com",
                "Referer": f"https://www.instagram.com/p/{kod}/", "Sec-Fetch-Site": "same-origin", "Sec-Fetch-Mode": "cors", "Sec-Fetch-Dest": "empty"},
                govde.encode())
            veriler.append(cevap)
            onceki, imlec = imlec, instagram_devami(cevap)
            if imlec == onceki:
                break
            time.sleep(1)
    except Exception:
        pass
    return veriler


def _instagram_oku(kod, sahip):
    # Sayfa, tarayıcının sayfa açarken gönderdiği başlıklar olmadan yorumsuz bir kabuk olarak geliyor
    with denetli_ac(f"https://www.instagram.com/p/{kod}/", {"User-Agent": TARAYICI, "Accept": "text/html", "Accept-Language": "en-US,en;q=0.9",
                    "Sec-Fetch-Mode": "navigate", "Sec-Fetch-Site": "none", "Sec-Fetch-Dest": "document"}, 30,
                    lambda h: h == "www.instagram.com") as cevap:
        html = cevap.read(CEVAP_SINIRI).decode("utf-8", errors="replace")
    return instagram_yorumlari(_instagram_ek_sayfalar(html, kod), sahip)


# --- Ortak ------------------------------------------------------------------------------------------------
def tepki_ekle(url, bilgi):
    """Yorumları okuyup bilgi["_tepki"]ye ham koyar: {"yer", "yorumlar"} (X'inki tweet okunurken gelir). Ham yorum buradan yalnız
    eleğe (elek.py) gider; analiz modeline ve karta gitmez. Hata fırlatmaz."""
    try:
        if bilgi.get("_tepki"):
            return
        host, yorumlar, yer = (urlsplit(url).hostname or "").lower(), [], ""
        if youtube_no(url) and tepki_acik("youtube"):
            yer, yorumlar = "youtube", _youtube_oku(youtube_no(url))
        elif instagram_kodu(url) and tepki_acik("instagram"):
            yer, yorumlar = "instagram", _instagram_oku(instagram_kodu(url), str(bilgi.get("channel") or ""))
        elif (host == "tiktok.com" or host.endswith(".tiktok.com")) and tepki_acik("tiktok"):
            m = re.search(r"/(?:video|photo)/(\d+)", urlsplit(url).path)
            no = m.group(1) if m else str(bilgi.get("id") or "")  # Kısa bağlantıda numarayı indirme aracı söyler
            if re.fullmatch(r"\d{10,25}", no):
                yer, yorumlar = "tiktok", _tiktok_oku(no, str(bilgi.get("uploader") or ""))
        if yorumlar:
            bilgi["_tepki"] = {"yer": yer, "yorumlar": yorumlar}
    except Exception:
        pass
