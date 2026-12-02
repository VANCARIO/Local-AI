# AGENTS.md — working notes for AI coding agents

This file is for automated coding agents (and humans acting like one). Read it together with
`README.md` and `HANDOFF.md` before editing anything.

## Project in one paragraph

`LOCAL AI` is a Windows desktop app (CustomTkinter) that runs GGUF models offline through
`llama-cpp-python`, keeps chat history in SQLite, queries local documents via ChromaDB, and can run
a ReAct agent that uses sandboxed file/Python tools. Entry point: `app.py`. Python 3.11,
venv at `.\venv`.

## Commands

```bat
:: run (dev)
START_AI_MODEL.bat
.\venv\Scripts\python.exe app.py

:: syntax check (do this after every edit)
.\venv\Scripts\python.exe -m py_compile app.py engine.py rag.py agent_tools.py agent_loop.py safety_guard.py

:: confirm llama_cpp stays lazy at import time
.\venv\Scripts\python.exe -c "import app, sys; print('llama_cpp' in sys.modules)"   :: must print False

:: GPU check
set PYTHONIOENCODING=utf-8
.\venv\Scripts\python.exe check_gpu.py

:: build EXE (only when the user explicitly asks)
BUILD_EXE.bat
```

There is no pytest suite in the repo. Verification = `py_compile`, import smoke test, and a GUI
smoke test (`App()` → `withdraw()` → `update()` → `_on_close()`).

## Hard invariants — do not "simplify" these

1. **Lazy `llama_cpp` import.** `import llama_cpp` lives only inside `engine.ensure_llama_cpp()`.
   The GUI must start (and report an error) without the native library.
2. **Engine state stays consistent after failures.** `load_model` failure → `llm = None` and all
   telemetry reset. Never reintroduce `del self.llm` / leaving a half-loaded model.
3. **Agent handshake** — `stop_event`, `approval_event`, `approval_result` are `threading.Event` /
   `bool` coordinated between the Tk thread and the agent thread. Do not replace them with flags.
   `AgentLoop._await_approval` polls `approval_event.wait(0.1)`.
4. **Stop semantics.** `on_stop` must: set `stop_event`, set `approval_result = False`,
   `approval_event.set()`, and call `tool_executor.kill_active()`. The agent must be killable at any
   step, including while `run_python` is executing.
5. **Sandbox.** All agent paths go through `safety_guard.resolve_workspace_path`; nothing outside
   `workspace/` may be read or written. Do not add tools that bypass it.
6. **`_busy()` is the single lock** for conflicting UI actions. New long-running operations must
   add their flag to `_busy()` and reset it in the queue handler (success *and* error paths).
7. **Never write to the Tk widgets from a worker thread.** Workers put tuples into `self.q`;
   `_poll_queue` (scheduled every 60 ms) does the rendering.
8. **File writes** (settings snapshot, profiles, DB) must not corrupt existing data on failure —
   keep the temp-file + `os.replace` pattern used by `on_cpsai_snapshot`.
9. **`profiles.json` is user data.** Preserve unknown keys; normalize, never drop profiles.
10. **Do not build the EXE unless the user explicitly says yes.**

## File map

| File | Responsibility |
| --- | --- |
| `app.py` | All GUI, profiles, tabs, worker threads, queue, agent wiring, snapshots, backups |
| `engine.py` | `AIEngine`: llama.cpp load/unload, streaming, tokens, code-block parsing |
| `rag.py` | `RAGSystem`: ChromaDB, `intfloat/multilingual-e5-small`, ingestion, two-phase rebuild |
| `agent_loop.py` | `AgentLoop`: ReAct prompt loop, tool-call parsing, approvals, pruning |
| `agent_tools.py` | `ToolExecutor`: 6 tools, subprocess (`run_python`), kill logic |
| `safety_guard.py` | Sandbox resolution, traffic light, forbidden commands, truncation |

Data: `chat_history.db` (`sessions`, `messages`), `profiles.json`, `config.json`,
`chroma_db/`, `Models AI/`, `LoRA/`, `Docs/`, `workspace/`.

## Threading model

- Tk main thread: only UI and `_poll_queue`.
- Workers: `_generate_worker`, `_load_model_worker`, `_unload_worker`, `_rag_worker`,
  `_bench_worker`, `_compact_history_worker`, `_exec_code_worker`, `_vram_worker`.
- `self.q: queue.Queue` carries `(kind, payload)` tuples: `token`, `reasoning`, `done`,
  `gen_done`, `gen_error`, `model_loaded`, `model_error`, `model_unloaded`, `rag_done`,
  `rag_error`, `bench_done`, `bench_error`, `compact_done`, `compact_error`, `agent_*`.
- `self._engine_lock` (`RLock`) serializes model use; `self._rag_lock` protects RAGSystem lifecycle.

## Pitfalls discovered the hard way

- Chroma collection names: 3–512 chars, `[a-zA-Z0-9._-]`, lowercase in practice. `kb` is invalid.
- `sentence-transformers` loads its model on first use (network) — cache must exist on the machine.
- Windows console is cp1251: set `PYTHONIOENCODING=utf-8` when printing Cyrillic.
- `taskkill /F /T /PID` is required to kill `run_python` children; `proc.kill()` alone leaks them.
- Do not touch `config.json` values for the user's machine; they are personal.
- The CPU is Ryzen 7 5700X (Zen 3, AVX2 only). Never install AVX-512 or rebuilt-from-source
  `llama-cpp-python`. The working wheel is 0.3.35 AVX2 + CUDA 13.
- 8 GB VRAM: default `n_ctx=4096`; large models use partial offload.

## Style

- Keep the existing structure: `App` methods near related UI code, module-level helpers above
  classes, Russian UI strings, English code comments/docstrings is acceptable.
- Prefer small targeted edits and backups (`backups/<tag>/`) before risky changes.
- After edits: run `py_compile`, run the import check, then state exactly what was and was not
  verified live.
- Update `HANDOFF.md` when a task is finished or when the context/model is about to change.

## Out of scope without an explicit request

- Building/shipping the EXE, changing dependencies, renaming public classes/methods
  (`AIEngine`, `RAGSystem`, `AgentLoop`, `ToolExecutor`), adding network calls, or touching
  user data (`chat_history.db`, `profiles.json`, `Docs/`).
