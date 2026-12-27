# LOCAL AI — Offline Local LLM Desktop Studio

**English** · [Русский](#русский)

A Windows desktop app for running **local GGUF models offline** with llama.cpp/CUDA: chat, ChromaDB RAG, a ReAct agent with workspace tools, a three-stage multi-agent pipeline, LoRA adapters, hardware telemetry and a one-click diagnostic snapshot.

> **No artificial limits.** LOCAL AI does not ship a VRAM cap, a model allow-list or forced weak defaults. Drop any `.gguf` into `Models AI/` and choose the context size and GPU layers your hardware supports (8 GB, 16 GB, 24 GB — or CPU-only). The shipped `profiles.json` is a clean universal template that works out of the box with the first `.gguf` it finds.

---

## English

### Features

- **Unrestricted local inference** — `AIEngine` wraps `llama-cpp-python` with CUDA offload, streaming output, context clamping and lazy loading. Tested live on an 8 GB RTX 2080 SUPER with 7B, 9B and 30B MoE (Qwen3-Coder-30B-A3B) models; larger GPUs can offload more layers or full models.
- **LoRA adapters** — pick `.gguf`/`.bin` adapters from `LoRA/` per profile and adjust scale.
- **Bilingual-friendly chat** — streaming answers, reasoning output toggle, context meter and code-block detection with a confirmation prompt to run Python snippets.
- **ChromaDB RAG** — persistent vector base with multilingual `intfloat/multilingual-e5-small` embeddings. Recursively indexes `.txt`, `.md` and `.pdf` files from `Docs/` (subfolders included) and rebuilds collections atomically. Includes a `RAG` tab to rebuild and inspect the base.
- **7-tool ReAct Agent** — built-in tools: `list_dir`, `read_file`, `search_text` (green/read-only) and `write_file`, `edit_file`, `delete_file`, `run_python` (yellow/state-changing). Yellow calls ask for approval in Agent Mode, run inside a workspace sandbox (`safety_guard.py`), and every tool can be toggled visually in the `Агент` tab. Supports workspace skills (`workspace/skills/*/SKILL.md`) and hooks (`py_syntax_check`, `backup_on_write`).
- **3-stage Pipeline (Orchestrator → Maker → Checker)** — the Orchestrator produces a JSON plan, the Maker writes deliverables step by step, the Checker reviews (`APPROVED` / `REVISE`, up to `max_revisions`) and only approved drafts are assembled into the final workspace. Roles can use different profiles (live-tested: 30B Orchestrator → 7B Maker → 30B Checker). A dedicated VRAM lock serializes model unloading/loading across roles. Artifacts live in `.pipeline/` (`plan.json`, `drafts/`, `approved/`, `pipeline.log`).
- **Real-time hardware telemetry** — OLED-style status panel with generation speed (t/s), context usage, VRAM and RAM; VRAM is sampled via `nvidia-smi`.
- **CpsAI diagnostic exporter** — the red **CpsAI** button in the top bar writes `Current program settings for AI.md`: loaded model/LoRA/context/threads, Flash Attention and KV-cache mode, VRAM/RAM, active profile settings, RAG/agent/pipeline configuration, tools, profile list and active workspace files.
- **Visual profile control** — everything (Agent Mode, Pipeline Mode, tools, hooks, skills, workspaces, role profiles, max revisions) can be edited in the `Агент` tab, plus the usual model, LoRA, context, GPU layers and sampling controls on the main screen. Profiles are saved to `profiles.json`.
- **Clean universal `profiles.json` template** — ships with three generic profiles:
  - `Чат` — normal chat + RAG, `model` left empty (auto-picks the first `.gguf` found in `Models AI/`).
  - `Агент` — Agent Mode with all 7 tools enabled.
  - `Пайплайн` — Pipeline Mode; Orchestrator `Чат`, Maker `Агент`, Checker `Чат`; works even with a single model and can point each role at a different profile.
  - Workspaces are stored relative (`workspace`) in the template; at runtime the GUI resolves and normalizes them to absolute paths when saving.
- **Reliability fixes** — SQLite WAL mode + message index for `chat_history.db`, token-count LRU cache and background context counting (keeps the Tkinter UI thread responsive), atomic file/profile writes, frozen-EXE-aware base directory and portable `.bat` scripts.

### Architecture

| File | Responsibility |
|---|---|
| `app.py` | CustomTkinter GUI, profiles, chat/RAG/agent/pipeline orchestration, OLED telemetry, CpsAI export, SQLite `ChatDB` |
| `engine.py` | `AIEngine` llama.cpp wrapper: lazy import, model loading/unloading, streaming events, LoRA, context clamp, token cache, Flash Attention/KV telemetry |
| `agent_loop.py` | ReAct loop with tool-call parsing, stop/approval events and streaming callbacks |
| `agent_tools.py` | `ToolExecutor` with the 7 tools, workspace sandbox and prompt blocks |
| `agent_ui.py` | `Агент` tab builder: mode, workspaces, tools, skills, hooks, pipeline controls and save state |
| `pipeline_orchestrator.py` | Three-stage pipeline state machine with role switching and VRAM lock |
| `rag.py` | `RAGSystem`: persistent ChromaDB collections, recursive `Docs/` indexing, atomic rebuild, search |
| `safety_guard.py` | Workspace path validation, tool permission levels (green/yellow/red) and output limits |
| `profiles.json` / `config.json` | Universal profile template and base configuration |
| `START_AI_MODEL.bat` | Portable launcher (checks venv, UTF-8, starts `app.py`) |
| `BUILD_EXE.bat` | PyInstaller onedir build script (copies runtime folders + config/profile template) |
| `build_llama.bat` | Portable CUDA/AVX2 source build script for `llama-cpp-python` |

### Requirements

- Windows 10/11 x64, Python 3.11
- NVIDIA GPU with CUDA recommended (CPU inference is possible with `n_gpu_layers = 0`; the prebuilt environment uses a CUDA-enabled `llama-cpp-python`)
- Tested hardware: RTX 2080 SUPER 8 GB + Ryzen 7 5700X (AVX2)
- Tested Python packages (venv): `customtkinter 6.0.0`, `chromadb 1.5.9`, `sentence-transformers 6.3.0`, `llama-cpp-python 0.3.35` (CUDA build), `pymupdf 2.2`, `pillow 13.0.0`, `numpy 2.4.6`, `scikit-learn 1.9.1`, `onnxruntime 1.32.0`, `torch 2.15.0`, `transformers 5.24.1`

### Setup

1. Clone/copy the project folder.
2. Create the virtual environment and install the dependencies above (or use an existing working environment):
   ```bat
   python -m venv venv
   venv\Scripts\python.exe -m pip install --upgrade pip
   ```
   Install `llama-cpp-python` with CUDA support. On Windows this is usually a prebuilt CUDA wheel or a local build; `build_llama.bat` is included for rebuilding from source (it auto-detects Visual Studio Build Tools via `vswhere`, uses the project-local venv and accepts `CUDA_ARCH`, default `75`). Do not rebuild a working wheel unless you need to — it needs Visual Studio C++ Build Tools, CUDA Toolkit and Ninja.
3. Put any GGUF model into `Models AI/` (for example `Models AI\my-model-Q4_K_M.gguf`). Optional: put LoRA adapters into `LoRA/`.
4. Put your documents (`.txt`, `.md`, `.pdf`) into `Docs/` and rebuild the RAG base from the `RAG` tab (collection `knowledge_base` by default). First RAG initialization loads the multilingual embedding model and may take a few seconds; its Hugging Face cache must be available for offline use.
5. Start the app:
   ```bat
   START_AI_MODEL.bat
   ```
   The script checks for `venv\Scripts\python.exe`, activates it, sets UTF-8 and runs `app.py`.

### Using LOCAL AI

- **Chat** — choose a profile (default `Чат`), load a model, type a message. The context meter shows used/total tokens; `CpsAI` exports the current state.
- **RAG** — add files to `Docs/`, open the `RAG` tab and update/rebuild the base for the desired collection, then ask questions in chat. Retrieved passages and sources are attached to the prompt.
- **Agent** — select `Агент` (or enable Agent Mode in the `Агент` tab). Choose tools, hooks, skills and workspace. Read-only (green) tools run automatically; state-changing (yellow) tools show an approval bar in Agent Mode. Agent file paths are restricted to the active workspace.
- **Pipeline** — select `Пайплайн` and send a task description. The Orchestrator creates `.pipeline/plan.json`, the Maker writes each step in its own working folder, the Checker approves with `APPROVED` or requests revisions up to `max_revisions`, and the final files are assembled into the workspace. Monitor progress in the log/status area and `.pipeline/pipeline.log`. For multi-model setups, set different profiles as Orchestrator/Maker/Checker in the `Агент` tab.
- **CpsAI** — click the red `CpsAI` button in the top bar to write `Current program settings for AI.md` with all active settings, hardware/flash-attention data and workspace snapshot.

### Verification status

Verified on 2026-12-26–27 on Windows, RTX 2080 SUPER 8 GB:

- All modules pass `python -m py_compile`.
- 7B Qwen2.5-Coder live chat: model load 2.6–8 s, short answer ~0.1–10 s depending on first RAG initialization.
- 30B Qwen3-Coder-30B-A3B live chat (profile with `n_ctx=6144`, `n_gpu_layers=20`): cold load ~19 s (warm ~4.4 s), answer ~1.3 s, VRAM peak ~7.9/8 GB — works but tight on 8 GB.
- 7B pipeline passed (~13 s); real-profile combo 30B Orchestrator → 7B Maker → 30B Checker passed (~44 s) ending with an approved `hello.txt`.
- `Docs/` indexed into production `chroma_db` (`knowledge_base`): 100 chunks from 7 files; RAG retrieval verified in a temporary and in the real GUI.
- Full GUI end-to-end run in real Tk mainloop: **17/17 checks passed** — template profile/workspace/model resolution, 7B load, standard chat, RAG query with retrieved sources, Agent `read_file` tool call, Pipeline creating/checking `hello.txt`, background context counter, CpsAI snapshot (including workspace file list) and clean shutdown. No token counting/tokenizing on the Tk main thread during the CpsAI snapshot.
- **Standalone EXE (2026-12-27):** `BUILD_EXE.bat` (PyInstaller 6.22.3) built `dist\LocalAI\LocalAI.exe` (onedir, ~1.71 GB with CUDA llama.cpp and ML dependencies). The frozen EXE was smoke-tested: it found and loaded Qwen2.5-Coder-7B (all GPU layers, ~5.4 GB VRAM), answered `2+2` → `4`, exported the CpsAI snapshot with `dist\LocalAI\workspace`, stored chat history in WAL mode and closed cleanly. `dist/` and `build/` are git-ignored; no prebuilt EXE is published, and test artifacts/model were removed from `dist`.
- No automated test runner is committed yet; verification was performed with temporary scripts outside the repository.

### Screenshots (placeholders)

Ready-to-fill screenshot slots are listed in [`Docs/screenshots/README.md`](Docs/screenshots/README.md):

| Planned file | Scene |
|---|---|
| `Docs/screenshots/main-chat.png` | Main chat window with model loaded and OLED telemetry |
| `Docs/screenshots/rag.png` | RAG tab and answer with sources |
| `Docs/screenshots/agent.png` | Agent tab with the 7 tools, workspace and pipeline toggles |
| `Docs/screenshots/pipeline.png` | Pipeline run: statuses, plan, approved step and final file |
| `Docs/screenshots/cpsai.png` | CpsAI diagnostic snapshot |

### Known limitations

- Windows-only GUI (no Linux/macOS packaging yet).
- `BUILD_EXE.bat` builds a local standalone onedir EXE (`dist\LocalAI\LocalAI.exe`, ~1.7 GB); build output is git-ignored and no prebuilt EXE is published. Run from Python via `START_AI_MODEL.bat`, or build with `BUILD_EXE.bat` (installs PyInstaller automatically if missing). Models are not bundled — copy `.gguf` files into `dist\LocalAI\Models AI\`.
- RAG indexing is manual (add files to `Docs/` and rebuild from the `RAG` tab); there is no background filesystem watcher.
- On 8 GB VRAM, 30B models need reduced `n_gpu_layers` and `n_ctx` (e.g. `20` / `6144`); on 16–24 GB cards you can offload more layers or set `n_gpu_layers = -1`.
- Models, LoRA adapters, ChromaDB, backups, workspace data and chat history are local/ignored by git — bring your own GGUF files.
- The app makes no network calls at runtime; RAG embeddings require the local Hugging Face cache for `intfloat/multilingual-e5-small` to work offline.
- The GUI saves normalized absolute workspace/model paths into `profiles.json` on save/close; the repository copy is the clean relative template.

---

## Русский

Офлайн-приложение для Windows, чтобы запускать **локальные GGUF-модели через llama.cpp/CUDA**: чат, RAG на ChromaDB, ReAct-агент с инструментами для работы с файлами, трёхэтапный мультиагентный конвейер, LoRA-адаптеры, телеметрия железа и диагностический снимок в один клик.

> **Без искусственных ограничений.** В LOCAL AI нет жёсткого лимита VRAM, белого списка моделей или навязанных слабых настроек. Положите любой `.gguf` в `Models AI/` и выберите контекст и число слоёв на GPU под своё железо (8, 16, 24 ГБ — или только CPU). `profiles.json` поставляется как чистая универсальная заготовка и работает «из коробки» с первой найденной `.gguf`-моделью.

### Возможности

- **Неограниченный локальный инференс** — `AIEngine` оборачивает `llama-cpp-python` с CUDA-выгрузкой, потоковым выводом, ограничением контекста и ленивой загрузкой. Вживую проверено на 8 ГБ RTX 2080 SUPER с моделями 7B, 9B и 30B MoE (Qwen3-Coder-30B-A3B); на картах побольше можно выгружать больше слоёв или модель целиком.
- **LoRA-адаптеры** — выбор `.gguf`/`.bin` из `LoRA/` для профиля и регулировка масштаба.
- **Чат** — потоковые ответы, переключатель рассуждений, счётчик контекста, распознавание блоков кода с предложением выполнить Python-код.
- **ChromaDB RAG** — постоянная векторная база с мультиязычными эмбеддингами `intfloat/multilingual-e5-small`. Рекурсивно индексирует `.txt`, `.md` и `.pdf` из `Docs/` (включая подпапки) и атомарно пересобирает коллекции. Есть вкладка `RAG` для пересборки и проверки базы.
- **ReAct-агент с 7 инструментами** — `list_dir`, `read_file`, `search_text` (зелёные, только чтение) и `write_file`, `edit_file`, `delete_file`, `run_python` (жёлтые, изменяют данные). Жёлтые вызовы в режиме агента требуют подтверждения, работают в песочнице рабочей папки (`safety_guard.py`), а каждый инструмент включается галочкой во вкладке `Агент`. Поддерживаются скиллы (`workspace/skills/*/SKILL.md`) и хуки (`py_syntax_check`, `backup_on_write`).
- **Конвейер из 3 этапов (Дирижёр → Исполнитель → ОТК)** — Дирижёр строит JSON-план, Исполнитель пишет результат по шагам, ОТК проверяет (`APPROVED` / `REVISE`, до `max_revisions`), и в рабочую папку собираются только одобренные файлы. Ролям можно назначить разные профили (проверено: 30B Дирижёр → 7B Исполнитель → 30B ОТК). Отдельная VRAM-блокировка сериализует выгрузку/загрузку моделей между ролями. Артефакты лежат в `.pipeline/` (`plan.json`, `drafts/`, `approved/`, `pipeline.log`).
- **Телеметрия в реальном времени** — OLED-панель со скоростью генерации (t/s), заполнением контекста, VRAM и RAM; VRAM читается через `nvidia-smi`.
- **Диагностика CpsAI** — красная кнопка **CpsAI** в верхней панели создаёт `Current program settings for AI.md`: загруженная модель/LoRA/контекст/потоки, Flash Attention и режим KV-кэша, VRAM/RAM, настройки активного профиля, RAG/агент/конвейер, инструменты, список профилей и файлы активной рабочей папки.
- **Полное визуальное управление профилями** — режим агента, режим конвейера, инструменты, хуки, скиллы, рабочие папки, профили ролей и число ревизий настраиваются во вкладке `Агент`; модель, LoRA, контекст, слои GPU и сэмплирование — на главном экране. Сохраняется в `profiles.json`.
- **Чистая универсальная заготовка `profiles.json`** — три общих профиля:
  - `Чат` — обычный чат + RAG, поле `model` пустое (автоматически берётся первая `.gguf` из `Models AI/`).
  - `Агент` — режим агента со всеми 7 инструментами.
  - `Пайплайн` — режим конвейера: Дирижёр `Чат`, Исполнитель `Агент`, ОТК `Чат`; работает даже с одной моделью, а роли можно переназначить на разные профили.
  - В заготовке рабочие папки относительные (`workspace`); при сохранении GUI нормализует их в абсолютные пути.
- **Надёжность** — SQLite WAL + индекс сообщений для `chat_history.db`, LRU-кэш подсчёта токенов и фоновый пересчёт контекста (UI-поток Tkinter не занят), атомарная запись файлов и профилей, корректная база пути для frozen-EXE и переносимые `.bat`-скрипты.

### Архитектура

| Файл | Назначение |
|---|---|
| `app.py` | GUI на CustomTkinter, профили, связка чат/RAG/агент/конвейер, OLED-телеметрия, CpsAI, SQLite `ChatDB` |
| `engine.py` | Обёртка `AIEngine` над llama.cpp: ленивый импорт, загрузка/выгрузка, потоковые события, LoRA, лимит контекста, кэш токенов, телеметрия Flash Attention/KV |
| `agent_loop.py` | ReAct-цикл с разбором вызовов инструментов, событиями остановки/подтверждения и стримингом |
| `agent_tools.py` | `ToolExecutor` с 7 инструментами, песочницей рабочей папки и текстовыми блоками для промпта |
| `agent_ui.py` | Построитель вкладки `Агент`: режим, рабочие папки, инструменты, скиллы, хуки, настройки конвейера, сохранение |
| `pipeline_orchestrator.py` | Автомат трёхэтапного конвейера со сменой ролей и VRAM-блокировкой |
| `rag.py` | `RAGSystem`: постоянные коллекции ChromaDB, рекурсивная индексация `Docs/`, атомарная пересборка, поиск |
| `safety_guard.py` | Проверка путей рабочей папки, уровни доступа инструментов (зелёный/жёлтый/красный), лимиты вывода |
| `profiles.json` / `config.json` | Универсальная заготовка профилей и базовый конфиг |
| `START_AI_MODEL.bat` | Переносимый запуск (проверка venv, UTF-8, старт `app.py`) |
| `BUILD_EXE.bat` | Сборка PyInstaller onedir (копирует рабочие папки и заготовки конфига/профилей) |
| `build_llama.bat` | Переносимая сборка `llama-cpp-python` из исходников с CUDA/AVX2 |

### Требования

- Windows 10/11 x64, Python 3.11
- Желательна NVIDIA GPU с CUDA (на CPU можно через `n_gpu_layers = 0`; в окружении используется CUDA-сборка `llama-cpp-python`)
- Проверенное железо: RTX 2080 SUPER 8 ГБ + Ryzen 7 5700X (AVX2)
- Проверенные версии пакетов (venv): `customtkinter 6.0.0`, `chromadb 1.5.9`, `sentence-transformers 6.3.0`, `llama-cpp-python 0.3.35` (сборка с CUDA), `pymupdf 2.2`, `pillow 13.0.0`, `numpy 2.4.6`, `scikit-learn 1.9.1`, `onnxruntime 1.32.0`, `torch 2.15.0`, `transformers 5.24.1`

### Установка и запуск

1. Склонируйте/скопируйте папку проекта.
2. Создайте виртуальное окружение и установите зависимости выше (или используйте уже рабочее окружение):
   ```bat
   python -m venv venv
   venv\Scripts\python.exe -m pip install --upgrade pip
   ```
   Установите `llama-cpp-python` с поддержкой CUDA (готовое CUDA-колесо или локальная сборка). Для сборки из исходников есть `build_llama.bat`: он сам находит Visual Studio Build Tools через `vswhere`, использует локальный `venv` и понимает переменную `CUDA_ARCH` (по умолчанию `75`). Не пересобирайте рабочее колесо без необходимости — нужны Visual Studio C++ Build Tools, CUDA Toolkit и Ninja.
3. Положите любую GGUF-модель в `Models AI/` (например, `Models AI\my-model-Q4_K_M.gguf`). При желании — LoRA-адаптеры в `LoRA/`.
4. Положите документы (`.txt`, `.md`, `.pdf`) в `Docs/` и пересоберите базу на вкладке `RAG` (коллекция по умолчанию `knowledge_base`). Первая инициализация RAG загружает мультиязычную модель эмбеддингов и может занять несколько секунд; для офлайна её кэш Hugging Face должен быть локально доступен.
5. Запустите:
   ```bat
   START_AI_MODEL.bat
   ```
   Скрипт проверит `venv\Scripts\python.exe`, активирует окружение, включит UTF-8 и запустит `app.py`.

### Как пользоваться

- **Чат** — выберите профиль (по умолчанию `Чат`), загрузите модель и пишите сообщения. Счётчик показывает занятые/доступные токены контекста; `CpsAI` сохраняет текущее состояние.
- **RAG** — добавьте файлы в `Docs/`, откройте вкладку `RAG`, обновите/пересоберите базу для нужной коллекции и задавайте вопросы в чате. Найденные фрагменты и источники подмешиваются в промпт.
- **Агент** — выберите профиль `Агент` (или включите режим агента во вкладке `Агент`). Настройте инструменты, хуки, скиллы и рабочую папку. Зелёные инструменты чтения работают сразу, жёлтые изменяющие показывают панель подтверждения. Пути агента ограничены активной рабочей папкой.
- **Конвейер** — выберите профиль `Пайплайн` и отправьте задачу. Дирижёр создаст `.pipeline/plan.json`, Исполнитель напишет файлы шагов в отдельных папках, ОТК выдаст `APPROVED` или отправит на доработку (до `max_revisions`), после чего одобренные файлы будут собраны в рабочей папке. Следите за статусами и `.pipeline/pipeline.log`. Для мультимодельной схемы назначьте разные профили Дирижёра/Исполнителя/ОТК во вкладке `Агент`.
- **CpsAI** — нажмите красную кнопку `CpsAI` в верхней панели, чтобы записать `Current program settings for AI.md` со всеми настройками, данными по Flash Attention/железу и списком файлов рабочей папки.

### Что проверено

Проверено 26–27.12.2026 на Windows, RTX 2080 SUPER 8 ГБ:

- Все модули проходят `python -m py_compile`.
- Живой чат 7B Qwen2.5-Coder: загрузка 2.6–8 с, короткий ответ ~0.1–10 с (первый запуск включает инициализацию RAG).
- Живой чат 30B Qwen3-Coder-30B-A3B (профиль `n_ctx=6144`, `n_gpu_layers=20`): холодная загрузка ~19 с (тёплая ~4.4 с), ответ ~1.3 с, пик VRAM ~7.9/8 ГБ — работает, но впритык для 8 ГБ.
- Конвейер на 7B прошёл (~13 с); реальная комбинация 30B Дирижёр → 7B Исполнитель → 30B ОТК прошла (~44 с) с одобренным `hello.txt`.
- `Docs/` проиндексированы в рабочую `chroma_db` (`knowledge_base`): 100 фрагментов из 7 файлов; поиск RAG проверен на временной базе и в реальном GUI.
- Полный GUI end-to-end в настоящем главном цикле Tk: **17/17 проверок пройдено** — выбор профиля/рабочей папки/модели из заготовки, загрузка 7B, обычный чат, RAG-запрос с найденными источниками, вызов `read_file` агентом, конвейер с созданием и проверкой `hello.txt`, фоновый счётчик контекста, снимок CpsAI (со списком файлов рабочей папки) и корректное закрытие. Во время снимка CpsAI не было подсчёта/токенизации на главном потоке Tk.
- **Готовый EXE (27.12.2026):** `BUILD_EXE.bat` (PyInstaller 6.22.3) собрал `dist\LocalAI\LocalAI.exe` (onedir, ~1.71 ГБ с CUDA-llama.cpp и ML-зависимостями). Реальный EXE проверен: нашёл и загрузил Qwen2.5-Coder-7B (все слои на GPU, ~5.4 ГБ VRAM), ответил `4` на `2+2`, сохранил CpsAI-снимок с `dist\LocalAI\workspace`, писал историю в WAL и чисто закрылся. `dist/` и `build/` игнорируются git; готовый EXE не публикуется, тестовые артефакты и модель из `dist` удалены.
- Автотесты в репозиторий пока не добавлены; проверка выполнялась временными скриптами вне репозитория.

### Скриншоты (заготовки)

Список мест под скриншоты — в [`Docs/screenshots/README.md`](Docs/screenshots/README.md):

| Планируемый файл | Что показать |
|---|---|
| `Docs/screenshots/main-chat.png` | Главное окно чата с загруженной моделью и OLED-телеметрией |
| `Docs/screenshots/rag.png` | Вкладка RAG и ответ с источниками |
| `Docs/screenshots/agent.png` | Вкладка «Агент» с 7 инструментами, рабочей папкой и настройками конвейера |
| `Docs/screenshots/pipeline.png` | Прогон конвейера: статусы, план, одобренный шаг и итоговый файл |
| `Docs/screenshots/cpsai.png` | Диагностический снимок CpsAI |

### Известные ограничения

- GUI только для Windows (упаковки под Linux/macOS пока нет).
- `BUILD_EXE.bat` собирает локальный onedir EXE (`dist\LocalAI\LocalAI.exe`, ~1.7 ГБ); результат сборки игнорируется git, готовый EXE не публикуется. Запуск из Python — через `START_AI_MODEL.bat`, либо собрать `BUILD_EXE.bat` (PyInstaller ставится автоматически, если его нет). Модели в сборку не входят — положите `.gguf` в `dist\LocalAI\Models AI\`.
- Индексация RAG ручная (добавить файлы в `Docs/` и пересобрать на вкладке `RAG`), фонового наблюдателя за файлами нет.
- На 8 ГБ VRAM моделям 30B нужны уменьшенные `n_gpu_layers` и `n_ctx` (например, `20` / `6144`); на 16–24 ГБ можно выгружать больше слоёв или поставить `n_gpu_layers = -1`.
- Модели, LoRA-адаптеры, ChromaDB, бэкапы, рабочая папка и история чата локальные и игнорируются git — свои GGUF-файлы нужно положить самому.
- Во время работы приложение не делает сетевых запросов; для офлайн-RAG нужен локальный кэш Hugging Face для `intfloat/multilingual-e5-small`.
- GUI при сохранении/закрытии записывает в `profiles.json` нормализованные абсолютные пути к рабочей папке и модели; в репозитории лежит чистая относительная заготовка.

---

## License / Лицензия

MIT License — see [`LICENSE`](LICENSE). Copyright (c) 2026 VANCARIO.

Лицензия MIT — см. [`LICENSE`](LICENSE). Copyright (c) 2026 VANCARIO.
