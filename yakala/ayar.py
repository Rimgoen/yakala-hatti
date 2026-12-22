"""Ayar: ayarlar.json, ortam değişkenleri ve varsayılanlar. Not sistemi düzeni, sınırlar ve açma-kapama anahtarları burada."""
import json
import os
import sys
from pathlib import Path

PROJE = Path(__file__).resolve().parent.parent  # depo kökü: ayarlar.json, durum.json ve kilitler orada durur


def ayar_hepsi():
    """Kişisel ayar: kökteki ayarlar.json (git dışında; örneği ayarlar.example.json). Yoksa ya da bozuksa boş sözlük:
    birim testleri ve `--kuru` denemesi ayarsız da çalışır, hat ayar yüzünden durmaz."""
    try:
        veri = json.loads((PROJE / "ayarlar.json").read_text(encoding="utf-8"))
        return veri if isinstance(veri, dict) else {}
    except (OSError, ValueError):
        return {}


AYAR = ayar_hepsi()
# Not sistemi (vault) kökü: YAKALA_VAULT ortam değişkeni > ayarlar.json "vault" > ~/vault.
# Aynı kod Windows bilgisayarda ve Linux sunucuda çalışır; yalnız bu yol ve Python çağrısı değişir.
VAULT = Path(os.environ.get("YAKALA_VAULT") or AYAR.get("vault") or Path.home() / "vault")
PY = ["py", "-3", "-X", "utf8"] if os.name == "nt" else [sys.executable, "-X", "utf8"]  # beyin.py yalnız standart kütüphane
# Vault düzeni kodda durmaz (README, tasarım kuralı 10): yollar vault köküne göredir; ayarda yoksa aşağıdaki varsayılanlar.
_DUZEN = AYAR.get("vault_duzeni") or {}
KART_KLASORU = _DUZEN.get("kart_klasoru", "Inbox/Yakala")  # beyin.py'nin kartı açtığı gelen kutusu (dosyalar/, .ham/ altında)
LISTE_GORELI = _DUZEN.get("liste", "Kutuphane/yakalananlar.md")
KATALOG_GORELI = _DUZEN.get("katalog", "Kutuphane/Kart katalogu.md")
FIKIRLER_GORELI = _DUZEN.get("siniflanmamis", "Kutuphane/Siniflanmamis.md")  # Rafı bulunamayan fikir buraya düşer
# Raf düzeni (2026-11-10): fikir türüne göre doğrudan rafına yazılır; yığın birikmesin. Tür → raf dosyası.
RAF = AYAR.get("raflar") or {
    "iş fikri": "Kutuphane/Is fikirleri.md", "pasif gelir": "Kutuphane/Is fikirleri.md",
    "proje fikri": "Kutuphane/Is fikirleri.md", "araç": "Kutuphane/Arac kutusu.md",
    "içerik konusu": "Kutuphane/Icerik bicimleri.md", "içerik biçimi": "Kutuphane/Icerik bicimleri.md",
    "beceri": "Kutuphane/Beceriler.md", "konu başlığı": "Kutuphane/Konu basliklari.md",
}
# Aktif projeler (2026-11-10): projeye yarayan kart o projenin yakalananlar dosyasına tetiğiyle düşer; model analizden
# önce projenin şu anki durumunu okur (eskimiş öneri olmasın). Yeni proje: ayarlar.json "projeler"e anahtar → klasör
# (klasörde README.md olmalı).
PROJELER = AYAR.get("projeler") or {}
# Modelin "sen nerede kullanırsın" diyebilmesi için kullanıcıyı anlatan metin (git dışında; örneği profil.example.md)
# Sıra: YAKALA_PROFIL ortam değişkeni > ayarlar.json "profil" (vault köküne göre ya da tam yol) > depodaki profil.md.
# "profil" ayarı, profil zaten not sisteminde duruyorsa ikinci bir kopya tutmamak içindir.
PROFIL = Path(os.environ.get("YAKALA_PROFIL") or (VAULT / AYAR["profil"] if AYAR.get("profil") else PROJE / "profil.md"))
# Vault'tan bağlama eklenecek başka notlar: [["vault köküne göre yol", karakter sınırı], ...]
BAGLAM_DOSYALARI = AYAR.get("baglam_dosyalari") or []
MODEL = "medium"
KARE_SAYISI = 10
METIN_SINIRI = 30000  # Çok uzun videoda modele gidecek metin sınırı (karakter)
BOYUT_SINIRI = 500_000_000  # İnen video dosyası için üst sınır (bayt)
SURE_SINIRI = 1800  # 30 dakikadan uzun videoyu otomatik işleme: CPU'da çok uzun sürer


def ayar_oku(ad, varsayilan):
    """ayarlar.json'dan tek alan; dosya yoksa ya da bozuksa varsayılan (hat ayar yüzünden durmasın)."""
    try:
        return json.loads((PROJE / "ayarlar.json").read_text(encoding="utf-8")).get(ad, varsayilan)
    except (OSError, ValueError):
        return varsayilan


def gemini_acik():
    return ayar_oku("gemini", True)


# Yorum ve yerleştirme ayrı bir ajanda (2026-12-09): ayarlar.json "yorum": "ajan" iken model yalnız içeriği özetler
# (Ne anlatıyor, Görüntüde ne var, Kısa özet); neden tahmini, kullanım, fikir ve proje yazılmaz, kart listeye/rafa/projeye
# konmaz ve `bitti` denmez. Kartı not sistemine bağlı ayrı bir ajan (bu depoda değil) yorumlar, yerleştirir ve kendisi
# kapatır. Anahtar yoksa ya da "betik" ise eski davranış aynen sürer (geri dönüş: "yorum": "betik").
# Karta yazılan satır ve Telegram'daki ajan adı ayardan değişir ("ajan_satiri", "ajan_adi"): yorumcu ajanın talimatı
# bu satırı arıyorsa ya da eski kartlar başka bir satır taşıyorsa hat onlarla uyumlu kalır.
AJAN_SATIRI = AYAR.get("ajan_satiri") or "Yorum ve yerleştirme: ayrı ajan yapacak."
AJAN_ADI = AYAR.get("ajan_adi") or "Ajan"


def yorum_kipi():
    return "ajan" if ayar_oku("yorum", "betik") == "ajan" else "betik"


NOT_BASLIGI = AYAR.get("not_basligi") or "## Kullanıcının baktığı yer"  # Notlu kaynakta analiz bu başlıkla başlar (17.12)
# Sınırlar (ne tek ekran ne tam sayfa): site için ilk ekran + sayfa uzunsa bir ek görüntü. Her görüntü
# 1400x900 (Claude görseli zaten ~1568 px'e küçültür; büyütmek token artırır, ayrıntı getirmez). ayarlar.json "site_ekran".
SITE_EKRAN = 2


def siniflandirma_acik():
    ortam = os.environ.get("YAKALA_SINIFLANDIRMA", "").strip().lower()
    if ortam in ("1", "true", "evet", "acik"):
        return True
    if ortam in ("0", "false", "hayir", "kapali"):
        return False
    return ayar_oku("siniflandirma", False) is True


def site_ekran_sayisi():
    """ayarlar.json "site_ekran" (yoksa 2): sitede modele giden en çok görüntü. 1..4 arasına kırpılır."""
    try:
        return min(4, max(1, int(ayar_oku("site_ekran", SITE_EKRAN))))
    except (TypeError, ValueError):
        return SITE_EKRAN
