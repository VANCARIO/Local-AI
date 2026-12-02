# FINAL TECHNICAL SPECIFICATION (v2.1): Controlled ReAct Agent Loop

> **STRICT IMPLEMENTATION DIRECTIVE FOR DEVELOPER AGENT:**
> Implement the exact synchronization primitives (`threading.Event`, `ToolExecutor.kill_active()`, `stop=["</tool>"]` regex parsing, and dynamic tool prompt injection) specified below. **DO NOT** alter, simplify, or replace the threading/waiting architecture with blocking calls or alternative event patterns.

---

## 1. Objective
Upgrade single-turn chat execution (`_generate_worker` in `app.py`) into a controlled, multi-step **ReAct Agent Loop** tailored for Windows, Tkinter, and 7B–30B local GGUF models, featuring sandbox isolation, human-in-the-loop approval, token-aware memory management, and instant non-blocking emergency stop.

---

## 2. Core Modules & Hardened Implementation Rules

### Module A: `safety_guard.py` (Sandbox, Permissions & Token-Aware Truncation)
1. **Workspace Sandbox (`./workspace`):**
   - Resolve all paths relative to `BASE_DIR / "workspace"`.
   - Enforce `Path(target).resolve().is_relative_to(WORKSPACE_DIR.resolve())` to strictly block path traversal (`../`), symlinks, or access outside the sandbox.
2. **Permission Traffic Light:**
   - **GREEN (Auto-execute):** `list_dir`, `read_file`, `search_text`.
   - **YELLOW (Require User Approval):** `write_file`, `delete_file`, `run_python`.
   - **RED (Blocked):** Any path outside `./workspace` or forbidden system commands.
3. **Token-Aware Output Truncation:**
   - Replace character-based slicing with token-aware truncation via `engine.count_tokens`.
   - Cap individual tool outputs at `min(600, int(n_ctx * 0.15))` tokens (append `\n...[TRUNCATED]`).

### Module B: `agent_tools.py` (Stateful `ToolExecutor` & Instant Kill)
Implement a stateful `ToolExecutor` class to manage tool schemas and active OS processes:
1. **Active Process Tracking (Fix #2):**
   - Store `self.active_process: subprocess.Popen | None = None` protected by a lock.
   - Implement `kill_active()`: if `self.active_process` is running, immediately execute `proc.kill()` followed by `subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], creationflags=subprocess.CREATE_NO_WINDOW)` and reset `self.active_process = None`. This instantly unblocks `communicate()` when `STOP AGENT` is pressed.
2. **Registered Tools:**
   - `list_dir(path: str = ".")` *(GREEN)*
   - `read_file(path: str)` *(GREEN)*
   - `write_file(path: str, content: str)` *(YELLOW)*
   - `run_python(code: str)` *(YELLOW)*:
     - Launch with `subprocess.Popen(..., stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace", creationflags=subprocess.CREATE_NO_WINDOW)`.
     - Assign to `self.active_process`, run `stdout, stderr = proc.communicate(timeout=15)`, and clear `self.active_process = None` in a `finally` block.
     - On `subprocess.TimeoutExpired`, call `self.kill_active()` and return `"Error: Execution timed out (15s)."`.

### Module C: `agent_loop.py` (Resilient Orchestrator)
1. **Stop-Token-Aware Regex & Lenient JSON Parsing (Fix #3):**
   - Pass `stop=["</tool>"]` to `llama.cpp` when Agent Mode is active.
   - Because `llama.cpp` strips the matched stop token from the output, parse tool invocations using a regex that treats the closing `</tool>` tag as **optional**:
     ```python
     r'<tool\s+name=["\']([^"\']+)["\']>\s*(\{.*)(?:</tool>)?'
     ```
     *(with `re.DOTALL`)*.
   - Strip markdown fences (` ```json `), fix trailing commas / unclosed braces via regex or `json_repair` fallback. If JSON parsing still fails, return `"Error: Invalid JSON format in <tool> block. Fix syntax and retry."` to the model.
2. **Stateful Approval Handshake (Fix #1):**
   - Maintain `self.approval_event = threading.Event()` and `self.approval_result: bool = False`.
   - Before requesting YELLOW approval:
     ```python
     self.approval_result = False
     self.approval_event.clear()
     self.q.put(("agent_approval_request", tool_name, args_preview))
     while not self.approval_event.wait(timeout=0.1):
         if self.stop_event.is_set():
             return "ABORTED: Stopped by user."
     if not self.approval_result:
         return "ABORTED: User denied permission."
     ```
   - UI `[Allow]` button handler sets `self.approval_result = True` and calls `self.approval_event.set()`.
   - UI `[Deny]` button handler sets `self.approval_result = False` and calls `self.approval_event.set()`.
3. **Sliding Context Window Compression:**
   - Measure prompt tokens via `engine.count_tokens` before each step.
   - If the temporary agent scratchpad exceeds `60%` of `n_ctx`, prune older `<tool_result>` blocks, keeping only the **last 2 tool results** (replace older ones with `<tool_result>[PRUNED TO SAVE CONTEXT]</tool_result>`).
4. **Loop Guardrails:**
   - Hard limit: `max_steps = 5`. Exit when the model responds without a `<tool` tag or reaches step 5.

---

## 3. UI, Prompts & Engine Integration (`app.py`, `profiles.json`)

1. **Dynamic System Prompt & Tool Filtering (Fix #4):**
   - When `agent_mode` is `False`: keep the standard profile system prompt intact.
   - When `agent_mode` is `True`: **completely replace** the conflicting offline/no-tools directive with a dedicated **T-800 Tactical ReAct Prompt** (preserving the Russian T-800 persona/humor while enforcing strict `<tool>` or final answer output).
   - **Strict Tool Whitelisting:** Inject descriptions and JSON schemas **ONLY** for tools listed in `profile["enabled_tools"]`. Disabled tools MUST NOT appear anywhere in the system prompt.
2. **Instant Emergency Stop (`STOP AGENT` / `Esc`) (Fixes #1 & #2):**
   - Tie `agent_busy` into the unified `_busy()` lock.
   - Clicking **STOP AGENT** or pressing `Esc` must simultaneously execute:
     1. `self.stop_event.set()`
     2. `self.approval_result = False; self.approval_event.set()` *(unblocks pending YELLOW wait immediately)*
     3. `self.tool_executor.kill_active()` *(terminates running subprocess immediately without waiting for timeout)*
3. **Inline UI Approval & Telemetry:**
   - Render an inline **[Allow] / [Deny]** confirmation bar in the chat stream on `agent_approval_request`.
   - Add `"agent_mode": bool` and `"enabled_tools": [...]` to `profiles.json`.
   - Display `AGENT [Step X/5]` and `WAIT` indicators on the 4-channel OLED display.
