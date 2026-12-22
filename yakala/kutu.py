"""Kutu: telefondan gelen kayıtları (GitHub) okur, kapatır, etiketler; not sisteminde bekleyen kartları okur."""
import datetime as dt
import json
import re
import subprocess

from yakala.ayar import AJAN_SATIRI, KART_KLASORU, PY, VAULT, ayar_oku


def kutu_deposu():
    return ayar_oku("github_kutu", None)


def kutu(*arguman):
    """gh api çağrısı; başarı True. Hata yutulur: çağıran durumu kaydeder, sonraki tur yeniden dener."""
    try:
        return subprocess.run(["gh", "api", *arguman], capture_output=True, timeout=60).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def kutu_kapat(depo, kimlik):
    return kutu("-X", "PATCH", f"repos/{depo}/issues/{kimlik[3:]}", "-f", "state=closed")


def kutu_etiketle(depo, kimlik):
    return kutu("-X", "POST", f"repos/{depo}/issues/{kimlik[3:]}/labels", "-f", "labels[]=hata")


def github_mesajlari(depo):
    """Bekleme kutusundaki açık kayıtlar. GitHub'da süresiz durur: Bilgisayar haftalarca kapalı kalsa da link kaybolmaz."""
    r = subprocess.run(["gh", "api", "--paginate", f"repos/{depo}/issues?state=open&per_page=100&sort=created&direction=asc"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
    if r.returncode != 0:  # Hata yukarı çıkar: Kalp atışı yazılmaz, bekçi haber verir (ör. gh oturumu düştüyse)
        raise RuntimeError("gh: " + (r.stderr or "").strip()[:150])
    return sayfalari_birlestir(r.stdout)


def sayfalari_birlestir(metin):
    """`gh api --paginate` (sunucudaki 2.45'te --slurp yok) sayfaları art arda JSON dizileri olarak basar."""
    cozucu, kayitlar, i = json.JSONDecoder(), [], 0
    while i < len(metin):
        if metin[i].isspace():
            i += 1
            continue
        parca, i = cozucu.raw_decode(metin, i)
        kayitlar += parca
    return kayitlar


def masaustu_kartlari():
    """Vault'ta bekleyen ve analiz edilmemiş yakala kartları (telefon kartları analizle birlikte kapanır)."""
    r = subprocess.run([*PY, str(VAULT / "beyin.py"), "yakala", "liste", "--durum", "bekliyor"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60, cwd=VAULT)
    if r.returncode != 0:
        raise RuntimeError("yakala liste: " + (r.stderr or "").strip()[:150])
    return json.loads(r.stdout).get("kartlar", [])


DOSYA_BEKLEME_SAAT = 6  # K2: Ctrl+Alt+B görseli git'e girmez, PC bekçisi SSH ile gönderir (30 dk); en çok bu kadar beklenir


def dosyasi_eksik(kart_id, simdi, kutu=None):
    """Kartın andığı dosya (ekran görüntüsü, PDF) bu makinede yoksa ve kart 6 saatten gençse True: bu tur alma.

    6 saatten sonra yine alınır (dosyasız işlenir ya da deneme sınırına takılır, Telegram'a yazar): sessiz bekleme yok."""
    kutu = kutu or (VAULT / KART_KLASORU)
    try:
        govde = (kutu / f"{kart_id}.md").read_text(encoding="utf-8")
    except OSError:
        return False
    adlar = re.findall(r"\[\[[^\]]*?dosyalar/([^\]/\\|]+)", govde)
    if not adlar or all((kutu / "dosyalar" / ad).is_file() for ad in adlar):
        return False
    try:
        yas = simdi - dt.datetime.strptime(kart_id[:15], "%Y-%m-%d-%H%M").timestamp()
    except ValueError:
        return False
    return yas < DOSYA_BEKLEME_SAAT * 3600


def ajani_bekliyor(yol):
    """Analizi yazılmış, yorumu ayrı ajana bırakılmış kart (2026-12-09): `bekliyor` durur ama yeniden analize girmez.

    Telefon kartı da analizden sonra `bekliyor` kaldığı için bu bakış olmasa `kart-` olarak ikinci kez analiz edilirdi."""
    try:
        return AJAN_SATIRI in yol.read_text(encoding="utf-8")
    except OSError:
        return False
