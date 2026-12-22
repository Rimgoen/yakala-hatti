"""Belge okuyucu: PDF bağlantısı. Dosya indirilir, metni ayrı bir süreçte çıkarılır (bozuk ya da düşmanca bir PDF hattı
kilitlemesin), kaç sayfanın okunduğu metnin başına yazılır. Taranmış (yazısı resim olan) PDF okunmaz; kart bunu söyler."""
import json
import re
import sys
from pathlib import Path
from urllib.parse import urlsplit

from yakala.ortak import Hata, calistir
from yakala.ayar import METIN_SINIRI, PROJE, ayar_oku
from yakala.medya import denetli_ac
from yakala.okuyucu import _host

PDF_BOYUT = 50_000_000  # bayt
PDF_BELLEK = 1_500_000_000  # bayt; çözen alt sürecin adres alanı (Linux). Küçük dosyadan dev metin açan PDF hattı boğmasın
PDF_SAYFA = 80  # En çok kaç sayfanın metni çıkarılır; modele giden metin ayrıca METIN_SINIRI ile kesilir


def pdf_acik():
    """ayarlar.json "pdf_oku" (yoksa kapalı: PDF bağlantısı site sayılır). Yalnız sınıflandırma açıkken etkili."""
    return ayar_oku("pdf_oku", False) is True


def pdf_baglantisi(url):
    """Adresi PDF'i gösteriyor mu: yolu .pdf ile biten bağlantı ya da arxiv.org/pdf/<no>. Ağa çıkmaz."""
    yol = urlsplit(url).path
    return yol.lower().endswith(".pdf") or (_host(url) == "arxiv.org" and yol.startswith("/pdf/"))


def pdf_indir(url, hedef):
    try:
        with denetli_ac(url, sure=60) as cevap:
            veri = cevap.read(PDF_BOYUT + 1)
    except (OSError, ValueError) as e:
        raise Hata("pdf", f"PDF indirilemedi: {str(e)[:150]}")
    if len(veri) > PDF_BOYUT:
        raise Hata("pdf", f"PDF {PDF_BOYUT // 1_000_000} MB sınırını aşıyor")
    if b"%PDF-" not in veri[:1024]:
        raise Hata("pdf", "bağlantı PDF değil (giriş ya da ara sayfa olabilir)")
    hedef.write_bytes(veri)
    return hedef


def pdf_coz(yol, sayfa_siniri=PDF_SAYFA, sinir=METIN_SINIRI):
    """Ayrı süreçte koşar (`python -m yakala.belge <dosya>`): {"sayfa", "okunan", "baslik", "yazar", "metin"}."""
    from pypdf import PdfReader
    okur = PdfReader(str(yol))
    ust = okur.metadata or {}
    parcalar, n = [], 0
    for i, sayfa in enumerate(okur.pages[:sayfa_siniri], 1):
        metin = re.sub(r"[ \t]+", " ", sayfa.extract_text() or "").strip()
        parcalar.append(f"[sayfa {i}]\n{metin}")
        n += len(parcalar[-1]) + 2
        if n >= sinir:
            break
    return {"sayfa": len(okur.pages), "okunan": len(parcalar), "baslik": str(ust.get("/Title") or "").strip(),
            "yazar": str(ust.get("/Author") or "").strip(), "metin": "\n\n".join(parcalar)[:sinir]}


def pdf_oku(url, klasor):
    """(metin, bilgi, None). Metin çıkmasa da bilgi döner; yeterlilik denetimi karta "Eksik okundu" yazar."""
    dosya = pdf_indir(url, klasor / "belge.pdf")
    veri = json.loads(calistir([sys.executable, "-X", "utf8", "-m", "yakala.belge", str(dosya)], "pdf", 180, PROJE))
    dosya.unlink(missing_ok=True)  # Modele yalnız metin gider
    govde = re.sub(r"\[sayfa \d+\]\s*", "", veri["metin"]).strip()
    baslik = veri["baslik"] or next((s.strip() for s in govde.splitlines() if len(s.strip()) > 8), "") or Path(urlsplit(url).path).name
    ust = [f"PDF belgesi · {veri['sayfa']} sayfa, ilk {veri['okunan']} sayfasının metni okundu", f"Başlık: {baslik[:200]}"]
    if veri["yazar"]:
        ust.append(f"Yazar: {veri['yazar'][:200]}")
    bilgi = {"description": baslik[:300], "title": baslik[:200], "uploader": _host(url), "_araclar": "pypdf",
             "_belge_karakter": len(govde)}
    return ("\n".join(ust) + "\n\n" + veri["metin"])[:METIN_SINIRI], bilgi, None


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    try:
        import resource
        resource.setrlimit(resource.RLIMIT_AS, (PDF_BELLEK, PDF_BELLEK))
    except (ImportError, OSError, ValueError):
        pass  # Windows'ta yok; hat Linux'ta koşar
    print(json.dumps(pdf_coz(Path(sys.argv[1])), ensure_ascii=False))
