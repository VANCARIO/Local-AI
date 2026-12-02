# HANDOFF — Local AI Assistant (F:\LOCAL AI)

## CURRENT STATE
P0-правки по `AUDIT_REPORT.md` применены (02.12.2026). `app.py`, `engine.py`, `rag.py`
проходят `py_compile`; модули импортируются без `llama_cpp` (ленивый импорт).
Бэкап версии «до правок»: `backups\p0-fixes-20261202\`.

## Done (P0 по аудиту)
- **engine.py (3.1, 3.7, 4.3):** `del self.llm` больше нет; `self.llm` всегда `None`
  при сбое; `_reset_state()` сбрасывает `model_filename`, `lora_path`, `lora_scale`,
  `n_ctx`, `n_gpu_layers`, `n_threads` при ошибке и в `unload_model()`. Импорт
  `llama_cpp` ленивый (`ensure_llama_cpp()`), `llama_backend_free` опционален.
  Путь модели — от `BASE_DIR`, не от cwd. Чанки без `choices`/`delta` пропускаются.
  `response.close()` в `finally`. Regex ` ```(?:python|py)\s*\r?\n(.*?)``` `,
  `parse_code_blocks()` возвращает все блоки, `parse_and_execute()` — первый.
- **app.py (3.3, 3.4, 3.7, 4.4):** единый `_busy()` во всех входах (`on_send`,
  benchmark, compact, rag, load/unload, профили, вкладки чатов, `_open_session`,
  `on_new_chat`, `_rename_session`, `_delete_session`, `on_attach`);
  `_lockable` отключает кнопки. Генерация помнит `_stream_session_id` и пишет ответ
  в свой чат, UI обновляет только если чат текущий. `from engine import AIEngine`
  убран с уровня модуля: `_load_engine_class()` + `_report_startup_error()`
  (пишет `startup_error.log`, показывает messagebox). `_on_close()`: `stop_event`,
  ожидание до 5 с, `engine.unload_model()`, `rag.close()` в daemon-потоке (join 3 с),
  `db.close()`, `destroy()`. `_rag_lock` = RLock; при смене профиля старый
  `RAGSystem` закрывается.
- **rag.py (3.5, 4.4):** двухфазная пересборка (tmp-коллекция → проверка `count()` →
  атомарное переименование), старая база не удаляется до успеха. Внутренний `RLock`
  сериализует `update_base` и поиск. `close()` освобождает клиента Chroma и
  эмбеддер. Пустые `documents`/`metadatas` не роняют поиск.

## Verification done
- `py_compile app.py engine.py rag.py` — OK.
- `import app` без `llama_cpp` в `sys.modules`; `AIEngine` не утекает в модуль.
- engine: битый путь → `ValueError`, состояние сброшено (`llm=None`, `n_ctx=4096`,
  `n_gpu_layers=-1`), `unload_model()` и генерация без модели не падают; regex ловит
  `py`/CRLF и несколько блоков.
- rag (фейковый эмбеддер): сбой эмбеддинга оставляет старую коллекцию (`count` без
  изменений, tmp/old не остаются); успешная пересборка даёт новую; `close()` → `count()=0`.
- **НЕ проверено вживую:** реальная загрузка GGUF, GUI-смоук, удаление активного чата
  во время генерации, переключение профиля с RAG.

## Next
1. Смоук-тест вручную (VANCAR): запуск, загрузка/выгрузка модели, генерация,
   удаление/переключение чата во время генерации, пересборка RAG, закрытие окна.
2. P1 из аудита (не делались): 3.8 кэш токенов вне Tk-потока, 3.9 лимит/отмена
   сжатия, 4.2 WAL + индексы + транзакции SQLite, 4.5 единый VRAM-worker и
   process tree, `flash_attn_active`/`kv_cache_type` для CpsAI.
3. P2: размер окна от экрана, инкрементальные вкладки/история, `START_AI_MODEL.bat`
   (`setlocal` + проверка venv), обновление `ENGINE_FUNCTIONALITY.md`.

## Do not touch
- `config.json` — личный конфиг VANCAR (оттуда `n_ctx`/`n_gpu_layers` по умолчанию).
- Публичные сигнатуры `AIEngine` и `RAGSystem` — обратная совместимость.
- `.exe` не собирать без явного «да».
- **AVX-512 trap:** Ryzen 7 5700X (Zen 3, только AVX2). Не откатывать на старый
  `0.3.20+cuda13.0.sm75` wheel (`ILLEGAL_INSTRUCTION 0xc000001d`), не пересобирать
  `llama_cpp_python` из исходников (VS 2026 + CUDA 13 → падение `cudafe++`).

## Build & Run
`START_AI_MODEL.bat` (активирует `venv`, UTF-8, запуск `app.py`) либо:
```powershell
cd "F:\LOCAL AI"
.\venv\Scripts\python.exe app.py
```
Проверка синтаксиса: `.\venv\Scripts\python.exe -m py_compile app.py engine.py rag.py`

EXE: `BUILD_EXE.bat` → `dist\LocalAI\LocalAI.exe` (onedir). Перед первым запуском
скопировать GGUF в `dist\LocalAI\Models AI\`, LoRA в `dist\LocalAI\LoRA\`.

## Known pitfalls
- 8 ГБ VRAM (RTX 2080 Super): профиль `n_ctx=8192` + `n_gpu_layers=85` может не
  влезть; безопасный старт — `n_ctx=4096`, `n_gpu_layers=30-35`.
- `chat_history.db` и `chroma_db` создаются в корне проекта.
- `profiles.json` перезаписывается при смене/сохранении профиля и при закрытии.
- Имена коллекций Chroma — 3–512 символов из `[a-zA-Z0-9._-]` (на практике строчные).
- LoRA подходит только к своей базовой модели, активен один адаптер.
- `check_gpu.py` печатает эмодзи: запускать с `$env:PYTHONIOENCODING="utf-8"`.

## Agent Loop v2.1 (spec: FINAL TECHNICAL SPECIFICATION v2.1 Controlled.md)
- Iteration 1 DONE: `safety_guard.py` (workspace sandbox F:\LOCAL AI\workspace, GREEN/YELLOW/RED, token truncation min(600, n_ctx*0.15)), `agent_tools.py` (`ToolExecutor`, kill_active -> proc.kill + taskkill /F /T, CREATE_NO_WINDOW, run_python 15s).
- Verified: py_compile OK; smoke test ALL PASS (traversal blocked, YELLOW deny, exit code/stderr, kill_active <5s, truncation <= cap).
- Next: Iteration 2 = `agent_loop.py` only. Do NOT touch app.py before Iteration 3.
- Iteration 2 DONE: `agent_loop.py` (AgentLoop: stop=[</tool>] если движок умеет, иначе обрезка стрима по тегу; regex с необязательным закрывающим тегом; lenient JSON; approval_event polling 0.1s; pruning >60% n_ctx, keep 2 results; max_steps=5; events agent_step/agent_stream_chunk/agent_tool_call/agent_tool_result/agent_approval_request/agent_context_pruned/agent_done).
- Verified: py_compile OK, 26 checks ALL PASS.
- GAP: `engine.generate_stream_events` не принимает `stop=` — добавить `stop=None` и передать в create_chat_completion в Iteration 3.
- Next: Iteration 3 = app.py + profiles.json + UI.
- Iteration 3 DONE: app.py integrated (agent branch in _generate_worker, _build_agent_system_prompt, _run_agent_generation, _agent_event bridge, agent_busy in _busy(), STOP AGENT button + Esc -> stop_event/approval_event/kill_active, inline Allow/Deny bar, agent events in _poll_queue, approval cleanup in _finish_generation/_on_close).
- engine.py: generate_stream_events now accepts stop=[...] and passes it to create_chat_completion (generate_stream too).
- profiles.json: all 6 profiles got "agent_mode": true and enabled_tools [list_dir, read_file, write_file, run_python].
- Verified: py_compile all 5 files OK; integration tests ALL PASS (prompt whitelist, event bridge, _busy, on_stop, engine stop kwarg); GUI smoke (App create/destroy) OK.
- NOT verified: real GGUF agent run (needs model load + human approval click).
- Backup: backups\agent-v2.1-20261202\ (app.py, profiles.json).

## 2026-12-02 — CpsAI atomic write + split stop buttons
- on_cpsai_snapshot: temp file + os.replace, temp cleaned on error.
- Stop buttons: normal chat shows orange 'STOP CHAT' (stop_btn), agent mode hides it and shows dark-red 'STOP AGENT' (stop_agent_btn). Switching in _refresh_controls via grid/grid_remove.
- Verified: test_stop_cpsai.py ALL PASS (visibility per mode, enabled states, double overwrite leaves one header, no .tmp).
- Backup: backups/agent-v2.1-20261202/app.py.before-cpsai-stopbtn

## 2026-12-02 — документация

- Создан `README.md` (актуальное состояние, архитектура, установка, конфиг, запуск, ограничения) и `AGENTS.md` (жёсткие инварианты для ИИ-агентов: ленивый llama_cpp, stop_event/approval_event, sandbox, _busy, только через очередь, без EXE без спроса).
- Факты проверены по коду: config.json, ключи profiles.json (список профилей, 6 штук, active=DeepSeek R1), схема chat_history.db (sessions/messages), версии пакетов, hotkeys, _poll_queue 60 мс.
- Git-репозитория в F:\LOCAL AI нет, поэтому коммит не делался.
- README правка: убрал перечисление профилей по именам (это user data, дрейфует) — теперь «multiple named profiles ... current set lives in profiles.json». Версии пакетов помечены как проверенные на 2026-12-02, `config.json` — как пример. AGENTS.md проверен: конкретных инстанциаций user data нет.

## 2026-12-02 — Git repo
- Initialized git in F:\LOCAL AI (branch main), commit 53a80aa, 23 tracked files.
- .gitignore excludes venv, Models AI, Cpp (the wrong sm75 wheel), chroma_db, backups, workspace, chat_history.db, logs.
- Local identity: VANCAR <vancar@local>. No remote configured.
