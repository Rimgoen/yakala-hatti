"""Sınıflandırma ve türe özel okuyucular: GitHub (API), tweet (fxtwitter), site (headless Chrome)."""
import json
import os
import re
import shutil
import subprocess
import time
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit

from yakala.ortak import Hata, calistir
from yakala.ayar import METIN_SINIRI, MODEL, ayar_oku, site_ekran_sayisi
from yakala.medya import denetli_ac, guvenli_link, indir, metin_yolu, video_platformu
from yakala.gemini import video_oku
from yakala.tepki import (_liste, _sozluk, sahibin_yanitlari, tepki_acik, x_konusmasi, x_tepkileri, x_zinciri,
                           zincir_metni)

# --- Sınıflandırma: gelen bağlantı önce tanınır, sonra türüne göre okunur ----------------------------------
# Eskiden her link önce video diye indiriliyor, inmezse düz metne düşüyordu: canvas ile çizilen bir site
# "Süre: 0 sn" ve boş içerikle karta yazıldı, GitHub deposunun README'si, yıldızı, son commit'i okunmadı. Şimdi önce
# kural tabanlı (modelsiz) tür bulunur, her tür kendi okuyucusuyla derin okunur; okunan yetmiyorsa kart, özet ve istem
# bunu açıkça söyler (model uydurmasın). Açmak: ayarlar.json "siniflandirma": true ya da ortamda YAKALA_SINIFLANDIRMA=1.
# Kapalıyken (anahtar yok ya da false) eski davranış birebir.
GITHUB_AYRILMIS = {"features", "topics", "marketplace", "explore", "settings", "login", "logout", "join", "signup",
                   "sponsors", "collections", "trending", "about", "pricing", "enterprise", "apps", "notifications",
                   "search", "pulls", "issues", "new", "codespaces", "security", "site", "contact", "readme",
                   "customer-stories", "resources", "solutions", "team", "events", "github-copilot"}
CHROME = os.environ.get("YAKALA_CHROME") or "/usr/bin/google-chrome"
KISA_SINIR = 3000  # Tweetteki bağlantı bir seviye derin okunurken metin sınırı
MAKALE_SINIRI = 28000  # Bağlanan tweetteki ya da yazarın kendi zincirindeki X makalesinin sınırı
TWEET_SINIRI = 60000  # Tweetin bütün metni (makale, zincir, bağlantılar, video dökümü); METIN_SINIRI video ve PDF ile ortak, ona yetmez
DERIN_BAGLANTI = 2  # Tweetteki en çok kaç dış bağlantı okunur
CANVAS_NOTU = "canvas/oyun benzeri site; metin az, ekran görüntüsüne dayan"
EKRAN_X, EKRAN_Y = 1400, 900
TWEET_FOTO = 4  # Tweetin kendi görsellerinden en çok kaçı tek resimde birleşir
FOTO_SINIRI = 15_000_000  # Tek görsel indirme sınırı (bayt)
MAKALE_GORSEL = 8  # X makalesinin görsellerinden (kapak + gövde) en çok kaçı okunur; 4'erli tek resimlerde
GITHUB_SAYFA = 3  # Kuruluş/kullanıcı depoları: en çok 3 sayfa (300 depo)
VIDEO_DOKUM_SINIRI = 12000  # Tweetteki bağlantılı videonun dökümünden modele giden en çok karakter


def _host(url):
    return (urlsplit(url).hostname or "").lower().removeprefix("www.").removeprefix("mobile.").removeprefix("m.")


def github_parca(url):
    """github.com/<sahip>[/<depo>] → (sahip, depo ya da None). GitHub'ın kendi sayfaları ve garip adlar None."""
    if _host(url) != "github.com":
        return None
    parcalar = [p for p in urlsplit(url).path.split("/") if p]
    if parcalar[:1] == ["orgs"]:
        parcalar = parcalar[1:2]
    if not parcalar or parcalar[0].lower() in GITHUB_AYRILMIS or not re.fullmatch(r"[A-Za-z0-9-]{1,39}", parcalar[0]):
        return None
    depo = parcalar[1].removesuffix(".git") if len(parcalar) > 1 else None
    if depo is not None and not re.fullmatch(r"[A-Za-z0-9._-]{1,100}", depo):
        return None
    return parcalar[0], depo


def tweet_no(url):
    """Saf: tweetin numarası ya da None. Makale adresi (x.com/<hesap>/article/<no>) de tweet sayılır: makale bir tweetin içinde
    durur. x.com/i/article/<no> makalenin kendi numarasıdır, tweete çevrilemez; o site olarak kalır."""
    if _host(url) not in ("x.com", "twitter.com"):
        return None
    m = re.search(r"/status(?:es)?/(\d+)", urlsplit(url).path) or re.match(r"/(?!i/)\w{1,15}/article/(\d+)", urlsplit(url).path)
    return m.group(1) if m else None


def siniflandir(url):
    """Kural tabanlı, modelsiz: video | github | tweet | site. Instagram /p/ video sayılır (önce indir, inmezse metin)."""
    if github_parca(url):
        return "github"
    if tweet_no(url):
        return "tweet"
    if video_platformu(url):
        return "video"
    return "site"


# --- GitHub okuyucu -------------------------------------------------------------------------------------
def github_api(yol, ham=False):
    """`gh api <yol>`; gh yoksa ya da hata verirse api.github.com (urllib, anahtarsız). Olmazsa None."""
    basliklar = ["-H", "Accept: application/vnd.github.raw"] if ham else []
    try:
        r = subprocess.run(["gh", "api", *basliklar, yol], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=60, stdin=subprocess.DEVNULL)
        if r.returncode == 0:
            return r.stdout if ham else json.loads(r.stdout)
    except (OSError, subprocess.SubprocessError, ValueError):
        pass
    import urllib.request
    try:
        istek = urllib.request.Request("https://api.github.com/" + yol, headers={
            "Accept": "application/vnd.github.raw" if ham else "application/vnd.github+json", "User-Agent": "yakala"})
        with urllib.request.urlopen(istek, timeout=30) as cevap:
            govde = cevap.read().decode("utf-8", errors="replace")
        return govde if ham else json.loads(govde)
    except Exception:
        return None


def github_metni(repo, readme, commitler, surumler, tarih, sinir=METIN_SINIRI):
    """Saf: depo API cevaplarından modele gidecek düz blok."""
    lisans = repo.get("license") or {}
    satirlar = [
        f"Depo bilgileri (GitHub API, {tarih})",
        f"Depo: {repo.get('full_name')}",
        f"Açıklama: {repo.get('description') or '(yok)'}",
        f"Yıldız: {repo.get('stargazers_count', '?')} · Çatal: {repo.get('forks_count', '?')} · "
        f"Açık konu: {repo.get('open_issues_count', '?')}",
        f"Oluşturulma: {(repo.get('created_at') or '?')[:10]} · Son push: {(repo.get('pushed_at') or '?')[:10]}",
        f"Arşivli: {'evet' if repo.get('archived') else 'hayır'}",
        f"Lisans: {lisans.get('spdx_id') or lisans.get('name') or 'yok'}",
        f"Konular: {', '.join(repo.get('topics') or []) or '(yok)'}",
        f"Ana dal: {repo.get('default_branch') or '?'} · Dil: {repo.get('language') or '?'}",
    ]
    if repo.get("homepage"):
        satirlar.append(f"Ana sayfa: {repo['homepage']}")
    satirlar.append("\nSon commitler:")
    for c in (commitler if isinstance(commitler, list) else [])[:5]:
        ic = c.get("commit") or {}
        baslik = (ic.get("message") or "").splitlines()[0][:150] if ic.get("message") else "?"
        satirlar.append(f"- {((ic.get('author') or {}).get('date') or '?')[:10]} · {baslik}")
    if not isinstance(commitler, list) or not commitler:
        satirlar.append("- (okunamadı)")
    satirlar.append("\nSon sürümler:")
    for s in (surumler if isinstance(surumler, list) else [])[:3]:
        satirlar.append(f"- {s.get('name') or s.get('tag_name') or '?'} ({s.get('tag_name') or '?'}) · "
                        f"{(s.get('published_at') or '?')[:10]}")
    if not isinstance(surumler, list) or not surumler:
        satirlar.append("- (sürüm yok)")
    blok = "\n".join(satirlar)
    readme = (readme or "").strip()
    kalan = max(0, sinir - len(blok) - 20)
    return blok + "\n\nREADME:\n" + (readme[:kalan] if readme else "(README yok ya da okunamadı)")


def github_hesap_metni(hesap, depolar, tarih):
    """Saf: kuruluş/kullanıcı linki için hesap bilgisi + yıldıza göre ilk 10 depo."""
    satirlar = [f"Hesap bilgileri (GitHub API, {tarih})",
                f"Hesap: {hesap.get('login')} ({hesap.get('type') or '?'}) · Ad: {hesap.get('name') or '-'}",
                f"Açıklama: {hesap.get('description') or hesap.get('bio') or '(yok)'}",
                f"Herkese açık depo: {hesap.get('public_repos', '?')} · Site: {hesap.get('blog') or '-'}",
                "\nYıldıza göre ilk 10 depo:"]
    sirali = sorted((d for d in depolar if isinstance(d, dict)), key=lambda d: d.get("stargazers_count") or 0, reverse=True)
    for d in sirali[:10]:
        satirlar.append(f"- {d.get('name')} ★{d.get('stargazers_count', 0)} · son push {(d.get('pushed_at') or '?')[:10]}"
                        f"{' · arşivli' if d.get('archived') else ''} · {d.get('description') or '-'}")
    if not sirali:
        satirlar.append("- (depo okunamadı)")
    return "\n".join(satirlar)


def github_depolari(sahip, sayfa_siniri=GITHUB_SAYFA):
    """Hesabın depoları, sayfa sayfa (100'lük), en çok `sayfa_siniri` sayfa (17.12: 100'den çok depolu kuruluşta
    yıldızı yüksek depo ilk sayfada olmayabilir). Eksik sayfa gelince durur."""
    depolar = []
    for sayfa in range(1, sayfa_siniri + 1):
        parca = github_api(f"users/{sahip}/repos?per_page=100&type=owner&page={sayfa}")
        if not isinstance(parca, list):
            break
        depolar += parca
        if len(parca) < 100:
            break
    return depolar


def github_oku(url, kisa=False):
    """(metin, bilgi, None). Depo okunamazsa Hata: çağıran site okuyucusuna düşer."""
    sahip, depo = github_parca(url)
    tarih = time.strftime("%Y-%m-%d")
    if depo:
        repo = github_api(f"repos/{sahip}/{depo}")
        if not isinstance(repo, dict) or not repo.get("full_name"):
            raise Hata("github", f"{sahip}/{depo} okunamadı (özel depo, yanlış ad ya da API sınırı)")
        tam = repo["full_name"]
        metin = github_metni(repo, github_api(f"repos/{tam}/readme", ham=True), github_api(f"repos/{tam}/commits?per_page=5"),
                             github_api(f"repos/{tam}/releases?per_page=3"), tarih, KISA_SINIR if kisa else METIN_SINIRI)
        aciklama = f"{tam}: {repo.get('description')}" if repo.get("description") else tam
        return metin, {"description": aciklama, "title": tam, "uploader": (repo.get("owner") or {}).get("login") or sahip,
                       "_araclar": "GitHub API"}, None
    hesap = github_api(f"users/{sahip}")
    if not isinstance(hesap, dict) or not hesap.get("login"):
        raise Hata("github", f"{sahip} hesabı okunamadı")
    depolar = github_depolari(sahip)
    metin = github_hesap_metni(hesap, depolar, tarih)
    aciklama = f"{hesap['login']}: {hesap.get('description') or hesap.get('bio') or 'GitHub hesabı'}"
    return metin, {"description": aciklama, "title": hesap["login"], "uploader": hesap["login"], "_araclar": "GitHub API"}, None


# --- Site okuyucu (headless Chrome) ------------------------------------------------------------------------
def _gizli_mi(etiket, nitelikler):
    """Sınırlar (17.12): ekranda görünmeyen öğe mi? hidden, aria-hidden="true", style'da display:none ya da
    visibility:hidden, açık olmayan <dialog>. Kapalı menü ve pencere metni modele 'sayfada yazıyor' diye gitmesin."""
    n = {ad.lower(): (deger or "") for ad, deger in nitelikler}
    if "hidden" in n or "data-yakala-gizli" in n or n.get("aria-hidden", "").strip().lower() == "true":
        return True
    stil = re.sub(r"\s+", "", n.get("style", "").lower())
    if "display:none" in stil or "visibility:hidden" in stil:
        return True
    return etiket == "dialog" and "open" not in n


class _GorunurMetin(HTMLParser):
    ATLA = {"script", "style", "noscript", "template", "svg", "head"}
    BLOK = {"p", "div", "br", "li", "h1", "h2", "h3", "h4", "h5", "h6", "section", "article", "tr", "header",
            "footer", "nav", "main", "aside", "ul", "ol", "table", "blockquote", "pre", "button", "a"}
    # Kapanış etiketi olmayan öğeler: atlanan alt ağacın derinlik sayacını bozmasın
    BOS = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.derinlik, self.parcalar, self.baslik, self.baslikta = 0, [], "", False

    def handle_starttag(self, etiket, nitelikler):
        if etiket == "title":
            self.baslikta = True
        if etiket in self.BOS:
            if etiket == "br" and not self.derinlik:
                self.parcalar.append("\n")
            return
        if self.derinlik:  # Atlanan alt ağacın içindeyiz: yalnız derinlik sayılır (Chrome DOM'u iyi biçimli)
            self.derinlik += 1
        elif etiket in self.ATLA or _gizli_mi(etiket, nitelikler):
            self.derinlik = 1
        elif etiket in self.BLOK:
            self.parcalar.append("\n")

    def handle_endtag(self, etiket):
        if etiket == "title":
            self.baslikta = False
        if etiket in self.BOS:
            return
        if self.derinlik:
            self.derinlik -= 1
        elif etiket in self.BLOK:
            self.parcalar.append("\n")

    def handle_data(self, veri):
        if self.baslikta:
            self.baslik += veri
        elif not self.derinlik:
            self.parcalar.append(veri)


def gorunur_metin(dom):
    """Saf: JS sonrası DOM'dan görünür metin (script/style/head atılır) ve sayfa başlığı → (metin, başlık)."""
    ayristirici = _GorunurMetin()
    try:
        ayristirici.feed(dom or "")
        ayristirici.close()
    except Exception:
        pass
    satirlar, onceki = [], None
    for satir in "".join(ayristirici.parcalar).splitlines():
        satir = re.sub(r"\s+", " ", satir).strip()
        if satir and satir != onceki:
            satirlar.append(satir)
            onceki = satir
    return "\n".join(satirlar), re.sub(r"\s+", " ", ayristirici.baslik).strip()


def ek_ekran_konumlari(yukseklik, adet, ekran=EKRAN_Y):
    """Saf: ilk ekrandan sonra çekilecek görüntülerin kaydırma konumları (piksel). Sayfa 1,5 ekrandan kısaysa
    (canvas/oyun sayfası, kaydırma yok) boş. Tek ek görüntü sayfanın ortasından alınır, ilk ekranla çakışmasın diye
    en az ikinci ekrandan başlar; fazlası sayfaya eşit yayılır."""
    if adet <= 1 or not yukseklik or yukseklik <= 1.5 * ekran:
        return []
    son = yukseklik - ekran
    konumlar = []
    for k in range(1, adet):
        y = min(son, max(k * ekran, round(k * yukseklik / adet - ekran / 2)))
        if y > (konumlar[-1] if konumlar else 0):
            konumlar.append(y)
    return konumlar


# Boru yolunda DOM alınmadan önce: tarayıcıya göre görünmeyen (display:none, visibility:hidden, opacity:0; CSS sınıfıyla
# da olsa) her öğeye data-yakala-gizli konur, _gizli_mi onu atar. display:contents kutusuz ama çocukları görünür: atlanır.
GIZLI_ISARETLE = ("(() => { let n = 0; for (const e of document.querySelectorAll('body *')) { "
                  "if (!e.checkVisibility || getComputedStyle(e).display === 'contents') continue; "
                  "if (!e.checkVisibility({visibilityProperty: true, opacityProperty: true})) "
                  "{ e.setAttribute('data-yakala-gizli', '1'); n++; } } return n; })()")


class _ChromeBoru:
    """Sınırlar (17.12): Chrome'u --remote-debugging-pipe ile sürer (ağ portu açılmaz; komutlar 3. ve 4. dosya
    tanıtıcısından, sonu \\0 olan JSON). Yalnız Linux; Windows'ta kullanılmaz, eski komut satırı yolu sürer."""

    def __init__(self, klasor):
        import fcntl
        self.r_komut, self.w_komut = os.pipe()  # biz yazarız, Chrome 3'ten okur
        self.r_cevap, self.w_cevap = os.pipe()  # Chrome 4'e yazar, biz okuruz
        r, w = self.r_komut, self.w_cevap

        def hazirla():  # çocukta: tanıtıcıları 3 ve 4'e taşı (önce 10'un üstüne, çakışmasın)
            a, b = fcntl.fcntl(r, fcntl.F_DUPFD, 10), fcntl.fcntl(w, fcntl.F_DUPFD, 10)
            os.dup2(a, 3)
            os.dup2(b, 4)

        self.surec = subprocess.Popen(
            [CHROME, "--headless=new", "--no-sandbox", "--disable-gpu", "--hide-scrollbars",
             f"--window-size={EKRAN_X},{EKRAN_Y}", f"--user-data-dir={klasor / '.chrome'}", "--remote-debugging-pipe",
             "about:blank"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            close_fds=False, preexec_fn=hazirla)
        os.close(self.r_komut)
        os.close(self.w_cevap)
        self.no, self.tampon, self.olaylar, self.oturum = 0, b"", [], None

    def _oku(self, son):
        import select
        while b"\0" not in self.tampon:
            kalan = son - time.time()
            if kalan <= 0 or not select.select([self.r_cevap], [], [], kalan)[0]:
                raise TimeoutError("Chrome cevap vermedi")
            parca = os.read(self.r_cevap, 1 << 20)
            if not parca:
                raise EOFError("Chrome kapandı")
            self.tampon += parca
        ileti, self.tampon = self.tampon.split(b"\0", 1)
        return json.loads(ileti)

    def komut(self, yontem, sure=30, **parametre):
        self.no += 1
        ileti = {"id": self.no, "method": yontem, "params": parametre}
        if self.oturum:
            ileti["sessionId"] = self.oturum
        os.write(self.w_komut, json.dumps(ileti).encode() + b"\0")
        son = time.time() + sure
        while True:
            cevap = self._oku(son)
            if cevap.get("id") == self.no:
                if "error" in cevap:
                    raise RuntimeError(f"{yontem}: {cevap['error']}")
                return cevap.get("result") or {}
            self.olaylar.append(cevap.get("method"))

    def olay_bekle(self, yontem, sure):
        son = time.time() + sure
        while yontem not in self.olaylar:
            self.olaylar.append(self._oku(son).get("method"))

    def kapat(self):
        try:
            self.oturum = None
            self.komut("Browser.close", sure=5)
        except Exception:
            pass
        try:
            self.surec.wait(10)
        except subprocess.TimeoutExpired:
            self.surec.kill()
        for fd in (self.w_komut, self.r_cevap):
            try:
                os.close(fd)
            except OSError:
                pass


def _boru_ile_oku(url, klasor, ekran):
    """(dom, [png yolları]) ya da olmazsa None. İlk ekran her zaman; sayfa uzunsa ek görüntüler (ek_ekran_konumlari)."""
    if os.name == "nt" or not Path(CHROME).is_file():
        return None
    import base64
    try:
        cr = _ChromeBoru(klasor)
    except (OSError, subprocess.SubprocessError, ImportError):
        return None
    try:
        hedef = next(h for h in cr.komut("Target.getTargets")["targetInfos"] if h.get("type") == "page")
        cr.oturum = cr.komut("Target.attachToTarget", targetId=hedef["targetId"], flatten=True)["sessionId"]
        cr.komut("Emulation.setDeviceMetricsOverride", width=EKRAN_X, height=EKRAN_Y, deviceScaleFactor=1, mobile=False)
        cr.komut("Page.enable")
        cr.olaylar.clear()
        cr.komut("Page.navigate", url=url)
        try:
            cr.olay_bekle("Page.loadEventFired", 45)
        except TimeoutError:
            pass  # Yükleme bitmese de görünen çekilir (eski --virtual-time-budget da böyleydi)
        time.sleep(3)  # JS'in sayfayı çizmesi için

        def degerlendir(ifade):
            return (cr.komut("Runtime.evaluate", expression=ifade, returnByValue=True).get("result") or {}).get("value")

        yukseklik = degerlendir("Math.max(document.documentElement.scrollHeight, document.body ? "
                                "document.body.scrollHeight : 0)") or 0
        pngler = []
        for i, y in enumerate([0] + ek_ekran_konumlari(yukseklik, ekran)):
            if y:
                degerlendir(f"window.scrollTo(0, {int(y)})")
                time.sleep(1)  # tembel yüklenen görseller
            veri = cr.komut("Page.captureScreenshot", sure=60, format="png").get("data")
            if not veri:
                break
            yol = klasor / ("site.png" if i == 0 else f"site{i + 1}.png")
            yol.write_bytes(base64.b64decode(veri))
            pngler.append(yol)
        try:  # CSS sınıfıyla gizlenen menü/pencere: tarayıcının kendi görünürlük hesabıyla işaretlenir
            degerlendir(GIZLI_ISARETLE)
        except Exception:
            pass
        dom = degerlendir("document.documentElement.outerHTML") or ""
        return dom, pngler
    except Exception:
        return None
    finally:
        cr.kapat()


def chrome_oku(url, klasor, ekran=1):
    """headless Chrome: (görünür metin, dom, ilk ekran görüntüsü ya da None, başlık). Hata fırlatmaz. Ek görüntüler
    (site2.png...) klasöre yazılır; en çok `ekran` adet. Boru yolu düşerse eski tek görüntülü komut satırı yolu."""
    boru = _boru_ile_oku(url, klasor, ekran)
    shutil.rmtree(klasor / ".chrome", ignore_errors=True)
    if boru and (boru[0] or boru[1]):
        dom, pngler = boru
        metin, baslik = gorunur_metin(dom)
        return metin, dom, (pngler[0] if pngler else None), baslik
    ortak = [CHROME, "--headless=new", "--no-sandbox", "--disable-gpu", "--hide-scrollbars", "--window-size=1400,900",
             "--virtual-time-budget=8000", f"--user-data-dir={klasor / '.chrome'}"]
    png = klasor / "site.png"
    try:
        subprocess.run(ortak + [f"--screenshot={png}", url], capture_output=True, timeout=90, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        pass
    dom = ""
    try:
        r = subprocess.run(ortak + ["--dump-dom", url], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=90, stdin=subprocess.DEVNULL)
        if r.returncode == 0:
            dom = r.stdout or ""
    except (OSError, subprocess.SubprocessError):
        pass
    shutil.rmtree(klasor / ".chrome", ignore_errors=True)
    metin, baslik = gorunur_metin(dom)
    return metin, dom, (png if png.is_file() and png.stat().st_size > 0 else None), baslik


def site_oku(url, klasor, kuru, kisa=False):
    """(metin, bilgi, ekran görüntüsü ya da None). Önce eski metin yolu (kuru ve kısa kipte atlanır: vault'ta kart
    açar), sonra Chrome. Metin yolu düşse de Chrome bir şey aldıysa sürer."""
    metin, bilgi, notlar = "", None, []
    if not (kuru or kisa):
        try:
            metin, bilgi = metin_yolu(url)
        except Hata as e:
            notlar.append(f"metin yolu: {e}")
    gorunur, dom, png, baslik = chrome_oku(url, klasor, 1 if kisa else site_ekran_sayisi())
    if not metin and not gorunur and not png:
        raise Hata("metin", "sayfa okunamadı: " + ("; ".join(notlar) or "Chrome sayfayı açamadı"))
    if gorunur and len(metin) < 2000:  # Metin yolu iyi okuduysa (makale) Chrome metni tekrar olur
        blok = f"Sayfanın tarayıcıdaki görünür metni (headless Chrome, JS sonrası):\n{gorunur}"
        metin = f"{metin}\n\n{blok}" if metin else blok
    bilgi = bilgi or {"description": baslik or gorunur[:200] or url, "uploader": _host(url)}
    if baslik:
        bilgi.setdefault("title", baslik)
    bilgi["_araclar"] = ("headless Chrome" if (kuru or kisa) else "beyin.py metin, headless Chrome")
    if "<canvas" in dom.lower() and len(gorunur) < 300:
        bilgi["_site_notu"] = CANVAS_NOTU
    if _host(url) in ("x.com", "twitter.com") and "/article/" in urlsplit(url).path:  # Giriş duvarı: görüntü hata sayfasıdır
        bilgi["_eksik"] = "X makalesinin bu adresi giriş istiyor; makaleyi taşıyan tweetin bağlantısını at"
    bilgi["_site_gorsel"] = site_gorsel_sayisi(klasor) if png else 0  # Ölçüm: fayda/maliyet sonra tartılsın
    return metin[:KISA_SINIR if kisa else METIN_SINIRI], bilgi, png


def site_gorsel_sayisi(klasor):
    """site.png + site2.png, site3.png... (ara vermeden) kaç tane."""
    n = 1 if (klasor / "site.png").is_file() else 0
    while n and (klasor / f"site{n + 1}.png").is_file():
        n += 1
    return n


# --- Tweet okuyucu --------------------------------------------------------------------------------------
# Girişli tarayıcıyla profil okumak sunucuda ve tek tweet için uygun değil. Tek tweet girişsiz fxtwitter API'sinden
# okunur; düşerse eski metin yoluna (beyin.py) dönülür.
def metni_kes(metin, sinir):
    """Saf: sınırı aşan metni keser ve kesildiğini sonuna yazar (satır sınıra dahil). Kesilmiş metni yeniden kesmek satırı korur."""
    if len(metin) <= sinir:
        return metin
    son = f"\n(metin burada kesildi: {sinir} karakter sınırı aşıldı, devamı okunmadı)"
    return metin[:sinir - len(son)] + son


def yazilabilir(x):
    """Saf: ağdan gelen verideki yarım emojiler (tek kalmış surrogate) "?" olur; yoksa metin UTF-8'e yazılamaz ve kart düşer."""
    if isinstance(x, str):
        return x.encode("utf-16", "surrogatepass").decode("utf-16", "replace").replace("\ufffd", "?") if re.search("[\ud800-\udfff]", x) else x
    if isinstance(x, dict):
        return {yazilabilir(k): yazilabilir(v) for k, v in x.items()}
    return [yazilabilir(v) for v in x] if isinstance(x, list) else x


def tweet_duzelt(t):
    """Saf: hizmet biçimi değiştirirse beklenmeyen türdeki alan yok sayılır, tweetin geri kalanı okunur. None → None."""
    if not isinstance(t, dict):
        return None
    t = yazilabilir(t)
    for ad in ("author", "media", "raw_text", "article", "quote"):
        if ad in t and not isinstance(t[ad], dict):
            t[ad] = None
    if not isinstance(t.get("text"), str):
        t["text"] = ""
    if t.get("media"):
        t["media"] = {**t["media"], **{ad: _liste(t["media"].get(ad)) for ad in ("photos", "videos")}}
    if t.get("quote"):
        t["quote"] = tweet_duzelt(t["quote"])
    return t


def tweet_verisi(url):
    """api.fxtwitter.com'dan tweet sözlüğü; olmazsa None."""
    import urllib.request
    parcalar = [p for p in urlsplit(url).path.split("/") if p]
    no = tweet_no(url)
    if not no:
        return None
    kullanici = parcalar[0] if parcalar and re.fullmatch(r"\w{1,15}", parcalar[0]) else "i"
    try:
        istek = urllib.request.Request(f"https://api.fxtwitter.com/{kullanici}/status/{no}",
                                       headers={"User-Agent": "yakala"})
        with urllib.request.urlopen(istek, timeout=30) as cevap:
            veri = json.loads(cevap.read().decode("utf-8", errors="replace"))
        return veri.get("tweet") if isinstance(veri.get("tweet"), dict) else None
    except Exception:
        return None


MAKALE_BICIM = {"header-one": "### ", "header-two": "### ", "header-three": "#### ", "unordered-list-item": "- ",
                "blockquote": "> "}


def _makale_blogu(blok, varlik, sira=0):
    """Saf: makalenin tek bloğu; başlık ve liste işaretiyle (`sira`: numaralı listedeki sırası). Bağlantı adresi yazının yanına,
    gömülü kod, tweet ve görsel alt yazısı yerine konur (bunlar metinde değil, bloğun gösterdiği varlıkta durur)."""
    metin, ekler = (blok.get("text") or "").strip(), []
    for a in blok.get("entityRanges") or []:
        v = varlik.get(str(a.get("key"))) if isinstance(a, dict) else None
        veri = _sozluk(_sozluk(v).get("data"))
        if veri.get("markdown"):
            ekler.append(str(veri["markdown"]).strip())
        elif veri.get("tweetId"):
            ekler.append(f"(gömülü tweet: https://x.com/i/status/{veri['tweetId']})")
        elif str(veri.get("url") or "").startswith("https://") and veri["url"] not in metin:
            ekler.append(f"({veri['url']})")
        if isinstance(veri.get("caption"), str) and veri["caption"].strip():
            ekler.append(f"(görsel alt yazısı: {veri['caption'].strip()})")
    isaret = f"{sira}. " if sira else MAKALE_BICIM.get(blok.get("type"), "")
    return (isaret if metin else "") + " ".join(([metin] if metin else []) + ekler)


def _makale_govdesi(bloklar, varlik):
    """Saf: blokların metni. Biçimi bozuk blok düz metniyle kalır, metni de yoksa atlanır. Numaralı liste her derinlikte kendi
    sırasını tutar; araya liste olmayan bir blok girince baştan başlar."""
    satirlar, sayac = [], {}
    for b in _liste(bloklar):
        tur, derinlik = str(b.get("type")), b.get("depth") if type(b.get("depth")) is int else 0
        numarali = tur == "ordered-list-item"
        sayac = {d: n for d, n in sayac.items() if tur.endswith("-list-item") and (d < derinlik or d == derinlik and numarali)}
        if numarali:
            sayac[derinlik] = sayac.get(derinlik, 0) + 1
        try:
            satirlar.append(_makale_blogu(b, varlik, sayac[derinlik] if numarali else 0))
        except Exception:
            satirlar.append(b["text"].strip() if isinstance(b.get("text"), str) else "")
    return "\n".join(s for s in satirlar if s)


def _makale_metni(makale):
    if not isinstance(makale, dict):
        return ""
    icerik = makale.get("content") if isinstance(makale.get("content"), dict) else {}
    varlik = icerik.get("entityMap") or {}  # X bazen liste, bazen sözlük veriyor
    if isinstance(varlik, list):
        varlik = {str(v.get("key")): v.get("value") for v in varlik if isinstance(v, dict)}
    govde = _makale_govdesi(icerik.get("blocks"), _sozluk(varlik))
    return "\n".join(p for p in (f"Başlık: {makale.get('title')}" if makale.get("title") else "",
                                 govde or str(makale.get("preview_text") or "")) if p)


def tweet_baglantilari(t, alintidan=True):
    """Saf: tweetteki (ve `alintidan` ise alıntıdaki) bağlantılar, sırayla, tekrarsız. t.co ve X'in kendi sayfaları (makale, profil,
    tweetin kendi fotoğrafı) atılır; başka bir tweete bağlantı (17.12) x.com/<kullanıcı>/status/<no> olarak kalır.
    Tweetin kendisi ve alıntıladığı tweet zaten okunduğu için onlar atılır."""
    adaylar = []
    alinti = t.get("quote") if isinstance(t.get("quote"), dict) else {}
    bilinen = {str(t.get("id") or ""), str(alinti.get("id") or "")} - {""}
    for kaynak in (t, alinti) if alintidan else (t,):
        for f in _liste(_sozluk(kaynak.get("raw_text")).get("facets")):
            if f.get("type") == "url":
                adaylar.append(str(f.get("replacement") or f.get("expanded") or f.get("url") or ""))
        adaylar += re.findall(r"https?://[^\s)\]]+", kaynak["text"] if isinstance(kaynak.get("text"), str) else "")
    sonuc = []
    for a in adaylar:
        a = a.rstrip(".,;:!?…\"'”’»`")
        try:
            if not a.startswith("https://") or not _host(a):
                continue
        except ValueError:  # "https://[..." gibi adres sayılmayan yazı
            continue
        if _host(a) in ("x.com", "twitter.com"):
            m = re.match(r"/(\w{1,15})/(?:status(?:es)?|article)/(\d+)", urlsplit(a).path)
            if not m or m.group(2) in bilinen or m.group(1) == "i":
                continue
            a = f"https://x.com/{m.group(1)}/status/{m.group(2)}"
        elif _host(a) == "t.co":
            continue
        if a not in sonuc:
            sonuc.append(a)
    return sonuc


def tweet_fotolari(t, sinir=TWEET_FOTO):
    """Saf: tweetin kendi fotoğraflarının (fxtwitter media.photos) adresleri, en çok `sinir`, 'large' boyutta
    (orijinal 4096 px olabilir; model zaten küçültür). Yalnız twimg.com."""
    sonuc = []
    for f in ((t.get("media") or {}).get("photos") or []):
        adres = str(f.get("url") or "") if isinstance(f, dict) else ""
        if re.match(r"https://([\w-]+\.)*twimg\.com/", adres):
            sonuc.append(adres.split("?")[0] + "?name=large")
    return sonuc[:sinir]


def makale_gorsel_acik():
    """ayarlar.json "makale_gorsel" (yoksa kapalı: X makalesinin yalnız metni okunur)."""
    return ayar_oku("makale_gorsel", False) is True


def makale_gorselleri(t, sinir=MAKALE_GORSEL):
    """Saf: tweetteki (yoksa alıntıladığı tweetteki) X makalesinin kapak ve gövde görselleri, sırayla, tekrarsız. Yalnız twimg.com."""
    alinti = t.get("quote") if isinstance(t.get("quote"), dict) else {}
    makale = next((x["article"] for x in (t, alinti) if isinstance(x.get("article"), dict)), {})
    sonuc = []
    for oge in [makale.get("cover_media")] + (makale.get("media_entities") if isinstance(makale.get("media_entities"), list) else []):
        adres = str(_sozluk(_sozluk(oge).get("media_info")).get("original_img_url") or "")
        if re.match(r"https://([\w-]+\.)*twimg\.com/", adres):
            adres = adres.split("?")[0] + "?name=large"
            if adres not in sonuc:
                sonuc.append(adres)
    return sonuc[:sinir]


def foto_komutu(girdiler, cikti, hucre=EKRAN_X // 2):
    """Saf: 1-4 görseli tek resme dizen ffmpeg komutu. Tek görsel uzun kenarı ≤1400 px'e küçülür; 2 görsel yan yana
    (1400x700), 3-4 görsel 2x2 (1400x1400). Her hücre en-boy oranı korunarak sığdırılır, boşluk beyaz."""
    komut = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y"]
    for g in girdiler:
        komut += ["-i", str(g)]
    n = len(girdiler)
    if n == 1:
        komut += ["-vf", f"scale=w='min({2 * hucre},iw)':h='min({2 * hucre},ih)':force_original_aspect_ratio=decrease"]
    else:
        suzgec = ";".join(f"[{i}:v]scale={hucre}:{hucre}:force_original_aspect_ratio=decrease,"
                          f"pad={hucre}:{hucre}:(ow-iw)/2:(oh-ih)/2:color=white,setsar=1[v{i}]" for i in range(n))
        girisler = "".join(f"[v{i}]" for i in range(n))
        if n == 2:
            suzgec += f";{girisler}hstack=inputs=2[o]"
        else:
            yerler = ["0_0", f"{hucre}_0", f"0_{hucre}", f"{hucre}_{hucre}"][:n]
            suzgec += f";{girisler}xstack=inputs={n}:layout={'|'.join(yerler)}:fill=white[o]"
        komut += ["-filter_complex", suzgec, "-map", "[o]"]
    return komut + ["-frames:v", "1", "-q:v", "3", str(cikti)]


def fotolari_birlestir(adresler, klasor, ad="foto"):
    """Tweet görsellerini indirip tek <ad>.jpg yapar; indirilemeyen atlanır. Olmazsa None (hata fırlatmaz)."""
    inen = []
    for i, adres in enumerate(adresler):
        yol = klasor / f"{ad}_{i + 1}.jpg"
        try:
            with denetli_ac(adres, izinli=lambda h: h == "twimg.com" or h.endswith(".twimg.com")) as cevap:
                veri = cevap.read(FOTO_SINIRI + 1)
            if 0 < len(veri) <= FOTO_SINIRI:
                yol.write_bytes(veri)
                inen.append(yol)
        except Exception:
            continue
    if not inen:
        return None
    cikti = klasor / f"{ad}.jpg"
    try:
        calistir(foto_komutu(inen, cikti), "foto", 120)
    except Hata:
        return None
    return cikti if cikti.is_file() else None


def tweet_metni(t):
    """Saf: fxtwitter tweet sözlüğünden düz metin (yazar, metin, sayılar, alıntı, makale, topluluk notu, medya)."""
    yazar = t.get("author") or {}
    satirlar = [f"Tweet (fxtwitter API): {yazar.get('name') or '?'} @{yazar.get('screen_name') or '?'} · {t.get('created_at') or '?'}",
                t.get("text") or "(metin yok)",
                f"Beğeni: {t.get('likes', '?')} · Yeniden paylaşım: {t.get('retweets', '?')} · Yanıt: {t.get('replies', '?')}"
                f" · Görüntülenme: {t.get('views') if t.get('views') is not None else '?'}"]
    if t.get("replying_to"):
        satirlar.append(f"Yanıt verdiği: @{t['replying_to']}")
    medya = t.get("media") or {}
    if medya.get("photos") or medya.get("videos"):
        satirlar.append(f"Medya: {len(medya.get('photos') or [])} fotoğraf, {len(medya.get('videos') or [])} video")
    makale = _makale_metni(t.get("article"))
    if makale:
        satirlar.append(f"\nMakale (X makalesi):\n{makale}")
    alinti = t.get("quote")
    if isinstance(alinti, dict):
        ay = alinti.get("author") or {}
        satirlar.append(f"\nAlıntıladığı tweet (@{ay.get('screen_name') or '?'}, {alinti.get('created_at') or '?'}):\n"
                        f"{alinti.get('text') or '(metin yok)'}")
        if _makale_metni(alinti.get("article")):
            satirlar.append(f"Alıntıdaki makale:\n{_makale_metni(alinti.get('article'))}")
    notu = t.get("community_note")
    if notu:
        satirlar.append(f"\nTopluluk notu: {notu.get('text') if isinstance(notu, dict) else notu}")
    baglantilar = tweet_baglantilari(t)
    if baglantilar:
        satirlar.append("\nBağlantılar: " + " · ".join(baglantilar))
    return "\n".join(satirlar)


def derin_oku(baglantilar, klasor, kuru, video_hakki=False):
    """Tweetteki bağlantılar için bir seviye derin: (ek metin, ilk site ekran görüntüsü ya da None, video ya da None).
    Sınırlar (17.12): bağlantı başka tweetse fxtwitter ile (onun bağlantılarına inilmez); videoysa ve `video_hakki`
    varsa (tweetin kendi videosu yoksa) eski video yolu bir kez çalışır: indir (süre sınırı aynı) + döküm + kareler +
    Gemini, dosyalar ana klasöre (pano.jpg...). Video sözlüğü: pano, sure, gemini."""
    bloklar, ilk_png, video = [], None, None
    for i, bag in enumerate(baglantilar[:DERIN_BAGLANTI]):
        tur = "?"
        try:
            bag = guvenli_link(bag)
            tur = siniflandir(bag)
            if tur == "github":
                metin, _, _ = github_oku(bag, kisa=True)
            elif tur == "tweet":
                t2 = tweet_duzelt(tweet_verisi(bag))
                if t2 is None:
                    raise Hata("tweet", "fxtwitter okuyamadı")
                makaleli = t2.get("article") or (t2.get("quote") or {}).get("article")  # Makale kısa kesilirse işe yaramaz
                metin = metni_kes(tweet_metni(t2), MAKALE_SINIRI) if makaleli else tweet_metni(t2)[:KISA_SINIR]
            elif tur == "video" and video_hakki and video is None:
                dosya, vbilgi = indir(bag, klasor)
                dokum, sure, pano = video_oku(bag, dosya, vbilgi, klasor)
                video = {"pano": pano, "sure": sure, "gemini": vbilgi.get("_gemini")}
                baslik = vbilgi.get("title") or vbilgi.get("description") or ""
                metin = (f"Video: {baslik[:200]} · Kanal: {vbilgi.get('uploader') or '?'} · Süre: {int(sure or 0)} sn "
                         f"(kareleri pano.jpg'de)\nDöküm:\n{(dokum or '(konuşma yok)')[:VIDEO_DOKUM_SINIRI]}")
            elif tur == "site":
                alt = klasor / f"bag{i}"
                alt.mkdir(exist_ok=True)
                metin, bilgi, png = site_oku(bag, alt, kuru, kisa=True)
                if bilgi.get("_site_notu"):
                    metin = f"Not: {bilgi['_site_notu']}.\n{metin}"
                if png and not ilk_png:
                    ilk_png = klasor / "site.png"
                    shutil.copyfile(png, ilk_png)
                    metin = "(site.png bu bağlantının ekran görüntüsüdür)\n" + metin
            else:
                metin = f"({tur} bağlantısı; derin okunmadı" + (", tweette zaten bir video var)" if tur == "video" else ")")
        except Hata as e:
            metin = f"(okunamadı: {e})"
        bloklar.append(f"## Bağlantılı kaynak {i + 1} ({bag}, {tur})\n{metin}")
    return "\n\n".join(bloklar), ilk_png, video


def zincir_makaleleri(zincir):
    """Saf: yazarın zincirindeki tweetlerin X makaleleri (zincirin karakter sınırına girmez, her biri MAKALE_SINIRI)."""
    metinler = [(t["id"], _makale_metni(t.get("article"))) for t in zincir]
    return "".join(f"\n\nZincirdeki makale (https://x.com/i/status/{no}):\n{metni_kes(m, MAKALE_SINIRI)}" for no, m in metinler if m)


def tweet_oku(url, klasor, kuru):
    """(metin, bilgi, pano). Tweette video varsa (ya da API okunamadıysa) eski video yolu denenir. Tweetin kendi
    görselleri foto.jpg olur (17.12): video yoksa modele giden ana görüntü odur, video varsa kareye ek."""
    t = tweet_duzelt(tweet_verisi(url))
    metin, bilgi, pano = "", None, None
    if t is None or (t.get("media") or {}).get("videos"):
        try:
            video, bilgi = indir(url, klasor)
        except Hata:
            bilgi = None
        else:
            dokum, sure, pano = video_oku(url, video, bilgi, klasor)
            bilgi["_sure"] = sure
            bilgi["_araclar"] = f"yt-dlp, faster-whisper {MODEL}, ffmpeg"
            metin = dokum
    if t is None:
        if bilgi:  # Video indi ama tweet metni okunamadı: eski hal
            return metin, bilgi, pano
        if kuru:  # metin yolu vault'ta kart açar; kuru kipte vault'a dokunulmaz (17.12)
            raise Hata("tweet", "fxtwitter okuyamadı; kuru kipte metin yolu (beyin.py) atlandı")
        metin, bilgi = metin_yolu(url)
        bilgi["_araclar"] = "beyin.py metin"
        return metin, bilgi, pano
    yazili, baglantilar = tweet_metni(t), tweet_baglantilari(t)
    no = str(t.get("id") or tweet_no(url))
    konusma = _sozluk(yazilabilir(x_konusmasi(no))) if tepki_acik("x") else {}
    zincir, yanitlar = [], []
    try:  # Hizmet cevabın biçimini değiştirirse tweet yine okunsun; zincir ve yorumlar birbirini düşürmesin
        zincir = x_zinciri(konusma, no)
        yazili += zincir_metni(zincir, no) + zincir_makaleleri(zincir)
    except Exception:
        pass
    try:
        yanitlar = x_tepkileri(konusma)
    except Exception:
        pass
    okunan = {no} | {str(x["id"]) for x in zincir}
    for y in sahibin_yanitlari(konusma):  # "Bağlantı ilk yorumda": yazarın kendi yazdığı bağlantılar da okunur, alıntıladığı yabancınınki değil
        baglantilar += [b for b in tweet_baglantilari(y, alintidan=False) if b not in baglantilar and tweet_no(b) not in okunan]
    derin, png, video = derin_oku(baglantilar, klasor, kuru, video_hakki=pano is None)
    if derin:
        yazili += "\n\n" + derin
    fotolar = tweet_fotolari(t)
    foto = fotolari_birlestir(fotolar, klasor) if fotolar else None
    if foto:
        yazili += f"\n\n(foto.jpg tweetin kendi görselleri: {len(fotolar)} tanesi tek resimde)"
    makale = []
    adresler = makale_gorselleri(t) if makale_gorsel_acik() else []
    for i in range(0, len(adresler), 4):
        resim = fotolari_birlestir(adresler[i:i + 4], klasor, "makale" + (str(len(makale) + 1) if makale else ""))
        if resim:
            makale.append(resim)
    if makale:
        yazili += (f"\n\n({', '.join(p.name for p in makale)} X makalesinin görselleri: kapak ve gövdedeki ilk görseller, "
                   f"en çok {MAKALE_GORSEL})")
    if not pano and video:
        pano = video["pano"]
    pano = pano or foto or png or (makale[0] if makale else None)
    metin = f"{yazili}\n\n## Videonun dökümü\n{metin}" if metin else yazili
    yazar = (t.get("author") or {}).get("screen_name")
    bilgi = bilgi or {}
    bilgi.update(description=(t.get("text") or "")[:300] or bilgi.get("description") or url,
                 uploader=f"@{yazar}" if yazar else bilgi.get("uploader"))
    if yanitlar:
        bilgi["_tepki"] = {"yer": "x", "yorumlar": yanitlar}
    if video and video.get("gemini"):
        bilgi["_gemini"] = video["gemini"]
    araclar = ["fxtwitter API"] + ([bilgi["_araclar"]] if bilgi.get("_araclar") else [])
    if foto:
        araclar.append("ffmpeg (tweet görselleri)")
    if makale:
        araclar.append("ffmpeg (makale görselleri)")
    if derin:
        araclar.append("GitHub API/headless Chrome/fxtwitter (bağlantılar)")
    if video:
        araclar.append(f"yt-dlp, faster-whisper {MODEL} (bağlantılı video)")
    bilgi["_araclar"] = ", ".join(araclar)
    bilgi["_metin_siniri"] = TWEET_SINIRI  # analiz_et ve ölçüm de aynı sınırla keser (model.modele_giden)
    return metni_kes(yazilabilir(metin), TWEET_SINIRI), yazilabilir(bilgi), pano


def ture_gore_oku(tur, url, klasor, kuru, gorsel=None):
    """github/tweet/site için (metin, bilgi, sure, pano). Kullanıcının kendi görseli (Ctrl+Alt+B) varsa o modele gider."""
    if tur == "github":
        try:
            metin, bilgi, pano = github_oku(url)
        except Hata as e:
            metin, bilgi, pano = site_oku(url, klasor, kuru)
            bilgi["_araclar"] += f" (GitHub API düştü: {str(e)[:80]})"
    elif tur == "tweet":
        metin, bilgi, pano = tweet_oku(url, klasor, kuru)
    else:
        metin, bilgi, pano = site_oku(url, klasor, kuru)
    if gorsel:
        pano = klasor / f"gorsel{Path(gorsel).suffix.lower()}"
        shutil.copyfile(gorsel, pano)
    return metin, bilgi, bilgi.pop("_sure", 0), pano
