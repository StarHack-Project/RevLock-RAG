# Canlı demo akışı (yaklaşık 5 dakika)

Sunum günü sırası: önce **yedek kaydı al**, sonra canlı göster. Canlı demo bozulursa kayıt devreye girer.

## Sunumdan 30 dakika önce

1. Ollama'yı başlat (`tools/start_ollama.bat`), modelleri ısıt: `ollama run translategemma:4b "hi"` ve `ollama run bge-m3 ""` bir kez çalışsın.
2. API ve arayüz: `python src/serve.py`, `streamlit run ui/app.py`.
3. `python -m pytest -q` yeşil mi, bak.
4. İlk sorular yavaş olabilir (çeviri önbelleği boş). `GET http://127.0.0.1:8000/health` içindeki `warm.done / warm.total` ilerlemesini izle, ya da aşağıdaki sorulardan birini bir kez önceden sor: aynı soru ikinci kez anında gelir.
5. İki kullanıcı hazır olsun: bir teknisyen, bir mühendis (`python src/auth/users.py add ...`). Parolaları tarayıcıya kendin yaz, ekranda paylaşılıyorsa gizle.
6. Wi-Fi'yi kapat. Sistem yine çalışmalı (tek bağlantı yerel Ollama). Bunu sunumda söylemek için en güçlü an budur.
7. Yedek kayıt (aşağıda).

## Akış

| Süre | Ne yap | Ne söyle / göster |
|---|---|---|
| 0:30 | Giriş ekranı (teknisyen). Görev çubuğunda Wi-Fi kapalı; ikinci sekmede `http://127.0.0.1:8000/health` açık: `network_isolated: true` | "Fabrikada kılavuzu buluta yükleyemiyoruz; bu sistem internet olmadan çalışıyor. Wi-Fi şu an kapalı." |
| 1:00 | Makine: **SINAMICS-G120C**. Soru: `F01000 hatası ne anlama geliyor ve ne yapılmalı?` | Cevap yazılmıyor: kılavuzun kendi tablo satırı geliyor, altında İngilizce orijinal ve kanıt sayfası (s. 361). Türkçe satır satır akıyor. |
| 0:45 | Aynı makinede: `F99999 hata kodu ne anlama geliyor?` | "Kılavuzda yoksa uydurmuyor": **Kanıt yetersiz — Mühendise devret**. |
| 1:00 | `Arızalı inverteri hafıza kartındaki yedekle nasıl değiştiririm?` | **LOTO kapısı**: teknisyen onayı verilmeden adım gösterilmez. Onay düğmesine bas; onayın sunucudan bilet aldığını, kim/ne zaman onayladığının denetim kaydına yazıldığını söyle. |
| 0:45 | Makineyi **Haas Mill NGC** yap. Aynı kod: `F30002 hatası nedir?` | Başka makinenin kılavuzundan cevap verilmez: kanıt yetersiz. İki kılavuz birbirine karışmıyor. |
| 0:45 | Haas'ta `Tam makine yedeği nasıl alınır?` | Bölüm cevabı (tablo satırı yok), kanıt sayfası s. 136. |
| 1:00 | Parça kaydı (isteğe bağlı): bir makine numarası seç, "Parça kaydı" sekmesinde bir parça modeli kaydet (teknisyen). Mühendis olarak giriş yapıp onayla. Sonra o parçayı soran soruyu sor. | Teknisyen kaydı mühendis onayı bekler; onaydan sonra cevabın yanında "kayıtlı parça uyuşuyor / uyuşmuyor" uyarısı çıkar. Cevap değişmez. |

Toplam 5–6 dakika; parça kaydı kısmı zaman yetmezse atlanır.

## Jüri soruları için hazır cevaplar (yalnızca doğrulanmış olanlar)

- *"LLM neden cevap yazmıyor?"* Kılavuz cevabını kelime kelime kendi satırından veriyoruz; model yalnızca çeviri yapıyor ve çevrilen her satır kural tabanlı kontrolden (kod, sayı, yön, terim, ekran yazısı) geçmeden gösterilmiyor. Geçemeyen satır İngilizce kalıyor.
- *"Kaç kullanıcıya ölçeklenir?"* Hedef fabrika başına yerel kurulum. Gerçek modelle eşzamanlı yük **ölçmedik**; sahte modelle 20 eşzamanlı kullanıcı API katmanında hatasız. Ölçeklenen şey makine ve kılavuz sayısı. (README "Ölçek ve hız" bölümü.)
- *"Doğruluk?"* 17 soruluk altın sette davranış doğruluğu %100, sayfa isabeti %77,8; ayrı yazılmış Haas setinde (26 soru, gerçek model) %76,9. Kaçanlar temkinli yönde: 5 gereksiz kilit kartı, 1 çekimserlik; hangileri ve neden README'de tablo halinde. Bu sonuca göre kural ayarlamadık, çünkü set bağımsız kalmalı.
- *"Başka kılavuz eklenir mi?"* Evet, tek komut: kod kalıpları ve ilgisiz-soru eşiği kılavuzdan öğrenilir. İki farklı üretici ile gösterdik (Siemens, Haas).

## Yedek ekran kaydı

Windows: `Win + G` → Yakala → kayıt düğmesi (ya da `Win + Alt + R`). OBS Studio da olur. Sesli anlat; 5 dakikayı geçmesin. Kaydı bir USB belleğe ve sunum bilgisayarına koy; oynatıcıyı sunumdan önce bir kez aç.

Kayıtta Wi-Fi kapalı olduğunu gösteren görev çubuğu kesiti de olsun.

## Bir şey ters giderse

| Belirti | Ne yap |
|---|---|
| Türkçe çeviri gelmiyor, İngilizce kalıyor | Ollama kapalı ya da model yüklenmedi. Arayüzdeki uyarı normaldir; cevap kılavuzun kendi satırıdır. `ollama list` ile modelleri kontrol et. |
| "Kanıt yetersiz" her soruya | Yanlış makine seçili ya da indeks yok. `GET /health` içindeki `chunks` sıfır mı? |
| Giriş kilitlendi | 5 hatalı denemede 5 dk kilit; öbür kullanıcıyla devam et. |
| Her şey bozuldu | Yedek kayda geç, "canlı sistem sunum bilgisayarında hazırdı, bir sorun çıktı, kayıttan gösteriyoruz" de. |
