"""Sunucudaki Yakala bekçisi (README, tasarım kuralı 7). Sorun yoksa hiçbir şey yazmaz.

Zamanlanmış iş olarak 15 dakikada bir çalışır (canlıda bir ajan aracının model kullanmayan zamanlı işi; zamanlayıcı
bu depoda değil, cron da olur); çıktısı olduğu gibi Telegram'a gider.
Dört ölçü (dördüncüsü varsayılan kapalı), her biri için tek uyarı ve düzelince tek "düzeldi":
1. Kalp atışı: al.py her turda (2 dk) durum.json'a `son_kontrol` yazar. 10 dakikadan eskiyse n8n durmuş.
2. Kutu yaşı: kutuda `hata` etiketi olmayan en eski açık kayıt 26 saatten yaşlıysa hat takılmış (n8n duruşu,
   gh anahtarı, takılı kilit, sürekli hata: hepsini tek ölçü yakalar). Toplu analiz 24 saat bekleyebildiği için 26.
3. Kutu okunamıyor: GitHub üç tur üst üste okunamazsa (anahtar düşmüş olabilir). Her tur kendi içinde 20 sn arayla
   3 kez dener; 05.12.2026'da tek seferlik ağ takılması gece Telegram'a uyarı düşürmüştü.
4. Telefon halkası (isteğe bağlı): kutuya `bekci_sessiz_gun` gündür hiç yeni kayıt düşmediyse telefondaki kısayol ya da
   anahtarı bozulmuş olabilir. Hattın içinden görünmeyen tek halka budur: link kutuya hiç ulaşmazsa ilk üç ölçü
   "her şey yolunda" der. Varsayılan 0 = kapalı (az link atan kullanıcıda yanlış alarm olmasın); kullanıcı kendi
   alışkanlığına göre gün sayısı verir.
Süren arıza (isteğe bağlı): `bekci_hatirlat_saat` verilirse uyarı, arıza sürdükçe bu kadar saatte bir yinelenir; ilk mesajı
kaçıran kullanıcı arızayı "düzeldi" sanmasın diye. Varsayılan 0 = kapalı: uyarı bir kez gider (eski davranış).
Deneme: python bekci.py  (durum dosyası: bekci-durum.json, git dışında)
Kutu anahtarı: GH_TOKEN ortam değişkeni ya da YAKALA_GH_ENV dosyası (varsayılan ~/.config/yakala/gh.env, satır GH_TOKEN=...);
yalnız kutu deposunda Issues okuma yetkili, ince ayarlı bir anahtar yeter.
"""
import datetime as dt
import json
import os
import sys
import time
import urllib.request
from pathlib import Path

PROJE = Path(__file__).resolve().parent
DURUM = PROJE / "durum.json"
KENDI = PROJE / "bekci-durum.json"
ANAHTAR = Path(os.environ.get("YAKALA_GH_ENV") or "~/.config/yakala/gh.env").expanduser()
KALP_DAKIKA = 10
KUTU_SAAT = 26
OKUMA_TUR = 3
OKUMA_DENEME = 3
OKUMA_BEKLE = 20  # saniye


def kutu_oku(depo, anahtar):
    """Açık kayıtların tamamı (sayfa sayfa). Hata yukarı çıkar; çağıran 'okunamadı' sayar."""
    kayitlar, sayfa = [], 1
    while True:
        istek = urllib.request.Request(
            f"https://api.github.com/repos/{depo}/issues?state=open&per_page=100&page={sayfa}",
            headers={"Authorization": f"Bearer {anahtar}", "Accept": "application/vnd.github+json",
                     "User-Agent": "yakala-bekci"})
        with urllib.request.urlopen(istek, timeout=30) as r:
            parca = json.load(r)
        kayitlar += parca
        if len(parca) < 100:
            return kayitlar
        sayfa += 1


def kutu_son(depo, anahtar):
    """Kutuya düşen en yeni kaydın (açık ya da kapalı) oluşma zamanı; kutu boşsa None."""
    istek = urllib.request.Request(
        f"https://api.github.com/repos/{depo}/issues?state=all&sort=created&direction=desc&per_page=1",
        headers={"Authorization": f"Bearer {anahtar}", "Accept": "application/vnd.github+json",
                 "User-Agent": "yakala-bekci"})
    with urllib.request.urlopen(istek, timeout=30) as r:
        parca = json.load(r)
    return parca[0]["created_at"] if parca else None


def kutu_dene(oku_fn, deneme=OKUMA_DENEME, bekle=OKUMA_BEKLE):
    """Kısa ağ takılması turu düşürmesin: birkaç kez dener, son hatayı yukarı çıkarır."""
    for i in range(deneme):
        try:
            return oku_fn()
        except Exception:
            if i == deneme - 1:
                raise
            time.sleep(bekle)


def degerlendir(onceki, simdi, son_kontrol, kutu, kutu_hatasi, kayitlar, son_gelen=None, sessiz_gun=0, hatirlat_saat=0):
    """Saf karar. Döner: (yeni bekçi durumu, Telegram satırları).

    son_kontrol: ISO zaman ya da None; kutu: açık kayıt listesi ya da None (okunamadı);
    kayitlar: durum.json'daki deneme bilgisi (mesajda gösterilir);
    son_gelen: kutuya düşen en yeni kaydın ISO zamanı ya da None (bilinmiyor: hüküm verilmez);
    sessiz_gun: telefon halkası eşiği, 0 = ölçü kapalı;
    hatirlat_saat: süren arızada uyarının yinelenme aralığı, 0 = yinelenmez."""
    yeni, satirlar = dict(onceki), []

    def uyar(olcu, ilk, metin):
        """İlk uyarı ya da (ayar açıksa) süresi dolmuş hatırlatma. Son uyarının anı `<ölçü>_zaman` alanındadır."""
        an = f"{olcu}_zaman"
        if ilk:
            satirlar.append(metin)
        elif not hatirlat_saat or hatirlat_saat <= 0:
            return
        elif onceki.get(an) is not None:  # Ayar arıza sürerken açıldıysa sayaç şimdi başlar
            if simdi - onceki[an] < hatirlat_saat * 3600:
                return
            satirlar.append("🔁 Hâlâ sürüyor. " + metin)
        if hatirlat_saat and hatirlat_saat > 0:
            yeni[an] = simdi

    def duzeldi(olcu, metin):
        satirlar.append(metin)
        yeni.pop(f"{olcu}_zaman", None)

    try:
        kalp = (dt.datetime.fromtimestamp(simdi) - dt.datetime.fromisoformat(son_kontrol)).total_seconds() / 60
    except (TypeError, ValueError):
        kalp = None
    if kalp is None or kalp > KALP_DAKIKA:
        ne_zaman = son_kontrol[11:16] if son_kontrol else "hiç"
        uyar("kalp", not onceki.get("kalp"),
             f"⚠️ Yakala durmuş: n8n {'' if kalp is None else f'{kalp:.0f} dakikadır '}tur atmıyor "
             f"(son tur: {ne_zaman}). Linkler kutuda bekler, kaybolmaz.")
        yeni["kalp"] = True
    elif onceki.get("kalp"):
        duzeldi("kalp", "✅ Yakala yeniden tur atıyor.")
        yeni["kalp"] = False

    if kutu is None:
        yeni["okuma_hata"] = onceki.get("okuma_hata", 0) + 1
        if yeni["okuma_hata"] >= OKUMA_TUR:
            uyar("okuma", yeni["okuma_hata"] == OKUMA_TUR,
                 f"⚠️ Yakala bekçisi kutuyu okuyamıyor ({kutu_hatasi}). Anahtar düşmüş olabilir; linkler kutuda bekler.")
        return yeni, satirlar  # Kutu okunamadan kutu yaşı hakkında hüküm verilmez
    if onceki.get("okuma_hata", 0) >= OKUMA_TUR:
        duzeldi("okuma", "✅ Yakala kutusu yeniden okunuyor.")
    yeni["okuma_hata"] = 0

    bekleyen = [k for k in kutu if not any(e.get("name") == "hata" for e in k.get("labels") or [])]
    en_eski = min(bekleyen, key=lambda k: k["created_at"], default=None)
    yas = None
    if en_eski:
        olusma = dt.datetime.fromisoformat(en_eski["created_at"].replace("Z", "+00:00")).timestamp()
        yas = (simdi - olusma) / 3600
    if yas is not None and yas > KUTU_SAAT:
        kayit = kayitlar.get(f"gh-{en_eski['number']}") or {}
        ek = f", deneme {kayit['deneme']}/3" if kayit.get("deneme") else ""
        uyar("kutu", not onceki.get("kutu"),
             f"⚠️ Yakala takıldı: kutudaki #{en_eski['number']} {yas:.0f} saattir işlenmedi"
             f" ({kayit.get('durum') or 'sırada değil'}{ek}). {len(bekleyen)} link bekliyor, kaybolmaz.")
        yeni["kutu"] = True
    elif onceki.get("kutu"):
        duzeldi("kutu", "✅ Yakala kutusunda 26 saatten eski link kalmadı.")
        yeni["kutu"] = False

    if not sessiz_gun or sessiz_gun <= 0:
        yeni.pop("sessiz_zaman", None)
        yeni.pop("sessiz", None)  # Ölçü kapatıldıysa eski uyarı durumu taşınmaz
        return yeni, satirlar
    try:
        gun = (simdi - dt.datetime.fromisoformat(son_gelen.replace("Z", "+00:00")).timestamp()) / 86400
    except (AttributeError, ValueError):
        return yeni, satirlar  # Son kayıt okunamadı ya da kutu hiç kullanılmamış: hüküm yok
    if gun > sessiz_gun:
        uyar("sessiz", not onceki.get("sessiz"),
             f"📵 Yakala kutusuna {gun:.0f} gündür yeni link düşmedi (son: {son_gelen[:10]}). Bilerek atmadıysan "
             "telefondaki kısayol ya da anahtarı bozulmuş olabilir: bir link atıp dene.")
        yeni["sessiz"] = True
    elif onceki.get("sessiz"):
        duzeldi("sessiz", "✅ Yakala kutusuna yeniden link düşüyor.")
        yeni["sessiz"] = False
    return yeni, satirlar


def oku(yol):
    try:
        return json.loads(yol.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def anahtar_oku():
    if os.environ.get("GH_TOKEN"):
        return os.environ["GH_TOKEN"]
    for satir in ANAHTAR.read_text(encoding="utf-8").splitlines():
        if satir.strip().startswith("GH_TOKEN="):
            return satir.split("=", 1)[1].strip().strip('"').strip("'")
    raise RuntimeError("GH_TOKEN yok")


def main():
    durum = oku(DURUM)
    ayar = oku(PROJE / "ayarlar.json")
    depo = ayar.get("github_kutu")

    def sayi(ad):
        try:
            return float(ayar.get(ad) or 0)
        except (TypeError, ValueError):
            return 0
    sessiz_gun = sayi("bekci_sessiz_gun")
    son_gelen = None
    try:
        anahtar = anahtar_oku()
        kutu, hata = kutu_dene(lambda: kutu_oku(depo, anahtar)), None
        if sessiz_gun > 0:
            try:
                son_gelen = kutu_dene(lambda: kutu_son(depo, anahtar), bekle=5)
            except Exception:
                pass  # Bu tur ölçülemedi: susmak yanlış alarmdan iyidir; kutu okunamıyorsa üçüncü ölçü söyler
    except Exception as e:  # Ağ, anahtar, GitHub: hepsi "okunamadı"
        kutu, hata = None, f"{type(e).__name__}: {e}"[:120]
    yeni, satirlar = degerlendir(oku(KENDI), time.time(), durum.get("son_kontrol"), kutu, hata,
                                 durum.get("kayitlar") or {}, son_gelen, sessiz_gun, sayi("bekci_hatirlat_saat"))
    gecici = KENDI.with_name(KENDI.name + ".yeni")
    gecici.write_text(json.dumps(yeni), encoding="utf-8")
    os.replace(gecici, KENDI)
    if satirlar:
        print("\n".join(satirlar))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    try:
        main()
    except Exception as e:  # Bekçinin kendisi de sessizce ölmesin
        print(f"⚠️ Yakala bekçisi çalışamadı ({type(e).__name__}: {e}).")
