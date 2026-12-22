"""İşçi modelin adım adım akışını (stream-json) çözer: açılan sayfayı ve kullanılan aracı model değil kod sayar."""
import json
import re


_ICERIK_DEGIL = re.compile(r"\bHTTP(/[\d.]+)?[ :]+[345]\d\d\b|status( code)?[ :]+[345]\d\d\b|^\W*(error\W+)?[345]\d\d\b"
                           r"|\b[45]\d\d (not found|forbidden|unauthorized|bad gateway|service unavailable|internal server error)\b"
                           r"|REDIRECT DETECTED|redirects to a different host", re.I)


def _icerik_geldi(icerik):
    """Sayfa açma cevabında gerçekten sayfa içeriği var mı. Boş cevap, HTTP 3xx/4xx/5xx ve "başka siteye yönlendiriyor" bildirimi
    içerik değildir (yönlendirilen adres ayrıca açılırsa o sayılır)."""
    if isinstance(icerik, list):
        icerik = "\n".join(str(b.get("text") or "") for b in icerik if isinstance(b, dict))
    metin = icerik.strip() if isinstance(icerik, str) else ""
    return bool(metin) and not _ICERIK_DEGIL.search(metin[:400])


def akis_coz(cikti):
    """(zarf, akış). Komut tek bir JSON zarfı ('--output-format json') ya da satır satır akış ('stream-json --verbose') dönebilir.
    Akıştan KODUN saydığı ölçü çıkar: işçide açık araçlar, yapılan aramalar, gerçekten açılan sayfalar (hata dönmeyen sayfa açma),
    açılamayanlar, internet aracı dışındaki araç denemeleri. Zarf ya da akış yoksa (düz metin cevap) (None, None)."""
    try:
        tek = json.loads(cikti)
    except ValueError:
        tek = None
    if isinstance(tek, dict):
        return (tek if "result" in tek and "type" in tek else None), None
    olaylar = []
    for satir in cikti.splitlines():
        try:
            o = json.loads(satir)
        except ValueError:
            continue
        if isinstance(o, dict) and o.get("type"):
            olaylar.append(o)
    zarf = next((o for o in reversed(olaylar) if o.get("type") == "result" and "result" in o), None)
    if zarf is None:
        return None, None
    akis = {"araclar": None, "aramalar": [], "acilan": [], "acilamayan": [], "baska_arac": []}
    bekleyen = {}
    for o in olaylar:
        if o.get("type") == "system" and o.get("subtype") == "init" and isinstance(o.get("tools"), list):
            akis["araclar"] = [str(t) for t in o["tools"]]
        icerik = (o.get("message") or {}).get("content") if o.get("type") in ("assistant", "user") else None
        for c in icerik if isinstance(icerik, list) else []:
            if not isinstance(c, dict):
                continue
            if c.get("type") == "tool_use":
                girdi = c.get("input") if isinstance(c.get("input"), dict) else {}
                if c.get("name") == "WebFetch" and girdi.get("url"):
                    bekleyen[c.get("id")] = str(girdi["url"])
                elif c.get("name") == "WebSearch":
                    akis["aramalar"].append(str(girdi.get("query", ""))[:200])
                else:
                    akis["baska_arac"].append(str(c.get("name")))
            elif c.get("type") == "tool_result" and c.get("tool_use_id") in bekleyen:
                adres = bekleyen.pop(c["tool_use_id"])
                kotu = bool(c.get("is_error")) or not _icerik_geldi(c.get("content"))
                hedef = akis["acilamayan"] if kotu else akis["acilan"]
                if adres not in hedef:
                    hedef.append(adres)
    akis["acilamayan"] += [a for a in bekleyen.values() if a not in akis["acilamayan"]]   # cevabı gelmeyen açma denemesi
    return zarf, akis
