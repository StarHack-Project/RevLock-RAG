@echo off
rem Ollama'yi hizli ayarlarla baslatir. Once sistem tepsisindeki Ollama'yi kapat (sag tik > Quit), sonra bunu calistir.
rem   NUM_PARALLEL  : satir ceviri istekleri ayni anda islenir (TR_PARALLEL=4 ile ayni sayi)
rem   MAX_LOADED    : ceviri + soru cevirisi modeli bellekte birlikte kalir, her soruda yukleme/bosaltma olmaz
rem   FLASH/KV      : daha az VRAM, daha hizli dikkat hesabi
set OLLAMA_NUM_PARALLEL=4
set OLLAMA_MAX_LOADED_MODELS=3
set OLLAMA_KEEP_ALIVE=30m
set OLLAMA_FLASH_ATTENTION=1
set OLLAMA_KV_CACHE_TYPE=q8_0
ollama serve
