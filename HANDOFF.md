# HANDOFF — Local AI Assistant (F:\LOCAL AI)

## 2026-12-27 — Тёмно-багровый редизайн UI, окно «О программе», раздельная документация

### Done
- **Тема (`ui_theme.py`, новый модуль):** палитра (`BG_DEEP #141417`, `BG_BOTTOM #1B1B1F`, `PANEL_TOP #22222A`, `PANEL #1E1E24`, `INPUT_BG #18181D`, `BORDER #2C2C35`, `CRIMSON #D32F2F`, `CRIMSON_DARK #B71C1C`, `CRIMSON_DEEP #7F1D1D`, `CRIMSON_BRIGHT #FF5252`, `GOLD #FFC107`, `TEXT #F5F5F7`, `TEXT_MUTED`), `apply_theme()` (CTk theme overrides), `GradientButton(tk.Canvas)` с вариантами `primary` (тёмно-красный→ярко-красный градиент, контур `#FF5252`, белый жирный текст), `secondary` (тёмное тело, белый текст, подсвеченный контур), `cpsai` (тёмное тело, золотой контур `#FFC107` + золотое свечение); игнорирует legacy-CTk color kwargs для drop-in замены. `GlowFrame(ctk.CTkFrame)` — угольный градиент + кэшированные радиальные багровые свечения в углах. Метаданные: `APP_NAME="LOCAL AI"`, `APP_VERSION="1.0.0"`, `APP_RELEASE_DATE="2026-12-27"`, `APP_AUTHOR="VANCARIO"`, `APP_REPO_URL="https://github.com/VANCARIO/Local-AI"`, `APP_LICENSE="MIT License"`.
- **`app.py`:** `apply_theme()` вызывается в `App.__init__` до `super().__init__()`; `fg_color=theme.BG_DEEP`; сайдбар/основная область/модалки на `GlowFrame`; все 42 `ctk.CTkButton` заменены на `GradientButton` (primary: `new_chat_btn`, `save_profile_btn`, `load_btn`, `compact_action_btn`, `stop_btn`, `stop_agent_btn`, `send_btn`, Apply/Paste импорта, Allow подтверждения, Open истории, Close «О программе»; `cpsai_btn` — `variant="cpsai"`; остальные — secondary). Вкладки `CTkTabview` — активная `#7F1D1D` с ярко-красной рамкой, неактивные тёмные; вкладки чатов аналогично. Пузыри: пользователь `#7F1D1D`/рамка `#FF5252`, ассистент `PANEL_TOP`/`BORDER`, tool `#2A1A1E`; заголовки приглушённые; `SelectableMessage` — выделение багровое/белое; `ToolTip` тёмный с багровой рамкой; панель подтверждения тёмная с багровой рамкой и золотым заголовком. Поля ввода/системный промпт/диалог импорта — `theme.INPUT_BG`, рамка `theme.BORDER`. Контекстные меню сообщений/ввода/сессий/поля ввода — через новый `_make_menu(master)` (тёмные, багровые). OLED-телеметрия намеренно оставлена неоновой на чёрном.
- **Кнопка и окно «О программе»:** `self.about_btn` в верхнем ряду сайдбара (визуальный порядок: `Новый чат | О программе | CpsAI | История`), не входит в `_lockable`; открывает `App.on_open_about()` — модальное `GlowFrame`-окно `700x640` с заголовком `О программе — LOCAL AI`: имя, бейдж версии `v1.0.0`, дата релиза `2026-12-27`, краткое описание движка, стек (`llama.cpp / llama-cpp-python · CUDA · GGUF`, `Python 3.11 · CustomTkinter 6 · Pillow`, `Windows · CUDA · ChromaDB · sentence-transformers`), сводка возможностей, тип сборки (`sys.frozen`), автор `VANCARIO`, ссылка на репозиторий, `MIT License · © 2026 VANCARIO`. Закрытие: кнопка **Закрыть** (primary), `Esc`, `WM_DELETE_WINDOW`. Сетевых запросов нет.
- **`agent_ui.py`:** локальный ttk-стиль переведён на `clam`, добавлены тёмные `Agent.TCombobox` (стили + option DB), стилизованы combobox'ы и spinbox; палитра обновлена на тёмно-багровую (`BG_MAIN #1E1E24`, `BG_CARD #22222A`, `BG_INPUT #18181D`, `ACCENT #D32F2F`, `ACCENT_DARK #B71C1C`, `ACCENT_BRIGHT #FF5252`, золото/белый текст). Кнопка сохранения: грязное состояние — красная, чистое — тёмная с контуром.
- **Документация:** `README.md` переписан на английский, создан `README_RU.md` на русский; вверху каждой — взаимные ссылки. Разделы: обзор/фичи (GGUF, профили, LoRA+сила, RAG, агент, конвейер, Flash Attention, Thinking, телеметрия), быстрый старт, руководство по интерфейсу (`Модель`, `Генерация`, `RAG`, `Сервис`, `Агент`; `Компактизация`, `Умная очистка`; `Enter`/`Shift+Enter`/`Esc`), «О программе», тема, архитектура, статус проверки, ограничения, MIT.
- **Проверки:** синтаксис всех модулей (in-memory `compile()`, т.к. `py_compile` упирается в read-only `__pycache__`) — OK. UI-смоук в реальном Tk mainloop со скриншотами (`%TEMP%\opencode\ui_smoke.py`, `ui_main.png`, `ui_about.png`, `ui_agent.png`, `ui_chat_bubbles.png`): корректные варианты кнопок, заголовок, модалка «О программе» (имя, версия, MIT, URL, стек, автор), закрытие по `Esc`, тёмные вкладка «Агент» с combobox/spinbox и пузыри чата. Полный GUI e2e `%TEMP%\opencode\e2e_app_test.py` на 7B — **17/17 PASS**, exit 0. После тестов `profiles.json` и `Current program settings for AI.md` восстановлены из git, `config.json` не менялся, процессов приложения не осталось.
- Не сделано/не делать без спроса: EXE не пересобирался (в `dist\LocalAI\LocalAI.exe` — сборка до редизайна), push на GitHub не выполнялся, реальные скриншоты в `Docs/screenshots/` не добавлялись.

### Next
- По команде VANCAR: пересобрать EXE (`BUILD_EXE.bat`) и проверить новый UI в замороженной сборке; push в `origin/main`.
- Реальные скриншоты в `Docs/screenshots/` (включая окно «О программе»).

## 2026-12-27 — Сборка EXE (PyInstaller) и смоук-тест

### Done
- VANCAR подтвердил сборку («да»); в venv установлен `pyinstaller 6.22.3`; `BUILD_EXE.bat` отработал с exit 0.
- Исправлены 3 бага `BUILD_EXE.bat`: (1) неэкранированная `)` в `echo ... (see README.md)` внутри блока `if (...)` ломала парсинг — заменено на запятую; (2) `%ERRORLEVEL%` внутри блока раскрывался на этапе парсинга — заменено на `if errorlevel 1`; (3) `--hidden-import llama_cpp` заменён на `--collect-all llama_cpp`, иначе в `_internal` не попадали `llama_cpp\lib\llama.dll`, `ggml*.dll`, `ggml-cuda.dll`.
- Собран `dist\LocalAI\LocalAI.exe` (onedir: exe ~85 МБ, всего ~1.71 ГБ / 8425 файлов; `_internal\llama_cpp\lib\*` на месте; `config.json` и `profiles.json` скопированы в корень сборки; созданы `Docs`, `Models AI`, `LoRA`, `backups`, `workspace`).
- Смоук-тест реального EXE (не Python): запуск OK, окно «LOCAL AI — профили, LoRA, RAG»; кнопка 🔄 нашла 7B после hardlink в `dist\LocalAI\Models AI`; загрузка модели OK (VRAM ~5.4/8.2 ГБ, Flash Attention ON, KV Q8_0, GPU:ALL); чат «2+2» → «4» (3.7 t/s, первый ответ ~22 с из-за инициализации RAG/эмбеддингов); CpsAI сохранил `dist\LocalAI\Current program settings for AI.md` (1758 байт; Workspace = `F:\LOCAL AI\dist\LocalAI\workspace`); `chat_history.db` в WAL, 2 сообщения; закрытие по WM_CLOSE за 1 с, процесс завершился.
- После теста `dist` очищен от следов: удалены тестовая hardlink-модель, `chat_history.db*`, `Current program settings for AI.md`, `chroma_db/`; `dist\LocalAI\profiles.json` восстановлен из корневой чистой заготовки. `dist/` и `build/` игнорируются git.
- **GitHub:** добавлена MIT-лицензия (`LICENSE`, Copyright (c) 2026 VANCARIO, коммит `d51bade`); создан публичный репозиторий **https://github.com/VANCARIO/Local-AI**, запушен `main`, заполнен блок About (описание + темы `local-llm`, `llama-cpp`, `rag`, `ai-agent`, `customtkinter`, `windows`, `offline-ai`, `chromadb`); GitHub определяет лицензию как MIT.

### Next
- Обновить и закоммитить `README.md`, `HANDOFF.md`, `BUILD_EXE.bat` (фиксы сборки).
- При желании: добавить реальные скриншоты в `Docs/screenshots/`; опционально — отмена/лимит компактификации истории (старый P1 3.9), GitHub Release с EXE/zip.

### Known pitfalls (EXE)
- Модели в сборку не входят: после чистки `dist\LocalAI\Models AI\` пуст — положить `.gguf` и нажать 🔄; `dist\LocalAI\config.json`/`profiles.json` можно править, но при пересборке они перезаписываются из корня.
- После запуска EXE `dist\LocalAI\profiles.json` перезаписывается нормализованными абсолютными путями — для чистой раздачи восстанавливать копированием корневого шаблона.
- `BUILD_EXE.bat` при каждом запуске удаляет `build`, `dist`, `LocalAI.spec`; полная сборка ~3–4.5 мин, установка PyInstaller требует сети (если ещё не установлен).
- Batch-ловушки: `)` в `echo` внутри `if (...)` экранировать `^)` или не использовать; `%ERRORLEVEL%` внутри блока не обновляется — использовать `if errorlevel 1`; для `llama_cpp` обязателен `--collect-all llama_cpp`, иначе нативные DLL не попадут в EXE.

## 2026-12-26 — Подготовка релиза: P1, RAG, универсальный шаблон, e2e

### Done
- **Бэкап и git-база:** `backups\backup-20261226-pre-release.zip` (исходники, bat, md, json, Docs, workspace, старая `chat_history.db` через sqlite backup API; внутри сохранён старый локальный `profiles.json`). `.gitignore` расширен (GGUF/LoRA/venv/chroma_db/backups/workspace/БД/логи/dist/build), добавлены `.gitkeep` в `Models AI/`, `LoRA/`, `Docs/`, `backups/`. Исходный снимок закоммичен как `316e9a7`; исправлено владение `.git` (было у Administrators).
- **P1 в коде:**
  - `app.py`: SQLite WAL + `synchronous=NORMAL` + `busy_timeout=5000` + индекс `idx_messages_session_id`; убрано токенизирование истории на UI-потоке — `_context_usage()` берёт кэш/оценку, фоновый `_context_usage_worker` считает под `_engine_lock` и шлёт `ctx_usage` через очередь; `_on_agent_tab_change` сразу синхронизирует галочки в in-memory профиль; относительные `workspaces`/`active_workspace` разрешаются от `BASE_DIR`; frozen-aware `BASE_DIR`; `_resolve_profile_model()` и исправленный `n_gpu_layers=0` в `_pipeline_switch_profile`; CpsAI-снимок теперь берёт файлы/бэкапы активной рабочей папки (а не жёстко `BASE_DIR/workspace`) и пишет строку `**Workspace:**`.
  - `engine.py`: LRU-кэш `count_tokens` (очистка при load/reset), `flash_attn_active`/`kv_cache_type` для CpsAI, frozen-aware `BASE_DIR` и fallback конфига из `sys._MEIPASS`.
  - `agent_ui.py`: добавлен `edit_file` в жёлтые инструменты (итого 7), убран жёсткий дефолт `Qwen3-30B-A3B` для Дирижёра, относительные пути рабочих папок от `base_dir`.
  - `pipeline_orchestrator.py`: `_vram_lock = RLock()` вокруг `switch_profile_fn` и всех 4 вызовов `run_agent_step_fn`.
  - `rag.py`: `_update_base` рекурсивно обходит `Docs/` (`.txt/.md/.pdf`, пропуск скрытых/`__pycache__`/`.bak/.tmp`, `source` = относительный POSIX-путь, id `rel::index`).
  - `safety_guard.py`: frozen-aware `BASE_DIR`.
- **`profiles.json` — универсальный шаблон:** `Чат`, `Агент`, `Пайплайн`; у всех `model=""` (авто-первая `.gguf` из `Models AI/`), `n_ctx=8192`, `n_gpu_layers=-1`, `workspace="workspace"`, коллекция `knowledge_base`, RAG вкл., хуки `py_syntax_check`; `Агент` — все 7 инструментов; `Пайплайн` — роли `Чат`/`Агент`/`Чат`, `max_revisions=2`. Чистая заготовка сохранена в `%TEMP%\opencode\profiles_template_clean.json`.
- **RAG-база:** `Docs/` проиндексированы в рабочую `chroma_db`, коллекция `knowledge_base`: 100 фрагментов из 7 файлов (recursive). `chroma_db/` в git игнорируется.
- **Скрипты:** `START_AI_MODEL.bat` (проверка venv, setlocal), `BUILD_EXE.bat` (setlocal, копирует `config.json`/`profiles.json` и создаёт `workspace` в `dist\LocalAI`), `build_llama.bat` (vswhere + fallback пути VS, относительный venv, `CUDA_ARCH` по умолчанию 75, версия в pip осталась 0.3.20 из исходного скрипта).
- **Документация:** `README.md` переписан двуязычно (EN/RU) под текущую архитектуру; `REPO_METADATA.md` (Description + Topics: local-llm, llama-cpp, rag, ai-agent, customtkinter, windows, offline-ai, chromadb + команды gh); `Docs/screenshots/README.md` со списком будущих скриншотов.
- **Проверки:** `py_compile` всех 8 модулей — OK. Temp-тесты: WAL/индекс, LRU-кэш токенов, рекурсивный RAG (23 с) — PASS. Живой e2e в реальном `App.mainloop()` на 7B: **17/17 PASS** (шаблон/воркспейс/модель, загрузка 7B 2.6 с, чат «4», RAG с источниками, агент `read_file` → «КВАНТ-7788», конвейер `hello.txt`/плана/`approved`/лога, фоновый счётчик контекста, снимок CpsAI 1631 символ без `count_tokens` на MainThread, чистое закрытие). Более ранние живые тесты: 7B/30B чат, пайплайн 7B (13 с) и 30B→7B→30B (44 с).

### Next
- Релизные изменения закоммичены `34cfb24`; 27.12.2026 сборка EXE проверена и фиксы `BUILD_EXE.bat`/доки закоммичены; GitHub-репозиторий создан и запушен: https://github.com/VANCARIO/Local-AI (см. раздел 2026-12-27 выше).
- Добавить реальные скриншоты в `Docs/screenshots/` по списку и при желании вставить их в README.
- Опционально из старых P1: отмена/лимит компактификации истории (3.9) — в этой итерации не делалось.

### Do not touch
- `config.json` (значения не менялись), публичные сигнатуры `AIEngine`, `RAGSystem`, `AgentLoop`, `ToolExecutor`.
- Рабочее колесо `llama-cpp-python 0.3.35` в venv — не пересобирать/не понижать.
- Пользовательские модели, `Docs`, `workspace`, `chat_history.db`, `chroma_db` (кроме явно запрошенной индексации).
- Не строить EXE без явного «да»; не добавлять сетевые вызовы в рантайм приложения.

### Build & run
- Запуск из Python: `START_AI_MODEL.bat` (venv: `F:\LOCAL AI\venv\Scripts\python.exe`, Python 3.11).
- Проверка синтаксиса: `venv\Scripts\python.exe -m py_compile app.py engine.py rag.py agent_loop.py agent_tools.py agent_ui.py safety_guard.py pipeline_orchestrator.py` с `PYTHONPYCACHEPREFIX=%TEMP%\opencode\aipyc`.
- EXE: `BUILD_EXE.bat` → `dist\LocalAI\LocalAI.exe` (собран и смоук-тестирован 27.12.2026; перед запуском положить `.gguf` в `dist\LocalAI\Models AI\`).
- Сборка колёс llama.cpp: `build_llama.bat` (не запускалась; не трогать рабочее колесо).

### Known pitfalls
- Запущенный GUI держит профили в памяти и при закрытии перезаписывает `profiles.json` (абсолютные пути/выбранная модель). После любых живых тестов восстанавливать чистый шаблон из `%TEMP%\opencode\profiles_template_clean.json` (или `git checkout -- profiles.json` после коммита). Не запускать второй GUI при открытом первом.
- 30B на 8 ГБ VRAM впритык: нужны `n_ctx=6144`, `n_gpu_layers=20` (пик ~7.9/8 ГБ); шаблон с `n_ctx=8192`, `-1` рассчитан на разумный выбор пользователя/карту побольше.
- Первая инициализация RAG (~9–55 с в зависимости от кэша) требует локального кэша HF `intfloat/multilingual-e5-small`.
- В GUI-режиме агента жёлтые инструменты требуют подтверждения в панели; в конвейере `_pipeline_run_agent_step` ставит `auto_approve_yellow=True`.
- Тестовый harness для Tk должен работать через `app.mainloop()` + `after()`; ручной `update()` + `sleep` даёт `main thread is not in main loop` из рабочих потоков.
- `chat_history.db-wal/-shm` и `chroma_db/` игнорируются git; не коммитить.


## CURRENT STATE
P0-правки по `AUDIT_REPORT.md` применены (02.12.2026). `app.py`, `engine.py`, `rag.py`
проходят `py_compile`; модули импортируются без `llama_cpp` (ленивый импорт).
Бэкап версии «до правок»: `backups\p0-fixes-20261202\`.

## 2026-12-07 — Жёсткий аудит движка (8 фиксов)
Бэкап: `backups\audit-20261207\` (app.py, engine.py, agent_loop.py,
pipeline_orchestrator.py, agent_tools.py).
- **engine.py `generate_stream_events`:** при `budget < 32` больше не просит
  минимум 128 токенов (это вылезало за окно контекста) — отдаёт понятное
  сообщение «контекст переполнен» и завершает стрим. Иначе
  `max_tokens = max(1, min(max_tokens, budget))`.
- **app.py `_generate_worker`:** убрано `self.reasoning_text += token` —
  reasoning дублировался (worker + `_poll_queue`). Теперь копит только UI-поток.
- **app.py `_finish_generation`:** `was_agent` запоминается до сброса
  `agent_busy`; `_clean()` использует его, поэтому финальный текст агента
  очищается от `<tool>`-разметки.
- **app.py `_run_agent_generation`:** проверка пустого `enabled_tools` не
  срабатывает для `pipeline_mode` (пайплайн сам добавляет обязательные
  инструменты) — pipeline-профиль с пустым списком теперь стартует.
- **app.py `_pipeline_switch_profile`:** ошибка переключения профиля больше не
  глотается: уходит `status` с текстом и `model_unloaded`, чтобы UI не считал
  модель загруженной; `_pipeline_active_profile` сбрасывается.
- **agent_loop.py `_stream_once`:** `try/except TypeError` обёрнут только вокруг
  создания генератора; `TypeError` при итерации больше не вызывает повторную
  генерацию без `stop`.
- **pipeline_orchestrator.py:** в промпт фазы 1 добавлен разделитель
  (`per step.\n\nPlanning rules:`); `_collect_draft_files` переживает
  исчезнувший файл (`p.stat()` в try, size=0).
- **Verification:** `py_compile` всех модулей — OK; `import app` —
  `llama_cpp loaded: False`; GUI-смоук `App()` → withdraw → update →
  `_on_close()` — OK; clamp-смоук (переполнение и норма) — OK. Живой прогон
  модели/пайплайна не выполнялся.
- **Next:** живой прогон пайплайна; P1 из прошлого списка (token cache вне Tk,
  отмена сжатия, SQLite WAL/индексы, единый VRAM-воркер).


## 2026-12-07 - Уборка папки проекта

- В `Docs\archive\` перенесены: `AUDIT_REPORT.md`, `ENGINE_FUNCTIONALITY.md`, `task.md`,
  `fix_prompts.py` (неприменённый патчер), `app.py.bak`, `pipeline_orchestrator.py.bak`,
  заметки старых сессий `.superpowers\sdd\*` (в `Docs\archive\superpowers\`).
- Удалены: `build_llama.log`, `pip_install.log`, `wheel_install.log`, `__pycache__\`,
  пустая `.superpowers\`.
- В `.gitignore` добавлены `*.bak` и `.superpowers/`.
- Оставлено на месте: код и батники, `README.md`, `AGENTS.md`,
  `FINAL TECHNICAL SPECIFICATION v2.1 Controlled.md`, данные (`Models AI`, `LoRA`, `Cpp`,
  `Datasets`, `chroma_db`, `venv`, `chat_history.db`, `config.json`, `profiles.json`),
  `Docs`, `workspace`, `backups`.
- Бэкапы удалены 07.12.2026 по просьбе; папка `backups\` очищена и оставлена пустой.

## 2026-12-03 — Maker draft path + max_tokens clamp
- **Maker пишет в свой draft-каталог (`app.py`):** `_pipeline_run_agent_step`
  на время шага переключает sandbox-корень `tool_executor.set_workspace(...)` на
  `workspace/<work_subdir>` (для Maker это `.pipeline/drafts/step_N`). Файлы
  ложатся в нужную папку, а не в корень workspace; после шага корень
  восстанавливается в `finally`. Проверка sandbox в `safety_guard` остаётся
  валидной (подкаталог workspace). Путь защищён от выхода за пределы workspace.
- **Clamp max_tokens (`engine.py`):** в `generate_stream_events` перед
  `create_chat_completion` считается prompt-токены и
  `max_tokens = max(128, min(max_tokens, n_ctx - prompt_tokens - 64))` —
  ошибка "Requested tokens exceed context window" больше не должна возникать.
- **Verification:** `py_compile app.py engine.py pipeline_orchestrator.py
  agent_tools.py` — OK; смоук: clamp 4096 -> 186 при n_ctx=1000 и промпте ~750
  токенов; во время Maker-шага workspace = `workspace\.pipeline\drafts\step_1`,
  после — восстановлен; draft-каталог создаётся.
- **Backup:** `backups\pipeline-draftpath-clamp-20261203\`.
- **Next:** живой прогон пайплайна.

## 2026-12-03 — Pipeline Maker tools fix + авто-скролл (настоящая причина)
- **Корень сбоя пайплайна (`app.py` `_pipeline_run_agent_step`):** профиль
  Maker «Qwen Coder» в `profiles.json` имеет `enabled_tools: []`. Пайплайн брал
  инструменты из профиля -> Maker запускался БЕЗ инструментов, системный промпт
  показывал `(none)`, XML-теги не распознавались, файлы не писались, Checker резал
  «Файлы не созданы». План при этом парсился верно (2 шага).
  Фикс: пайплайн всегда добавляет обязательный набор
  `PIPELINE_REQUIRED_TOOLS = (list_dir, read_file, write_file, edit_file, run_python)`
  (пересечение с реально существующими), системный промпт строится из этого
  расширенного набора. Нативные `tools` больше не передаются (`tools=[]`) —
  работаем по XML, как обычный агент, потому что `engine.generate_stream_events`
  не отдаёт `delta["tool_calls"]`.
- **Лог пайплайна (`pipeline_orchestrator.py`):** `_log` теперь дополнительно
  пишет строки в `.pipeline/pipeline.log` (с меткой времени). Сырой ответ Maker
  при отсутствии файлов идёт через `self.pipeline._log`, т.е. тоже в файл.
- **Авто-скролл чата (`app.py`):** настоящая причина — `_refresh_chat_scrollregion`
  выходил раньше по флагу `_window_resizing`, который залипал в True при стриме.
  `scrollregion` не рос (оставался `0 0 526 79`), канвас считал, что всё влезает,
  и `yview_moveto(1.0)` ничего не делал. Убран ранний выход — scrollregion всегда
  обновляется. Проверено на реальном окне: scrollregion растёт (1092x3239),
  `yview` всегда у низа.
- **Verification:** `py_compile app.py pipeline_orchestrator.py` — OK; `import app`
  без `llama_cpp`; смоук: Maker-профиль с пустыми tools -> на выходе
  `[list_dir, read_file, write_file, edit_file, run_python]`, `tools=[]`, промпт
  содержит write_file и не содержит `(none)`; `_log` пишет в файл; реальный GUI:
  scrollregion растёт, yview у низа.
- **Backup:** `backups\pipeline-tools-scroll-20261203\`.
- **Next:** живой прогон пайплайна (Maker должен писать файлы).

## 2026-12-03 — Pipeline Maker hardening + авто-скролл (fix)
- **Maker-промпт (`pipeline_orchestrator.py`):** добавлена константа
  `MAKER_DELIVERABLE_RULES` (строгие правила) и вставлена в оба Maker-промпта
  (первый заход и ревизии): файлы создавать ТОЛЬКО через `write_file`/`edit_file`;
  НЕ выдавать исходник только текстом; перед завершением вызвать `list_dir` и
  проверить, что все ожидаемые файлы есть.
- **Парсер плана Orchestrator:** найден и исправлен баг — `_strip_thinking_blocks`
  был определён ДВА раза, второй (без удаления markdown-заборов) перекрывал первый,
  поэтому `extract_json_payload` не снимал ```json-заборы. Второй переименован в
  `_strip_reasoning_for_verdict` (используется `parse_verdict`). Теперь заборы
  снимаются. Плюс `extract_json_payload` предпочитает кандидата, похожего на план
  (ключи steps/plan/tasks/instructions/title/step или список dict), а не первый
  попавшийся `{`. `_phase1_planning` умеет: `{"steps":[...]}` и любые вложенные
  списки, одиночный объект-шаг -> оборачивает в список. Fallback на
  "Execute user goal" остаётся только для реально нечитаемого вывода.
- **Авто-скролл чата (`app.py`):** прошлая правка сломала слежение — после
  добавления контента доля `yview()[1]` падает, и проверка `>= 0.92` отказывалась
  скроллить. Теперь `_scroll_chat_to_bottom(force=False)` пинит к низу, если
  `self._autoscroll` (флаг обновляется на колесо и перетаскивание скроллбара) ИЛИ
  `bottom >= 0.92`. Порог `_is_near_bottom` снижен 0.98 -> 0.92.
- **Verification:** `py_compile pipeline_orchestrator.py app.py` — OK; смоук:
  парсер (fences/prose/single-step/nested/thinking) — ок; `_phase1_planning` даёт
  реальный план для fenced/single/wrapped и fallback только для мусора; Maker-промпт
  содержит все правила; логика скролла 4/4.
- **Backup:** `backups\pipeline-maker-hardening-20261203\` (post-change).
- **Next:** живой прогон пайплайна.

## 2026-12-03 — CpsAI snapshot + умный авто-скролл чата (app.py)
- **CpsAI-снимок (`on_cpsai_snapshot`):** в разделе «Агент и конвейер» добавлена
  строка `- **Orchestrator Profile:** ...` над Maker Profile (читается из
  `agent_tab.var_orchestrator_profile`). В `Active tools` теперь добавляется
  `edit_file`, если включён `write_file` (edit_file — YELLOW-инструмент рядом с
  write_file).
- **Умный авто-скролл:** добавлен `_scroll_chat_to_bottom(force=False)`;
  `_scroll_bottom()` теперь делегирует в него. force=True -> update_idletasks +
  `yview_moveto(1.0)` безусловно (отправка, карточка подтверждения, финиш).
  force=False -> пин к низу только если `yview()[1] >= 0.92` (не дёргает, если
  пользователь отлистал вверх). `_add_bubble()` теперь скроллит после вставки;
  `_add_approval_bar()` скроллит с force=True.
- **agent_ui.py не менялся:** он не вставляет виджеты в чат (проверено grep),
  вся отрисовка баблов/карточек — в app.py.
- **Verification:** `py_compile app.py agent_ui.py` — OK; `import app` без
  `llama_cpp` (False); смоук: снимок содержит Orchestrator-строку (значение
  Qwen3-30B-A3B) и edit_file, порядок Orchestrator выше Maker; логика скролла
  (force/не-near/near) — 3/3 ок. `Current program settings for AI.md` восстановлен.
- **Backup:** `backups\cpsai-scroll-20261203\app.py` (post-change).
- **Next:** живой прогон в GUI.

## 2026-12-03 — OLED: таймер задачи и терминальные статусы (app.py)
- **Done:** в OLED добавлена строка 6 `timer_label` (row=6, вес 1; высоты OLED
  подняты до 165/215/270). Новые методы: `_fmt_mmss`, `_task_begin(kind)`,
  `_task_end(kind, reason)`, `_oled_set_timer()` (вызывается из `_oled_tick`
  каждые 150 мс).
- **Таймер:** `_start_generation` определяет kind (pipeline/agent/chat) и зовёт
  `_task_begin`; пока идёт задача — `Прошло: MM:SS`, а для agent/pipeline ещё и
  `Осталось: ~MM:SS` (из `_agent_eta`), на первом шаге — `Осталось: расчёт...`.
- **Терминалы (липкие до следующей задачи):** `_finish_generation` зовёт
  `_task_end`: стоп -> `ОБРЫВ` (янтарный #FFC107), ошибка/лимит шагов/сбой
  пайплайна -> `СБОЙ` (красный #FF5555), успех -> `ГОТОВО` (зелёный #00FF00).
  Детект: error содержит 'stopped by user'/'aborted' -> ОБРЫВ; текст начинается
  с 'aborted' -> ОБРЫВ; 'step limit' / 'pipeline error' -> СБОЙ.
- **ETA пайплайна:** `_pipeline_run_agent_step` теперь получает
  `on_event=self._pipeline_agent_event` — фильтр, пробрасывающий только
  `agent_step` и `agent_llm_stats` (без токенов и tool-баблов), чтобы ETA
  обновлялась и в конвейере.
- **Убрано:** дубль `ETA` из `ch4_label` (теперь ETA только в строке таймера).
- **Verification:** `py_compile app.py agent_loop.py pipeline_orchestrator.py` — OK;
  `import app` без `llama_cpp` (False); GUI-смоук `smoke_timer.py` и
  `smoke_tick.py`: idle/running/ETA/расчёт/ОБРЫВ/СБОЙ/ГОТОВО, детект
  `_finish_generation`, фильтр pipeline-событий, живой тик таймера (00:01) —
  всё прошло. `chat_history.db` не тронут.
- **Backup:** `backups\oled-timer-20261203\app.py` (версия из git HEAD).
- **Next:** живой прогон агента и конвейера в GUI.

## 2026-12-03 — Профиль Дирижёра + подсветка несохранённых настроек
- **Дирижёр (Orchestrator):** в секции «Конвейер» (agent_ui.py) добавлен
  комбобокс «Профиль Дирижёра (Orchestrator)» (var_orchestrator_profile,
  orchestrator_combo) над Maker; по умолчанию «Qwen3-30B-A3B», если есть.
  load_from_profile/save_to_profile читают/пишут `orchestrator_profile`.
  app.py `_run_pipeline` больше не хардкодит self.active — берёт
  `orchestrator_profile` из профиля (fallback на self.active). Импортёр настроек
  (parse_settings_text) распознаёт синонимы orchestrator/дирижёр/профиль дирижёра.
  `_pipeline_switch_profile` пишет `self._pipeline_active_profile`, и
  `_pipeline_run_agent_step` использует его (каждая фаза — со своим профилем).
  `_run_pipeline` обновляет snapshot `self.pipeline.profiles`.
  pipeline_orchestrator `_phase1_planning` уже переключается на orchestrator_profile
  до фаз 2-3 (добавлен лог).
- **Подсветка несохранённых настроек (agent_ui.py):** `_dirty`/`_loading` +
  `_set_dirty()`/`_update_save_button()`. Есть изменения -> кнопка
  «● Сохранить настройки» (янтарный #d97706, белый жирный). Сохранено/загрузка ->
  «✓ Настройки сохранены» (серый). Авто-сохранение отключено:
  `_on_agent_tab_change` теперь no-op, `_on_workspace_change` применяет папку,
  но не пишет на диск; сохранение — только по кнопке (save_callback ->
  `_save_agent_profile_values`). Импорт настроек сбрасывает dirty после записи.
- **Verification:** py_compile app.py/agent_ui.py/pipeline_orchestrator.py — OK;
  import app без llama_cpp (False); GUI-смоук: комбобокс Дирижёра (3 профиля,
  дефолт Qwen3-30B-A3B), dirty False->True->False, load не пачкает, save_to_profile
  пишет orchestrator_profile, парсер ловит orchestrator_profile, _run_pipeline
  передаёт orchestrator_profile из профиля. profiles.json защищён (monkeypatch).
- **Backup:** backups\orchestrator-dirty-20261203\ (app.py из HEAD,
  agent_ui.py.post, pipeline_orchestrator.py.bak).
- **Next:** живой прогон конвейера с выбранным Дирижёром.

## 2026-12-03 — Smart Import: авто-профиль + кнопка обновления моделей
- **Auto-create profile:** при импорте с незнакомым именем профиля (напр.
  "Qwen 3.5") создаётся новый профиль-клон текущего и происходит переключение
  (`_create_profile_from_current`), активный профиль не перезатирается.
  `parse_settings_text` теперь сохраняет явное имя профиля даже если его нет в
  profiles.json (свободный текст по-прежнему матчит только известные имена).
- **Refresh Models:** кнопка у дропдауна GGUF теперь "🔄" (`on_refresh_models`),
  пересканирует `Models AI`, сохраняет выбор, пишет "Найдено моделей: N".
- **Verification:** `py_compile app.py` OK; `import app` без `llama_cpp`; GUI-смоук:
  создание профиля "Qwen 3.5", переключение, сохранение прежнего активного,
  применение n_ctx/temp, кнопка 🔄 — OK (profiles.json в тесте не тронут).
- **Backup:** `backups\import-autocreate-refresh-20261203\app.py`.

## 2026-12-03 — Smart Config Dropzone (Импорт настроек)
- **Done:** кнопка "Импорт настроек" в табе "Модель" (app.py, `_build_model_tab`),
  добавлена в `_lockable`. Модальное окно `_open_import_settings_dialog`
  (CTkToplevel 520x460, resizable(False,False)): tk.Text для вставки, кнопки
  "Вставить из буфера"/"Очистить", live-превью "Распознано:", "Применить и
  сохранить"/"Отмена".
- **Парсер (без LLM):** module-level `parse_settings_text(text, profile_names,
  model_names)` + `_format_import_preview`. Понимает JSON-объект, Markdown-таблицы,
  строки `ключ: значение`, свободный текст (RU/EN синонимы). Поля: profile,
  model(*.gguf), n_gpu_layers (gpu/слоёв gpu, -1/все), n_ctx, n_threads,
  max_tokens, temperature, top_p, top_k, repeat_penalty, disable_reasoning
  (да/нет/вкл/выкл), maker_profile, checker_profile, max_revisions.
- **Применение:** `_apply_imported_settings(parsed)` — при известном имени профиля
  сначала переключает профиль, затем правит слайдеры/переменные, сохраняет через
  `_save_profiles()`, пишет статус и системный бабл (железные n_gpu_layers/n_ctx
  применятся при следующей загрузке модели). Уважает `_busy()`.
- **Verification:** `py_compile app.py agent_ui.py` — OK; `import app` без
  `llama_cpp` (False); юнит-тест парсера (JSON/таблица/RU-строки/свободный
  текст/пусто/мусор/gpu=all/нет) — все прошли; GUI-смоук: окно 520x460
  resizable(0,0), применение настроек (слайдеры, disable_reasoning, max_revisions),
  busy-guard — OK (в тесте `_save_profiles` подменён, profiles.json не тронут).
- **Next:** живой прогон в GUI.

## 2026-12-03 — 7 улучшений (pipeline / инструменты / UI / скиллы)
- **1. Детерминированная сборка Phase 4 (`pipeline_orchestrator.py`):**
  `_reset_pipeline_dirs()` чистит `.pipeline/drafts` и `.pipeline/approved` в
  начале прогона; `_assemble_approved_into_root()` копирует `approved/step_*/*`
  в корень workspace через `shutil.copy2`, сохраняя подкаталоги, пропуская
  `__pycache__`/`.pyc`, логируя каждый файл. LLM больше не вызывает `write_file`
  в Phase 4 (промпт просит только резюме, без тулов).
- **2. Без мигания консолей (`agent_tools.py`):** `run_python` Popen и
  `kill_active` taskkill уже с `creationflags=CREATE_NO_WINDOW`; Auto-Lint —
  `py_compile` в процессе (без subprocess).
- **3. Скрытие `<tool>`-мусора в чате (`app.py`):** `_strip_agent_tool_markup()` +
  `_agent_tool_badge()` прячут сырые `<tool ...>`/`<write_file ...>` блоки,
  показывая бейдж `Running tool: write_file (file.py)... N chars / M lines`
  (live-счётчик при стриме). Применено в `_render_stream()` и `_finish_generation()`.
- **4. Инструмент `edit_file` (`agent_tools.py`, `safety_guard.py`):**
  `edit_file(path, old_text, new_text)` в YELLOW (авто-одобрение в пайплайне).
  Уникальность `old_text` проверяется (0 -> ошибка, >1 -> ошибка), бэкап в
  `.agent_tmp/backup/`, Auto-Lint `.py` после правки. Промпт агента и скиллы
  рекомендуют `edit_file` вместо перезаписи файла.
- **5. `run_python` защита (`agent_tools.py`):** `ast.parse()` перед запуском ->
  чёткий `SyntaxError` вместо зависания; новый аргумент `path=` для запуска
  готового `.py` из workspace без копирования исходника в JSON.
- **6. `disable_reasoning` + ETA (`agent_loop.py`, `app.py`):** флаг прокинут
  `_generate_worker -> _run_agent_generation -> AgentLoop`; в `_stream_once` при
  `disable_reasoning` добавляется prefill assistant с пустым think-блоком.
  ETA считается по среднему времени шага (`_agent_step_samples`,
  `_agent_recompute_eta()`) и показывается в OLED (`ETA: Ns`).
- **7. Скиллы (`workspace/skills/`):** созданы `file_analyst/SKILL.md` и
  `python_script/SKILL.md` со списком пакетов venv и строгими правилами Tkinter
  (`mainloop()` только под `if __name__`, не запускать блокирующий GUI через
  `run_python`; `root.resizable(False, False)`; фиксированный `width` у Label).
- **Пакеты venv:** `pypdf`, `python-docx`, `requests`, `Pillow`, `PyMuPDF`,
  `openpyxl`, `matplotlib`, `beautifulsoup4` — все стоят (три последних
  доустановлены 03.12.2026), скиллы обновлены.
- **Verification:** `py_compile` всех изменённых `.py` — OK; `import app` без
  `llama_cpp` (False); смоук: `edit_file` (unique/missing/ambiguous), `run_python`
  (ast-SyntaxError, `path=`, inline), бэкапы, reset+assemble пайплайна,
  prefill reasoning, стрип `<tool>` — всё прошло.
- **Next:** живой прогон пайплайна и агента с `edit_file`; решить по 3 пакетам.

## 2026-12-03 — Копирование в чате, меню, чистка панели
- **Done:** бабл сообщения теперь `SelectableMessage(tk.Text)` (не CTkLabel):
  `state="normal"`, но `<Key>` блокирует ввод/правки, разрешены `Ctrl+C`,
  `Ctrl+A`, стрелки/Home/End/PgUp/PgDn; `<<Paste>>`, `<<Cut>>`, `<Button-2>`
  заблокированы. ПКМ по баблу: «Копировать выделенное» (или весь текст),
  «Выделить всё», для ответов ассистента — «Повторить генерацию»/«Продолжить».
  ПКМ по полю ввода: Вырезать/Копировать/Вставить/Удалить/Выделить всё.
  Удалена панель `Копировать/Повторить/Продолжить/Сжать / Очистить`; кнопки
  файлов, СТОП ЧАТ и Отправить на месте.
- **Verification:** `py_compile app.py` — OK; `import app` без `llama_cpp`;
  GUI-смоук: создание баблов, копирование выделения и всего текста, блокировка
  клавиш — прошли.
- **Fixed:** «Сжать / Очистить» возвращена кнопкой в ряд файлов:
  `Файл…` → `Очистить файлы` → `Сжать / Очистить`; меню снова доступно из UI.
- **Backup:** `backups\chat-select-20261203\app.py`.

## 2026-12-03 — Pipeline: авто-одобрение YELLOW
- **Done:** `AgentLoop(auto_approve_yellow=True)` пропускает подтверждение для
  YELLOW-инструментов (`write_file`, `run_python`), RED по-прежнему блокируется
  в `safety_guard.permission_for` до одобрения. `_pipeline_run_agent_step`
  (app.py) включает флаг для всех шагов пайплайна (Maker/Checker/Orchestrator)
  и берёт `max_steps = max(self.agent_max_steps, PIPELINE_AGENT_MAX_STEPS=8)`
  из `pipeline_orchestrator.py`.
- **Verification:** `py_compile agent_loop.py app.py pipeline_orchestrator.py` — OK;
  ассерты: YELLOW выполняется без UI, RED блокируется, обычный режим всё ещё
  даёт `ABORTED: User denied permission`; `import app` без `llama_cpp`.
- **Backup:** `backups\pipeline-auto-approve-20261203\`.
- **Next:** живой прогон пайплайна с Maker → Checker.

## 2026-12-03 — XML-теги инструментов (`agent_loop.py`)
- **Done:** `parse_tool_call(text, tools=None)` понимает не только
  `<tool name="write_file">{json}</tool>`, но и `<write_file path="a.py">{json}</write_file>`,
  `<read_file path="x"/>`, текст без JSON (уходит в `content`, если параметр есть),
  и пустое тело при аргументах в атрибутах. Атрибуты сливаются с JSON (JSON важнее).
  Учитываются только включённые инструменты (`enabled_tools` / `self.tools`).
  `_consume` останавливает стрим на `</write_file>` вместо ожидания `</tool>`,
  чтобы не жечь `max_tokens`.
- **Verification:** `py_compile agent_loop.py` — OK; ассерты на 8 кейсов парсера,
  фильтр включённых инструментов, ошибку для `<run_python>text</run_python>` и
  ранний стоп стрима — все прошли.
- **Next:** живой прогон агентом с Qwen Coder (write_file через XML-тег);
  при желании — маппинг raw-тела в `code` для `run_python`.
- **Backup:** `backups\xml-tool-parser-20261203\agent_loop.py`.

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

## 2026-12-02 — Агент-таб: убран Canvas/Scrollbar (agent_ui.py)

- AgentTabBuilder._build_ui: canvas + scrollbar + inner_frame + canvas_window + wheel-binding удалены.
- Секции (mode/tools/skills/hooks/pipeline) pack'ятся прямо в parent_frame (self.parent_frame).
- Удалены методы: _on_inner_configure, _on_canvas_configure, _install_mousewheel_recursive, _iter_widgets, _bind_wheel, _on_mousewheel; мёртвый стиль Agent.Vertical.TScrollbar убран; INNER_WIDTH удалён.
- Padding секций ужат (padx 8→6, mode pady (8,4)→(6,4), hooks/pipeline pady (4,8)→(4,6)).
- Verified: py_compile agent_ui.py OK; headless check (нет Canvas/Scrollbar/inner_frame, pack в parent_frame, tabs row=1 < oled row=2) OK.
- Не проверял: живой GUI (высота таба vs «Модель» — нужен смоук на машине VANCAR).

## 2026-12-02 — Pipeline live test fixes

- Root cause: `_pipeline_switch_profile` no-op guard сравнивал имя профиля с `self.active` (UI-состояние) — а пайплайн грузит модель напрямую из профиля, состояние разошлось → ложный no-op при возврате к «Qwen Coder» (engine держал Qwen3-30B-A3B).
- Fix: no-op теперь срабатывает только если `engine.llm is not None` и `engine.model_filename == target profile model`.
- Fix: Maker prompt (pipeline_orchestrator) — добавлен DELIVERABLE RULE: write_file обязателен, plain text не есть deliverable.
- Fix: `max_tokens` pipeline-шагам в `_pipeline_run_agent_step` поднят до минимума 2048.
- Verified: `py_compile app.py pipeline_orchestrator.py` OK; headless check OK.
- Fix (this session): tools/tool_choice теперь передаются в `create_chat_completion`
  (`engine.generate_stream_events(..., tools=..., tool_choice=...)` + `AgentLoop` -> `_stream_once`).
- Fix (this session): `AgentLoop` эмитит `agent_llm_stats` (tokens, elapsed, ctx) после каждого LLM-вызова;
  app обновляет OLED (SPEED/CTX) и статус стадий (`MAKER: WRITING`, `CHECKER: CHECKING`, `CHECKER: REJECTED`).
- Fix (this session): при 0 файлов в work_dir — `pipeline_log` с raw reply preview (решение «(empty)»).
- Verified: `py_compile app.py agent_loop.py pipeline_orchestrator.py engine.py` OK; headless check OK.

## 2026-12-02 — `_pipeline_switch_profile` safety guards (app.py:3034)

- Guard A: если модели нет (`engine.llm is None`) — выгрузка пропускается, загрузка целевого
  профиля идёт сразу (чистый старт).
- Guard B: если целевой профиль уже активен (`profile["name"] == self.active`) и модель
  загружена — `return True` без unload/reload (no-op success).
- `unload_model()` теперь только при `model_loaded`.
- Verified: `py_compile app.py` OK; `import app` без `llama_cpp` OK.
- Backup: не требовался (текстовые правки, компиляция OK).

## 2026-12-03 Agent workspaces + chat cleanup buttons (agent-workspaces plan)
- SafetyGuard: instance-level workspace (resolve/relative use self.workspace); ToolExecutor.set_workspace(path) (missing -> FileNotFoundError); executor no longer touches global WORKSPACE_DIR; backup_on_write/run_python use executor root.
- Pipeline: set_base_dir(path) recalculates .pipeline; _rel() returns workspace-relative POSIX (step drafts, final base). Maker/Checker prompts use rel step folder.
- app: _load_profiles normalizes per-profile workspaces/active_workspace; _apply_active_workspace applies to ToolExecutor + pipeline; _on_workspace_change persists + applies; new profile inherits workspaces.
- agent_ui: workspace section (listbox + add/remove/activate buttons), load/save from profile, controls enable/disable.
- app: _build_agent_system_prompt appends 'Workspace root: <path>...' plus outside-rejection rule; _start_generation blocks agent start when agent_mode and active_workspace missing; controls disable during agent run (gen_done/gen_error via _finish_generation).
- app: _smart_cleanup_payload(rows) -> compacted rows or None; on_smart_cleanup keeps last summary + last exchange, trims to 2 when no summary; old menu methods removed; two buttons now: Kompatiatsiya / Umnyaya ochistka in new history row (grid row 3; input moved to row 4, stats stays row 5).
- Backup: backups\agent-workspaces-20261203\
- Verified: check_sandbox/pipeline_paths/agent_ui/agent_prompt/gui_smoke all PASS; py_compile all modules OK; lazy llama_cpp False.
- Next: manual UI run (real folder add/activate, agent run confinement, smart cleanup on real chat).
- Build & run: START_AI_MODEL.bat, .venv\Scripts\python.exe app.py.
- Known pitfalls: summary stored as tool but loaded as assistant; pipeline paths must be recalculated; run_python cwd is workspace root, step folder is relative.
