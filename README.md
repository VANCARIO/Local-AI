# LOCAL AI — Offline Local LLM Desktop Studio

**English** | [Русский](README_RU.md)

A Windows desktop app for running **local GGUF language models offline** on `llama.cpp`/CUDA: chat, profiles, LoRA adapters, ChromaDB RAG, a 7-tool ReAct agent, a three-stage Orchestrator → Maker → Checker pipeline, real-time hardware telemetry, and a one-click diagnostic snapshot for other AI assistants.

> **No artificial limits.** LOCAL AI ships with no hardcoded VRAM cap, model allow-list, or forced weak profiles. Drop any `.gguf` into `Models AI/` and choose the context size and GPU layers your hardware can handle — 8 GB, 16 GB, 24 GB, or CPU-only. The bundled `profiles.json` is a clean universal template that works out of the box with the first `.gguf` it finds.

---

## Overview & Key Features

- **Local GGUF inference** — `AIEngine` wraps `llama-cpp-python` with CUDA offload, streaming responses, lazy loading, context-size control, and full GPU-layer control (`-1` / `100` = all layers). The app makes no network requests at runtime.
- **Profiles system** — every profile bundles model, LoRA adapter, context/GPU/thread settings, sampling parameters, system prompt, RAG collection, and Agent/Pipeline configuration. The template contains three ready profiles: `Чат` (chat + RAG; empty `model` auto-selects the first `.gguf`), `Агент` (Agent Mode with all 7 tools), and `Пайплайн` (Orchestrator `Чат` → Maker `Агент` → Checker `Чат`). Save/New/Delete and Smart Import are in the `Модель` tab.
- **LoRA adapters with strength control** — attach `.gguf`/`.bin` adapters from `LoRA/` per profile and tune scale (`0.0`–`1.5`) right from the `Модель` tab.
- **RAG over your documents** — `RAGSystem` uses persistent ChromaDB collections with multilingual `intfloat/multilingual-e5-small` embeddings. It recursively indexes `.txt`, `.md`, and `.pdf` files from `Docs/` (subfolders included), rebuilds collections atomically, and shows retrieved sources in chat.
- **7-tool ReAct Agent** — read-only tools `list_dir`, `read_file`, `search_text` run directly; state-changing tools `write_file`, `edit_file`, `delete_file`, `run_python` ask for approval in Agent Mode and run inside a workspace sandbox (`safety_guard.py`). Tools can be toggled in the `Агент` tab. Supports workspace skills (`workspace/skills/*/SKILL.md`) and hooks (`py_syntax_check`, `backup_on_write`).
- **Three-stage Pipeline** — Orchestrator writes `.pipeline/plan.json`, Maker executes steps in isolated working folders, Checker answers `APPROVED` / `REVISE` (up to `max_revisions`), and only approved drafts are assembled into the workspace. Roles may use different profiles/models; a dedicated VRAM lock serializes unloading/loading between roles.
- **Hardware scalability** — tested on 8 GB VRAM, where large models are handled via dynamic model swapping between roles, the engine scales seamlessly to high-VRAM GPUs (16 GB, 24 GB, 48+ GB): users can assign large models (30B–70B+) to every pipeline role simultaneously without swapping.
- **Flash Attention & Thinking mode** — accelerator telemetry shows `FLASH:ON` and KV-cache type; `Thinking` mode reveals model reasoning, with an option to disable it in `Генерация`.
- **Real-time hardware & VRAM telemetry** — the OLED-style sidebar panel shows engine state, I/O, GPU VRAM (via `nvidia-smi`), RAM, neural/generation pulse, active modules (`FLASH`, `RAG`, `THINK`, `LoRA`), speed (t/s), context usage, elapsed time/ETA, and terminal status.
- **CpsAI diagnostics** — the yellow-glowing **CpsAI** button writes `Current program settings for AI.md` with the active model/LoRA/context/GPU layers/threads, Flash Attention and KV-cache mode, VRAM/RAM, speed, profile settings, RAG/Agent/Pipeline configuration, tools, workspaces, and workspace file list — everything another AI needs to understand the current state.
- **Dark corporate UI with an "About" window** — matte charcoal surfaces, subtle crimson corner glows, red gradient primary buttons, dark outlined secondary buttons, a yellow-glowing CpsAI accent, and an **О программе** (About) button in the top navigation bar that opens a clean `О программе` modal with version, stack, capabilities, author, repository, and license.
- **Reliability** — SQLite WAL mode + message index, background context/token counting with an LRU token cache (no tokenization on the Tk main thread), atomic profile/file writes, frozen-EXE-aware base paths, and portable `.bat` scripts.

---

## Quick Start

> **Prebuilt Windows x64 package:** download [`LOCAL-AI-v1.0.0-win64.zip`](https://github.com/VANCARIO/Local-AI/releases/download/v1.0.0/LOCAL-AI-v1.0.0-win64.zip) from [GitHub Releases v1.0.0](https://github.com/VANCARIO/Local-AI/releases/tag/v1.0.0), extract it, put your `.gguf` files into `LocalAI\Models AI\`, and run `LocalAI\LocalAI.exe` (no Python install needed). Models are not bundled.

### Requirements

- Windows 10/11 x64, Python 3.11
- NVIDIA GPU with CUDA recommended (CPU-only works with `n_gpu_layers = 0`); tested on RTX 2080 SUPER 8 GB + Ryzen 7 5700X
- Working Python environment with `llama-cpp-python` (CUDA wheel), `customtkinter`, `pillow`, `chromadb`, `sentence-transformers`, `pymupdf`, and their dependencies. Tested set: `customtkinter 6.0.0`, `llama-cpp-python 0.3.35`, `chromadb 1.5.9`, `sentence-transformers 6.3.0`, `pymupdf 2.2`, `pillow 13.0.0`.

### Step-by-step

1. **Get the project and dependencies.**
   ```bat
   python -m venv venv
   venv\Scripts\python.exe -m pip install --upgrade pip
   ```
   Install `llama-cpp-python` with CUDA support (prebuilt CUDA wheel or local build). `build_llama.bat` is included for building from source with Visual Studio Build Tools, CUDA Toolkit, and Ninja; do not rebuild an already working wheel unless needed.
2. **Add a model.** Copy any `.gguf` file into `Models AI/` (for example `Models AI\my-model-Q4_K_M.gguf`). Optional: copy LoRA adapters into `LoRA/`.
3. **Start the app.** Run `START_AI_MODEL.bat` — it checks `venv\Scripts\python.exe`, sets UTF-8, and starts `app.py`.
4. **Select a profile.** In the `Модель` tab choose `Чат`, `Агент`, or `Пайплайн` (the clean template defaults to `Чат`). A profile stores the whole configuration.
5. **Pick the model and parameters.** Choose your `.gguf` from the model dropdown (or press 🔄 to rescan `Models AI/`). Set **Контекст, токенов** and **Слоёв на GPU (100 = все)**; optionally add a LoRA adapter and adjust **Сила LoRA** or **Потоков CPU**. These settings apply on load.
6. **Load the model.** Press the red **Загрузить модель** button. The OLED header switches to `● ONLINE` with GPU layers, threads, Flash Attention, KV-cache type, and VRAM; **Выгрузить** unloads it.
7. **Start chatting.** Type in the input box below the chat:
   - `Enter` — send
   - `Shift+Enter` — new line
   - `Esc` — stop generation or the agent
   - The context meter in the OLED panel shows used / total tokens; **Отправить** is the red primary action.
8. **Optional add-ons:**
   - **RAG:** place `.txt`/`.md`/`.pdf` files in `Docs/`, open the `RAG` tab, check the folder and collection (`knowledge_base`), press **Обновить базу RAG**, then ask questions in chat.
   - **Agent:** switch to `Агент` or enable Agent Mode in the `Агент` tab, pick a workspace, tools, hooks, and skills.
   - **Pipeline:** switch to `Пайплайн` (or enable Pipeline Mode in `Агент`) and send a task description.
   - **Diagnostics:** press **CpsAI** in the top bar to save `Current program settings for AI.md`.

---

## Interface Guide

### Top navigation bar

- **Новый чат** — red primary button; creates a new chat session/tab.
- **О программе** — dark outlined button; opens the About modal.
- **CpsAI** — special yellow-glowing button; writes the diagnostic snapshot.
- **История** — dark outlined button; opens saved chats (open, rename via `Имя`, delete, right-click menu, export current chat).

Below the bar in the chat area: browser-style chat tabs with `+` to start a new chat, `×` to close a tab, right-click to reopen/rename/delete.

### Sidebar tabs

| Tab | What you control |
|---|---|
| **Модель** | Profile dropdown, **Сохранить / Новый / Удалить**, **Импорт настроек** (JSON/key-value/Markdown table paste), model dropdown + refresh, LoRA dropdown + refresh, sliders for LoRA scale, context length, GPU layers, CPU threads; **Загрузить модель** / **Выгрузить**. |
| **Генерация** | Temperature, Top-P, Top-K, repeat penalty, max answer tokens, system prompt editor; switches for completion sound and disabling ` thinking` reasoning. Sliders apply immediately without reloading the model. |
| **RAG** | Documents folder and collection name, number of chunks retrieved into context (`rag_k`), **Использовать базу знаний** switch, **Обновить базу RAG** button, document/chunk info, and notes. |
| **Сервис** | Backup tools (**Создать бэкап**, **Открыть папку бэкапов**, **Восстановить из ZIP**) and tools (**Экспорт текущего чата**, **Замерить скорость модели**), plus hotkey reminders. |
| **Агент** | Agent Mode toggle; workspace list (add/remove/activate); **Права (инструменты)** checkboxes for all 7 tools; skills list; hooks (`py_syntax_check`, `backup_on_write`); Pipeline Mode with Orchestrator/Maker/Checker profile selectors and max revisions; Save Settings button (dirty state highlighted red). |

### Chat controls

- **Компактизация** (red primary button) — compress long history into a shorter summary; **Умная очистка** (dark outlined button) — smart-clean current chat history.
- **Файл…** / **Очистить файлы** — attach files to the next message or clear attachments; attached context is shown to the right.
- Input box with right-click **Вырезать / Копировать / Вставить / Удалить / Выделить всё**.
- **СТОП ЧАТ** and **STOP AGENT** — red primary stop controls shown/disabled according to state (the agent stop is shown instead of the chat stop while the agent runs).
- **Отправить** — send the message.
- Chat bubbles: user — crimson bubble with bright red border; assistant — dark elevated panel; system/tool — muted dark panel. Right-click any message to copy or replay (assistant messages also offer **Повторить генерацию** / **Продолжить**).
- Approval bar: when the agent requests a state-changing tool in Agent Mode, a panel appears above the input with **Allow / Разрешить** (red primary) and **Deny / Запретить** (dark outlined).

### Hotkeys

| Key | Action |
|---|---|
| `Enter` | Send message |
| `Shift+Enter` | Insert newline in the input box |
| `Esc` | Stop current generation / agent (closes modals when focused) |
| `Ctrl+N` | New chat |
| `Ctrl+H` | Open chat history |
| `Ctrl+S` | Save active profile |

### About window (`О программе`)

Click **О программе** in the top bar to open a dark modal containing the app name `LOCAL AI`, version badge `v1.0.0`, release date `2026-12-27`, short description, backend/hardware stack (`llama.cpp / llama-cpp-python · CUDA · GGUF`, `Python 3.11 · CustomTkinter 6 · Pillow`, `Windows · CUDA · ChromaDB · sentence-transformers`), capability summary, build type, author `VANCARIO`, repository link `https://github.com/VANCARIO/Local-AI`, and `MIT License · © 2026 VANCARIO`. Close with **Закрыть**, `Esc`, or the window close button. No network requests are made.

---

## Visual Design & Theme

The interface uses a serious matte-charcoal / crimson style:

- **Background:** `#141417`–`#1B1B1F` with subtle dark-crimson radial corner glows on the sidebar, main area, and modal.
- **Panels, inputs, sliders, telemetry:** elevated dark surfaces (`#1E1E24` / `#22222A`), 1px `#2C2C35` borders, red accent sliders/progress/indicators; OLED telemetry keeps semantic neon channel colors on black.
- **Primary / active buttons:** red dark-to-vibrant gradient (`#2D1216`→`#D32F2F`) with bright red outline (`#FF5252`) and white bold text — e.g. **Новый чат**, **Загрузить модель**, **Отправить**, **Сохранить**, **Компактизация**, active stop buttons, dialog confirm actions, and active chat tabs.
- **Inactive / secondary buttons:** dark body with white text and a lit outline — **О программе**, **История**, **Выгрузить**, **Удалить**, **Очистить файлы**, **Умная очистка**, service/backup/export buttons, close/deny actions.
- **CpsAI signature button:** dark body with a yellow-glowing `#FFC107` border and soft yellow glow.

The theme is implemented in `ui_theme.py` (`GradientButton`, `GlowFrame`, `apply_theme()` using Pillow-rendered gradients and CustomTkinter theme overrides) so no external theme assets are needed.

---

## Architecture

| File | Responsibility |
|---|---|
| `app.py` | Main CustomTkinter window, tabs, chat/RAG/agent/pipeline wiring, OLED telemetry, About/History/Import modals, CpsAI export, SQLite `ChatDB` (WAL) |
| `ui_theme.py` | Palette, CustomTkinter theme application, Pillow gradient buttons (`GradientButton`), radial-glow frames (`GlowFrame`), app metadata |
| `engine.py` | `AIEngine`: lazy llama.cpp wrapper, CUDA offload, streaming, LoRA, context clamp, token cache, Flash Attention/KV telemetry, frozen-aware paths |
| `agent_loop.py` | ReAct loop with tool-call parsing, stop/approval events, streaming callbacks |
| `agent_tools.py` | `ToolExecutor` with 7 workspace tools and prompt formatting |
| `agent_ui.py` | `Агент` tab builder: mode, workspaces, tools, skills, hooks, pipeline settings, save state, dark ttk styling |
| `pipeline_orchestrator.py` | Three-stage pipeline state machine with role switching and VRAM lock |
| `rag.py` | `RAGSystem`: persistent ChromaDB collections, recursive `Docs/` indexing, atomic rebuild, search |
| `safety_guard.py` | Workspace path validation, tool permission levels, output limits |
| `profiles.json` / `config.json` | Clean universal profile template and base configuration |
| `START_AI_MODEL.bat` | Portable Python launcher (checks venv, UTF-8, starts `app.py`) |
| `BUILD_EXE.bat` | PyInstaller onedir build script (bundles `llama_cpp` DLLs, runtime folders, config/profile template) |
| `build_llama.bat` | Portable CUDA/AVX2 source build helper for `llama-cpp-python` |

---

## Verification Status

Verified on 2026-12-26–27 on Windows, RTX 2080 SUPER 8 GB:

- All modules pass syntax compilation (`python -m py_compile` / `compile()`).
- Live 7B Qwen2.5-Coder chat: load 2.6–8 s, short answer ~0.1–10 s depending on first RAG initialization.
- Live 30B Qwen3-Coder-30B-A3B (profile `n_ctx=6144`, `n_gpu_layers=20`): cold load ~19 s (warm ~4.4 s), answer ~1.3 s, VRAM peak ~7.9/8 GB — works on 8 GB but tight.
- 7B Pipeline passed (~13 s); real mixed-model combo 30B Orchestrator → 7B Maker → 30B Checker passed (~44 s) with approved `hello.txt`.
- `Docs/` indexed into production `chroma_db` collection `knowledge_base`: 100 chunks from 7 files; retrieval verified in a temporary base and in the real GUI.
- **UI redesign + About (2026-12-27):** `ui_theme.py` and dark/crimson styles verified in a real Tk mainloop run — red primary vs dark outlined button variants, OLED/tabs/Agent tab rendering, About modal content (name, version, MIT, repo, stack), Escape/button close, and bubble/menu styling. Full GUI end-to-end suite passed **17/17**: template profile/workspace/model resolution, 7B load, standard chat, RAG retrieval with sources, Agent `read_file`, Pipeline creating/approving `hello.txt`, background context counter, CpsAI snapshot, clean shutdown. No tokenization on the Tk main thread during CpsAI.
- **Standalone EXE v1.0.0 (2026-12-27):** `BUILD_EXE.bat` (PyInstaller 6.22.3) rebuilt `dist\LocalAI\LocalAI.exe` with the Dark Crimson UI, About modal, and privacy path fixes. The redesigned EXE was smoke-tested: it launches, renders the updated UI (`О программе` and yellow-glowing `CpsAI` present), and closes cleanly. The clean archive `dist\LOCAL-AI-v1.0.0-win64.zip` (~1005 MB, 8,424 files, no models/logs/chat history/ChromaDB) is published at [GitHub Releases v1.0.0](https://github.com/VANCARIO/Local-AI/releases/tag/v1.0.0); ZIP SHA-256 `138772f3289578a2629dd37bc0d482fbf99f8e2a6299616108563f10abacc54f`, EXE SHA-256 `c6163ba87c4775fdc9231bba28c8553a3bc212e231bb5cd7418b87c6a245b879`. The new frozen EXE was not run through live model inference in this smoke check; the earlier pre-redesign EXE passed live 7B chat (`2+2` → `4`), CpsAI snapshot, WAL history, and clean close. `dist/` and `build/` remain git-ignored.
- No automated test runner is committed yet; verification used temporary scripts outside the repository.

---

## Screenshots

Real captures from the redesigned app running locally on `Qwen2.5-Coder-7B-Instruct-Q4_K_M.gguf` with a privacy-safe demo workspace (`workspace\demo`). See [`Docs/screenshots/README.md`](Docs/screenshots/README.md) for the inventory.

### Main window & chat

![LOCAL AI main window: dark charcoal/crimson UI, loaded 7B model, question and answer bubbles, OLED telemetry with Flash Attention](Docs/screenshots/main-chat.png)

### RAG over project documents

![RAG tab with the knowledge_base collection and a chat answer listing retrieved sources from Docs](Docs/screenshots/rag.png)

### Agent Mode: tools, workspace and pipeline settings

![Agent tab with Agent Mode enabled, workspace\demo, all seven tools, hooks, and a read_file tool result](Docs/screenshots/agent.png)

### Three-stage pipeline run

![Pipeline run on the Модель tab: approved step log, copied hello.txt, and completed status](Docs/screenshots/pipeline.png)

### CpsAI diagnostic snapshot

![Current program settings for AI.md open in dark Notepad++ showing model, Flash Attention/KV cache, tools, pipeline and workspace files](Docs/screenshots/cpsai.png)

---

## Known Limitations

- Windows-only GUI (no Linux/macOS packaging yet).
- `BUILD_EXE.bat` builds a local onedir EXE (`dist\LocalAI\LocalAI.exe`, ~1.7 GB); build output is git-ignored. A prebuilt Windows x64 package is available at [GitHub Releases v1.0.0](https://github.com/VANCARIO/Local-AI/releases/tag/v1.0.0) (`LOCAL-AI-v1.0.0-win64.zip`); alternatively run from source with `START_AI_MODEL.bat` or rebuild with `BUILD_EXE.bat` (PyInstaller is installed automatically if missing). Models are not bundled — copy `.gguf` files into `Models AI\` (or `dist\LocalAI\Models AI\` for a local build).
- RAG indexing is manual (add files to `Docs/` and rebuild from the `RAG` tab); there is no background filesystem watcher.
- On 8 GB VRAM, 30B models need reduced `n_gpu_layers` and `n_ctx` (e.g. `20` / `6144`); larger GPUs can offload more layers or use `n_gpu_layers = -1`.
- Models, LoRA adapters, ChromaDB, backups, workspace data, and chat history are local and git-ignored — bring your own GGUF files.
- The app makes no network calls at runtime; RAG embeddings require a local Hugging Face cache for `intfloat/multilingual-e5-small` to work fully offline.
- The GUI rewrites `profiles.json` with normalized absolute workspace/model paths when profiles are saved/closed; the repository copy remains the clean relative template.

---

## License

MIT License — see [`LICENSE`](LICENSE). Copyright (c) 2026 VANCARIO.

Repository: **https://github.com/VANCARIO/Local-AI**
