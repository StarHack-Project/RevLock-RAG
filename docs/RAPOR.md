# RevLock RAG — İnceleme ve İyileştirme Raporu (19 Aralık 2026)

Kapsam: tüm kaynak kod, testler, README/mimari belgesi, commit geçmişi (GitHub `main`) ve projenin alanı (endüstriyel bakım, LOTO, kılavuz uyumluluğu).
Başlangıç durumu: 71 test geçiyordu. Şimdi: 75 test geçiyor (4 yeni test). Gerçek Ollama ve gerçek kılavuz indeksi bu incelemede **çalıştırılmadı**; eval ve probe sonuçları README'dekilerdir.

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

Gradyan başlık, rol/ağ durumu çipleri, örnek soru düğmeleri, sonuç için renkli durum şeridi (cevap / LOTO / kanıt yetersiz), metrik kartları (revizyon, skor, süre, kayıt), kaynak çipleri, kart düzeninde saha notları, karakter sayaçları, boş durum mesajları. İşlev ve kural akışı aynı; karar yine yalnızca API'de. Streamlit'in test çerçevesiyle (giriş, cevap, çekimser, LOTO akışı) ve gerçek tarayıcı ekran görüntüsüyle doğrulandı.

## 3. Açık bırakılanlar (öncelik sırasıyla)

1. **Tek kılavuz, bağımsız sınav yok.** Altın set geliştirme sırasında şekillendi; cevap kalitesi ölçülmüyor (README'de zaten yazılı). En değerli iş: farklı bir kılavuzdan, geliştirmeye hiç sokulmamış 20–30 soru.
2. **`loto_confirmed` istemciden geliyor.** Sunucu onayın gerçekten verildiğini doğrulayamaz; yalnızca denetim kaydına işler. Öneri: onay zamanı ve kullanıcıyı ayrı bir denetim olayı olarak yazmak, onay için kısa ömürlü sunucu belirteci kullanmak.
3. **LOTO anahtar kelimeleri tr/en/de ile sınırlı** ve fiil listesi. Fransızca/İspanyolca vb. çeviri sekmesi var ama kapı yok; kaynak uyarısı (`loto_required`) bu yüzden asıl güvence.
4. **Kod kalıpları Siemens'e özel** (`F/A + 5 hane`, `p/r + 4 hane`). Başka üreticinin kılavuzu eklenince tablo satırı yolu çalışmaz, yalnızca bölüm yolu kalır. `p294` gibi eksik sıfırlı parametre yazımı normalleştirilmiyor (`f1018` ise ediliyor).
5. **Denetim kaydı** döndürülmüyor (rotasyon yok) ve değiştirilmeye karşı korumasız; hash zinciri eklenebilir. `logs/*.jsonl` zaten git dışında.
6. **Oturum tarayıcı yenilenince düşüyor** (Streamlit `session_state`); 8 saatlik sunucu oturumu var ama arayüz belirteci saklamıyor.
7. **`users.json` ve kendinden imzalı TLS** (README'de belirtilen sınırlar): fiziksel erişimi olan değiştirebilir.
8. Bölüm cevapları yavaş (her satır çevrilip geri çevrilerek doğrulanıyor, 1–2 dk). Arayüzde ilerleme gösterimi için API'nin akışa (SSE) geçmesi gerekir.

## 4. Alan taraması: ürünü "sahaya yakın" yapacak eksikler

- **Yazdırılabilir / dışa aktarılabilir cevap.** Avrupa'da Makine Yönetmeliği (AB) 2023/1230, kullanım talimatlarının dijital sunulmasına izin veriyor ancak yazdırılabilir olmasını ve kullanıcının kolay anlayacağı dilde verilmesini bekliyor ([AB OSHA özeti](https://osha.europa.eu/en/legislation/directive/regulation-20231230eu-machinery); yönetmelik 20 Ocak 2027'den itibaren zorunlu: [AB Komisyonu](https://single-market-economy.ec.europa.eu/sectors/mechanical-engineering/machinery_da)). Cevabı kanıt sayfasıyla tek PDF'e döken bir "iş emrine ekle" düğmesi saha için doğal bir ek.
- **LOTO belgeleme.** OSHA 1910.147(c)(6) enerji kontrol prosedürlerinin en az yılda bir denetlenmesini ister ([OSHA](https://www.osha.gov/etools/lockout-tagout/tutorial/periodic-inspection)). Uygulama, hangi LOTO onayının ne zaman verildiğini zaten kaydedebilir; bunu yıllık denetime kanıt olacak bir rapora dönüştürmek mümkün.
- **Geri bildirim düğmesi** ("bu cevap yanlış/eksik"): hem gerçek eval verisi toplar hem de mühendis kuyruğunu besler.
- **Çoklu kılavuz / ekipman seçici** (şu an tek `EQUIPMENT_ID` ortam değişkeni) ve kılavuz yükleme ekranı (mühendis rolü).
- **Erişilebilirlik ve saha kullanımı:** büyük yazı/kontrast modu, eldivenle dokunmatik kullanım için büyük düğmeler, tablet düzeni.
- **Sıfır kurulum paketi:** Windows için tek tıkla başlatan betik (Ollama + API + arayüz) ve sürüm sabitlenmiş `requirements.txt`.

Bu bölümdeki öneriler benim değerlendirmem; yalnızca yönetmelik/standart atıfları kaynaklıdır.
