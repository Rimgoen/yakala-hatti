#!/usr/bin/env python3
"""Ctrl+Alt+B ekran görüntülerini bilgisayardan sunucuya taşır.

Neden: görseller gizlilik için git'e girmez (kart klasöründeki `dosyalar/` not deposunun .gitignore'unda). Kart git
ile sunucuya gider, görsel gitmez; sunucudaki al.py görselsiz kartı en çok 6 saat bekletir. Taşıyıcı bir kez sessizce
düştü ve bir kartın görseli gitmedi; bu yüzden hata sürerse haber verir.

Ne yapar: vault'taki `dosyalar/` içinde son GUN gün içinde değişen ve sunucuda olmayan dosyaları ssh ile yollar
(dosya stdin'den akar, ara kopya yok; `.yari` adıyla yazılıp sonra yeniden adlandırılır). Ayar: ayarlar.json
"gorsel_tasiyici" (ssh hedefi, uzak klasör, isteğe bağlı uzak önek: ör. sunucudaki bir kapsayıcının içine giren
`sudo lxc exec <kab> --`). Windows Görev Zamanlayıcı 10 dakikada bir çalıştırır (gizli, vbs ile).
Hata 3 tur sürerse yalnız durum değişince bir haber kuyruğu dosyasına satır yazar (ayarda "haber_ssh_hedef" verildiyse);
o kuyruğu Telegram'a ileten araç bu depoda değildir.

    py -3 gorsel_gonder.py            gönder
    py -3 gorsel_gonder.py --dene     neyin gideceğini yaz, gönderme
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
    """Haber kuyruğu dosyasına tek satır (kendi ayarındaki yol; ~ uzakta açılsın diye tırnaklanmaz)."""
    hedef = _G.get("haber_ssh_hedef")
    if not hedef:
        return
    kuyruk = _G.get("haber_kuyrugu", "~/.yakala/haber-kuyruk.txt")
    ic = f"mkdir -p {posixpath.dirname(kuyruk)} && printf '%s\\n' {shlex.quote(metin)} >> {kuyruk}"
    subprocess.run(["ssh", "-o", "ConnectTimeout=15", "-o", "BatchMode=yes", hedef, ic], capture_output=True, timeout=60)


def main():
    dene = "--dene" in sys.argv
    if not YEREL.is_dir():
        return 0
    sinir = time.time() - GUN * 86400
    yeni = [p for p in sorted(YEREL.iterdir()) if p.is_file() and p.stat().st_mtime >= sinir]
    DURUM.parent.mkdir(parents=True, exist_ok=True)
    try:
        once = json.loads(DURUM.read_text("utf-8"))
    except (OSError, ValueError):
        once = {}
    hata = ""
    giden = []
    try:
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
        return 0
    # Bilgisayar ağsız açılabilir; tek başarısız tur haber değildir. 3 tur (30 dk) sürerse haber.
    sayac = once.get("hata_sayac", 0) + 1 if hata else 0
    haber_verildi = once.get("haber", False)
    if hata and sayac >= 3 and not haber_verildi:
        haber(f"Yakala görsel taşıyıcı 30 dakikadır çalışamıyor: {hata}")
        haber_verildi = True
    elif not hata and haber_verildi:
        haber("Yakala görsel taşıyıcı: düzeldi.")
        haber_verildi = False
    DURUM.write_text(json.dumps({"hata_sayac": sayac, "haber": haber_verildi, "son": time.strftime("%Y-%m-%d %H:%M"),
                                 "son_hata": hata, "son_giden": giden}, ensure_ascii=False), "utf-8")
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
