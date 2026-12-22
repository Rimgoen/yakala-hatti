# Yakala v2: sindirim ve sabah raporu

Bu klasör canlı hattan bağımsızdır: `al.py`, `analiz.py`, `bildir.py`, `bekci.py` dosyalarına dokunmaz (ortak kullandığı tek parça `yakala/akis.py`, işçi akışını çözen saf fonksiyon), hiçbir nota yazmaz, kendiliğinden çalışmaz. Klasörü silmek v2'yi tamamen söker.

Komutlardaki `../veri/` (kart klasörü, kapsam dosyası) ve `teslim/` (çıktı) klasörleri depoda yoktur: girdi kendi not sisteminden verilir, çıktı git dışında kalır (`.gitignore`).

## Tek komut
```
python3 -m v2.calistir --kartlar ../veri/kartlar --kapsam ../veri/kapsamlar.md --cikti teslim --yakalananlar ../veri/yakalananlar
```
- Girer: kart klasörü (`*.md`) ve işlerin kapsam dosyası.
- Çıkar (yalnız `--cikti` klasörüne): `sindirim.json` (kart başına sonuç), `telegram.txt` (sabah raporu, düz metin, en çok 3.500 karakter), `--yakalananlar` verilirse `olcum.md`.
- Çıkış kodu: **0** rapor çıktı · **2** girdi hatası (kart klasörü yok, klasörde hiç kart yok, iş listesi yok ya da boş, geçersiz `--bitis`); `telegram.txt` içine "Sabah raporu çıkmadı: neden" yazılır, durum dosyasına dokunulmaz · **3** arıza (modele giden kartların yarısından çoğu sindirilemedi); rapor "sindirilemedi, bu bir arıza" der, eski iyi sonuçlar korunur. Canlıda sarmalayıcı bu koda bakar: 0 değilse raporu "eylem raporu" diye göndermez, arıza haberi verir.
- Ek seçenekler: `--son 5` (yalnız en yeni 5 kart, deneme için), `--gun 3` (rapor kaç günü kapsar), `--bitis 2026-11-29` (raporun son günü; verilmezse en yeni kartın günü), `--bastan` (hazır sonuçları kullanma, hepsini yeniden sor), `--onceki-kosu dosya.json` (iki koşunun tutarlılığını ölçüme ekler), `--ayar dosya.json`.

## Ne yapar
1. **Kart okur** (`kart.py`): kartın içerik bölümlerini (ne anlatıyor, görüntü, kaynağa inme notu, kullanıcının notu, dökümün başı) kısa metne çevirir. Eski hattın yorum bölümlerinden yalnız "sen nerede kullanırsın" verilir (ilk 750 karakter): kullanıcının engelleri orada yazar (aboneliği yok, pahalı, cihazında çalışmaz) ve satır bunu bilmek zorundadır. Proje ataması, "sıradaki adım" ve özet verilmez; iş seçimi eski atamadan olabildiğince bağımsız kalsın diye. Kartın tarihi gerçek bir gün değilse (ör. 31 Kasım) dosya adındaki tarihe bakılır; o da geçersizse kart tarihsiz sindirilir, raporda "tarihi okunamayan N kart" diye geçer. Bağlantılar açılmaz, modele de gitmez. Boş, bozuk ya da içeriksiz kart modele gitmez; "işlenemedi: neden" olarak kaydedilir.
2. **Sindirir** (`sindir.py`): kartları günlerine göre 10'arlı gruplarla modele verir. Soru: "Bu, kullanıcının hangi işine, nereye, nasıl girer?" Kart başına: iş (ya da "yok" ve nedeni), işin içinde nereye, somut tek satır, gerekçe. **Kanıt işaretini model değil kod verir:** kartta "<asistanın adı> kaynağa indi" (ya da yalnız "Kaynağa indi") bölümü doluysa `kanitli`, değilse `yalniz-soz` (videoda görünen README kanıt sayılmaz). Cevap biçim denetiminden geçer: tanınmayan iş adı, boş satır kabul edilmez. Bir grup en çok iki kez denenir (ikincide yalnız eksik kalanlar); olmazsa o kartlar "işlenemedi" olur (`ariza: true`; sade neden `neden` alanında, teknik hata metni yalnız `ayrinti` alanında), çalışma durmaz.
3. **Rapor yazar** (`rapor.py`): model çağırmaz. Son 3 günün kartlarını işe göre gruplar; bağlantı, dosya yolu, kimlik numarası ve işaretlemeyi ayıklar. Her işin içinde en yeni kart üstte. Hiçbir adım cümlenin ortasında kesilmez: sınırı aşarsa önce yer bilgisini atar, sonra en eski karttan başlayarak adımı tam yazılan kart sayısını azaltır; adımı yazılmayan kartlar o işin altında "yalnız adıyla" sayılır ve ilk satır kaç tanesinin tam göründüğünü söyler. Model arızasında "N şey yakaladın, 0 tanesi işine giriyor" demez; "sindirilemedi, bu bir arıza" der.
4. **Ölçer** (`olcum.py`): v2'nin seçtiği işi bugünkü listelerle karşılaştırır, boş fiil sayar. Hüküm vermez.

## İkinci kez çalıştırınca (durum dosyası)
`sindirim.json` durum dosyasıdır; bir kart **bir kez** sindirilir:
- Kartın modele giden metni ve istem sürümü (`sindir.py` içinde `SURUM`) aynıysa hazır sonuç kullanılır. Kapsam dosyasında bir şey değişmesi kartları yeniden sordurmaz; yalnız seçtiği iş listeden kalkmış kartlar yeniden sorulur. Kuralları değiştiren `SURUM`'u da artırır (o zaman hepsi yeniden sorulur) ya da `--bastan` verir.
- Yeniden sorulan kartta model hata verirse eski iyi sonuç silinmez, `bayat: true` işaretiyle korunur; sonraki koşuda yeniden denenir.
- Koşuya girmeyen kartların (ör. `--son 5`) eski sonuçları `saklanan` altında durur; durum küçülmez.
- Dosya önce geçici ada yazılıp yerine konur; okunamayan eski durum silinmez, `sindirim.bozuk.json` diye kenara alınır.
- Bu, günden güne tutarlılığı sağlar; **ilk kararın kendisi** hâlâ modele bağlıdır (aynı istemle iki taze koşuda 95 kartın 14'ü farklı işe gitti, denetçinin ölçümü).

98 kartın ilk koşusu 10 model çağrısıdır (yaklaşık 2-3 dakika, 3 çağrı yan yana).

## İşçi modeli değiştirmek
Komut `v2/ayar.json` içindeki `model_komutu` satırında; `YAKALA_V2_MODEL` ortam değişkeni onu ezer. Komut istemi standart girdiden alıp cevabı standart çıktıya yazan herhangi bir şey olabilir (ör. başka bir model aracı). Varsayılan: `~/.local/bin/claude -p --model sonnet --tools "" --strict-mcp-config --no-session-persistence`.

## Ayarlar (`ayar.json`)
`bilgi_kullanici_baglami` (kullanıcının cihaz, bütçe ve abonelik durumu; boşsa kökteki `ayarlar.json` içindeki `kullanici_baglami` okunur), `grup_boyu`, `paralel`, `model_zaman_asimi_sn`, `kart_metin_siniri`, `rapor_karakter_siniri`, `rapor_gun`, raporun ilk ve son satırı, `ek_hedefler` (kapsam dosyasında olmayan hedefler; şimdilik yalnız "Denenecek araçlar"), `bos_fiiller` (ölçümde sayılan fiiller).

## Sınamalar
```
python3 -m unittest discover testler
```
v2 sınamaları `testler/test_v2.py`; gerçek model yerine `testler/v2_sahte_model.py` koşar (ağ gerekmez).

## Bilinen sınırlar
- İşler yalnız kapsam dosyasından gelir; orada olmayan bir iş (ör. tasarım ilhamı rafı) seçilemez.
- Model her koşuda aynı kararı vermeyebilir; tutarlılık `olcum.md`'de sayıyla durur.
- "Kanıtlı" yalnız kartta kaynağa inme bölümü olduğunu söyler; v2 hiçbir aracı kendisi denemez (bu, tasarımın 3. adımı).
- "Sen nerede kullanırsın" bölümü eski hattın yorumudur ve bazen bir iş adı içerir; iş seçimini bir miktar eski atamaya yaklaştırabilir (`olcum.md` 1. bölümü okurken akılda tutulmalı).
- Rapor penceresi bugüne değil en yeni kartın gününe bağlıdır (`--bitis` verilmezse); yeni kart gelmezse aynı rapor yinelenir. Canlıda sarmalayıcı `--bitis` ile dünü verir.
- Rapor Telegram'a kendisi gitmez; yalnız metni üretir.

---

# İkinci dilim: bilgi kartı, kategori dizini, "bizde var mı" araması (30.11.2026, deneme)

İlk dilim karta "şimdi yapılacak iş var mı?" diye soruyordu; bu dilim **"bu, hangi durumda çözüm olur?"** diye sorar. Yine canlı hattan bağımsızdır: hiçbir nota yazmaz, kendiliğinden çalışmaz. İlk dilimin komutu ve davranışı değişmedi.

## Tek kaynak: bilgi kartı
Yakalanan her şey için **tek dosya** (`<çıktı>/kartlar/*.md`). Dizin ve iş görünümleri karttan üretilir; elle kopya tutulmaz.
- **Üst bilgi** (program ve model okur; her satır `alan: JSON değeri`): `id` (kaynak kartın dosya adı), `ad`, `tur`, `ne`, `durumlar` (kategori listesinden 1-3; boş olamaz), `isler` (boş olabilir), `tetik` (o durumda söylenecek 3-6 günlük söz), `ayrica` (kaynağın asıl konusu dışındaki ikinci bulgular, 0-4 kısa söz; aramada bulunur), `bedel` + `bedel_notu`, `dogrulama` + `dogrulama_notu` + `bakilan` (gerçekten **açılan** sayfalar; akış varsa kod sayar) + `aramada_gorulen` (açılmadan yalnız arama sonucunda görülen adresler), `kaynak_tarihi`, `son_bakildi`, `tazelik`, `bagli`, `gecerli` (+ `gecersiz_neden`, `gecersiz_tarih`), `kategori_onerisi`.
- **Gövde** (kullanıcı okur): Ne · Fiyat · Doğrulama (kaç sayfa açıldığıyla) · Bizim işlerde nerede çözüm olur · Nerede çözüm olmaz · Bu kaynakta ayrıca · Bağlı yakalananlar · Şu sözleri duyunca akla gelmeli · Dikkat. Biçimi kod kurar; model yalnız metinleri yazar.
- Dosya adı id'nin ilk 40 karakteridir (dizin satırı 220 karakteri geçmesin diye); tam id üst bilgidedir.
- Geçersiz kart **silinmez**: `gecerli: "hayir"` yapılır, neden ve tarih yazılır; dizinden düşer, dosyası durur.

## Komutlar
```
python3 -m v2.isle  --kartlar ../veri/kartlar --kapsam ../veri/kapsamlar.md --cikti teslim/bilgi --katalog teslim/sindirim.json --sec 2026-11-24-1750,2026-11-27-2328
python3 -m v2.dizin --bilgi teslim/bilgi --kapsam ../veri/kapsamlar.md
python3 -m v2.bul "render çok uzun sürüyor"
python3 -m v2.bul --kategori guc-yetmeyince
python3 -m v2.bilgi_olcum --bilgi teslim/bilgi --kapsam ../veri/kapsamlar.md --sorular teslim/bilgi/arama-sorulari.json --kaba-sayim teslim/bilgi/kategori-kaba-sayim.json
```
- **`v2.isle`** (model çağırır): seçilen kartları işler, kartı yazar, sonra dizini, `kayit.md`, `telegram.txt` ve `kosu.json` dosyalarını üretir. `--sec` verilmezse klasördeki bütün kartlar. Kartı zaten olan yeniden sorulmaz (`--bastan` ile sorulur). Çıkış: 0 bitti · 2 girdi hatası · 3 arıza (modele giden kartların yarısından çoğu işlenemedi).
- **`v2.dizin`** (model yok): `dizin.md` (başta kategori listesi: tanım, kart sayısı, örnek sözler; sonra kategori başına kartlar, kart başına tek satır, en çok 220 karakter) ve `isler/<iş>.md`. Her seferinde baştan yazar: elle eklenen satır kaybolur, iki üretim bayt bayt aynıdır. Kusurlu kart dizine girmez, dizinin sonunda nedeniyle listelenir (çıkış 1).
- **`v2.bul`** (model yok): tetik sözleri, ad, `ne`, `ayrica` ve kartın kategorilerinin tanımı ile örnek sözlerinde arar; en iyi 5 kartın dizin satırını, tazelik ve doğrulama uyarısını, eşleşen ve eşleşmeyen sözleri basar. **Sözle bulamayınca "bizde yok" hükmü vermez** (denetim, 30.11): `Sözle bulamadım…` der, kartı olan kategorileri basar; hükmü kategoriye bakan verir (`--kategori <anahtar>` o kategorinin kartlarını basar); son satır koşulludur: `Hiçbiri uymuyorsa: Bizde yok. Saha araştırması yap; bulduğunu bilgi kartı olarak ekle.` Eşleşme zayıfsa (puan 0,5 altı) kartın yanında kategori listesi de basılır. Tam `Bizde yok…` cümlesi yalnız hiç kart yokken ya da soru boşken çıkar. Klasör: `--bilgi`, yoksa `YAKALA_V2_BILGI`, yoksa ayardaki `bilgi_klasoru`.
- **`v2.bilgi_olcum`** (model yok): `olcum.md` dosyasını kurar (süre, tahmin, dizin kanıtı, arama sınaması, hüküm sözü sayımı).

## Kodun verdiği, modelin veremediği kararlar
- `id`, `kaynak_tarihi`, `son_bakildi`, `gecerli`: koddan.
- **Kategori yalnız listeden** (`v2/kategoriler.json`, 15 durum): listede olmayan kategori `durumlar`dan çıkarılıp `kategori_onerisi`ne taşınır; liste kendiliğinden büyümez. Öneriler `kayit.md`de toplanır; eklemek kullanıcının kararı.
- **Uydurma doğrulama olmaz:** model "doğrulandı" dese de bakılan adres yazmadıysa ya da hiç internet aracı kullanmadıysa kod `kaynagin-sozu`ne indirir.
- **Arama özeti kaynak değildir (denetim, 30.11):** işçinin adım adım akışından kod, gerçekten açılan sayfaları sayar (hata dönen açma sayılmaz). `bakilan` bu listedir, modelin beyanı değil; modelin yazıp açmadığı adres `aramada_gorulen`e gider. Hiç sayfa açılmadıysa doğrulama `kaynagin-sozu`ne iner. İstem, kaynak kartta adı ya da adresi geçen sayfanın aramadan önce doğrudan açılmasını ister; karttaki adresler ve depo adları isteme ayrıca listelenir.
- **İşçide yalnız internet okuma aracı (denetim, 30.11):** akışın ilk satırındaki araç listesinde `bilgi_izinli_araclar` dışında araç varsa kart yazılmaz ("işçi komutu internet okuma dışında araç açıyor"), koşu arıza sayar. Okunan sayfa işçiye buyruk verebileceği için.
- **Hüküm yok:** gövdede "geç", "kurma", "gerek yok", "işine yaramaz", "bekle" gibi sözler (liste `bilgi.py` içinde), bağlantı, dosya adı, komut varsa kart yazılmaz; model bir kez aramasız düzeltme çağrısıyla düzelttirilir (kart başına en çok 2 çağrı). Olmazsa kart "işlenemedi" olur.

## İşçi modeli
`ayar.json` içinde `bilgi_model_komutu` (ortam değişkeni `YAKALA_V2_BILGI_MODEL` ezer). Şu an: `claude -p --model sonnet --tools "WebSearch,WebFetch" --allowedTools "WebSearch,WebFetch" --strict-mcp-config --no-session-persistence --output-format stream-json --verbose`. **`--tools` kısıtlar, `--allowedTools` yalnız izin verir:** ilki olmadan işçide 25 araç açık kalıyordu (komut çalıştırma, dosya yazma, zamanlama; ölçüm denetim kaydında, o kayıt bu depoda değil); ikisi birlikte 2 araç kalır ve sayfa açma doğrudan çalışır. Komut istemi standart girdiden alıp cevabı standart çıktıya yazan her şey olabilir: düz metin, `--output-format json` zarfı (adım sayısı ve liste fiyatı ölçülür) ya da `stream-json --verbose` akışı (ayrıca açık araçlar, arama ve açılan sayfa kodla sayılır). Başka bir işçide araç adları farklıysa `bilgi_izinli_araclar` ve `yakala/akis.py` `akis_coz` içindeki araç adları (WebSearch, WebFetch) birlikte değişir. Model boş bir geçici klasörde koşar (proje kurallarını yüklemesin diye).

## Bilinen sınırlar (ikinci dilim)
- Arama **kök eşleşmesidir** (ilk 4 harf ortaksa eşleşir), anlam araması değildir: kartta geçmeyen kelimeyle söylenen aynı durumu bulmaz (denetçinin 6 sözünden 1'i bulundu), ortak kök yüzünden ilgisiz kart da getirebilir. Bu yüzden bulamayınca hüküm vermez, kategori listesini basar; kategoriden seçmeyi kullanan model yapar. Bunun işe yaradığı ölçülmedi (model çağrısı gerekir).
- Açılan sayfa kodla sayılır ama **içerik geldi mi bilinmez**: giriş ya da ödeme duvarı dönen sayfa da "açıldı" sayılır (denemede bir kartta 2 sayfa böyleydi; kart yine de "kaynağın sözü" dedi). "En çok 4 arama ya da sayfa" kuralı hâlâ yalnız modele söyleniyor; kod aşımı kayda yazar, durdurmaz.
- Araç denetimi çağrıdan **sonra** yapılır (akışın ilk satırı okunur): yanlış komutla bir çağrı yine de koşmuş olur, ama kartı yazılmaz ve koşu arıza verir.
- `ayrica` (ikinci bulgu) kartın içinde bir satırdır: sözle aranınca bulunur ama kategori dizininde kendi satırı yoktur ("kısa videoya biçim ve kanca" kategorisi bu yüzden boş görünür). Satır mı ayrı kart mı, kullanıcının kararı.
- Doğrulama etiketi koşudan koşuya oynayabilir (ses kartı üç koşuda 1 "doğrulandı", 2 "kısmen"; içerik üçünde de aynı).
- `bagli` alanını model, öbür kartların yalnız kısa adına bakarak seçer; gövdedeki "Bağlı yakalananlar" adları yazıldığı andaki adlardır.
- "Aynı şey yeniden yakalandı" tanıması yalnız aynı kart kimliğiyle çalışır; aynı aracı anlatan başka bir video ayrı kart olur.
- Bilgiyi tazeleme (eski kartın fiyatına yeniden bakma) bu dilimde yok; `v2.bul` yalnız uyarır.
- Gövde, üst bilgiden yazım anında kurulur; üst bilgi elle değişirse gövde kendiliğinden yenilenmez.
