# Agent Workspaces + Chat History Buttons — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let each profile point agents at one or more real workspace folders, keep every agent file operation inside the active folder, and add separate «Компактизация» / «Умная очистка» chat buttons.

**Architecture:** Make `SafetyGuard` own a configurable root and route every tool path through it. Store a workspace list per profile, expose it in the AGENT tab, and apply the active root to `ToolExecutor` and `PipelineOrchestrator` (which must recalculate its derived paths). Chat cleanup reads DB rows, keeps the `[Сжатая память диалога]` tool row and the last exchange.

**Tech Stack:** Python 3.11, CustomTkinter/Tkinter, SQLite, existing `safety_guard` / `agent_tools` / `agent_ui` / `pipeline_orchestrator` modules.

**Spec:** `docs/superpowers/specs/2026-12-03-agent-workspaces-design.md`

## Global Constraints

- Python 3.11, venv `.\venv\Scripts\python.exe`.
- No new dependencies.
- `import llama_cpp` stays lazy (only inside `engine.ensure_llama_cpp()`).
- Worker threads never touch Tk widgets; UI work goes through `self.q`.
- Backups before edits; this task uses `backups/agent-workspaces-20261203/`.
- `profiles.json` writes keep the temp-file + `os.replace` pattern and preserve unknown keys.
- No EXE build.
- Russian UI strings, English code comments.
- Project convention: no git commits in this task (the repo already has unrelated uncommitted changes). Use backups + `HANDOFF.md`.

## Review Focus

1. Active workspace deleted/renamed between profile load and agent start → start is blocked with a message; no silent write to the default workspace.
2. Agent passes `..` or an absolute path outside the active root → `SandboxViolation`, no file created.
3. Pipeline runs with a new base dir → `plan.json`, `drafts/`, `approved/` appear under the new root and nothing new appears under the old one.
4. «Умная очистка» on a real DB containing a `tool` summary → summary survives reload and the last exchange is kept.
5. `run_python` and `backup_on_write` with an external workspace → files only under the active root, never in `BASE_DIR/workspace`.

---

### Task 1: Instance-based sandbox root

**Files:**
- Modify: `safety_guard.py:85-126`, `safety_guard.py:214-226`
- Modify: `agent_tools.py:33-38`, `agent_tools.py:162-167`, `agent_tools.py:280-284`, `agent_tools.py:409-410`, `agent_tools.py:470-488`
- Test: `C:\Users\VANCAR\AppData\Local\Temp\opencode\check_sandbox.py`

**Interfaces:**
- Produces: `SafetyGuard.resolve(self, path: str | Path) -> Path`
- Produces: `SafetyGuard.relative(self, path: Path | str) -> str`
- Produces: `ToolExecutor.set_workspace(self, path: str | Path) -> Path`
- Produces: `ToolExecutor.safety.workspace: Path`

- [ ] **Step 1: Back up the files**

```powershell
New-Item -ItemType Directory -Force backups\agent-workspaces-20261203 | Out-Null
Copy-Item safety_guard.py,agent_tools.py,agent_ui.py,app.py,pipeline_orchestrator.py backups\agent-workspaces-20261203\
```

- [ ] **Step 2: Write the failing sandbox check**

Create `C:\Users\VANCAR\AppData\Local\Temp\opencode\check_sandbox.py`:

```python
import sys, tempfile
from pathlib import Path

sys.path.insert(0, r"F:\LOCAL AI")
from safety_guard import SafetyGuard, SandboxViolation
from agent_tools import ToolExecutor

with tempfile.TemporaryDirectory() as td:
    root = Path(td) / "ws"
    root.mkdir()
    guard = SafetyGuard(workspace=root)

    assert guard.resolve("a.txt") == (root / "a.txt").resolve()
    assert guard.relative(root / "a.txt") == "a.txt"

    for bad in ("../escape.txt", str(Path(td) / "outside.txt")):
        try:
            guard.resolve(bad)
        except SandboxViolation:
            pass
        else:
            raise AssertionError(f"escape allowed: {bad}")

    ex = ToolExecutor(safety=guard)
    ex._write_file("inside.txt", "hello")
    assert (root / "inside.txt").read_text(encoding="utf-8") == "hello"
    assert not (Path(r"F:\LOCAL AI") / "workspace" / "inside.txt").exists()

    ex_hook = ToolExecutor(safety=guard, enabled_hooks=["backup_on_write"])
    ex_hook._write_file("inside.txt", "v1")
    ex_hook._write_file("inside.txt", "v2")
    assert list((root / ".agent_tmp" / "backup").rglob("inside.txt_*.bak")), \
        "backup_on_write did not use the active workspace"

    ex._run_python("from pathlib import Path; Path('cwd.txt').write_text('x')")
    assert (root / "cwd.txt").exists()

    missing = Path(td) / "missing"
    try:
        ex.set_workspace(missing)
    except FileNotFoundError:
        pass
    else:
        raise AssertionError("missing workspace accepted")

    other = Path(td) / "other"
    other.mkdir()
    assert ex.set_workspace(other) == other.resolve()
    assert ex.safety.workspace == other.resolve()

print("sandbox checks passed")
```

- [ ] **Step 3: Run it to verify it fails**

Run: `.\venv\Scripts\python.exe C:\Users\VANCAR\AppData\Local\Temp\opencode\check_sandbox.py`
Expected: `AttributeError` for `SafetyGuard.resolve` or `ToolExecutor.set_workspace`.

- [ ] **Step 4: Implement the instance root**

In `safety_guard.py`:
- Add `resolve()` and `relative()` methods to `SafetyGuard` using `self.workspace`; copy the checks from `resolve_workspace_path` / `relative_to_workspace`.
- Keep module-level functions as wrappers over `WORKSPACE_DIR`.
- `__init__` keeps `self.workspace.mkdir(parents=True, exist_ok=True)` for its own root only.

In `agent_tools.py`:
- Remove the `ensure_workspace()` call from `ToolExecutor.__init__`; use `self.safety = safety or SafetyGuard(engine=engine)`.
- `_resolve()` returns `self.safety.resolve(path)`; `_label()` returns `self.safety.relative(path)`.
- `_run_python`: `workspace = self.safety.workspace`; use `workspace / ".agent_tmp"`, `cwd=str(workspace)`.
- `_write_file`: backup dir `self.safety.workspace / ".agent_tmp" / "backup"`.
- Add `set_workspace()`: resolve, require `is_dir()`, raise `FileNotFoundError` if missing, assign `self.safety.workspace`, return it.

- [ ] **Step 5: Run the check to verify it passes**

Run: `.\venv\Scripts\python.exe C:\Users\VANCAR\AppData\Local\Temp\opencode\check_sandbox.py`
Expected: `sandbox checks passed`

- [ ] **Step 6: Compile**

Run: `.\venv\Scripts\python.exe -m py_compile safety_guard.py agent_tools.py`
Expected: no output.

---

### Task 2: Pipeline base-dir recalculation and relative step paths

**Files:**
- Modify: `pipeline_orchestrator.py:195-207`, `pipeline_orchestrator.py:347`, `pipeline_orchestrator.py:479`, `pipeline_orchestrator.py:510`, `pipeline_orchestrator.py:615`
- Modify: `app.py:3264-3317`
- Test: `C:\Users\VANCAR\AppData\Local\Temp\opencode\check_pipeline_paths.py`

**Interfaces:**
- Consumes: `ToolExecutor.safety.workspace` from Task 1.
- Produces: `PipelineOrchestrator.set_base_dir(self, path: Path | str) -> None`
- Produces: `PipelineOrchestrator._rel(self, path: Path) -> str`

- [ ] **Step 1: Write the failing path check**

Create `C:\Users\VANCAR\AppData\Local\Temp\opencode\check_pipeline_paths.py`:

```python
import sys, tempfile, threading, queue
from pathlib import Path

sys.path.insert(0, r"F:\LOCAL AI")
from pipeline_orchestrator import PipelineOrchestrator

with tempfile.TemporaryDirectory() as td:
    old = Path(td) / "old"; old.mkdir()
    new = Path(td) / "new"; new.mkdir()
    p = PipelineOrchestrator(
        base_dir=old,
        profiles={},
        switch_profile_fn=lambda name: True,
        run_agent_step_fn=lambda prompt, sub: "",
        stop_event=threading.Event(),
        ui_queue=queue.Queue(),
    )
    p.set_base_dir(new)
    assert p.base_dir == new.resolve()
    for attr in ("pipeline_dir", "plan_path", "drafts_dir", "approved_dir"):
        assert getattr(p, attr).is_relative_to(new.resolve()), attr
    assert p._rel(p.drafts_dir / "step_1") == ".pipeline/drafts/step_1"
    assert p._rel(p.base_dir) == "."
    assert not (old / ".pipeline").exists()

print("pipeline path checks passed")
```

- [ ] **Step 2: Run it to verify it fails**

Run: `.\venv\Scripts\python.exe C:\Users\VANCAR\AppData\Local\Temp\opencode\check_pipeline_paths.py`
Expected: `AttributeError: 'PipelineOrchestrator' object has no attribute 'set_base_dir'`.

- [ ] **Step 3: Implement `set_base_dir` and `_rel`**

In `pipeline_orchestrator.py`:
- `__init__` sets `self.base_dir` and calls `self.set_base_dir(base_dir)`.
- `set_base_dir()` sets `self.base_dir = Path(path).resolve()` and recalculates `pipeline_dir`, `plan_path`, `drafts_dir`, `approved_dir`.
- `_rel()` returns `path.resolve().relative_to(self.base_dir).as_posix()` or `"."`; fall back to `str(path)` on `ValueError`.
- Change the four `run_agent_step_fn` calls to pass `self._rel(...)`: `self.pipeline_dir`, `step_draft` (twice), `self.base_dir`.
- In the Maker and Checker prompts, replace the absolute `({step_draft})` wording with the relative `self._rel(step_draft)` and add: `Your shell cwd is the workspace root; use this relative path or the absolute path.` Keep the prompt's existing deliverable rules.

In `app.py` `_pipeline_run_agent_step`:
- Resolve `work_dir` against `self.tool_executor.safety.workspace` when `work_subdir` is relative; keep absolute paths as-is.
- Use that resolved path for the `wrote_files` check.

- [ ] **Step 4: Run the check to verify it passes**

Run: `.\venv\Scripts\python.exe C:\Users\VANCAR\AppData\Local\Temp\opencode\check_pipeline_paths.py`
Expected: `pipeline path checks passed`

- [ ] **Step 5: Compile**

Run: `.\venv\Scripts\python.exe -m py_compile pipeline_orchestrator.py app.py`
Expected: no output.

---

### Task 3: AGENT tab workspace section and profile persistence

**Files:**
- Modify: `agent_ui.py:61-72`, `agent_ui.py:179-184`, `agent_ui.py:473-556`
- Modify: `app.py:705-739`, `app.py:2437-2443`, `app.py:2704-2744`, `app.py:1310-1313`
- Test: `C:\Users\VANCAR\AppData\Local\Temp\opencode\check_agent_ui.py`

**Interfaces:**
- Produces: `AgentTabBuilder.__init__(..., on_workspace_change: Optional[Callable[[], None]] = None)`
- Produces: `AgentTabBuilder.get_workspaces(self) -> list[str]`
- Produces: `AgentTabBuilder.get_active_workspace(self) -> str`
- Produces: `AgentTabBuilder.add_workspace(self, path: str) -> bool`
- Produces: `AgentTabBuilder.remove_workspace(self, path: str) -> bool`
- Produces: `AgentTabBuilder.activate_workspace(self, path: str) -> bool`
- Produces: `AgentTabBuilder.set_workspace_controls_enabled(self, enabled: bool) -> None`
- Produces: `App._apply_active_workspace(self) -> None`
- Produces: `App._on_workspace_change(self) -> None`

- [ ] **Step 1: Write the failing Agent-tab check**

Create `C:\Users\VANCAR\AppData\Local\Temp\opencode\check_agent_ui.py`:

```python
import sys, tempfile, tkinter as tk
from pathlib import Path

sys.path.insert(0, r"F:\LOCAL AI")
from agent_ui import AgentTabBuilder

with tempfile.TemporaryDirectory() as td:
    a = Path(td) / "a"; a.mkdir()
    b = Path(td) / "b"; b.mkdir()

    root = tk.Tk(); root.withdraw()
    builder = AgentTabBuilder(
        root,
        base_dir=r"F:\LOCAL AI",
        on_change_callback=lambda: None,
        on_workspace_change=lambda: None,
    )
    assert hasattr(builder, "workspace_list")

    builder.load_from_profile(
        {"workspaces": [str(a), str(b)], "active_workspace": str(b)}
    )
    assert builder.get_workspaces() == [str(a), str(b)]
    assert builder.get_active_workspace() == str(b)

    profile = builder.save_to_profile({})
    assert profile["workspaces"] == [str(a), str(b)]
    assert profile["active_workspace"] == str(b)

    builder.set_workspace_controls_enabled(False)
    assert str(builder.workspace_list.cget("state")) == "disabled"
    builder.set_workspace_controls_enabled(True)
    root.destroy()

print("agent tab checks passed")
```

- [ ] **Step 2: Run it to verify it fails**

Run: `.\venv\Scripts\python.exe C:\Users\VANCAR\AppData\Local\Temp\opencode\check_agent_ui.py`
Expected: `AttributeError` or `TclError` for the missing workspace widgets.

- [ ] **Step 3: Implement the workspace section**

In `agent_ui.py`:
- Add `on_workspace_change` to `__init__` and store it.
- Add `_build_workspace_section()` between mode and tools:
  - `tk.Listbox` height 4, dark colors matching the tab.
  - Buttons `Добавить…` (`filedialog.askdirectory`), `Удалить`, `Сделать активной`.
  - Active-path label under the list.
  - Double-click activates the selected item.
- Internal state `self.workspace_paths: list[str]`, `self.active_workspace: str`.
- `get_workspaces()` / `get_active_workspace()` return copies/values.
- `add_workspace(path)`: resolve, require `is_dir()`, skip duplicates, append, set active if first, refresh, save to the current profile via the app callback, notify.
- `remove_workspace(path)`: remove; if it was active, pick the first remaining or seed the default `BASE_DIR/workspace`; refresh, notify.
- `activate_workspace(path)`: require it is in the list; set active; refresh, notify.
- `_refresh_workspace_list()`: clear and insert each path, prefix the active one with `● `.
- `set_workspace_controls_enabled(bool)`: set `state` on the listbox and buttons.
- `load_from_profile()`: read `workspaces` / `active_workspace`; normalize absolute strings; seed `BASE_DIR/workspace` when empty; ensure active is in the list.
- `save_to_profile()`: write both keys.
- Rename the tools section title to `Права (инструменты)`.

In `app.py`:
- `_load_profiles()`: normalize `workspaces` and `active_workspace` for every entry after `entry.update(item)`.
- `_apply_profile()`: after `agent_tab.load_from_profile(profile)`, call `self._apply_active_workspace()`.
- Add `_apply_active_workspace()`: read the active profile's `active_workspace`; if missing/not a dir, fall back to `BASE_DIR/workspace` (create it), update the profile, call `_save_profiles()`; then `tool_executor.set_workspace(path)`, `pipeline.set_base_dir(path)`, and update the agent tab label **only if `hasattr(self, "agent_tab")`** (the first `_apply_profile(initial=True)` runs before the AGENT tab is built).
- Add `_on_workspace_change()`: if `_busy()` return; save `agent_tab.save_to_profile(self._profile(self.active))`, `_save_profiles()`, then `_apply_active_workspace()`.
- Pass `on_workspace_change=self._on_workspace_change` when constructing `AgentTabBuilder`.
- After the `AgentTabBuilder` is created (around `app.py:1121`), call `self._apply_active_workspace()` once so the profile's external workspace is applied to the tool executor and pipeline.
- `on_profile_change()`: save the agent tab into the current profile before `_apply_profile(choice)`.
- `on_new_profile()`: copy `workspaces` / `active_workspace` from the current profile into the new profile.

- [ ] **Step 4: Run the check to verify it passes**

Run: `.\venv\Scripts\python.exe C:\Users\VANCAR\AppData\Local\Temp\opencode\check_agent_ui.py`
Expected: `agent tab checks passed`

- [ ] **Step 5: Compile**

Run: `.\venv\Scripts\python.exe -m py_compile agent_ui.py app.py`
Expected: no output.

---

### Task 4: Agent start validation, prompt path, and control locking

**Files:**
- Modify: `app.py:174-190` (`AGENT_SYSTEM_PROMPT`), `app.py:3320-3326`, `app.py:3094-3110` (`_start_generation`), queue handlers for `gen_done` / `gen_error`
- Test: `C:\Users\VANCAR\AppData\Local\Temp\opencode\check_agent_prompt.py`

**Interfaces:**
- Consumes: `ToolExecutor.safety.workspace`, `App._apply_active_workspace()`.
- Produces: start-time validation and prompt line; no new public API.

- [ ] **Step 1: Write the failing prompt check**

Create `C:\Users\VANCAR\AppData\Local\Temp\opencode\check_agent_prompt.py`:

```python
import sys, tempfile
from pathlib import Path
from unittest import mock

sys.path.insert(0, r"F:\LOCAL AI")
import app as app_module

a = app_module.App()
a.withdraw()
a.update()

class _NoThread:
    def __init__(self, *args, **kwargs):
        pass
    def start(self):
        pass

try:
    with tempfile.TemporaryDirectory() as td:
        missing = Path(td) / "gone"
        profile = a._profile(a.active)
        profile["agent_mode"] = True
        profile["active_workspace"] = str(missing)
        before = len(a.bubbles)
        with mock.patch.object(app_module.threading, "Thread", _NoThread):
            with mock.patch.object(app_module.messagebox, "showerror") as err:
                a._start_generation([], "", {}, a.active, a.active, "")
        assert err.called, "missing workspace was not reported"
        assert len(a.bubbles) == before, "bubble added despite invalid workspace"
        assert not a.agent_busy

        ws = Path(td) / "ws"
        ws.mkdir()
        a.tool_executor.set_workspace(ws)
        prompt = a._build_agent_system_prompt(a._profile(a.active))
        assert str(ws.resolve()) in prompt
        assert "outside it are rejected" in prompt
finally:
    a._on_close()

print("agent prompt/start checks passed")
```

- [ ] **Step 2: Run it to verify it fails**

Run: `.\venv\Scripts\python.exe C:\Users\VANCAR\AppData\Local\Temp\opencode\check_agent_prompt.py`
Expected: `AssertionError: missing workspace was not reported`.

- [ ] **Step 3: Implement validation and prompt**

In `app.py`:
- Change `AGENT_SYSTEM_PROMPT` rule 4 from the literal `"workspace"` to `"the agent workspace root"`.
- `_build_agent_system_prompt()`: append
  `f"\n\nWorkspace root: {self.tool_executor.safety.workspace}. All relative paths are resolved against it; paths outside it are rejected."`
- `_start_generation()`: before setting `agent_busy` / adding the placeholder bubble, if the profile has `agent_mode` enabled, read `active_workspace`; if it is not a directory, show `messagebox.showerror` on the Tk thread and return (normal chat keeps working).
- On successful agent start: `self.agent_tab.set_workspace_controls_enabled(False)`.
- In the `gen_done` and `gen_error` queue handlers: `self.agent_tab.set_workspace_controls_enabled(True)`.

- [ ] **Step 4: Compile and lazy-import check**

Run: `.\venv\Scripts\python.exe -m py_compile app.py`
Run: `.\venv\Scripts\python.exe -c "import app, sys; print('llama_cpp' in sys.modules)"`
Expected: `False`.

---

### Task 5: Chat history buttons and smart cleanup

**Files:**
- Modify: `app.py:1180-1210` (attach row), `app.py:3553-3684` (menu + cleanup methods), `app.py:390-398` (`ChatDB` helpers if needed)
- Test: `C:\Users\VANCAR\AppData\Local\Temp\opencode\check_smart_cleanup.py`

**Interfaces:**
- Produces: `_smart_cleanup_payload(rows: list[tuple[str, str]]) -> list[dict] | None`
- Produces: `App.on_smart_cleanup(self) -> None`

- [ ] **Step 1: Write the failing cleanup check**

Create `C:\Users\VANCAR\AppData\Local\Temp\opencode\check_smart_cleanup.py`:

```python
import sys, tempfile
from pathlib import Path

sys.path.insert(0, r"F:\LOCAL AI")
from app import ChatDB, _smart_cleanup_payload

rows = [
    ("user", "old question"),
    ("assistant", "old answer"),
    ("tool", "[Сжатая память диалога]\n- важный факт"),
    ("user", "new question"),
    ("assistant", "new answer"),
]
payload = _smart_cleanup_payload(rows)
assert payload == [
    {"role": "tool", "content": "[Сжатая память диалога]\n- важный факт"},
    {"role": "user", "content": "new question"},
    {"role": "assistant", "content": "new answer"},
], payload

assert _smart_cleanup_payload([("user", "q"), ("assistant", "a")]) is None
assert _smart_cleanup_payload([("user", "q")]) is None

with tempfile.TemporaryDirectory() as td:
    db = ChatDB(Path(td) / "chat.db")
    sid = db.create_session("test")
    for role, content in rows:
        db.add_message(sid, role, content)
    payload = _smart_cleanup_payload(
        [(r[0], r[1]) for r in db.load_messages(sid)]
    )
    db.replace_messages(sid, payload)
    saved = db.load_messages(sid)
    assert saved[0][0] == "tool"
    assert saved[-1] == ("assistant", "new answer")

print("smart cleanup checks passed")
```

- [ ] **Step 2: Run it to verify it fails**

Run: `.\venv\Scripts\python.exe C:\Users\VANCAR\AppData\Local\Temp\opencode\check_smart_cleanup.py`
Expected: `ImportError` for `_smart_cleanup_payload`.

- [ ] **Step 3: Implement the helper and the button**

In `app.py` (module level, above `App`):
- `_smart_cleanup_payload(rows)` implements the algorithm from the spec:
  - `None` when fewer than 3 rows.
  - Find the last `assistant`; `None` if absent.
  - Cut at the last `user` at or before it (or at the assistant).
  - Keep the most recent `[Сжатая память диалога]` row before the cut as `{"role": "tool", ...}`.
  - Return `[summary?] + tail` as dicts.

In `App`:
- Remove `_open_compact_menu()`, `on_keep_last_two()`, `on_delete_last_exchange()`, `self.compact_btn` and its `_lockable` entry.
- Add a `history_row` at grid row 3 (move `input_frame` to row 4; keep `stats_row` at 5) with two equal-width buttons:
  - `Компактизация` → `self.on_compact_history`
  - `Умная очистка` → `self.on_smart_cleanup`
- `on_smart_cleanup()`: `_busy()` guard; `rows = self.db.load_messages(self.current_session)`; `payload = _smart_cleanup_payload([(r[0], r[1]) for r in rows])`; if `payload is None` and `len(rows) > 2`, fall back to `trim_messages(session, 2)`; otherwise `replace_messages`; reload and refresh tabs; status message.
- Add both buttons to `_lockable`.

- [ ] **Step 4: Run the check to verify it passes**

Run: `.\venv\Scripts\python.exe C:\Users\VANCAR\AppData\Local\Temp\opencode\check_smart_cleanup.py`
Expected: `smart cleanup checks passed`

- [ ] **Step 5: Compile**

Run: `.\venv\Scripts\python.exe -m py_compile app.py`
Expected: no output.

---

### Task 6: Full verification and handoff

**Files:**
- Modify: `HANDOFF.md`
- Test: `C:\Users\VANCAR\AppData\Local\Temp\opencode\check_gui_smoke.py`

- [ ] **Step 1: Compile everything**

Run:
`.\venv\Scripts\python.exe -m py_compile app.py engine.py rag.py agent_tools.py agent_loop.py safety_guard.py agent_ui.py pipeline_orchestrator.py`
Expected: no output.

- [ ] **Step 2: Lazy import check**

Run: `.\venv\Scripts\python.exe -c "import app, sys; print('llama_cpp' in sys.modules)"`
Expected: `False`.

- [ ] **Step 3: GUI smoke**

Create `C:\Users\VANCAR\AppData\Local\Temp\opencode\check_gui_smoke.py`:

```python
import sys, tempfile
from pathlib import Path

sys.path.insert(0, r"F:\LOCAL AI")
import app as app_module

with tempfile.TemporaryDirectory() as td:
    ws = Path(td) / "ws"; ws.mkdir()
    a = app_module.App()
    a.withdraw()
    a.update()

    a.tool_executor.set_workspace(ws)
    a.pipeline.set_base_dir(ws)
    assert a.tool_executor.safety.workspace == ws.resolve()
    assert a.pipeline.base_dir == ws.resolve()

    prompt = a._build_agent_system_prompt(a._profile(a.active))
    assert str(ws.resolve()) in prompt

    a._add_bubble("assistant", "тест")
    a.update()
    a._on_close()
print("gui smoke passed")
```

Run: `.\venv\Scripts\python.exe C:\Users\VANCAR\AppData\Local\Temp\opencode\check_gui_smoke.py`
Expected: `gui smoke passed`.

- [ ] **Step 4: Manual checks**

- Add a temp folder in AGENT → «Рабочие папки», make it active, save the profile, switch profiles and back; the folder is still there.
- Run a small agent task (`write_file` a test file) and confirm it appears only in the active folder.
- Delete/rename the active folder, try to start the agent: a message appears and no bubble is added.
- Create a chat with several exchanges, run «Компактизация», then «Умная очистка»; the summary and last exchange remain.
- Start an agent run and confirm the workspace buttons are disabled until it finishes.

- [ ] **Step 5: Update `HANDOFF.md`**

Add a 2026-12-03 section with:
- Done: instance sandbox, per-profile workspaces, pipeline path recalculation, chat buttons.
- Next: none.
- Do not touch: lazy `llama_cpp`, worker/Tk boundary, `profiles.json` unknown keys.
- Build & run: `START_AI_MODEL.bat`, `.\venv\Scripts\python.exe app.py`.
- Known pitfalls: pipeline derived paths must be recalculated; summary is stored as `role="tool"` but loaded as assistant.
