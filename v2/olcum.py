"""Ölçüm (hüküm değil): v2'nin seçtiği iş, bugünkü hattın atamasıyla kaç kartta aynı; boş fiil sayımı."""
import re
from pathlib import Path


def eski_atamalar(klasor):
    """yakalananlar listelerinden {kart kimliği: {proje: eski satır}}."""
    atama = {}
    for yol in sorted(Path(klasor).glob("*.md")):
        metin = yol.read_text(encoding="utf-8", errors="replace")
        m = re.search(r'^project:\s*(\S+)', metin, re.M)
        proje = m.group(1).strip() if m else yol.stem
        for blok in re.split(r'^### ', metin, flags=re.M)[1:]:
            k = re.search(r'\[\[[^\]|]*?/([^/\]|]+)\|Kart\]\]', blok)
            if not k:
                continue
            satir = re.search(r'^- (?!\[Kaynak\])(.+)$', blok, re.M)
            atama.setdefault(k.group(1).strip(), {})[proje] = (satir.group(1).split(" · Tetik:")[0].strip() if satir else "")
    return atama


def _fiil_kaliplari(bos_fiiller):
    ek = r'(?:y?[ıiuü]n(?:[ıiuü]z)?|y?[ae]l[ıi]m|m[ae]k|s[ıiuü]n|y?[ae]bilirsin|y?[ıiuü]p|[ıiuü]lmal[ıi]|m[ae]l[ıi]sin)?'
    return [re.compile(r'^' + r'\s+'.join(re.escape(p) for p in f.split()) + ek + r'$', re.I) for f in bos_fiiller]


def bos_fiil(satir, bos_fiiller):
    """(başta mı, sonda mı). Türkçede buyruk fiili çoğunlukla cümlenin sonundadır; ikisi de sayılır."""
    kelimeler = re.findall(r"[^\W\d_]+", satir.replace("İ", "i").replace("I", "ı").lower())
    if not kelimeler:
        return False, False
    kalip = _fiil_kaliplari(bos_fiiller)
    bas = any(k.match(" ".join(kelimeler[:n])) for k in kalip for n in (1, 2, 3))
    son = any(k.match(" ".join(kelimeler[-n:])) for k in kalip for n in (1, 2, 3))
    return bas, son


def olc(sindirim, atama, bos_fiiller):
    sonuclar = {s["kart"]: s for s in sindirim["sonuclar"]}
    ayni, farkli, disarida = [], [], 0
    for kimlik, projeler in sorted(atama.items()):
        s = sonuclar.get(kimlik)
        if s is None:
            disarida += 1          # liste 14 günden eski kartları da içerir
            continue
        if s["durum"] != "sindirildi":
            farkli.append((s, projeler, "işlenemedi"))
        elif s["is"] in projeler:
            ayni.append((s, projeler))
        else:
            farkli.append((s, projeler, s["is"]))
    satirlar = [s for s in sindirim["sonuclar"] if s["durum"] == "sindirildi" and s["is"] != "yok"]
    bas = [s for s in satirlar if bos_fiil(s["satir"], bos_fiiller)[0]]
    son = [s for s in satirlar if bos_fiil(s["satir"], bos_fiiller)[1]]
    return {"ayni": ayni, "farkli": farkli, "liste_disi": disarida, "satirlar": satirlar, "bos_bas": bas, "bos_son": son}


def yaz(sindirim, atama, bos_fiiller, ornek=5, diger=None):
    o = olc(sindirim, atama, bos_fiiller)
    ad = {i["anahtar"]: i["ad"] for i in sindirim["isler"]}
    ad["yok"] = "hiçbir işe girmiyor"
    ad["işlenemedi"] = "işlenemedi"
    toplam = len(o["ayni"]) + len(o["farkli"])
    dagilim = {}
    for s in sindirim["sonuclar"]:
        a = s["is"] if s["durum"] == "sindirildi" else "işlenemedi"
        dagilim[a] = dagilim.get(a, 0) + 1
    kanitli = sum(1 for s in sindirim["sonuclar"] if s.get("kanit") == "kanitli")
    m = ["# Ölçüm: v2 sindirimi ile bugünkü atama", "",
         "Bu sayfa sayım yapar, hüküm vermez. 'Farklı' yanlış demek değildir: bugünkü atama da bir modelin kararı; hangisinin doğru olduğuna denetçi ve kullanıcı bakar.", "",
         "## 1. İş seçimi: bugünkü atamayla karşılaştırma",
         f"- Bugünkü listelerde bir işe atanmış ve bu 14 günlük kart kümesinde bulunan kart: **{toplam}**",
         f"- v2 aynı işi seçti: **{len(o['ayni'])}**",
         f"- v2 farklı seçti: **{len(o['farkli'])}**" + (f" (oran: {len(o['ayni'])}/{toplam} aynı)" if toplam else ""),
         f"- Listelerde olup bu kart kümesinde olmayan (14 günden eski) kayıt: {o['liste_disi']} (karşılaştırılmadı)",
         "- Sayım kuralı: bir kart bugünkü listelerde iki işe birden yazılmışsa v2'nin seçtiği iş ikisinden biriyse 'aynı' sayıldı. v2 kart başına tek iş seçer.", ""]
    fark_dagilim = {}
    for s, projeler, yeni in o["farkli"]:
        anahtar = f"{' + '.join(sorted(projeler))} → {ad.get(yeni, yeni)}"
        fark_dagilim[anahtar] = fark_dagilim.get(anahtar, 0) + 1
    if fark_dagilim:
        m += ["Farklıların dağılımı (bugünkü atama → v2):"] + [f"- {k}: {v}" for k, v in sorted(fark_dagilim.items(), key=lambda x: -x[1])] + [""]
    m += [f"### Farklı olanlardan {min(ornek, len(o['farkli']))} örnek"]
    adim = max(1, len(o["farkli"]) // ornek) if o["farkli"] else 1
    for s, projeler, yeni in o["farkli"][::adim][:ornek]:
        m += ["", f"**{s['baslik'][:90]}** ({s['tarih']})",
              f"- Bugünkü atama: {', '.join(sorted(projeler))}. Bugünkü satır: {next(iter(projeler.values()))[:240]}",
              f"- v2: {ad.get(yeni, yeni)}" + (f". Satır: {s.get('satir', '')}" if s.get("satir") else ""),
              f"- v2'nin gerekçesi: {s.get('gerekce') or s.get('neden_yok') or s.get('neden', '')}"]
    m += ["", "## 2. Somut satırlarda boş fiil sayımı",
          f"- Bir işe giren kart (somut satırı olan): **{len(o['satirlar'])}**",
          f"- Boş fiille **başlayan** satır: **{len(o['bos_bas'])}**",
          f"- Boş fiille **biten** satır (Türkçede asıl fiil sonda olduğu için ayrıca sayıldı): **{len(o['bos_son'])}**",
          f"- Sayılan fiiller: {', '.join(bos_fiiller)}",
          "- Sınır: bu bir kelime sayımıdır; satırın gerçekten yapılabilir olup olmadığını ölçmez."]
    isaretli = o["bos_bas"] + [x for x in o["bos_son"] if x not in o["bos_bas"]]
    if isaretli:
        m.append(f"- İşaretlenen satırların tamamı ({len(isaretli)}); hangisinin gerçekten boş olduğuna okuyan karar verir:")
    for s in isaretli:
        m.append(f"  - {s['satir']}")
    m += ["", "## 3. Genel dağılım (bütün kartlar)", f"- Toplam kart: {sindirim['kart_sayisi']}; sindirilen: {sindirim['sindirilen']}; işlenemeyen: {sindirim['islenemeyen']}"]
    m += [f"- {ad.get(k, k)}: {v}" for k, v in sorted(dagilim.items(), key=lambda x: -x[1])]
    m += [f"- 'Kanıtlı' işaretlenen kart: {kanitli}; 'yalnız kaynağın sözü': {sindirim['sindirilen'] - kanitli}", ""]
    if diger:
        eski = {s["kart"]: s for s in diger["sonuclar"] if s["durum"] == "sindirildi"}
        ortak = [(s, eski[s["kart"]]) for s in sindirim["sonuclar"] if s["durum"] == "sindirildi" and s["kart"] in eski]
        ayni_is = [x for x in ortak if x[0]["is"] == x[1]["is"]]
        ayni_kanit = [x for x in ortak if x[0]["kanit"] == x[1]["kanit"]]
        m += ["## 4. Tutarlılık: aynı kartlar iki ayrı koşuda",
              f"- İki koşuda da sindirilen kart: **{len(ortak)}**",
              f"- İki koşuda aynı işe giden: **{len(ayni_is)}**; farklı işe giden: **{len(ortak) - len(ayni_is)}**",
              f"- Kanıt işareti iki koşuda aynı: {len(ayni_kanit)}; farklı: {len(ortak) - len(ayni_kanit)}",
              "- Not: iki koşu arasında istem (kurallar, karta eklenen bölüm) değiştiyse fark yalnız modelin oynaklığı değildir. Kanıt işaretini artık kod verir.",
              "- İş değiştiren kartlar (önceki koşu → bu koşu):"]
        for yeni, es in ortak:
            if yeni["is"] != es["is"]:
                m.append(f"  - {yeni.get('kisa_ad') or yeni['baslik'][:50]}: {ad.get(es['is'], es['is'])} → {ad.get(yeni['is'], yeni['is'])}")
        m.append("")
    return "\n".join(m)
