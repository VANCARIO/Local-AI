# Repository metadata for GitHub

## Description (About)

```text
Offline local LLM desktop studio for Windows: llama.cpp/CUDA for any GGUF model, LoRA, ChromaDB RAG, 7-tool ReAct Agent, 3-stage Orchestrator -> Maker -> Checker pipeline, hardware telemetry and CpsAI diagnostics.
```

Shorter alternative:

```text
Unrestricted offline local AI desktop app (Windows): llama.cpp/CUDA GGUF chat, LoRA, ChromaDB RAG, ReAct Agent, 3-stage Pipeline, CpsAI diagnostics.
```

## Topics

```text
local-llm, llama-cpp, rag, ai-agent, customtkinter, windows, offline-ai, chromadb
```

## License

MIT (`LICENSE`, Copyright (c) 2026 VANCARIO). GitHub detects it automatically and shows **MIT license** in the repository About block.

## Suggested GitHub commands

Create a new public repository from this local folder (run only when ready — not executed automatically):

```powershell
gh repo create VANCARIO/Local-AI --public --source=. --remote=origin --description "Unrestricted offline local AI desktop app for Windows: llama.cpp/CUDA GGUF chat, LoRA, ChromaDB RAG, ReAct Agent, 3-stage Pipeline, CpsAI diagnostics." --push
```

If the repository already exists, update About metadata:

```powershell
gh repo edit VANCARIO/Local-AI --description "Unrestricted offline local AI desktop app (Windows): llama.cpp/CUDA GGUF chat, LoRA, ChromaDB RAG, ReAct Agent, 3-stage Pipeline, CpsAI diagnostics." --add-topic local-llm,llama-cpp,rag,ai-agent,customtkinter,windows,offline-ai,chromadb
```

## Files that must stay out of git

See `.gitignore`: `Models AI/*.gguf`, `LoRA/*.gguf|*.bin`, `venv/`, `chroma_db/`, `backups/`, `workspace/`, `chat_history.db*`, `*.log`, `dist/`, `build/`. Only `.gitkeep` placeholders are tracked for `Models AI/`, `LoRA/`, `Docs/`, `backups/`.
