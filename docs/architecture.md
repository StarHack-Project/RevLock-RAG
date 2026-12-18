# RevLock RAG — Mimari

Tamamen yerel (air-gapped) çalışan endüstriyel bakım asistanı. Çalışma zamanında dış ağ çağrısı yoktur.

## Akış

1. **Ingest** (`src/ingest/build_index.py`): PDF -> sayfa metni + sayfa PNG kırpması. Her chunk `schemas/chunk_metadata.json` ile doğrulanır; eksik/hatalı metadata reddedilir.
2. **Retrieval**: BM25 (hata/parça kodları) + yerel embedding (BGE-M3) -> RRF birleşimi.
3. **Guardrails** (`src/guardrails/`, LLM dışı, deterministik):
   - `revision_lock`: yalnızca seçili ekipmanın aktif revizyonu; `superseded` chunk'lar elenir.
   - `loto_gate`: `loto_required` veya yüksek voltaj/basınç/hareketli parça sinyali varsa onay kapısı.
   - `abstention`: skor/kod eşleşmesi eşik altındaysa LLM'e gitmeden "Kanıt yetersiz — Mühendise Devret".
4. **LLM** (Ollama, yerel): yalnızca getirilen kanıta dayanarak cevap üretir. Hedef model: Qwen 2.5 7B Instruct Q4_K_M (8 GB VRAM'e sığar).
5. **Karantina** (`src/quarantine/`): saha notu `pending_review` -> mühendis onayı -> `approved_field_note` olarak indekslenir.
6. **Audit**: her sorgu `logs/audit.jsonl` içine (soru, revizyon, kaynak sayfa, karar, gecikme, `network_isolated`).

## Eval

`eval/golden.jsonl` (11 senaryo: 6 cevap, 3 abstention, 2 LOTO; revizyon tuzakları ikinci baskıyla eklenecek). `src/eval/run_eval.py` bunları API'ye karşı koşturur.

Örnek doküman: Siemens SINAMICS G120C Operating Instructions, 09/2017, FW V4.7 SP9 (yerelde tutulur, repoya girmez).
Revizyon tuzakları (eski/yeni baskı çelişkisi) ikinci bir baskı eklenince golden.jsonl'e eklenecek.
