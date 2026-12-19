# RevLock RAG — Mimari

Tamamen yerel (air-gapped) çalışan endüstriyel bakım asistanı. Çalışma zamanında dış ağ çağrısı yoktur; tek ağ bağlantısı yerel Ollama'dır (127.0.0.1).

**İlke:** hiçbir dil modeli cevap *yazmaz*. Model yalnızca çevirir; cevap kılavuzun kendi tablo satırı ya da bölümüdür. Karar veren her şey deterministik koddur.

## Akış (`src/api/pipeline.py`)

1. **Ingest** (`src/ingest/build_index.py`): PDF → sayfa metni + sayfa PNG'si + (isteğe bağlı) bge-m3 vektörleri. Her chunk `schemas/chunk_metadata.json` ile doğrulanır; eksik/hatalı metadata reddedilir.
2. **Revizyon kilidi** (`guardrails/revision_lock.py`): yalnızca seçili ekipmanın seçili (ya da en güncel aktif) revizyonu aranır.
3. **Arama** (`api/retrieval.py`): tam kod eşleşmesi + BM25 + vektör, RRF ile birleşir. Soru, yalnızca arama için İngilizceye çevrilir (`ollama.translate`); Ollama yanıt vermezse soru olduğu gibi aranır ve cevapta `degraded: true` döner.
4. **Çekimser kalma** (`guardrails/abstention.py`): kod kanıtta yoksa ya da skor eşik altındaysa "Kanıt yetersiz — Mühendise Devret".
5. **LOTO kapısı** (`guardrails/loto_gate.py`): riskli fiil (tr/en/de) ya da kaynak uyarısı varsa teknisyen onayı olmadan adım gösterilmez. Onay istemcinin bayrağı değil sunucu biletidir (`api/loto_ticket.py`): `POST /loto/confirm` kullanıcı + makine + soru özetine bağlı, 10 dakikalık bir bilet verir ve onayı denetim kaydına yazar; `/ask` yalnızca geçerli biletle kapıyı açar. Bilet bellekte tutulur.
6. **Cevap** (`api/pipeline.py`, `api/trans.py`): kod sorulduysa kılavuzun kendi tablo satırı, sorulmadıysa soruyu en iyi kapsayan bölüm. Satırlar Türkçeye çevrilir ve **tek tek** kaynakla denetlenir (kod/sayı, ekran yazısı, yön, terim; model çağırmadan); tek model (TranslateGemma), satır başına tek çağrı; geçemeyen satır İngilizce kalır ve işaretlenir. Orijinal metin ve kanıt sayfası her zaman gösterilir.
7. **Saha notu karantinası** (`quarantine/store.py`): not `pending_review` → mühendis onayı (dört göz) → `approved_field_note` olarak aranır, "kılavuz değildir" etiketiyle gösterilir. Dosya yazımları kilitli ve atomiktir.
8. **Giriş ve denetim** (`auth/users.py`, `logs/audit.jsonl`): scrypt parola, teknisyen/mühendis rolleri, 5 hatalı denemede 5 dk kilit; her soru, giriş, LOTO onayı, not ve parça kaydı işlemi denetim kaydına yazılır. Kayıt hash zincirlidir (`api/auditlog.py`: her satır önceki satırın SHA-256 özetini taşır, 8 MB'ta dönüş yapar, zincir sürer); `python tools/verify_audit.py` zinciri doğrular.
9. **Parça kaydı** (`quarantine/units.py`, `api/parts.py`): makine numarası + parça etiketi için model/not kaydı (teknisyen kaydı mühendis onayı bekler). Parça sorusunda kayıt kanıt sayfasındaki parça numaralarıyla karşılaştırılır (`match` / `mismatch` / `unverifiable` / `unregistered` / `no_unit` / `recorded`); cevap değişmez, uyarı çıkar. Eski baskı kılavuz varsa kayıtlı parçanın baskısı seçilir (`older_edition`).

## Servisler

- `src/serve.py` → FastAPI (`src/api/main.py`). Uç noktalar: `/login /logout /me /health /meta /ask /loto/confirm /translate /notes /notes/{id}/review /units /parts /page/{doc}/{page}`. Girdi sınırları: soru 1000, not 2000, çeviri 6000 karakter.
- `ui/app.py` → Streamlit arayüzü; yalnızca API ile konuşur, kural kararı vermez.

## Eval

`eval/golden.jsonl` (17 soru: cevap, çekimser, LOTO kapısı, revizyon tuzakları) ve Haas için ayrı yazılmış `eval/heldout_haas.jsonl` (26 soru) `src/eval/run_eval.py` ile gerçek indeks ve gerçek Ollama'ya karşı koşturulur; sonuç `eval/results.json`. `tools/probe.py` 30 soruluk elle yazılmış ek bir sınamadır. Birim ve arayüz testleri: `python -m pytest` (Ollama ve indeks gerekmez; arayüz Streamlit AppTest ile sınanır). `src/eval/run_eval.py` `--out`, `--golden` ve `--bm25-only` alır.

Örnek doküman: Siemens SINAMICS G120C Operating Instructions, 09/2017, FW V4.7 SP9 (yerelde tutulur, repoya girmez).

## Makine profili (çok makine)

Boru hattı (revision_lock → arama → çekimserlik → LOTO kapısı → satır/pasaj → çeviri) her makine için aynıdır. Kılavuza bağlı üç değer `src/api/machine_profile.py` içinde öğrenilir ve `data/index/equipment.json` → `profile` alanında saklanır: `shapes` (tablo satırı kimlik kalıpları), `footer` (sayfa üst/alt bilgisi), `min_cosine` (ilgisiz sorularla ölçülen eşik). `pipeline.run(..., prof=...)` bunu bir `ContextVar` ile işleyen fonksiyonlara iletir. Profili olmayan makine açılışta kılavuzundan türetilir; ilk kılavuz (G120C) ayarlı değerlerini korur. Arama makine bazlıdır (makine başına BM25), kılavuzda geçmeyen kod-benzeri bir ifade sorulursa cevap verilmez. Tehlike denetimi (`loto_gate.py`) soru fiillerini ve kanıt metnindeki uyarıyı kendisi tarar.
