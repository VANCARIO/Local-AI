# LOCAL AI — Local AI Assistant

A Windows desktop application that runs GGUF language models **fully offline** on your own GPU
(llama.cpp), keeps chat history in SQLite, searches local documents through a vector database,
and can act as a tool-using agent that reads, writes and executes files inside a sandbox folder.

Entry point: `app.py`. GUI: CustomTkinter.

**Last updated: 2026-12-02**

---

## What the program currently does

- Loads local `.gguf` models from the `Models AI` folder and generates chat answers on the GPU
  (CUDA-accelerated `llama-cpp-python`), with streaming output.
- Keeps multiple named **profiles** (each with its own model, LoRA, sampler settings, context size,
  system prompt and RAG options). The current set lives in `profiles.json`.
- Stores chat sessions and messages in `chat_history.db` and shows them as browser-style chat tabs.
- Builds a **RAG** index from your documents and injects the most relevant chunks into the prompt.
- Runs an **agent mode** (ReAct loop) where the model can call tools inside `./workspace`,
  with a traffic-light permission model and per-call user approval.

## Features that are implemented

### Model engine (`engine.py`)
- Lazy `llama_cpp` import: the GUI starts even if the native library is missing (error is logged
  to `startup_error.log` and shown in a dialog).
- Model load / unload with proper VRAM release; failed loads leave the engine in a clean state.
- Optional LoRA adapter with scale.
- Flash Attention + Q8_0 KV cache with automatic fallback when the model/GPU does not support it.
- Streaming chat completion, reasoning-token stream, `stop` sequences, token counting.
- Streaming is always closed in `finally`, malformed chunks are skipped.

### Chat UI (`app.py`)
- Profile editor: model, LoRA, `n_ctx`, `n_gpu_layers`, `n_threads`, sampling parameters,
  system prompt, RAG settings, agent settings.
- Browser-style chat tabs; history window; new chat; rename/delete sessions; delete last exchange;
  regenerate; continue; copy; export chat.
- History compaction (summarizes older messages into a memory note, keeps the last exchanges).
- File attachments appended to the next prompt.
- Tokens/s, context usage, VRAM and RAM telemetry, OLED-style status panel.
- Code blocks (```` ```python ```` / ```` ```py ````) in answers can be executed after a
  confirmation dialog, in a worker thread, with output shown in the chat.
- "CpsAI" button: writes `Current program settings for AI.md` (atomic overwrite) with the current
  settings, model state, telemetry and the last error.
- Backup / restore / open-backups for `profiles.json` and the chat database; benchmark button.
- All long operations run in worker threads; a single `_busy()` lock blocks conflicting actions.
- Hotkeys: `Ctrl+N` new chat, `Ctrl+H` history, `Ctrl+S` save profile, `Esc` stop.
- Two separate stop buttons: orange **СТОП ЧАТ** for a normal reply, dark-red **STOP AGENT**
  for the agent (also kills a running `run_python` process). Only one is visible at a time.

### RAG (`rag.py`)
- ChromaDB persistent store in `chroma_db/`, one collection per profile.
- Embeddings: `sentence-transformers` model `intfloat/multilingual-e5-small`.
- Ingests `.txt`/`.md` and PDF files (PyMuPDF) from a configurable docs folder (default `Docs`).
- Two-phase rebuild: builds a temporary collection, verifies it, then swaps it in — the old
  index stays usable if embedding fails mid-way.
- Search returns source chunks that are injected into the prompt.

### Agent mode (`agent_loop.py`, `agent_tools.py`, `safety_guard.py`)
- ReAct loop with a strict `<tool name="...">{json}</tool>` protocol, JSON repair, `</tool>`
  stop sequence, max 5 steps, automatic pruning of old tool results to save context.
- Tools: `list_dir`, `read_file`, `search_text` (yellow/green), `write_file`, `delete_file`,
  `run_python` (yellow, require approval).
- Sandbox: every path is resolved and must stay inside `workspace/`; traversal and symlink escapes
  are rejected. Forbidden shell commands are blocked.
- Approval flow: the GUI shows an inline Allow/Deny bar; the loop waits on a `threading.Event`.
- `run_python` runs with a 15 s timeout, output is truncated to a token budget; the process (and its
  children) can be killed from the UI.
- Agent usage is controlled per profile: `"agent_mode": true/false` and `"enabled_tools": [...]`
  in `profiles.json`.

## Architecture / project layout

| Path | Role |
| --- | --- |
| `app.py` | GUI, profiles, chat tabs, worker threads, event queue, agent integration |
| `engine.py` | `AIEngine`: llama.cpp wrapper (load, stream, tokens, unload) |
| `rag.py` | `RAGSystem`: ChromaDB + embeddings, document ingestion, search |
| `agent_loop.py` | `AgentLoop`: ReAct loop, tool-call parsing, approvals, context pruning |
| `agent_tools.py` | `ToolExecutor`: tool implementations, subprocess control |
| `safety_guard.py` | Sandbox, permission levels, command filter, output truncation |
| `config.json` | Default engine settings |
| `profiles.json` | Saved profiles + active profile |
| `chat_history.db` | SQLite: `sessions(id, title, created)`, `messages(id, session_id, role, content, ts)` |
| `Models AI/` | GGUF models (scanned automatically) |
| `LoRA/` | LoRA adapters (scanned automatically) |
| `Docs/` | Default document folder for RAG |
| `workspace/` | Agent sandbox (created on demand) |
| `chroma_db/` | ChromaDB persistence |
| `backups/` | Manual backups made by the app and by maintenance |
| `START_AI_MODEL.bat` | Launcher (activates venv, runs `app.py`) |
| `BUILD_EXE.bat` | PyInstaller build (one-dir) into `dist\LocalAI\` |
| `check_gpu.py` | Prints whether `llama-cpp-python` has GPU offload |
| `HANDOFF.md` | Working notes / current state for the next session |
| `AUDIT_REPORT.md`, `ENGINE_FUNCTIONALITY.md` | Earlier audit and engine notes |

Runtime flow: GUI thread → `_start_generation` → worker thread (`_generate_worker`) →
`AIEngine.generate_stream_events` (or `AgentLoop.run`) → events pushed to a `queue.Queue` →
`_poll_queue` (every 60 ms) renders bubbles/status on the Tk thread.

## Requirements

- Windows 10/11, Python 3.11 (project venv uses 3.11.9).
- NVIDIA GPU with CUDA 13 runtime for GPU offload (tested on RTX 2080 Super, 8 GB).
- Package versions verified in the venv on 2026-12-02: `customtkinter 6.0.0`, `llama_cpp_python 0.3.35`
  (AVX2 + CUDA build), `chromadb 1.5.9`, `sentence-transformers 6.3.0`, `torch 2.15.0`,
  `PyMuPDF 2.2`, `numpy 2.4.6`, `pyinstaller` (only for building the EXE).
- Local GGUF model files; nothing is downloaded from the internet at runtime
  (the embedding model is downloaded once by `sentence-transformers` on first RAG use).

## Install dependencies

```bat
cd /d "F:\LOCAL AI"
py -3.11 -m venv venv
venv\Scripts\activate.bat
python -m pip install customtkinter chromadb sentence-transformers pymupdf
python -m pip install llama-cpp-python --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cu124
```

**Do not upgrade `llama-cpp-python`** on this machine: the working build is the AVX2 + CUDA 13
wheel (see `HANDOFF.md`). The CPU is Zen 3, so AVX-512 builds crash.

## Configuration

### `config.json` (engine defaults — values below are examples, `model_path` is machine-specific)

```json
{
  "model_path": "Models AI\\Qwen2.5-Coder-7B-Instruct-Q4_K_M.gguf",
  "system_prompt": "...",
  "n_ctx": 4096,
  "n_gpu_layers": -1,
  "rag_docs_dir": "Docs",
  "db_path": "chroma_db"
}
```

### `profiles.json`

Top level: `{"active": "<profile name>", "profiles": [ {...}, ... ]}` (a list of profiles).

Profile keys: `model`, `lora`, `lora_scale`, `n_ctx`, `n_gpu_layers`, `n_threads`,
`temperature`, `top_p`, `top_k`, `repeat_penalty`, `max_tokens`, `system_prompt`,
`docs_dir`, `collection`, `rag_enabled`, `rag_k`, `disable_reasoning`, `agent_mode`,
`enabled_tools`, `name`.

- `agent_mode: true` switches the profile to the agent prompt and tool loop.
- `enabled_tools` is a subset of `list_dir`, `read_file`, `search_text`, `write_file`,
  `delete_file`, `run_python`. There is currently **no GUI toggle** for these fields — edit the file
  and restart (values are re-saved by the app on profile save/switch/close).
- Chroma collection names must be 3–512 chars of `[a-zA-Z0-9._-]`.

### Environment

- `PYTHONIOENCODING=utf-8` — needed for Cyrillic console output (`START_AI_MODEL.bat` sets it).
- No API keys, no network services.

## Run

Development / normal use:

```bat
START_AI_MODEL.bat
```

or manually:

```bat
cd /d "F:\LOCAL AI"
venv\Scripts\python.exe app.py
```

Production build (optional, PyInstaller one-dir):

```bat
BUILD_EXE.bat
dist\LocalAI\LocalAI.exe
```

The EXE is not built automatically; run `BUILD_EXE.bat` yourself when needed.

## Tests

There is **no committed automated test suite** in the repository. What exists:

- Syntax check of every module:

```bat
venv\Scripts\python.exe -m py_compile app.py engine.py rag.py agent_tools.py agent_loop.py safety_guard.py
```

- Import smoke test (must not import `llama_cpp` at startup):

```bat
venv\Scripts\python.exe -c "import app, sys; print('llama_cpp' in sys.modules)"
```

- GUI smoke test: create `App()`, `withdraw()`, `update()`, check widgets, `_on_close()`.

Ad-hoc scenario tests used during development (safety sandbox, agent loop, integration, stop
buttons, CpsAI atomic write) live outside the project and are not part of the repo.

## Usage examples

1. **Chat**: pick a profile → `Загрузить модель` → type a question → `Отправить`.
   `Esc` or **СТОП ЧАТ** stops the reply.
2. **Documents**: put `.txt`/`.md`/`.pdf` files into `Docs` (or set another folder in the RAG tab)
   → `Обновить базу RAG` → enable `rag_enabled` in the profile. Answers are grounded in the
   retrieved chunks.
3. **Agent**: set `"agent_mode": true` in `profiles.json`, keep the profile's `enabled_tools`.
   Ask e.g. *"Посмотри, какие файлы есть в workspace, и прочитай первый"*. The model prints a
   `<tool ...>` call; read-only tools run immediately, `write_file` / `delete_file` / `run_python`
   wait for **Allow / Deny**. **STOP AGENT** aborts the step and kills the process.
4. **Snapshot**: `CpsAI` writes `Current program settings for AI.md` (one file, overwritten atomically).

## Known limitations / TODO

- Windows-only: `taskkill`, `CREATE_NO_WINDOW`, batch launchers, GUI focus behaviour.
- One engine, one generation at a time; loading a model blocks other heavy actions by design.
- 8 GB VRAM: `n_ctx=4096` and `n_gpu_layers` around 30–35 are the practical range for 7–9B models;
  the 30B MoE model will not fully fit and falls back to slower partial offload.
- `agent_mode` / `enabled_tools` are file-only settings (no UI switch yet).
- Agent tools are limited to the `workspace/` sandbox; there is no multi-file patch tool.
- RAG re-index is manual (button), there is no file watcher.
- Token counting for context display falls back to a rough `len // 4` estimate when no model
  is loaded.
- No crash reporting/telemetry; startup failures go to `startup_error.log`.
- Planned but **not implemented**: background VRAM worker separation, WAL mode for SQLite,
  per-chat model settings, tool plugins.

---

Maintained as a personal local project. See `HANDOFF.md` for the latest working notes.
