# Task: Build Local AI Assistant GUI

You are a senior Python developer. We are building a local AI assistant on Windows 11 using `customtkinter`.
The project folder is `F:\LOCAL AI`.
Python version: 3.11.
GPU: RTX 2080 Super (8GB VRAM).

The project already has `engine.py`, `rag.py`, and `config.json` written. You need to write `app.py` which connects them.

## Architecture & Requirements:
1. **GUI Library:** Use `customtkinter` (dark mode).
2. **Layout:**
   - Left Sidebar (width=250): Dropdown for model selection (read `.gguf` files from `Models AI` folder), Button to load model, Button to update RAG database (`Docs` folder), Textbox for System Prompt, Status Label (shows VRAM status or "Model Loaded").
   - Right Main Area: A scrollable chat window and a text entry box at the bottom with a "Send" button.
3. **Threading:** LLM generation and RAG updates MUST run in separate threads (`threading.Thread`) to prevent the GUI from freezing. Use `queue.Queue` or `app.after()` to update the chat UI from the thread.
4. **Streaming:** When user sends a message, use `engine.generate_stream()`. Update the chat window token by token (like ChatGPT).
5. **Custom Parser:** When generation finishes, pass the text to `engine.parse_and_execute()`. If it returns code, ask the user in a popup (messagebox) "Execute this code?" and if yes, run it via `subprocess` or `exec()`.
6. **RAG Integration:** Before generating an answer, use `RAGSystem.search(query)` to get context. Inject this context into the system prompt or user message.
7. **Chat History:** Save chats to `chat_history.db` (SQLite) so they load on startup.

## Code Integration:
- `engine.py` has `AIEngine` class with `load_model(model_name)`, `generate_stream(messages)`.
- `rag.py` has `RAGSystem` class with `update_base(docs_dir)` and `search(query)`.

Write the complete, functional `app.py`. Include all necessary imports and error handling. Ensure the UI looks modern and professional.