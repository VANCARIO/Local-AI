# Agent Workspaces + Chat History Buttons — Design

Date: 2026-12-03
Status: draft for user approval
Project: `F:\LOCAL AI` (CustomTkinter desktop app, Python 3.11)

## Intent

Agents must work the way a coding agent works in OpenCode: the operator points at one
or more real project folders ("workshops"), picks the active one, and the agent reads,
writes and runs Python only inside it. Nothing may be created anywhere else on the PC.
The AGENT tab is the single place for agent permissions and workspace settings.
The chat gets two explicit history buttons: **Компактизация** (AI summary) and
**Умная очистка** (trim old raw messages, keep the summary and the last exchange).

## Goals

- G1. AGENT tab gets a "Рабочие папки" section: list of workspace roots, add via folder
  picker, remove, mark one as active.
- G2. A profile can hold several workspaces; the active workspace is used by the agent
  and by the pipeline.
- G3. Every agent filesystem operation is confined to the active workspace. Absolute
  paths and `..` escapes outside it are rejected exactly as today.
- G4. The agent system prompt contains the absolute active workspace path. `run_python`
  runs with `cwd` = active workspace; temp scripts and backup copies live in
  `<active_workspace>/.agent_tmp`.
- G5. Chat buttons:
  - **Компактизация** — existing AI summary of older messages, last two messages kept.
  - **Умная очистка** — delete older raw messages, keep `[Сжатая память диалога]` if
    present plus the last user message and everything after it (the last exchange).
  - **Удалить чат** — existing behavior, unchanged.
- G6. Permissions stay the existing per-tool checkboxes in the AGENT tab; the section
  is renamed "Права (инструменты)". No new permission model.

## Non-goals

- No network access and no new tools.
- No roaming outside the active workspace; a project must be placed inside a workspace.
- No backup/snapshot of external project trees. The existing `backup_on_write` hook
  copies into the active workspace's `.agent_tmp/backup`.
- No change to the Maker/Checker pipeline protocol, prompts or step count.
- No EXE build.

## Current state (verified in code)

- `safety_guard.py`: `WORKSPACE_DIR = BASE_DIR / "workspace"`; module-level
  `resolve_workspace_path()` and `relative_to_workspace()` are hardcoded to it.
  `SafetyGuard` stores `self.workspace` but `resolve()`/`relative()` ignore it.
- `agent_tools.py`: `ToolExecutor.__init__` calls `ensure_workspace()`; `_resolve()` and
  `_label()` call the module-level functions. `_run_python` uses `WORKSPACE_DIR` for
  `cwd`, temp dir and script path; `_write_file` uses `WORKSPACE_DIR / ".agent_tmp" /
  "backup"` for the `backup_on_write` hook.
- `app.py`: `ToolExecutor(...)` is created once in `App.__init__`.
  `PipelineOrchestrator(base_dir=BASE_DIR / "workspace", ...)`. `_apply_profile()` calls
  `agent_tab.load_from_profile(profile)` but does not touch the workspace.
  `_build_agent_system_prompt()` uses the static `AGENT_SYSTEM_PROMPT` that says the
  sandbox is `"workspace"`.
- `agent_ui.py`: sections are Режим, Инструменты, Скиллы, Хуки, Конвейер.
  `save_to_profile()` / `load_from_profile()` persist agent settings per profile.
- `profiles.json` shape: `{"active": "...", "profiles": [...]}`; writes use temp file +
  `os.replace`.
- Chat history: SQLite. Compaction stores a `role="tool"` message whose content starts
  with `[Сжатая память диалога]`, then the last two messages. `db.trim_messages()` and
  `db.delete_last_exchange()` exist.
- Chat input area: attach row (`Файл…`, `Очистить файлы`, `Сжать / Очистить`,
  `attach_label`), input frame, stats row. `Сжать / Очистить` opens a three-item menu.

## Approaches considered

- **A. Configurable workspace roots list (chosen).** Real folders anywhere on disk,
  several per profile, active one selected. Requires making the sandbox root
  instance-based. Best match to the request.
- **B. One configurable path field.** Simpler, but only one folder; rejected.
- **C. Subfolders inside `BASE_DIR/workspace`.** Safest and cheapest, but projects would
  have to be copied into the app folder; rejected because the operator wants to point at
  existing project folders.

## Design

### 1. Data model (per profile)

Add to each profile in `profiles.json`:

```json
"workspaces": ["F:\\Projects\\alpha", "F:\\Projects\\beta"],
"active_workspace": "F:\\Projects\\alpha"
```

Rules:
- Missing/empty `workspaces` → seed with `str(BASE_DIR / "workspace")`.
- `active_workspace` must be one of `workspaces`; otherwise use the first entry.
- Paths are stored as absolute strings, normalized with `Path(...).resolve()`.
- Unknown profile keys are preserved (AGENTS invariant 9).
- `_load_profiles()` normalizes both keys for every profile (old profiles included).
- `on_new_profile()` copies `workspaces` and `active_workspace` from the current
  profile, so a new profile starts with the same workshop instead of none.
- Workspace add/remove/activate saves the current profile immediately
  (`agent_tab.save_to_profile(profile)` + `_save_profiles()`), so switching profiles
  cannot lose the list.
- Per-profile (not global) because agent mode, tools, hooks and pipeline settings are
  already per profile; switching profile switches the workshop.

### 2. Safety refactor

`SafetyGuard` becomes the single source of truth:

- `SafetyGuard(engine=None, workspace=None)` keeps `self.workspace` resolved and creates
  only that root if missing. It never creates `BASE_DIR/workspace` while an external
  workspace is active.
- Add `SafetyGuard.resolve(path)` and `SafetyGuard.relative(path)` that use
  `self.workspace` (same checks as today: relative paths join the root; absolute paths
  must resolve inside the root; symlinks resolved).
- Keep module-level `resolve_workspace_path()` / `relative_to_workspace()` as thin
  wrappers over the default `WORKSPACE_DIR` for backward compatibility. No tool code may
  call them after this change.
- `ToolExecutor._resolve()` → `self.safety.resolve()`; `_label()` →
  `self.safety.relative()`.
- `ToolExecutor.__init__` no longer calls `ensure_workspace()` unconditionally; `App`
  passes a `SafetyGuard` whose root is the active workspace (profiles are loaded before
  the executor is built).
- `ToolExecutor.set_workspace(path)`: validate that the directory exists (do not create
  it), update `self.safety.workspace`, return the resolved path. On failure raise and
  keep the previous root. Called only while the agent is idle.
- Replace `WORKSPACE_DIR` uses in `_run_python` and `_write_file` with
  `self.safety.workspace`.

### 3. AGENT tab UI (`agent_ui.py`)

New section "Рабочие папки", placed between "Режим" and "Инструменты":

- `tk.Listbox` (height 4) showing workspace paths; the active one prefixed with `● `.
- Buttons: `Добавить…` (`filedialog.askdirectory`), `Удалить`, `Сделать активной`.
- A small label with the active path, truncated to fit.
- Double-click on an item also makes it active.
- `load_from_profile()` reads `workspaces` / `active_workspace` (with defaults).
- `save_to_profile()` writes them back as absolute strings.
- Add a separate `on_workspace_change` callback; only add/remove/activate call it.
  `on_change_callback` keeps firing for tools/skills/hooks/pipeline as before.
- Add `set_workspace_controls_enabled(bool)`: App disables the listbox and the three
  buttons while the agent runs, so a workspace cannot change mid-run.
- Rename section "Инструменты" → "Права (инструменты)"; checkboxes and tool vars are
  unchanged.

### 4. App wiring (`app.py`)

- `_apply_profile()`: after `agent_tab.load_from_profile(profile)`, call
  `self._apply_active_workspace()`.
- `_apply_active_workspace()`: resolve the profile's active workspace; if it is missing
  or not a directory, fall back to `BASE_DIR/workspace` (create the default if needed),
  write the fallback into the profile, and show a status warning. Then call
  `tool_executor.set_workspace(path)`, `pipeline.set_base_dir(path)` and update the
  active-path label.
- Workspace change: `AgentTabBuilder` calls `on_workspace_change`; App checks
  `agent_busy`. If idle: apply, save the current profile and call `_save_profiles()`.
  If busy: ignore (the controls are disabled, so this is a safety net).
- `on_profile_change()`: call `agent_tab.save_to_profile(self._profile(self.active))`
  before switching, so pending workspace edits persist.
- `on_new_profile()`: copy `workspaces` / `active_workspace` from the current profile.
- `_load_profiles()`: normalize both keys for every profile (old files included).
- Agent start: `_start_generation()` validates the active workspace on the Tk thread
  before spawning `_generate_worker`; if invalid, show a messagebox and return without
  adding a bubble or setting `agent_busy`. Worker threads never show dialogs.
- `_build_agent_system_prompt()`: append a line with the absolute workspace path:
  `Workspace root: <path>. All relative paths are resolved against it; paths outside it
  are rejected.` Make the static `AGENT_SYSTEM_PROMPT` wording neutral ("the agent
  workspace") instead of the literal `"workspace"`.
- Pipeline: `PipelineOrchestrator.set_base_dir(path)` recalculates `pipeline_dir`,
  `plan_path`, `drafts_dir` and `approved_dir` (they are computed once in `__init__`).
  Call it on workspace change and before each pipeline run.
- Pipeline `work_subdir`: pass a path relative to the workspace root
  (`step_draft.relative_to(base_dir)`, `"."` for final assembly) instead of an absolute
  path. `_pipeline_run_agent_step` resolves `workspace_root / work_subdir` for the
  `wrote_files` check. Tools keep resolving relative paths against the root; the prompt
  tells the agent the step folder relative to the root.
- Skills and the CpsAI snapshot stay app-level under `BASE_DIR/workspace` (agent
  capabilities and app backups, not project files). This is intentional; no skills
  rescan is needed on workspace change.
- `ToolExecutor` stays long-lived; workspace switching updates it in place.

### 5. Chat history buttons (`app.py`)

- Remove the `Сжать / Очистить` menu button and `_open_compact_menu()`; remove the now
  orphaned `on_keep_last_two()` and `on_delete_last_exchange()` (their actions are
  replaced by «Умная очистка»; no button calls them anymore).
- Add a new row under the attach row with two equal-width buttons:
  - `Компактизация` → `on_compact_history()` (existing behavior).
  - `Умная очистка` → new `on_smart_cleanup()`.
- `on_smart_cleanup()` works on DB rows, not `self.history` (the loader converts the
  `tool` summary row into an `assistant` entry, so `self.history` cannot see it):
  1. Refuse if `_busy()`.
  2. `rows = db.load_messages(session_id)`; if `len(rows) <= 2`, status "Чистить нечего".
  3. Find the last row with `role == "assistant"`. If none, fall back to
     `db.trim_messages(session_id, 2)` and return.
  4. Cut point = the last row with `role == "user"` at or before that assistant row;
     if none, cut at the assistant row. `tail = rows[cut:]`.
  5. Find the most recent row before the cut whose content starts with
     `[Сжатая память диалога]` (it is stored with `role="tool"`). Keep it first.
  6. Persist with `db.replace_messages(session_id, [{"role": "tool", "content": summary}] + tail)`,
     preserving the original roles of the tail rows. Reload the chat and refresh tabs.
  7. Status: "История очищена, память сохранена" (or "без сводки").
- `on_new_chat()` stays as the existing "Новый чат" control; there is no separate
  delete-chat button in the current UI, so none is added.
- `_lockable` includes both new buttons; disabled while busy.
- Both buttons work without a loaded model (pure DB operations); compaction still
  requires a loaded model.

### 6. Error handling

- `set_workspace()` never creates a missing folder; it raises and keeps the previous
  root. Creation happens only for the default workspace during startup fallback.
- Profile load: missing/invalid active workspace → fall back to `BASE_DIR/workspace`,
  persist the fallback, warn in the status bar.
- Agent start: if the active workspace disappeared after load (deleted/renamed), block
  the run on the Tk thread with a readable message; do not silently write into the
  default workspace.
- Workspace with no write permission → tool returns an error to the model; no crash.
- `profiles.json` writes keep the temp-file + `os.replace` pattern.
- Any path resolution failure raises `SandboxViolation`, which the tool layer turns into
  an `Error:` string for the model.

### 7. Verification plan

- `py_compile` on `app.py`, `agent_ui.py`, `agent_tools.py`, `safety_guard.py`,
  `pipeline_orchestrator.py`.
- `import app`; assert `llama_cpp` is not in `sys.modules`.
- Sandbox checks with a temp root: relative path resolves inside; `..` and absolute
  paths outside raise `SandboxViolation`; `relative()` returns a POSIX label.
- `ToolExecutor` with a temp workspace: `write_file`, `read_file`, `list_dir`,
  `search_text` touch only that root; `run_python` cwd is the root and its temp script
  is under `<root>/.agent_tmp`.
- GUI smoke: AGENT tab has the workspace section; add/remove/activate works;
  `save_to_profile` → `load_from_profile` round-trips; active path label updates;
  workspace list survives a profile switch.
- Chat: create a real session in a temp DB with a `tool` summary row + user/assistant
  rows; smart cleanup keeps the summary (still `role="tool"`) and the last exchange;
  reload shows the same; compaction path unchanged; buttons disabled while busy.
- Pipeline: point `base_dir` at a temp workspace and run one step; assert
  `plan.json`, `drafts/` and `approved/` appear under the new root and no `.pipeline`
  appears in `BASE_DIR/workspace`.
- Invalid workspace: delete/rename the active folder, try to start an agent; assert the
  run is blocked with a message, no bubble is added and `agent_busy` stays false.
- Isolation: with an external workspace active, run `write_file` and `run_python`;
  assert nothing is created in `BASE_DIR/workspace` and `backup_on_write` lands in
  `<active>/.agent_tmp/backup`.
- Workspace controls are disabled while the agent runs and re-enabled after stop/error.
- Manual end-to-end: point a profile at a temp folder, run a write-file agent task,
  confirm the file appears only there and nothing appears in `BASE_DIR/workspace`.

## Decisions left to the builder

- Exact listbox styling (ttk vs tk) consistent with the tab.
- Whether `Добавить…` allows a non-existent path (folder picker returns existing only).
- Wording of the workspace line in the system prompt.
- Whether the workspace list is also shown in the pipeline section (not required).

## Backups / handoff

- Backup to `backups/agent-workspaces-20261203/` before edits.
- Update `HANDOFF.md` when done (Done / Next / Do not touch / Build & run / Known
  pitfalls).
