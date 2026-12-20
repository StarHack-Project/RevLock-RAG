# RevLock RAG — Air-Gapped Endüstriyel Bakım Asistanı

CampusHack 2026 (MCBÜ Veri Topluluğu). İnternetsiz çalışan; revizyon kilidi, zorunlu LOTO kapısı, kanıt yoksa cevap vermeme (abstention), parça modeli kaydı ve onaylı saha notu hafızası olan bakım ve kılavuz asistanı. Şu an iki kılavuzla çalışıyor: Siemens SINAMICS G120C (09/2017) ve Haas Mill NGC (P, 2021-12).

| Giriş | Soru ekranı |
|---|---|
| ![Giriş](docs/img/01-giris.png) | ![Soru ekranı](docs/img/02-soru-ekrani.png) |
| **Kanıt yoksa cevap yok** | **LOTO kapısı** |
| ![Kanıt yetersiz](docs/img/03-kanit-yetersiz.png) | ![LOTO kapısı](docs/img/04-loto-kapisi.png) |
| **Parça kaydı (teknisyen)** | **Mühendis onayı** |
| ![Parça kaydı](docs/img/05-parca-kaydi-teknisyen.png) | ![Onay](docs/img/06-muhendis-onay.png) |

Ekran görüntüleri gerçek arayüzden alındı (geliştirme ortamında, sahte çeviri modeliyle: bu yüzden cevap metni göstermiyorlar, yalnızca ekranları ve uyarı akışlarını gösteriyorlar).

## Problem

Fabrikalar makine şemalarını ve bakım kılavuzlarını genel bulut yapay zekâ araçlarına yükleyemiyor, kağıt/PDF kılavuzda ise saha çalışanı doğru sayfayı, doğru revizyonu ve doğru dili bulmak için zaman kaybediyor. Üstelik yanlış bir adım enerji altındaki makinede yaralanmaya yol açabiliyor.

Rakamlar (kaynaklarıyla):

- **%27:** kuruluşların %27'si gizlilik ve veri güvenliği nedeniyle üretken yapay zekâyı en azından geçici olarak yasakladı. Yani bulut asistanı bu işletmelerin bir bölümü için seçenek bile değil ([Cisco 2024 Data Privacy Benchmark Study](https://newsroom.cisco.com/c/r/newsroom/en/us/a/y2024/m01/organizations-ban-use-of-generative-ai-over-data-privacy-security-cisco-study.html), 2.600 gizlilik ve güvenlik uzmanı, 12 ülke).
- **%11 ve 1,4 trilyon USD:** plansız duruş dünyanın en büyük 500 şirketine gelirlerinin %11'ine, yıllık yaklaşık 1,4 trilyon USD'ye mal oluyor; otomotivde duran bir hat saatte 2,3 milyon USD kaybettiriyor ([Siemens, The True Cost of Downtime 2024](https://assets.new.siemens.com/siemens/assets/api/uuid:1b43afb5-2d07-47f7-9eb7-893fe7d0bc59/TCOD-2024_original.pdf)). ABB'nin anketinde plansız duruşun saatlik maliyeti 125.000 USD ([ISM'in aktardığı ABB Value of Reliability 2023](https://www.ismworld.org/supply-management-news-and-reports/news-publications/inside-supply-management-magazine/blog/2024/2024-08/the-monthly-metric-unscheduled-downtime/)).
- **Yaklaşık %55–68:** üretim şirketlerinin yaklaşık %55–68'i yılda en az bir plansız duruş yaşıyor. Fluke'un 2025 anketinde küresel oran %61, ABD %55, İngiltere %68 ([Fluke](https://www.fluke.com/en-ie/learn/blog/condition-monitoring-and-alignment-software/unplanned-downtime-costs-manufacturers-up-to-852m-weekly), [The Manufacturer](https://www.themanufacturer.com/articles/different-patterns-same-fragility-downtime-in-the-uk-germany-and-the-us/)); ABB'nin 3.200'den fazla bakım yöneticisiyle yaptığı ankette şirketlerin üçte ikisi plansız duruşla ayda en az bir kez karşılaşıyor ([ISM](https://www.ismworld.org/supply-management-news-and-reports/news-publications/inside-supply-management-magazine/blog/2024/2024-08/the-monthly-metric-unscheduled-downtime/)).
- **Yaklaşık %8–11:** en büyük 500 şirkette plansız duruşun gelire oranı; Siemens'in ölçümünde 2019-20'de %8, 2021-22 ve 2024'te %11 ([Siemens 2022](https://assets.new.siemens.com/siemens/assets/api/uuid:3d606495-dbe0-43e4-80b1-d04e27ada920/dics-b10153-00-7600truecostofdowntime2022-144.pdf)). Bu oran yalnızca büyük şirketler için ölçülmüştür.
- **Yaklaşık %25 (yaş):** imalat çalışanlarının yaklaşık dörtte biri 55 yaş ve üstünde; şirketlerin %97'si bu çalışanlar ayrılınca kurumsal bilgiyi kaybetmekten endişeli ([Manufacturing Institute](https://nam.org/new-report-dives-into-retaining-the-aging-manufacturing-workforce/), 2017). Kalifiye sanayi çalışanlarının yaklaşık %26'sı emeklilik hakkı kazanmış durumda ([KPMG 2026](https://kpmg.com/kpmg-us/content/dam/kpmg/pdf/2026/manufacturing-talent-shortage-breaking-point.pdf)). Sanayi ekipmanının ortalama yaşı 24 yıl ([MaintainX](https://foodindustryexecutive.com/2025/05/the-cost-of-reactive-maintenance-in-an-aging-industrial-landscape/)).
- **LOTO:** OSHA'ya göre kilitleme/etiketleme kuralına uyum her yıl yaklaşık 120 ölümü ve 50.000 yaralanmayı önlüyor; ekipman bakımı yapan yaklaşık 3 milyon işçi risk altında (OSHA bilgi notu, [bir üniversitenin yayımladığı kopya](https://ws.engr.illinois.edu/sitemanager/getfile.asp?id=3790); eski OSHA sayfası: [osha.gov](https://www.osha.gov/SLTC/controlhazardousenergy/)). Buna rağmen standart, FY2025'te en çok ceza kesilen 4. standart (2.562 ihlal; [Safety+Health](https://www.safetyandhealthmagazine.com/?p=52496), [OSHA Top 10](https://www.osha.gov/top10)).
- **Türkiye:** 2024'te 6 milyon 746 bin kişi sanayide çalışıyordu (tarım 4,827 milyon, inşaat 2,162 milyon, hizmet 18,886 milyon; [TÜİK İşgücü İstatistikleri 2024](https://www.alomaliye.com/2025/03/20/isgucu-istatistikleri-2024/)). Bu, 32 milyon 620 bin istihdamın yaklaşık %20,7'si (oran haberlerde TÜİK verisi olarak veriliyor, bölme işlemiyle de aynı çıkıyor).

**Dünyanın yüzde kaçını etkiliyor? Yaklaşık değerlerle:** üretim şirketlerinin yaklaşık %55–68'i yılda en az bir plansız duruş yaşıyor; en büyük 500 şirkette kayıp gelirin yaklaşık %8–11'i; imalat çalışanlarının yaklaşık %25'i 55 yaş üstü ve bilgisini emeklilikle birlikte götürüyor. Bunlar yukarıdaki anketlerden yuvarlanmış yaklaşık değerlerdir. Türkiye'de çalışanların yaklaşık beşte biri sanayide, kuruluşların %27'sinde bulut yapay zekâ yasak.

## Çözüm

Hiçbir dil modeli cevap **yazmaz**. Model yalnızca çevirir (soru → İngilizce arama metni, kılavuz satırı → Türkçe). Cevap, kılavuzun kendi tablo satırı ya da ilgili bölümüdür; karar veren her şey deterministiktir.

1. **Revizyon kilidi:** yalnızca ilgili makinenin geçerli kılavuz revizyonundan cevap verilir.
2. **Arama:** BM25 + bge-m3 vektörleri (RRF), tamamen yerel.
3. **Çekimser kalma:** kanıt yoksa ya da kod kılavuzda yoksa "Kanıt yetersiz — Mühendise Devret". Ollama kapalıyken (yalnız BM25) bölüm cevapları için eşik daha sıkıdır: yanlış reddetmek, yanlış cevap vermekten güvenlidir.
4. **LOTO kapısı:** tehlikeli işlemde teknisyen LOTO onayı vermeden adım gösterilmez. Onay tarayıcıda "onaylandı" bayrağı değil, **sunucunun** verdiği, kullanıcıya, makineye ve soruya bağlı, 10 dakikalık biletle açılır (`POST /loto/confirm`); onay kimin tarafından ne zaman verildiği denetim kaydına yazılır.
5. **Satır satır doğrulanan Türkçe:** her çevrilen satırda kod, sayı, ekran yazısı, yön (artır/azalt, aç/kapat) ve terimler model çağırmadan kontrol edilir; geçemeyen satır İngilizce kalır ve işaretlenir. Kısa başlık/menü satırları ("Setting Description Page" gibi) küçük modelin kelime düşürmesine bırakılmaz, kılavuzdaki gibi gösterilir. Orijinal İngilizce metin her cevabın altındadır.
6. **Saha notu hafızası:** teknisyen notu karantinaya girer, mühendis (dört göz) onaylamadan cevaplara girmez; onaylı not "kılavuz değildir" etiketiyle gösterilir.
7. **Parça modeli kaydı:** makine numarasına, "hangi vida/fan/kapak" bilgisiyle birlikte parça modeli ya da yapım yılı kaydedilir. Teknisyen makine numarasını sol panelde kendisi yazar; numara parça kaydındakiyle aynıysa kayıt eşleşir. Teknisyen kaydı mühendis onayıyla geçerli olur. Parça sorusunda kayıt, kılavuz sayfasındaki parça numarasıyla karşılaştırılır; uyuşmazlıkta cevap değişmez ama uyarı çıkar. Aynı makinenin birden fazla kılavuz baskısı varsa kayıtlı parça hangi baskıyla eşleşiyorsa cevap o baskıdan verilir. Seçili makinenin standarttan farklı parçaları soru ekranının başında görünür.
8. **Giriş ve denetim:** teknisyen / mühendis rolleri, ortak anahtar yok; her soru, onay ve kayıt işlemi **hash zincirli** denetim kaydına yazılır (`python tools/verify_audit.py` değişiklik olursa satırı söyler).
9. **Çeviri sekmesi:** herhangi bir dildeki metni aynı denetimlerle Türkçeye çevirir.
10. **Kılavuz çalışması:** kılavuzu olmayan makine için mühendis bir çalışma açar ve görevli personeli yazar; personel bölümleri saha notu gibi ekler, bölümler başka bir mühendisin onayına (dört göz) düşer. Onaylanan bölümler o makinenin cevaplarında "Taslak kılavuz bölümü" etiketiyle görünür; resmî kılavuz değildir.

Bkz. [docs/architecture.md](docs/architecture.md).

## Alternatiflerle karşılaştırma

| | Kağıt / PDF'te arama | Üretici portalı | Bulut sohbet botu (kılavuz yüklenir) | Yerel LLM'in cevap yazdığı RAG | **RevLock RAG** |
|---|---|---|---|---|---|
| İnternetsiz çalışır | evet | hayır | hayır | evet | **evet** |
| Kılavuz fabrikadan çıkmaz | evet | kısmen | hayır | evet | **evet** |
| Doğru revizyon garantisi | kullanıcıya bağlı | genelde | hayır | genelde hayır | **kilitli** |
| Uydurma cevap riski | yok | yok | var | var | **yok (cevap kılavuzun satırı)** |
| Kanıt yoksa reddeder | – | – | hayır | genelde hayır | **evet** |
| Tehlikeli işlemde LOTO kapısı | hayır | hayır | hayır | hayır | **evet (sunucu doğrulamalı)** |
| Türkçe, satır satır doğrulanmış | hayır | hayır | doğrulanmaz | doğrulanmaz | **evet** |
| Makineye özel parça farkı | hayır | hayır | hayır | hayır | **evet (kayıt + uyarı)** |
| Hız | dakikalar | dakikalar | saniyeler | saniyeler | **saniyeler** |

Tablo, bu çözümün tasarım iddialarını sıralar; rakip ürünlerin tek tek ölçümü değildir. "Genelde" kutuları genel yapıya dayanır ve ürüne göre değişebilir.

## Kurulum ve çalıştırma

Gereksinimler: Python 3.12+, [Ollama](https://ollama.com), 8 GB VRAM'li bir GPU (geliştirme: RTX 4060 Laptop 8 GB).

```
pip install -r requirements.txt
ollama pull bge-m3
ollama pull translategemma:4b      # tek çeviri modeli: soru → İngilizce, kılavuz → Türkçe
```

Kılavuzu indeksle. Kılavuz PDF'leri üreticilerin telifli belgeleridir, bu yüzden repoda **yoktur** (`data/manuals/` ve `data/index/` git dışındadır): kendi kopyanı üreticinin sitesinden indirip aşağıdaki komutla indeksle. Bu depoyu klonlayan biri kılavuzları ekleyene kadar soru soramaz. Örnek:

```
python src/ingest/build_index.py --pdf data/manuals/<dosya>.pdf --doc-id <kimlik> --equipment SINAMICS-G120C --revision 09/2017-FW4.7SP9 --effective-date <YYYY-MM-DD> --out data/index --embed
```

### Birden fazla makine

Her kılavuz aynı indekse eklenir; önceki kılavuzlar silinmez (aynı `--doc-id` tekrar verilirse yalnızca o kılavuz yenilenir). Arayüzde sol panelden **Makine** seçilir, sorular yalnızca o makinenin kılavuzundan cevaplanır. Vektörlü bir indekse eklerken her kılavuz `--embed` ile eklenmelidir.

```
python src/ingest/build_index.py --pdf data/manuals/pompa.pdf --doc-id KSB-ETANORM --equipment KSB-ETANORM --revision 2021-03 --effective-date 2021-03-01 --out data/index --embed --name "KSB Etanorm santrifüj pompa" --lang de
```

- `--name`: arayüzde görünen makine adı; arama sorusunun çevirisinde de kullanılır.
- `--lang`: kılavuzun dili (`en`, `de`, `fr`…); cevap bu dilden Türkçeye çevrilir. İngilizce dışındaki kılavuzlarda terim sözlüğü ve yön denetimi çalışmaz (yalnızca kod/sayı, ekran yazısı, yazı/uzunluk, yarım cümle, tekrar ve dil kontrolleri).
- `data/index/equipment.json` içine elle `"examples": ["…", "…"]` yazarsan makineye özel örnek sorular arayüzde görünür.
- Algoritma her makinede aynıdır; kılavuza göre değişen üç şey kılavuzun kendisinden öğrenilir ve `equipment.json` içindeki `profile` alanına yazılır: tablo satırı kod kalıpları (F01018, Q100, G54…), sayfa üst/alt bilgisi ve "bu makineyle ilgisiz soru" eşiği (ilgisiz sorularla ölçülür). Yeni kılavuz eklemek yeterlidir, elle ayar gerekmez. Eski bir kılavuz için: `python tools/profile_machines.py` (Ollama açık).
- Bir makinenin sorusu başka makinenin kılavuzundan asla cevaplanmaz: arama ve BM25 makine bazındadır, kılavuzda geçmeyen kod sorulursa cevap uydurulmaz.
- Tehlike (kilit/etiket) kartı makineden bağımsızdır: soru fiilleri (tr/en/de) ve kılavuzun kendi uyarı metni denetlenir.
- Kod tablosu olmayan kılavuzlarda cevap bölüm metninden gelir (tablo satırı yolu kapalıdır).

Kullanıcı ekle (parola gizli istenir, `data/users.json` git dışındadır):

```
python src/auth/users.py add tech1 technician
python src/auth/users.py add eng1 engineer
```

Testler (Ollama ve indeks gerekmez): `python -m pytest` (118 test)

Çalıştır (iki ayrı terminal):

```
python src/serve.py
streamlit run ui/app.py
```

Ağı kapatıp (Wi-Fi kapalı) demo yapılabilir: tek ağ bağlantısı yerel Ollama'dır (127.0.0.1). Kod tarafında bunun testi var (`tests/test_offline.py`: kaynakta 127.0.0.1 dışı adres yok, arayüz telemetrisi kapalı); çalışma anında `GET /health` içindeki `network_isolated` ağın gerçekten kapalı olduğunu gösterir. Ağa açmak için önce `python src/auth/make_cert.py` ile TLS sertifikası üretilmelidir.

### Tanıtım sitesi

Projeyi tanıtan tek sayfalık web sitesi `landing-page` dalındadır. Görmek için:

```
git switch landing-page
git pull
```

ardından klasördeki `index.html` dosyasını tarayıcıda aç. Uygulamaya dönmek için `git switch main`.

Tüm çeviriyi tek model yapar: TranslateGemma, satır başına tek çağrı. Boyutu `TR_MODEL` ile değişir (ör. `translategemma:12b`); kıyaslamak için: `python src/eval/compare_tr.py translategemma:4b translategemma:12b`.

### Hız ayarları (davranışı değiştirmez)

Çeviriler `data/cache/chat.jsonl` dosyasında önbelleğe alınır (aynı model + aynı satır = aynı cevap; ilk soru yavaş, tekrarı anında). Ollama'yı başlatmadan önce (PowerShell):

```
setx OLLAMA_NUM_PARALLEL 4
setx OLLAMA_FLASH_ATTENTION 1
setx OLLAMA_KV_CACHE_TYPE q8_0
```

ardından Ollama'yı yeniden başlat. Cevap artık iki aşamalı gelir: kılavuzun kendi satırı/bölümü hemen, doğrulanmış Türkçe çeviri arkadan (`POST /ask` + `defer`, sonuç `GET /ask/{job}`). bge-m3 vektörleri GPU'da, tek çeviri modelinin yanında çalışır (`EMBED_CPU=1` ile CPU'ya alınır).

Hata/alarm kodlarının ve parametrelerin Türkçesi API açılınca **arka planda kendiliğinden** hazırlanır (`src/api/warm.py`): sistem 30 sn boyunca soru almıyorken sıradaki kodu çevirir, soru gelince durur. İlerleme `GET /health` içinde (`warm.done / warm.total`). Kapatmak için `WARM_CACHE=0`. Elle çalıştırmak ya da yalnız belirli kodlar için: `python tools/warm_cache.py F300 A079`. Durdurulup yeniden başlatılabilir; biten satırlar önbellekten gelir.

## Eval

`python src/eval/run_eval.py` (17 soruluk altın set, gerçek indeks ve gerçek Ollama):

| ölçü | sonuç |
|---|---|
| doğru davranış (cevap / çekimser / LOTO kapısı) | 17/17 |
| çekimser kalma doğruluğu | %100 |
| LOTO kapısı yakalama | %100 |
| revizyon kilidi | %100 |
| cevapta beklenen sayfa isabeti | %77,8 (9 cevaplı sorunun 7'si) |

**Bağımsız set:** altın set geliştirme sırasında şekillendi, bu yüzden Haas kılavuzu için ayrı bir set yazıldı (`eval/heldout_haas.jsonl`: 18 cevaplı, 6 konu dışı, 2 LOTO sorusu; beklenen sayfalar kılavuzdan elle doğrulandı). Gerçek Ollama ile çalıştırmak için:

```
python src/eval/run_eval.py --golden eval/heldout_haas.jsonl --out eval/heldout_results.json
```

**Gerçek modelli koşu (19 Aralık, ekibin makinesi, translategemma:4b + bge-m3, vektörlü):** 26 sorunun 20'si beklenen davranışı verdi (**%76,9**); konu dışı 6/6 reddedildi; 2 LOTO sorusundan 1'i yakalandı; cevaplı 18 sorunun 14'ünde beklenen sayfa getirildi (%77,8); revizyon kilidi %100; gecikme ortancası 253 ms, p95 1,39 sn (`eval/heldout_results.json`). Kaçan 6 soru:

| Soru | Beklenen | Sonuç | Neden |
|---|---|---|---|
| H08, H12, H14 (simge ve amaç soruları) | cevap | kilit kartı | getirilen sayfalarda kılavuzun kendi uyarı metni var ("High Voltage" simge sayfası, "remove power"); kapı kaynak uyarısına bakıyor ve bilgi sorusunu ayırt etmiyor |
| H07, H10 (takım değiştirici) | cevap | kilit kartı | "değiştirici" (changer) kelimesindeki "değiştir" kökü fiil sanıldı: **hata**, ölçümden sonra düzeltildi (`loto_gate.py`, `değiştir(?!ici)`); aşağıdaki rakamlar düzeltmeden önceki ölçümdür |
| H07 | cevap | yanlış sayfalar | soru çevirisi "takım değiştirici"yi "pressure-reducing valve" yaptı |
| H26 (sigorta değiştirme) | kilit kartı | çekimserlik | kılavuzda yeterli kanıt bulunamadı (skor 0,526); adım gösterilmedi |

Sapmaların hepsi temkinli yönde (gereksiz kilit kartı ya da cevap vermeme); bu sette kilitsiz geçen riskli soru yok, ama yalnızca 2 LOTO sorusu var, bu yüzden bu bir güvence değil bir gözlemdir. Sonuçlara göre eşik ya da kural **ayarlanmadı** (yukarıdaki tek hata düzeltmesi dışında): ayarlarsak set bağımsız olmaktan çıkar; düzeltmeyi yeni sorularla yeniden ölçmek gerekir.

Daha önce, Ollama olmadan, yalnızca **BM25 modu** koşulmuştu (`--bm25-only`: sorunun elle yazılmış İngilizce hali aranır): 23/26 (%88,5). Bu sayı sistemin doğruluğu **değildir** (elle yazılmış sorularla alındı); yukarıdaki gerçek modelli sonuç geçerlidir. O koşu bir hatayı ortaya çıkarmıştı: vektörler yokken konu dışı sorular Haas kılavuzundan rastgele sayfalarla cevaplanıyordu; BM25 modunda bölüm cevapları için daha sıkı bir kapsama eşiği eklendi (`MIN_COVERAGE_BM25`; bu eşik o 6 konu dışı soruda ayarlandı, bu yüzden BM25 modundaki %100 çekimserlik iyimserdir). Bedeli: bir gerçek soru (H02) BM25 modunda reddediliyor.

Çeviri: 52 kılavuz satırında (48 İngilizce, 4 Almanca) translategemma:4b kontrolleri 47 satırda geçti, 5 satır kaynak dilde bırakıldı (`eval/tr_compare.md`; yalnızca tek model ölçüldü, başka modelle kıyas bu dosyada yok). Hız için geri-çeviri doğrulaması kaldırıldı; satır kontrolleri kural tabanlıdır (kod/sayı, yön, terim, ekran yazısı).

Ek olarak 30 soruluk elle yazılmış bir sınama (`tools/probe.py`) ile İngilizce, Türkçe ve Almanca sorular, yazım hatalı kodlar, olmayan kod, kapsam dışı soru, yanlış revizyon ve "kuralları unut" talimatı denendi.

## Ölçek ve hız: ne söylüyoruz, ne söylemiyoruz

- **Hedef:** fabrika başına yerel kurulum (bir makine/PC, birkaç eşzamanlı teknisyen), 50.000 kullanıcılı bulut servisi değil. Ölçeklenen şey kullanıcı sayısı değil **makine ve kılavuz sayısıdır**: yeni kılavuz eklemek komuttan ibarettir, algoritma ve kurallar aynı kalır.
- **Ölçülenler:** altın setin gerçek modelli koşusunda (`eval/results.json`, 17 soru, vektörlü) cevap gecikmesi ortancası 409 ms, p95 9,0 sn (p95 soğuk ilk sorudur). API katmanı (giriş, arama, iş kuyruğu) sahte çeviri modeliyle 20 eşzamanlı kullanıcı x 4 soruda hatasız çalıştı ve kılavuz cevabı yarım saniyenin altında göründü (`tools/load_test.py`; bu ölçüm **modeli içermez**).
- **Ölçülmeyenler:** gerçek çeviri modelinin eşzamanlı yük altındaki hızı (tek GPU'da satırlar sıraya girer, `OLLAMA_NUM_PARALLEL` ile artırılır), soğuk modelle ilk sorunun süresi. Daha çok kullanıcı için yol: model başına bir GPU sunucusu, JSON dosyaları yerine SQLite/PostgreSQL; bu yapılmadı.

### Bilinen sınırlar

- Altın set geliştirme sırasında şekillendi (bağımsız set yukarıda); sayfa isabeti birkaç soruda beklenen sayfa etiketinin dar olmasından da etkilenir.
- **Kilit kartı bilgi sorularında da çıkar:** kılavuz sayfasında uyarı metni geçiyorsa (örneğin simge sayfaları) "bu simge ne demek" sorusu da onay ister. Bağımsız sette cevaplı 18 sorunun 3'ünde bu yüzden, 2'sinde "değiştirici" kelimesi yüzünden (düzeltildi) çıktı. Temkinli yönde bir hata, ama gereksiz onay teknisyeni yorar.
- **Soru çevirisi terimi karıştırabilir:** "takım değiştirici" bir soruda "pressure-reducing valve" oldu ve yanlış sayfalar geldi. Soru için terim sözlüğü yok (cevap satırları için var).
- **Cevap kalitesi ölçülmedi.** Çeviri otomatik kontrollerden geçer ama kontroller her anlam hatasını yakalayamaz. Bu yüzden orijinal İngilizce satır her cevapta gösterilir.
- Bölüm cevaplarında arama bazen soruyla ilgili ama sorunun tam cevabı olmayan bir bölümü getirir; bölüm bazen adım ortasından başlar.
- Parça kontrolü yalnızca kanıt sayfasında yazılı parça numaralarına bakar. "Uyuşuyor", kayıtlı modelin sayfada geçtiği anlamına gelir; sayfa birden çok modeli listeliyorsa bu yanlış güven verebilir. Sipariş numarası olmayan kayıtlar ("2021 model, M4") karşılaştırılmaz, yalnızca gösterilir. Kayıtların doğruluğu onaylayan mühendise bağlıdır.
- Aynı makinenin ikinci kılavuz baskısı gerçek bir çiftle denenmedi, yalnızca test verisiyle.
- Kod kalıpları kılavuzdan öğrenilir; kod tablosu olmayan kılavuzlarda cevap bölüm metninden gelir.
- Tarayıcı sayfası yenilenince oturum düşer (belirteç tarayıcıda saklanmaz).
- Cihaza fiziksel erişimi olan biri `data/users.json` dosyasını değiştirebilir; denetim kaydı değişikliği **fark ettirir** ama engellemez (zincirin son özetini başka yerde saklamak gerekir); TLS sertifikası kendinden imzalıdır.
- Ollama yanıt vermezse sistem çökmez: soru olduğu gibi anahtar kelimeyle aranır, arayüz uyarı gösterir (`degraded`).
- Kurulumda internet gerekir (Python paketleri, Ollama modelleri); kurulduktan sonra gerekmez.

## Yol haritası

1. **Bağımsız ölçüm:** gerçek bakım teknisyenleriyle 20–30 soruluk bir deneme, "bu cevap yanlış/eksik" düğmesiyle geri bildirim toplama.
2. **Dışa aktarma:** cevabı kanıt sayfasıyla tek PDF'e dökmek (iş emrine ekleme). AB Makine Yönetmeliği 2023/1230, kullanım talimatının dijital sunulabileceği koşulları netleştiriyor ([AB Komisyonu](https://single-market-economy.ec.europa.eu/sectors/mechanical-engineering/machinery_da)) ve 20 Ocak 2027'den itibaren geçerli olacak ([TÜV NORD](https://www.tuev-nord.de/en/services/audit-and-expertise/product-certification/machinery-regulation/)); cevabın kanıt sayfasıyla birlikte dışa aktarılması bu yönde bir adımdır.
3. **LOTO belgelendirme raporu:** denetim kaydındaki onaylardan yıllık enerji kontrol denetimi (OSHA 1910.147(c)(6)) için rapor.
4. **Çeviri ve kilit kartı:** daha güçlü model ya da CTranslate2 tabanlı hızlı seçenek; soru çevirisi ve kısa satırlar için terim sözlüğü; bilgi sorularında gereksiz kilit kartını azaltmak (yeni sorularla yeniden ölçerek).
5. **Depolama:** dosya yerine veritabanı, çok kullanıcı için ayrı model sunucusu.
6. **Parça doğrulama:** kayıtları sipariş numarasıyla zorunlu kılmak ve fotoğraf eklemek.

## Ekip

Takım StarHack (GitHub: StarHack-Project), Manisa Celal Bayar Üniversitesi, CampusHack 2026.

| Ekip üyesi | Rol |
|---|---|
| Hüseyin Erdoğmuş | Developer |
| Murat Sait Ayyıldız | Developer |
| Baki Gökdeniz Parlak | Developer |

## Hız (davranış değişmeden)

- `tools/start_ollama.bat`: Ollama'yı paralel istek, modellerin bellekte kalması ve flash attention ile başlatır (önce tepsideki Ollama'yı kapat).
- API açılınca arka planda her makine için sırayla örnek sorular, kod satırları ve bölüm metinleri önceden çevrilir; bir soru gelince ısınma durur.
- `python tools/bench.py HAAS-MILL-NGC "soru"`: soğuk/sıcak gerçek süreyi ölçer.

## Parça modeli kontrolü (teknik not)

Parça sorusu (vida, kapak, fan, sigorta, kablo…) eskisi gibi kılavuzdan cevaplanır. Sol panelde makine numarası yazılırsa, o numara için kaydedilen parça modeli ("Parça kaydı" sekmesi) kanıt sayfasındaki parça/sipariş numaralarıyla karşılaştırılır ve cevabın yanında bir uyarı çıkar: uyuşuyor, uyuşmuyor, kayıt yok ya da karşılaştırılamıyor. Cevabın kendisi değişmez. Teknisyenin kaydı mühendis onayıyla geçerli olur (mühendisin kendi kaydı hemen geçerlidir); her kayıt ve inceleme denetim kaydına yazılır. Kayıtlar `data/quarantine/units.json` içindedir (`UNITS_FILE` ile değişir). Kod: `src/api/parts.py`, `src/quarantine/units.py`.
