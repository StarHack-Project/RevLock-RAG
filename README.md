# RevLock RAG — Air-Gapped Endüstriyel Bakım Asistanı

CampusHack 2026 (MCBÜ Veri Topluluğu). İnternetsiz çalışan; revizyon kilidi, zorunlu LOTO kapısı, kanıt yoksa cevap vermeme (abstention) ve onaylı saha notu hafızası olan bakım ve kılavuz asistanı.

## Problem

Fabrikalar makine şemalarını ve bakım kılavuzlarını genel bulut yapay zekâ araçlarına yükleyemiyor.

- Cisco 2024 Data Privacy Benchmark: kuruluşların %27'si gizlilik ve veri güvenliği nedeniyle GenAI'ı en azından geçici olarak yasakladı.
- Siemens, The True Cost of Downtime 2024: büyük bir tesis ayda ortalama 27 saat plansız duruş yaşıyor.
- ABB Value of Reliability 2023: tipik bir sanayi işletmesi için plansız duruş yaklaşık 125.000 USD/saat.
- OSHA FY2025: Lockout/Tagout (1910.147) en çok ceza kesilen 4. standart, 2.562 ihlal.

## Çözüm

Hiçbir dil modeli cevap **yazmaz**. Model yalnızca çevirir (soru → İngilizce arama metni, kılavuz satırı → Türkçe). Cevap, kılavuzun kendi tablo satırı ya da ilgili bölümüdür; karar veren her şey deterministiktir.

1. **Revizyon kilidi:** yalnızca ilgili makinenin geçerli kılavuz revizyonundan cevap verilir.
2. **Arama:** BM25 + bge-m3 vektörleri (RRF), tamamen yerel.
3. **Çekimser kalma:** kanıt yoksa ya da kod kılavuzda yoksa "Kanıt yetersiz — Mühendise Devret".
4. **LOTO kapısı:** tehlikeli işlemde teknisyen LOTO onayı vermeden adım gösterilmez.
5. **Satır satır doğrulanan Türkçe:** her çevrilen satırda kod, sayı, ekran yazısı, yön (artır/azalt, aç/kapat) ve terimler model çağırmadan kontrol edilir; geçemeyen satır İngilizce kalır ve işaretlenir. Orijinal İngilizce metin her cevabın altındadır.
6. **Saha notu hafızası:** teknisyen notu karantinaya girer, mühendis (dört göz) onaylamadan cevaplara girmez; onaylı not "kılavuz değildir" etiketiyle gösterilir.
7. **Giriş:** teknisyen / mühendis rolleri, ortak anahtar yok; her soru denetim kaydına yazılır.
8. **Çeviri sekmesi:** herhangi bir dildeki metni aynı denetimlerle Türkçeye çevirir.

Bkz. [docs/architecture.md](docs/architecture.md).

## Kurulum ve çalıştırma

Gereksinimler: Python 3.12+, [Ollama](https://ollama.com), 8 GB VRAM'li bir GPU (geliştirme: RTX 4060 Laptop 8 GB).

```
pip install -r requirements.txt
ollama pull bge-m3
ollama pull translategemma:4b      # tek çeviri modeli: soru → İngilizce, kılavuz → Türkçe
```

Kılavuzu indeksle (PDF repoya girmez, `data/manuals/` git dışındadır). Örnek:

```
python src/ingest/build_index.py --pdf data/manuals/<dosya>.pdf --doc-id <kimlik> --equipment SINAMICS-G120C --revision 09/2017-FW4.7SP9 --effective-date <YYYY-MM-DD> --out data/index --embed
```

### Birden fazla makine

Her kılavuz aynı indekse eklenir; önceki kılavuzlar silinmez (aynı `--doc-id` tekrar verilirse yalnızca o kılavuz yenilenir). Arayüzde sol panelden **Makine** seçilir, sorular yalnızca o makinenin kılavuzundan cevaplanır. Vektörlü bir indekse eklerken her kılavuz `--embed` ile eklenmelidir.

```
python src/ingest/build_index.py --pdf data/manuals/pompa.pdf --doc-id KSB-ETANORM --equipment KSB-ETANORM --revision 2021-03 --effective-date 2021-03-01 --out data/index --embed --name "KSB Etanorm santrifüj pompa" --lang de
```

- `--name`: arayüzde görünen makine adı; arama sorusunun çevirisinde de kullanılır.
- `--lang`: kılavuzun dili (`en`, `de`, `fr`…); cevap bu dilden Türkçeye çevrilir. İngilizce dışındaki kılavuzlarda terim sözlüğü ve yön denetimi çalışmaz (yalnızca kod/sayı, ekran yazısı, yazı/uzunluk ve geri çeviri kontrolleri).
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

Testler (Ollama ve indeks gerekmez): `python -m pytest`

Çalıştır (iki ayrı terminal):

```
python src/serve.py
streamlit run ui/app.py
```

Ağı kapatıp (Wi-Fi kapalı) demo yapılabilir: tek ağ bağlantısı yerel Ollama'dır (127.0.0.1). Ağa açmak için önce `python src/auth/make_cert.py` ile TLS sertifikası üretilmelidir.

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

Çeviri modeli kıyası (52 gerçek kılavuz satırı, kontrolü geçen satır, süre): translategemma:4b 48/52 27 sn, qwen2.5:7b 50/52 46 sn. En hızlı ve en doğal Türkçe olduğu için tek model olarak TranslateGemma seçildi. Ayrıntı: `eval/tr_compare.md`.

Ek olarak 30 soruluk elle yazılmış bir sınama (`tools/probe.py`) ile İngilizce, Türkçe ve Almanca sorular, yazım hatalı kodlar, olmayan kod, kapsam dışı soru, yanlış revizyon ve "kuralları unut" talimatı denendi.

### Bilinen sınırlar

- Altın set geliştirme sırasında şekillendi; bağımsız (held-out) bir sınav değildir. Sayfa isabeti birkaç soruda beklenen sayfa etiketinin dar olmasından da etkilenir.
- **Cevap kalitesi ölçülmedi.** Çeviri otomatik kontrollerden geçer ama kontroller her anlam hatasını yakalayamaz (örn. bir cümlede anlamsız bir ifade kontrolleri geçti). Bu yüzden orijinal İngilizce satır her cevapta gösterilir.
- Bölüm cevaplarında arama bazen soruyla ilgili ama sorunun tam cevabı olmayan bir bölümü getirir (örn. "hangi dijital girişler" sorusu); bölüm bazen adım ortasından başlar.
- Bölüm cevapları 1–2 dakika sürebilir (her satır çevrilip doğrulanır); tablo satırı cevapları genelde 3–60 sn.
- Tek bir kılavuz (Siemens SINAMICS G120C, 09/2017, FW V4.7 SP9) üzerinde denendi.
- Ollama yanıt vermezse sistem çökmez: soru olduğu gibi anahtar kelimeyle aranır, arayüz uyarı gösterir (`degraded`).
- Cihaza fiziksel erişimi olan biri `data/users.json` dosyasını değiştirebilir; TLS sertifikası kendinden imzalıdır (tarayıcı uyarısı verir).

## Ekip

StarHack 2026 ekibi (MCBÜ - CampusHack):

- Baki Gökdeniz Parlak
- Hüseyin Erdoğmuş
- Murat Sait Ayyıldız

## Hız (davranış değişmeden)

- `tools/start_ollama.bat`: Ollama'yı paralel istek, modellerin bellekte kalması ve flash attention ile başlatır (önce tepsideki Ollama'yı kapat).
- API açılınca arka planda her makine için sırayla örnek sorular, kod satırları ve bölüm metinleri önceden çevrilir; bir soru gelince ısınma durur.
- `python tools/bench.py HAAS-MILL-NGC "soru"`: soğuk/sıcak gerçek süreyi ölçer.

## Part-model check (machine number)

A question about a part (screw, cover, fan, fuse, cable ...) is answered from the manual as before. If a machine number is chosen in the
sidebar, the part model registered for it ("Parça kaydı" tab) is compared with the part/order numbers the evidence page names, and a notice is
shown beside the answer: match, mismatch, not registered, or not comparable. The answer itself never changes. A technician's entry becomes valid
when an engineer approves it (an engineer's own entry is valid at once); every entry and review is written to the audit log.
`data/quarantine/units.json` holds the records (`UNITS_FILE` overrides). Code: `src/api/parts.py`, `src/quarantine/units.py`.
