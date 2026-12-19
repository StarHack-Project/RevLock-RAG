# RevLock RAG — İnceleme ve İyileştirme Raporu (19 Aralık 2026)

Kapsam: tüm kaynak kod, testler, README/mimari belgesi, commit geçmişi (GitHub `main`) ve projenin alanı (endüstriyel bakım, LOTO, kılavuz uyumluluğu).
Başlangıç durumu: 71 test geçiyordu. İlk tur sonunda 75, ikinci tur sonunda 115 test geçiyor (`python -m pytest -q`). Gerçek Ollama bu raporun yazıldığı ortamda **çalıştırılmadı**; gerçek modelli sonuçlar `eval/results.json` içindeki, ekibin kendi makinesinde alınmış koşudur.

## 0. İkinci tur (19 Aralık): hackathon beklentilerine göre eksiklerin kapatılması

| Eksik | Ne yapıldı | Durum |
|---|---|---|
| LOTO onayı istemciden geliyordu (aşağıda madde 3.2) | `POST /loto/confirm` sunucu biletini verir (kullanıcı + makine + soru özetine bağlı, 10 dk, bellekte); `/ask` yalnızca geçerli biletle kapıyı açar; onay denetim kaydına yazılır | **Kapandı** (testli) |
| Denetim kaydı değiştirilebilirdi (3.5) | Her satır önceki satırın SHA-256 özetini taşır, 8 MB'ta dönüş; `tools/verify_audit.py` bozulan satırı bulur | **Kapandı**; zincirin son özeti başka yerde saklanmazsa kaydın tamamını silen biri fark edilemez |
| Kısa menü/başlık satırları model tarafından bozuluyordu; "voltaj" yazımı reddediliyordu | Kısa başlık satırları kılavuzdaki gibi gösterilir (`is_label`); sözlüğe "voltaj" eklendi | **Kapandı** (testli) |
| `p294` yazımı (3.4) | Zaten `p0294`e normalleşiyordu; bu rapordaki iddia eskiydi | **Geçersizdi** |
| Parça kaydı yalnızca sipariş numarasını karşılaştırıyordu | Serbest metin kayıtları ("2021 yapım, M4") karşılaştırılmadan **gösterilir** (`recorded`); aynı makinede birden çok parça (etiket + not) ve geçmiş; mühendis onay listesi tüm makineleri kapsar | **Kapandı** (testli) |
| Vektörsüz modda konu dışı sorular rastgele sayfalarla cevaplanıyordu | BM25 modunda bölüm cevapları için `MIN_COVERAGE_BM25` (0,55); bir gerçek soru artık reddediliyor | **Kapandı**, bedeli yazılı (README) |
| Bağımsız ölçüm yoktu (3.1) | Haas için 26 soruluk `eval/heldout_haas.jsonl` yazıldı (beklenen sayfalar elle) | **Kapandı**: gerçek modelle koşuldu, doğru davranış %76,9 (20/26), sayfa isabeti %77,8; 5 gereksiz kilit kartı ve 1 çekimserlik (README'de tablo). Bu koşu `değiştirici` kelimesinin fiil sanılması hatasını buldu, düzeltildi |
| Çevrimdışılık yalnızca iddiaydı | Kaynakta 127.0.0.1 dışı adres olmadığını ve Streamlit telemetrisinin kapalı olduğunu denetleyen test; `/health` içinde `network_isolated` | **Kapandı** |
| Arayüz otomatik test edilmiyordu | `tests/test_ui.py` (Streamlit AppTest: giriş, cevap, LOTO bileti) | **Kapandı** |
| Yük altında davranış bilinmiyordu | `tools/load_test.py`; sahte model ile 20 eşzamanlı kullanıcı hatasız | **Kısmen**: gerçek modelli yük ölçülmedi |
| README eksikti | Ekran görüntüleri, alternatif karşılaştırması, kaynaklı rakamlar, ölçek dürüstlüğü, yol haritası, `docs/DEMO.md` | **Kapandı**; ekip rolleri boş bırakıldı |

Elle kapatılamayanlar (kod yazarak çözülmez): sahadan gerçek kullanıcı doğrulaması, aynı makinenin iki gerçek kılavuz baskısıyla deneme, yedek ekran kaydı, deponun herkese açık olduğunun ve commit geçmişinin düzenli olduğunun kontrolü.

## 1. Düzeltilen hatalar

| # | Sorun | Etki | Düzeltme |
|---|---|---|---|
| 1 | `store.py`: not dosyası kilitsiz okunup yazılıyordu | Aynı anda iki not gönderilince biri kaybolabiliyor, yarım yazılan dosya bozulabiliyordu (kilit kaldırılınca yeni test düşüyor) | Kilit + atomik yazma |
| 2 | `users.login`: scrypt global kilidin içinde hesaplanıyordu | Her giriş denemesi, giriş yapmış tüm kullanıcıların isteklerini ~onlarca ms bekletiyordu; hatalı giriş yağmuru tüm API'yi yavaşlatabilir | Hash kilit dışında hesaplanıyor |
| 3 | Ollama kapalıyken `/ask` 500 veriyordu | Model çökünce bütün sistem düşüyordu | Soru olduğu gibi aranıyor, vektör yoksa BM25; cevapta `degraded: true`, arayüzde uyarı |
| 4 | `/ask` ve `/notes` girdi sınırsızdı | Çok uzun metin BM25/çeviri hattını şişirebilir | Soru ≤1000, not ≤2000 karakter, ≤20 LOTO adımı (422) |
| 5 | LOTO kapısı Almanca riskli fiilleri tanımıyordu | "Umrichter austauschen" gibi sorular kapıya takılmıyordu (probe seti Almanca soruyor) | `austausch/ersetz/ausbau/berühr/entfern/abklemm/trenn` eklendi |
| 6 | `serve.py` indeks yokken ham traceback veriyordu | İlk kurulumda anlaşılmaz hata | Açık Türkçe mesaj |
| 7 | UI: sunucu 422/500 dönünce `KeyError` ile çöküyordu; zaman aşımı "API'ye ulaşılamadı" diye yanlış raporlanıyordu; kanıt PNG'si her etkileşimde yeniden indiriliyordu; revizyon serbest metindi (yazım hatası sessizce "kanıt yok" üretiyordu) | Kötü kullanıcı deneyimi | Güvenli JSON okuma, ayrı zaman aşımı mesajı, önbellek, `/meta` ile revizyon seçici |
| 8 | `requirements.txt` `httpx` içermiyordu | `TestClient` testleri temiz kurulumda hata verir | `httpx` eklendi |
| 9 | `tools/auto_check.bat` her çalışmada sabit mesajla otomatik `git commit` + `push` yapıyordu | Yanlışlıkla çalıştırılırsa yanlış mesajlı commit yayınlar | Yalnızca test çalıştırıp durumu yazıyor |
| 10 | `docs/architecture.md` eskiydi ("LLM cevap üretir", "11 senaryo") ve README'yle çelişiyordu | Jüri/ekip için yanıltıcı | Gerçek mimariye göre yeniden yazıldı |

## 2. Arayüz

Gradyan başlık, kullanıcı/rol çipleri, örnek soru düğmeleri, sonuç için renkli durum şeridi (cevap / LOTO / kanıt yetersiz), metrik kartları (revizyon, skor, süre, kayıt), kaynak çipleri, kart düzeninde saha notları, karakter sayaçları, boş durum mesajları. İşlev ve kural akışı aynı; karar yine yalnızca API'de. Streamlit'in test çerçevesiyle (giriş, cevap, çekimser, LOTO akışı) ve gerçek tarayıcı ekran görüntüsüyle doğrulandı.

## 3. Açık bırakılanlar (öncelik sırasıyla)

1. **Bağımsız sınav küçük ve tek kılavuzda.** Haas seti (26 soru) gerçek modelle koşuldu (%76,9); altın set geliştirme sırasında şekillendi; cevap kalitesi ölçülmüyor. En değerli iş: sahadan, geliştirmeye hiç sokulmamış 20–30 soru. Haas koşusunun gösterdikleri: kilit kartı uyarı metni geçen bilgi sorularında da çıkıyor; soru çevirisi terimi karıştırabiliyor ("takım değiştirici" → "pressure-reducing valve").
2. ~~`loto_confirmed` istemciden geliyor.~~ **Kapandı (ikinci tur):** sunucu bileti ve denetim olayı (bkz. bölüm 0). Kalan sınır: bilet bellekte tutulur, API yeniden başlarsa teknisyen onayı yeniden verir.
3. **LOTO anahtar kelimeleri tr/en/de ile sınırlı** ve fiil listesi. Fransızca/İspanyolca vb. çeviri sekmesi var ama kapı yok; kaynak uyarısı (`loto_required`) bu yüzden asıl güvence.
4. **Kod kalıpları Siemens'e özel** (`F/A + 5 hane`, `p/r + 4 hane`). Başka üreticinin kılavuzu eklenince tablo satırı yolu çalışmaz, yalnızca bölüm yolu kalır. (`p294` ve `f1018` gibi eksik sıfırlı yazımlar normalleştiriliyor.)
5. ~~Denetim kaydı~~ **Kapandı (ikinci tur):** rotasyon + hash zinciri. Zincirin son özeti başka bir yerde saklanmazsa kaydın tamamını silmek fark edilmez.
6. **Oturum tarayıcı yenilenince düşüyor** (Streamlit `session_state`); 8 saatlik sunucu oturumu var ama arayüz belirteci saklamıyor.
7. **`users.json` ve kendinden imzalı TLS** (README'de belirtilen sınırlar): fiziksel erişimi olan değiştirebilir.
8. ~~Bölüm cevapları yavaş~~ Kılavuz satırı hemen, Türkçesi satır satır akarak gelir; geri-çeviri kaldırıldı, kontroller kural tabanlı.

## 4. Alan taraması: ürünü "sahaya yakın" yapacak eksikler

- **Yazdırılabilir / dışa aktarılabilir cevap** (yapılmadı). Avrupa'da Makine Yönetmeliği (AB) 2023/1230, kullanım talimatlarının dijital sunulmasına izin veriyor ancak yazdırılabilir olmasını ve kullanıcının kolay anlayacağı dilde verilmesini bekliyor ([AB OSHA özeti](https://osha.europa.eu/en/legislation/directive/regulation-20231230eu-machinery); yönetmelik 20 Ocak 2027'den itibaren zorunlu: [AB Komisyonu](https://single-market-economy.ec.europa.eu/sectors/mechanical-engineering/machinery_da)). Cevabı kanıt sayfasıyla tek PDF'e döken bir "iş emrine ekle" düğmesi saha için doğal bir ek.
- **LOTO belgeleme.** OSHA 1910.147(c)(6) enerji kontrol prosedürlerinin en az yılda bir denetlenmesini ister ([OSHA](https://www.osha.gov/etools/lockout-tagout/tutorial/periodic-inspection)). Uygulama, hangi LOTO onayının ne zaman verildiğini zaten kaydedebilir; bunu yıllık denetime kanıt olacak bir rapora dönüştürmek mümkün.
- **Geri bildirim düğmesi** ("bu cevap yanlış/eksik"): hem gerçek eval verisi toplar hem de mühendis kuyruğunu besler.
- **Çoklu kılavuz / ekipman seçici** (şu an tek `EQUIPMENT_ID` ortam değişkeni) ve kılavuz yükleme ekranı (mühendis rolü).
- **Erişilebilirlik ve saha kullanımı:** büyük yazı/kontrast modu, eldivenle dokunmatik kullanım için büyük düğmeler, tablet düzeni.
- **Sıfır kurulum paketi:** Windows için tek tıkla başlatan betik (Ollama + API + arayüz) ve sürüm sabitlenmiş `requirements.txt`.

Bu bölümdeki öneriler benim değerlendirmem; yalnızca yönetmelik/standart atıfları kaynaklıdır.
