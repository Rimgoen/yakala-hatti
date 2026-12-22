#!/usr/bin/env python3
"""Ctrl+Alt+B ekran görüntülerini bilgisayardan sunucuya taşır.

Neden: görseller gizlilik için git'e girmez (kart klasöründeki `dosyalar/` not deposunun .gitignore'unda). Kart git
ile sunucuya gider, görsel gitmez; sunucudaki al.py görselsiz kartı en çok 6 saat bekletir. Taşıyıcı bir kez sessizce
düştü ve bir kartın görseli gitmedi; bu yüzden hata sürerse haber verir.

Ne yapar: vault'taki `dosyalar/` içinde son GUN gün içinde değişen ve sunucuda olmayan dosyaları ssh ile yollar
(dosya stdin'den akar, ara kopya yok; `.yari` adıyla yazılıp sonra yeniden adlandırılır). Ayar: ayarlar.json
"gorsel_tasiyici" (ssh hedefi, uzak klasör, isteğe bağlı uzak önek: ör. sunucudaki bir kapsayıcının içine giren
`sudo lxc exec <kab> --`). Windows Görev Zamanlayıcı 10 dakikada bir çalıştırır (gizli, vbs ile).
Hata 30 dakika sürerse yalnız durum değişince bir haber kuyruğu dosyasına satır yazar (ayarda "haber_ssh_hedef"
verildiyse); o kuyruğu Telegram'a ileten araç bu depoda değildir. Haber yazılamadıysa bir sonraki turda yeniden denenir.
Kart klasörü bulunamazsa bu da hatadır: yanlış ayarla sessizce "yapacak iş yok" demez.

    python gorsel_gonder.py            gönder
    python gorsel_gonder.py --dene     neyin gideceğini yaz, gönderme
Yalnız standart kütüphane.
"""
import json
import os
import posixpath
import shlex
import subprocess
import sys
import time
from pathlib import Path

try:
    AYAR = json.loads((Path(__file__).resolve().parent / "ayarlar.json").read_text(encoding="utf-8"))
except FileNotFoundError:
    AYAR = {}
_G = AYAR.get("gorsel_tasiyici") or {}
KASA = Path(os.environ.get("YAKALA_KASA") or AYAR.get("vault") or Path.home() / "vault")
_KART_KLASORU = (AYAR.get("vault_duzeni") or {}).get("kart_klasoru", "Inbox/Yakala")
YEREL = KASA / _KART_KLASORU / "dosyalar"
UZAK = _G.get("uzak_klasor", "/srv/vault/Inbox/Yakala/dosyalar")  # sunucudaki vault kopyasında aynı klasör
ONEK = _G.get("uzak_onek", "")  # uzak komutun önüne eklenir (ör. bir kapsayıcının içinde çalıştırmak için)
GUN = 7  # daha eski görsel gönderilmez (özel ekranlar gereksiz yere taşınmasın)
HABER_SANIYE = 30 * 60  # bilgisayar ağsız açılabilir: tek başarısız tur haber değildir
DURUM = Path(os.environ.get("LOCALAPPDATA", ".")) / "yakala-gorsel" / "durum.json"
SSH = ["ssh", "-o", "ConnectTimeout=15", "-o", "BatchMode=yes", _G.get("ssh_hedef", "sunucu")]


def uzak_komut(ic):
    return f"{ONEK} sh -c {shlex.quote(ic)}".strip()


def uzak_liste():
    komut = uzak_komut('mkdir -p ' + shlex.quote(UZAK) + ' && ls -1 ' + shlex.quote(UZAK))
    r = subprocess.run(SSH + [komut], capture_output=True, timeout=60)
    if r.returncode != 0:
        raise RuntimeError("sunucu listesi alınamadı: " + r.stderr.decode("utf-8", "replace")[-200:])
    return set(r.stdout.decode("utf-8", "replace").split("\n")) - {""}


def gonder(dosya):
    hedef = f"{UZAK}/{dosya.name}"
    ic = f"cat > {shlex.quote(hedef + '.yari')} && mv {shlex.quote(hedef + '.yari')} {shlex.quote(hedef)}"
    komut = uzak_komut(ic)
    with dosya.open("rb") as f:
        r = subprocess.run(SSH + [komut], stdin=f, capture_output=True, timeout=300)
    if r.returncode != 0:
        raise RuntimeError(f"{dosya.name} gönderilemedi: " + r.stderr.decode("utf-8", "replace")[-200:])


def haber(metin):
    """Haber kuyruğu dosyasına tek satır (kendi ayarındaki yol; ~ uzakta açılsın diye tırnaklanmaz). Yazıldıysa True;
    hedef ayarlı değilse ya da yazılamadıysa False."""
    hedef = _G.get("haber_ssh_hedef")
    if not hedef:
        return False
    kuyruk = _G.get("haber_kuyrugu", "~/.yakala/haber-kuyruk.txt")
    ic = f"mkdir -p {posixpath.dirname(kuyruk)} && printf '%s\\n' {shlex.quote(metin)} >> {kuyruk}"
    try:
        return subprocess.run(["ssh", "-o", "ConnectTimeout=15", "-o", "BatchMode=yes", hedef, ic], capture_output=True,
                              timeout=60).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def haber_karari(once, hata, simdi):
    """Saf: (yeni durum alanları, gönderilecek haber ya da None). Ölçü tur sayısı değil süredir: görev seyrek ya da sık
    çalışsa da haber 30 dakikalık arızada gider. `haber` alanı ancak haber gerçekten yazılınca değişir (çağıran işler)."""
    verildi = bool(once.get("haber"))
    if hata:
        bas = simdi if once.get("hata_bas") is None else once["hata_bas"]
        gec = simdi - bas >= HABER_SANIYE and not verildi
        return ({"hata_bas": bas, "hata_sayac": once.get("hata_sayac", 0) + 1, "haber": verildi},
                f"Yakala görsel taşıyıcı {(simdi - bas) / 60:.0f} dakikadır çalışamıyor: {hata}" if gec else None)
    return ({"hata_bas": None, "hata_sayac": 0, "haber": verildi},
            "Yakala görsel taşıyıcı: düzeldi." if verildi else None)


def main():
    dene = "--dene" in sys.argv
    sinir = time.time() - GUN * 86400
    DURUM.parent.mkdir(parents=True, exist_ok=True)
    try:
        once = json.loads(DURUM.read_text("utf-8"))
    except (OSError, ValueError):
        once = {}
    hata = ""
    giden = []
    try:
        if not YEREL.is_dir():
            raise RuntimeError(f"kart klasörü yok: {YEREL} (ayarlar.json \"vault\" ve \"vault_duzeni\")")
        yeni = [p for p in sorted(YEREL.iterdir()) if p.is_file() and p.stat().st_mtime >= sinir]
        var = uzak_liste() if yeni else set()
        for p in yeni:
            if p.name in var:
                continue
            if dene:
                print("gidecek:", p.name)
                continue
            gonder(p)
            giden.append(p.name)
    except Exception as e:  # ağ yoksa ya da sunucu kapalıysa bir sonraki turda yeniden dener
        hata = str(e)[:300]
    if giden:
        print("gönderildi:", ", ".join(giden))
    if dene:
        if hata:
            print("HATA:", hata)
        return 1 if hata else 0
    durum, metin = haber_karari(once, hata, time.time())
    if metin and haber(metin):
        durum["haber"] = bool(hata)
    DURUM.write_text(json.dumps({**durum, "son": time.strftime("%Y-%m-%d %H:%M"), "son_hata": hata, "son_giden": giden},
                                ensure_ascii=False), "utf-8")
    if hata:
        print("HATA:", hata)
        return 1
    return 0


if __name__ == "__main__":
    for _o in (sys.stdout, sys.stderr):
        try:
            _o.reconfigure(encoding="utf-8")
        except Exception:
            pass
    sys.exit(main())
