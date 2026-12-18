"""Sınamalar için sahte model: istemi stdin'den okur, SAHTE_KIP'e göre cevap verir. Ağ ve gerçek model gerektirmez."""
import json
import os
import re
import sys

# Çağıran taraf UTF-8 yazar ve okur; Windows'ta varsayılan kod sayfası farklı olduğu için açıkça UTF-8.
sys.stdin.reconfigure(encoding="utf-8")
sys.stdout.reconfigure(encoding="utf-8")
istem = sys.stdin.read()
kip = os.environ.get("SAHTE_KIP", "iyi")
sayac = os.environ.get("SAHTE_SAYAC")
if sayac:
    # Paralel çağrılar aynı sayaca yazar; Windows'ta "a" kipi atomik eklemez (yazım kaybolur), kısa bir kilitle yazılır.
    import time
    kilit = sayac + ".kilit"
    for _ in range(500):
        try:
            fd = os.open(kilit, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            break
        except OSError:
            time.sleep(0.01)
    else:
        fd = None
    try:
        with open(sayac, "a", encoding="utf-8") as f:
            f.write("x")
    finally:
        if fd is not None:
            os.close(fd)
            os.unlink(kilit)
if kip == "hata":
    print("usage limit reached", file=sys.stderr)
    sys.exit(1)
if kip == "cop":
    print("Üzgünüm, bunu JSON olarak veremiyorum.")
    sys.exit(0)
if kip == "bos":
    sys.exit(0)
if kip == "yavas":
    import time
    time.sleep(5)
if kip == "tuhaf":
    print('[1, null, "metin", {"no": "x"}, {"no": 1, "is": ["a"], "satir": {"a": 1}}, {"no": 2, "is": 5, "satir": null}, [3]]')
    sys.exit(0)
if "<kaynak_kart" in istem or "<onceki_cevap>" in istem:
    # Bilgi kartı işçisi (v2/isle.py). İlk çağrıda kip'e göre kusurlu cevap verebilir; düzeltme çağrısında temiz cevap verir.
    duzeltme = "<onceki_cevap>" in istem
    isler = re.findall(r'^- \[([^\]]+)\]', istem.split("KATEGORİLER")[0], re.M)
    kategoriler = re.findall(r'^- \[([^\]]+)\]', istem.split("KATEGORİLER")[-1], re.M) or ["guc-yetmeyince"]
    if duzeltme:
        kategoriler = [k.strip() for k in re.search(r"şu anahtarlardan 1-3 tane: ([^\n]+)\.", istem).group(1).split(",")]
    kart = {"ad": "Kiralık ekran kartı", "tur": "arac", "ne": "Güçlü ekran kartlı makineyi saatlik kiralama hizmeti.",
            "durumlar": [kategoriler[0]], "kategori_onerisi": "", "isler": isler[:1],
            "tetik": ["render çok uzun sürüyor", "bellek yetmiyor", "ekran kartı yine gitti"],
            "bedel": "ucretli", "bedel_notu": "0,34-0,69 dolar/saat", "dogrulama": "dogrulandi",
            "dogrulama_notu": "Sağlayıcının fiyat sayfasına baktım: saatlik fiyat tablosu duruyor.",
            "bakilan": ["https://ornek.invalid/fiyat"], "tazelik": "cabuk-eskir", "bagli": [], "arama_sayisi": 2,
            "metinler": {"ne": "Güçlü bir makineyi saatlik kiralarsın, iş bitince kapatırsın.",
                         "fiyat": "Saatlik 0,34-0,69 dolar arası.", "cozum_olur": "render laptopta saatler sürüyorsa; model laptopta açılmıyorsa",
                         "cozum_olmaz": "Premiere'in kendi render'ı.", "dikkat": "Kapatmayı unutursan ücret yazar."}}
    if kip == "bilgi-hep-yanlis-kategori" or (kip == "bilgi-yanlis-kategori" and not duzeltme):
        kart["durumlar"] = ["uydurma-kategori"]
    if kip == "bilgi-karma-kategori":
        kart["durumlar"] = [kategoriler[0], "uydurma-kategori"]
    if kip == "bilgi-hukum" and not duzeltme:
        kart["metinler"]["dikkat"] = "Pahalı, şimdilik geç."
    if kip == "bilgi-adressiz":
        kart["bakilan"] = []
    if kip == "bilgi-zarf-aramasiz":   # komut zarfı: tek adım, internet aracı yok; yine de 'doğrulandı' diyor
        print(json.dumps({"type": "result", "is_error": False, "num_turns": 1, "total_cost_usd": 0.01,
                          "usage": {"server_tool_use": {"web_search_requests": 0, "web_fetch_requests": 0}},
                          "result": json.dumps(kart, ensure_ascii=False)}, ensure_ascii=False))
        sys.exit(0)
    if kip == "bilgi-ayrica":
        kart["ayrica"] = ["soruyla açılan kısa tanıtım videosu biçimi", "altyazıyı kelime kelime boyayan kurgu"]
    if kip.startswith("bilgi-akis") and not duzeltme:   # adım adım akış (stream-json): araç listesi, araç çağrıları, sonuç zarfı
        araclar = ["WebFetch", "WebSearch"] + (["Bash", "Write"] if kip == "bilgi-akis-fazla-arac" else [])
        olaylar = [{"type": "system", "subtype": "init", "tools": araclar},
                   {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "a1", "name": "WebSearch", "input": {"query": "kiralık ekran kartı fiyat"}}]}},
                   {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "a1", "content": "sonuçlar"}]}}]
        if kip != "bilgi-akis-yalniz-arama":
            olaylar += [{"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "s1", "name": "WebFetch", "input": {"url": "https://ornek.invalid/fiyat"}}]}},
                        {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "s1", "content": "fiyat tablosu"}]}},
                        {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "s2", "name": "WebFetch", "input": {"url": "https://ornek.invalid/kapali"}}]}},
                        {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "s2", "is_error": True, "content": "403"}]}}]
        kart["bakilan"] = ["https://ornek.invalid/fiyat", "https://ornek.invalid/yalniz-aramada"]
        olaylar.append({"type": "result", "is_error": False, "num_turns": len(olaylar), "total_cost_usd": 0.02,
                        "result": json.dumps(kart, ensure_ascii=False)})
        print("\n".join(json.dumps(o, ensure_ascii=False) for o in olaylar))
        sys.exit(0)
    print("Kart:\n```json\n" + json.dumps(kart, ensure_ascii=False) + "\n```")
    sys.exit(0)
nolar = [int(n) for n in re.findall(r'<kart no="(\d+)">', istem)]
anahtarlar = re.findall(r'^### \[([^\]]+)\]', istem, re.M)
cevap = []
for no in nolar:
    oge = {"no": no, "kisa_ad": f"Deneme kartı {no}", "is": anahtarlar[0], "nereye": "ilk adım",
           "satir": "Aracı kur, tek bir kısa deneme yap ve sonucu yaz. " + os.environ.get("SAHTE_EK", ""),
           "gerekce": "Kartın konusu bu işin kapsamında.", "kanit": "yalniz-soz", "kanit_notu": "yalnız videonun sözü", "neden_yok": ""}
    if kip == "yok":
        oge.update({"is": "yok", "satir": "", "neden_yok": "Hiçbir işin kapsamına girmiyor."})
    if kip == "kanit-iddiasi":
        oge["kanit"] = "kanitli"
    if kip == "yanlis-is":
        oge["is"] = "boyle-bir-is-yok"
    cevap.append(oge)
if kip == "eksik":
    cevap = cevap[:-1]
print("İşte sonuç:\n```json\n" + json.dumps(cevap, ensure_ascii=False) + "\n```")
