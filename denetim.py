"""Tek doğrulama komutu: deponun "sağlam mı" sorusunu tek kısa çıktıyla cevaplar.

    python denetim.py          # yalnız kalan (geçmeyen) kapılar + tek satır özet
    python denetim.py --tam    # her kapının ayrıntısı ve testlerin tam dökümü

Yalnız okur: hiçbir dosyayı değiştirmez, ağa çıkmaz, model çağırmaz, mesaj göndermez. Çıkış kodu 0 = hepsi geçti,
1 = en az bir kapı kaldı. Değişiklikten sonra bu komut geçmeden "bitti" denmez.

Kapılar:
  1. derleme   her .py dosyası derleniyor mu (içe aktarmadan, sözdizimi)
  2. json      akış, örnek ayar ve v2 veri dosyaları geçerli JSON mu
  3. akış      n8n akışı altı düğüm mü ve yalnız al.py, analiz.py --hex, bildir.py çağırıyor mu
               (tasarım kuralı: n8n yalnız saat ve boru; mantık betiklerde)
  4. gizlilik  kişisel ayar dosyaları git'e girmemiş mi; izlenen dosyalarda anahtar kalıbı var mı
  5. testler   birim testleri (ağ, model ve anahtar gerektirmez)
"""
import json
import re
import subprocess
import sys
import time
from pathlib import Path

KOK = Path(__file__).resolve().parent
ATLA = {".git", ".venv", "node_modules", "__pycache__", ".n8n"}
JSONLAR = ["akis.json", "ayarlar.example.json", "package.json", "v2/ayar.json", "v2/kategoriler.json"]
KISISEL = ["ayarlar.json", "profil.md", "kategoriler.yerel.json", ".env", "durum.json", "bekci-durum.json"]
# Komutlar tam eşleşir: betikten sonra yalnız akışın kendi hex alanı gelebilir (araya başka komut ya da çıplak metin giremez).
_PY = r"\.venv(\\Scripts\\python\.exe|/bin/python)"
_HEX = r"\{\{ \$json\.hex \}\}"
BEKLENEN_KOMUT = [_PY + r" al\.py", _PY + r" analiz\.py --hex " + _HEX, _PY + r" bildir\.py " + _HEX]
BEKLENEN_KOD = [r"veri\.linkler\.map", r"link işlendi"]  # iki kod düğümünün ayırt edici sözü; içerikleri ayrıca denetlenmez
BEKLENEN_SIRA = ["scheduleTrigger", "executeCommand", "code", "executeCommand", "code", "executeCommand"]
# Genel anahtar kalıpları (GitHub, Google, OpenAI/Anthropic biçimi, Telegram bot anahtarı).
ANAHTAR = re.compile(r"ghp_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,}|AIza[0-9A-Za-z_-]{30,}"
                     r"|sk-[A-Za-z0-9_-]{30,}|\b\d{8,10}:[A-Za-z0-9_-]{35}\b")


def dosyalar(uzanti):
    for p in sorted(KOK.rglob(f"*{uzanti}")):
        if not ATLA & set(p.relative_to(KOK).parts) and not any(x.startswith(".gecici-") for x in p.parts):
            yield p


def izlenenler():
    """git'in izlediği dosyalar; git yoksa ya da depo değilse None (kapı o zaman çalışma ağacına bakar)."""
    try:
        r = subprocess.run(["git", "ls-files", "-z"], cwd=KOK, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return [a for a in r.stdout.split("\0") if a] if r.returncode == 0 else None


def kapi_derleme():
    kalan, n = [], 0
    for p in dosyalar(".py"):
        n += 1
        try:
            compile(p.read_text(encoding="utf-8"), str(p), "exec")
        except (SyntaxError, UnicodeDecodeError) as e:
            kalan.append(f"{p.relative_to(KOK)}: {e}")
    return kalan, f"{n} dosya derlendi"


def kapi_json():
    kalan = []
    for ad in JSONLAR:
        try:
            json.loads((KOK / ad).read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            kalan.append(f"{ad}: {e}")
    return kalan, f"{len(JSONLAR)} dosya okundu"


def kapi_akis():
    try:
        akis = json.loads((KOK / "akis.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        return [f"akis.json okunamadı: {e}"], ""
    akislar = akis if isinstance(akis, list) else [akis]
    if len(akislar) != 1 or not isinstance(akislar[0], dict):
        return [f"dosyada {len(akislar)} akış var (beklenen 1)"], ""
    akis = akislar[0]
    dugumler = akis.get("nodes", [])
    komutlar = [(d.get("parameters") or {}).get("command", "").lstrip("=") for d in dugumler
                if d.get("type", "").endswith("executeCommand")]
    kalan = []
    if len(dugumler) != 6:
        kalan.append(f"akış {len(dugumler)} düğüm (beklenen 6)")
    if len(komutlar) != len(BEKLENEN_KOMUT):
        kalan.append(f"{len(komutlar)} komut düğümü (beklenen {len(BEKLENEN_KOMUT)})")
    for komut, kalip in zip(komutlar, BEKLENEN_KOMUT):
        if not re.fullmatch(kalip, komut):
            kalan.append(f"beklenmeyen komut: {komut[:80]}")
    kalan += [f"beklenmeyen düğüm türü: {d.get('name')} ({d.get('type')})" for d in dugumler
              if d.get("type", "").rsplit(".", 1)[-1] not in BEKLENEN_SIRA]
    # Sıra bağlantılardan yürünerek bulunur (ekrandaki yer değil): saat → al → ayır → analiz → mesaj → bildir
    baglar = {a: [h.get("node") for cikis in (b.get("main") or []) for h in (cikis or [])] for a, b in (akis.get("connections") or {}).items()}
    adla = {d.get("name"): d for d in dugumler}
    zincir, ad = [], next((d.get("name") for d in dugumler if d.get("type", "").endswith("scheduleTrigger")), None)
    while ad in adla and ad not in zincir:
        zincir.append(ad)
        ad = baglar[ad][0] if len(baglar.get(ad, [])) == 1 else None
    turler = [adla[a].get("type", "").rsplit(".", 1)[-1] for a in zincir]
    alan = lambda ad, tur: [(adla[a].get("parameters") or {}).get(ad, "") for a in zincir if adla[a].get("type", "").endswith(tur)]
    if turler != BEKLENEN_SIRA or sum(map(len, baglar.values())) != len(zincir) - 1 \
            or not all(re.fullmatch(k, s.lstrip("=")) for k, s in zip(BEKLENEN_KOMUT, alan("command", "executeCommand"))) \
            or not all(re.search(k, s) for k, s in zip(BEKLENEN_KOD, alan("jsCode", "code"))):
        kalan.append("düğümler beklenen sırayla tek zincir değil")
    for ad in ("al.py", "analiz.py", "bildir.py"):
        if not (KOK / ad).is_file():
            kalan.append(f"akışın çağırdığı dosya yok: {ad}")
    return kalan, f"{len(dugumler)} düğüm, {len(komutlar)} komut"


def kapi_gizlilik():
    izlenen = izlenenler()
    kalan = []
    if izlenen is None:
        adaylar = [str(p.relative_to(KOK)).replace("\\", "/") for u in (".py", ".json", ".md", ".cmd", ".vbs", ".txt")
                   for p in dosyalar(u)]
        not_ = "git yok: çalışma ağacı tarandı, izlenen dosya denetimi atlandı"
    else:
        adaylar = izlenen
        kalan += [f"kişisel dosya git'te izleniyor: {ad}" for ad in izlenen if ad in KISISEL]
        not_ = f"{len(izlenen)} izlenen dosya tarandı"
    for ad in adaylar:
        try:
            metin = (KOK / ad).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as e:
            kalan.append(f"okunamadı (taranamadı): {ad}: {type(e).__name__}")
            continue
        for no, satir in enumerate(metin.split("\n"), 1):
            if ANAHTAR.search(satir):
                kalan.append(f"anahtar kalıbı: {ad}:{no}")
    return kalan, not_


def kapi_testler():
    r = subprocess.run([sys.executable, "-X", "utf8", "-m", "unittest", "discover", "testler"], cwd=KOK,
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=480)
    cikti = r.stderr + r.stdout
    kosan = re.search(r"Ran (\d+) tests? in ([\d.]+)s", cikti)
    durum = cikti.strip().split("\n")[-1]
    ozet = f"{kosan.group(1)} sınama, {durum}" if kosan else "test sayısı okunamadı"
    if r.returncode == 0 and kosan and int(kosan.group(1)) > 0:
        return [], ozet, cikti
    dusen = re.findall(r"^(?:FAIL|ERROR): (.+)$", cikti, flags=re.M)
    return ([f"düşen: {d}" for d in dusen] or [f"testler çalışmadı: {durum[:200]}"]), ozet, cikti


def main():
    tam = "--tam" in sys.argv
    bas = time.time()
    kapilar = [("derleme", kapi_derleme), ("json", kapi_json), ("akış", kapi_akis), ("gizlilik", kapi_gizlilik),
               ("testler", kapi_testler)]
    gecen, test_ozeti = 0, ""
    for ad, kapi in kapilar:
        sonuc = kapi()
        kalan, ozet = sonuc[0], sonuc[1]
        if ad == "testler":
            test_ozeti = ozet
            if tam:
                print(sonuc[2].rstrip())
        if kalan:
            print(f"KALDI  {ad}: {ozet}")
            for k in kalan:
                print(f"       - {k}")
        else:
            gecen += 1
            if tam:
                print(f"geçti  {ad}: {ozet}")
    print(f"DENETİM: {len(kapilar)} kapıdan {gecen} geçti · {test_ozeti} · {time.time() - bas:.1f} sn")
    return 0 if gecen == len(kapilar) else 1


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass
    sys.exit(main())
