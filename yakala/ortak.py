"""Bütün parçaların kullandığı küçük temel: hata türü, dış komut çağrısı, geçici iş klasörü, atomik yazım."""
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path


class Hata(Exception):
    def __init__(self, adim, mesaj):
        super().__init__(mesaj)
        self.adim = adim


def is_klasoru():
    """Sabit adlı geçici iş klasörü (yakala-is-1..9).

    2026-11-11: Eskiden her analiz rastgele adlı klasörde (mkdtemp) çalışıyordu; `claude -p` çalıştığı
    klasöre göre oturum klasörü açtığı için ~/.claude/projects altında analiz başına bir klasör birikti (92).
    Sabit ad, sabit oturum klasörü demek. Aynı anda birkaç analiz çalışırsa her biri boş olan ilk numarayı alır;
    2 saatten eski kalıntı (çökmüş analiz) silinip yeniden kullanılır.
    """
    kok = Path(tempfile.gettempdir())
    for n in range(1, 10):
        aday = kok / f"yakala-is-{n}"
        try:
            if aday.exists() and time.time() - aday.stat().st_mtime > 7200:
                shutil.rmtree(aday, ignore_errors=True)
            aday.mkdir()
            return aday
        except FileExistsError:
            continue
    return Path(tempfile.mkdtemp(prefix="yakala-"))  # dokuzu da doluysa eski davranış: analiz yine de çalışsın


def calistir(komut, adim, sure=900, cwd=None):
    try:
        r = subprocess.run(komut, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=sure, cwd=cwd, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        raise Hata(adim, f"{sure} saniyede bitmedi")
    except OSError as e:
        raise Hata(adim, str(e))
    if r.returncode != 0:
        # 2026-11-12: `claude -p` asıl nedeni (ör. limit doldu) stdout'a, zararsız "no stdin data" uyarısını
        # stderr'e yazıyor; eskiden yalnız uyarı görünüyordu ve gerçek neden Telegram'a hiç ulaşmıyordu.
        satirlar = [s for s in ((r.stderr or "") + "\n" + (r.stdout or "")).splitlines()
                    if s.strip() and "no stdin data" not in s]
        asil = next((s for s in reversed(satirlar) if s.startswith("ERROR")), satirlar[-1] if satirlar else f"çıkış kodu {r.returncode}")
        raise Hata(adim, asil[:300])  # yt-dlp nedeni "ERROR: ..." satırına yazar; son satır ilgisiz bir ilerleme satırı olabilir
    return r.stdout


def adres_gizle(metin):
    """Reddedilen adres haberde gösterilirken: `//`den sonra düz bir site adı (isteğe bağlı kapı numarasıyla) gelmiyorsa hiç
    gösterilmez. Parolayı ayıklamaya çalışmak yetmez, içinde boşluk, / ya da @ olabilir."""
    return "(adres gösterilmedi: site adı okunamadı)" if re.search(r"//(?![\w-]+(\.[\w-]+)+(:\d+)?([/?#]|$|\s(?![\s\S]*@)))", metin or "") else metin or ""


def atomik_yaz(yol, metin):
    """Dosyayı ya eski ya yeni hâliyle bırakır: önce yanına geçici adla yazar, sonra adını değiştirir. Düz
    `write_text` dosyayı önce boşalttığı için yazım ortasında ölen süreç rafın eski kayıtlarını da götürürdü."""
    yol.parent.mkdir(parents=True, exist_ok=True)
    gecici = yol.with_name(yol.name + ".yeni")
    gecici.write_text(metin, encoding="utf-8", newline="\n")
    os.replace(gecici, yol)
