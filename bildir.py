"""Hex ile verilen UTF-8 metni bildirim komutuyla (Telegram) gönderir; model gerektirmez.

Kullanım (n8n'in son düğümü): python bildir.py <hex>

Gönderen araç ayardadır: ayarlar.json "bildirim_komutu" bir komut listesidir; içindeki "{dosya}" yerine metnin
yazıldığı geçici dosyanın yolu konur. Canlı kurulumda bu, Telegram bağlantısını ve anahtarını kendisi tutan ayrı bir
ajan aracının "send --to telegram --file {dosya}" komutudur; bu betik anahtarı hiç görmez. O araç bu depoda değildir:
yerine Telegram'a ileti gönderen herhangi bir komut konabilir.
İsteğe bağlı "bildirim_sonrasi_komut": gönderimden sonra çalışan, hatası önemsenmeyen komut (canlıda, kart
sunucudaki kopyaya yazıldığı için not senkronunu beklemeden tetikler).
"""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

AYAR_YOLU = Path(__file__).resolve().parent / "ayarlar.json"


def ayar_oku():
    try:
        return json.loads(AYAR_YOLU.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}


def main():
    metin = bytes.fromhex(sys.argv[1]).decode("utf-8", "replace")
    ayar = ayar_oku()
    sablon = ayar.get("bildirim_komutu")
    if not sablon:
        print('{"gonderildi": false, "hata": "ayarlar.json içinde bildirim_komutu yok"}')
        return 1
    with tempfile.NamedTemporaryFile("w", suffix=".txt", encoding="utf-8", delete=False) as f:
        f.write(metin)
    try:
        komut = [os.path.expanduser(parca.replace("{dosya}", f.name)) for parca in sablon]
        r = subprocess.run(komut, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
        if ayar.get("bildirim_sonrasi_komut"):  # hata önemsiz: senkronun kendi turu yine çalışır
            try:
                subprocess.run(ayar["bildirim_sonrasi_komut"], capture_output=True, timeout=30)
            except (OSError, subprocess.TimeoutExpired):
                pass
        print('{"gonderildi": %s}' % ("true" if r.returncode == 0 else "false"))
        return r.returncode
    finally:
        os.unlink(f.name)


if __name__ == "__main__":
    sys.exit(main())
