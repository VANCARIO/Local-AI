"""agent_tools.py — stateful ToolExecutor with instant process kill.

Module B of the Controlled ReAct Agent Loop (spec v2.1).

The executor owns:
* tool schemas / prompt descriptions (whitelist friendly),
* the traffic-light check (RED is refused here, YELLOW is gated by the
  orchestrator via the ``approved`` flag),
* every filesystem operation, confined to ``workspace``,
* ``run_python`` subprocess tracking so that ``kill_active()`` can unblock a
  running ``communicate()`` immediately when STOP AGENT is pressed.

No Tkinter imports: safe to call from worker threads.
"""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import uuid
from pathlib import Path

from safety_guard import (
    PERMISSION_RED,
    PERMISSION_YELLOW,
    SandboxViolation,
    SafetyGuard,
    WORKSPACE_DIR,
    ensure_workspace,
    is_forbidden_command,
    permission_for,
    relative_to_workspace,
    resolve_workspace_path,
    truncate_tool_output,
)

__all__ = ["ToolExecutor", "TOOL_DEFINITIONS"]

CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

RUN_TIMEOUT_SECONDS = 15
MAX_READ_BYTES = 1024 * 1024          # 1 MB per read_file
MAX_WRITE_BYTES = 4 * 1024 * 1024      # 4 MB per write_file
MAX_LIST_ENTRIES = 400
MAX_SEARCH_RESULTS = 60
SEARCH_FILE_BYTES = 1024 * 1024
SEARCH_MAX_FILES = 2000

SKIP_DIRS = {
    ".git", ".hg", ".svn", "__pycache__", ".mypy_cache", ".pytest_cache",
    ".venv", "venv", "env", "node_modules", ".agent_tmp",
}

TOOL_DEFINITIONS = {
    "list_dir": {
        "permission": "GREEN",
        "description": "List files and folders in a workspace directory.",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "Workspace-relative directory, default '.'.",
                }
            },
            "required": [],
        },
    },
    "read_file": {
        "permission": "GREEN",
        "description": "Read a UTF-8 text file from the workspace.",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "Workspace-relative file path.",
                }
            },
            "required": ["path"],
        },
    },
    "search_text": {
        "permission": "GREEN",
        "description": "Case-insensitive text search inside workspace files.",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Text to find."},
                "path": {
                    "type": "string",
                    "description": "Workspace-relative file or directory, default '.'.",
                },
            },
            "required": ["query"],
        },
    },
    "write_file": {
        "permission": "YELLOW",
        "description": "Create or overwrite a text file in the workspace.",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "Workspace-relative file path.",
                },
                "content": {"type": "string", "description": "Full file content."},
            },
            "required": ["path", "content"],
        },
    },
    "delete_file": {
        "permission": "YELLOW",
        "description": "Delete a single file from the workspace.",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "Workspace-relative file path.",
                }
            },
            "required": ["path"],
        },
    },
    "run_python": {
        "permission": "YELLOW",
        "description": "Run a Python script inside the workspace (15s limit).",
        "parameters": {
            "type": "object",
            "properties": {
                "code": {"type": "string", "description": "Python source code."}
            },
            "required": ["code"],
        },
    },
}

PARAM_NAMES = {
    name: set(definition["parameters"]["properties"])
    for name, definition in TOOL_DEFINITIONS.items()
}


def _format_size(size: int) -> str:
    if size < 1024:
        return f"{size} B"
    if size < 1024 * 1024:
        return f"{size / 1024:.1f} KB"
    return f"{size / (1024 * 1024):.1f} MB"


class ToolExecutor:
    """Stateful owner of tool schemas, handlers and the active subprocess."""

    def __init__(self, engine=None, safety: SafetyGuard | None = None):
        ensure_workspace()
        self.engine = engine
        self.safety = safety or SafetyGuard(engine=engine)
        self.active_process: subprocess.Popen | None = None
        self._proc_lock = threading.Lock()
        self._handlers = {
            "list_dir": self._list_dir,
            "read_file": self._read_file,
            "search_text": self._search_text,
            "write_file": self._write_file,
            "delete_file": self._delete_file,
            "run_python": self._run_python,
        }

    # ------------------------------------------------------------------ api
    def set_engine(self, engine) -> None:
        """Attach / replace the model engine used for token counting."""
        self.engine = engine
        self.safety.engine = engine

    def permission(self, tool_name: str) -> str:
        return permission_for(tool_name)

    def is_active(self) -> bool:
        with self._proc_lock:
            proc = self.active_process
        return proc is not None and proc.poll() is None

    def kill_active(self) -> None:
        """Kill the tracked subprocess and its whole tree (non-blocking)."""
        with self._proc_lock:
            proc = self.active_process
            self.active_process = None
        if proc is None:
            return
        if proc.poll() is None:
            try:
                proc.kill()
            except OSError:
                pass
        try:
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=CREATE_NO_WINDOW,
                timeout=10,
            )
        except (OSError, subprocess.SubprocessError):
            pass

    def get_schemas(self, enabled: list[str] | tuple[str, ...] | None = None) -> list[dict]:
        """Return JSON schemas, filtered by the profile whitelist."""
        names = self.tool_names(enabled)
        result = []
        for name in names:
            definition = TOOL_DEFINITIONS[name]
            result.append({
                "name": name,
                "permission": definition["permission"],
                "description": definition["description"],
                "parameters": definition["parameters"],
            })
        return result

    def get_prompt_block(self, enabled: list[str] | tuple[str, ...] | None = None) -> str:
        """Compact tool catalogue for the system prompt (whitelisted only)."""
        lines = []
        for index, schema in enumerate(self.get_schemas(enabled), start=1):
            lines.append(
                f'{index}. {schema["name"]} ({schema["permission"]}) - '
                f'{schema["description"]}'
            )
            lines.append(f'   arguments: {schema["parameters"]}')
        return "\n".join(lines)

    def tool_names(self, enabled: list[str] | tuple[str, ...] | None = None) -> list[str]:
        names = [name for name in TOOL_DEFINITIONS if self.permission(name) != PERMISSION_RED]
        if enabled is None:
            return names
        allowed = {str(name).strip() for name in enabled}
        return [name for name in names if name in allowed]

    def execute(self, tool_name: str, arguments: dict | None = None, approved: bool = True) -> str:
        """Run one tool and return its (token-truncated) textual result."""
        name = (tool_name or "").strip()
        permission = permission_for(name)
        if permission == PERMISSION_RED:
            return f"Error: Tool '{name}' is blocked by the safety policy."
        handler = self._handlers.get(name)
        if handler is None:
            return f"Error: Unknown tool '{name}'."

        if permission == PERMISSION_YELLOW and not approved:
            return "ABORTED: User denied permission."

        raw_args = arguments if isinstance(arguments, dict) else {}
        allowed = PARAM_NAMES.get(name, set())
        kwargs = {key: value for key, value in raw_args.items() if key in allowed}

        try:
            result = handler(**kwargs)
        except SandboxViolation as exc:
            return f"Error: {exc}"
        except TypeError as exc:
            return f"Error: bad arguments for '{name}': {exc}"
        except Exception as exc:  # noqa: BLE001 - tool errors must reach the model
            return f"Error: {name} failed: {exc}"

        return truncate_tool_output(str(result), self.engine)

    # -------------------------------------------------------------- helpers
    def _resolve(self, path: str | Path) -> Path:
        return resolve_workspace_path(path)

    def _label(self, path: Path) -> str:
        return relative_to_workspace(path)

    # --------------------------------------------------------------- tools
    def _list_dir(self, path: str = ".") -> str:
        target = self._resolve(path)
        label = self._label(target)
        if not target.exists():
            return f"Error: Path not found: {label}"
        if target.is_file():
            stat = target.stat()
            return f"File: {label} ({_format_size(stat.st_size)})"

        entries = sorted(
            target.iterdir(),
            key=lambda item: (not item.is_dir(), item.name.lower()),
        )
        lines = [f"Directory: {label}"]
        for index, entry in enumerate(entries):
            if index >= MAX_LIST_ENTRIES:
                lines.append(f"... ({len(entries) - MAX_LIST_ENTRIES} more entries omitted)")
                break
            if entry.is_dir():
                lines.append(f"[dir]  {entry.name}")
            else:
                try:
                    size = _format_size(entry.stat().st_size)
                except OSError:
                    size = "?"
                lines.append(f"[file] {entry.name}  ({size})")
        if not entries:
            lines.append("(empty)")
        else:
            lines.append(f"{len(entries)} entries")
        return "\n".join(lines)

    def _read_file(self, path: str = "") -> str:
        if not str(path or "").strip():
            return "Error: 'path' is required."
        target = self._resolve(path)
        label = self._label(target)
        if not target.exists():
            return f"Error: File not found: {label}"
        if target.is_dir():
            return f"Error: '{label}' is a directory, not a file."
        try:
            size = target.stat().st_size
        except OSError as exc:
            return f"Error: cannot stat '{label}': {exc}"
        if size > MAX_READ_BYTES:
            return (
                f"Error: File too large ({_format_size(size)}). "
                f"Limit is {_format_size(MAX_READ_BYTES)}."
            )
        try:
            data = target.read_bytes()
        except OSError as exc:
            return f"Error: cannot read '{label}': {exc}"
        if b"\x00" in data[:8192]:
            return f"Error: '{label}' looks like a binary file."
        text = data.decode("utf-8", errors="replace")
        return f"File: {label} ({_format_size(size)})\n{text}"

    def _search_text(self, query: str = "", path: str = ".") -> str:
        needle = str(query or "").strip()
        if not needle:
            return "Error: 'query' is required."
        target = self._resolve(path)
        label = self._label(target)
        if not target.exists():
            return f"Error: Path not found: {label}"

        needle_lower = needle.lower()
        results: list[str] = []
        scanned = 0

        def scan_file(file_path: Path) -> bool:
            nonlocal scanned
            scanned += 1
            try:
                if file_path.stat().st_size > SEARCH_FILE_BYTES:
                    return False
                data = file_path.read_bytes()
            except OSError:
                return False
            if b"\x00" in data[:2048]:
                return False
            text = data.decode("utf-8", errors="replace")
            file_label = self._label(file_path)
            for number, line in enumerate(text.splitlines(), start=1):
                if needle_lower in line.lower():
                    snippet = line.strip()
                    if len(snippet) > 200:
                        snippet = snippet[:200] + "..."
                    results.append(f"{file_label}:{number}: {snippet}")
                    if len(results) >= MAX_SEARCH_RESULTS:
                        return True
            return False

        if target.is_file():
            scan_file(target)
        else:
            for root, dirs, files in os.walk(target):
                dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not d.startswith(".")]
                for file_name in files:
                    if scanned >= SEARCH_MAX_FILES:
                        break
                    if scan_file(Path(root) / file_name):
                        break
                if len(results) >= MAX_SEARCH_RESULTS or scanned >= SEARCH_MAX_FILES:
                    break

        if not results:
            return f"No matches for '{needle}' in {label}."
        header = f"Found {len(results)} match(es) for '{needle}' in {label}:"
        return "\n".join([header, *results])

    def _write_file(self, path: str = "", content: str = "") -> str:
        if not str(path or "").strip():
            return "Error: 'path' is required."
        target = self._resolve(path)
        label = self._label(target)
        if target.is_dir():
            return f"Error: '{label}' is a directory."
        payload = content if isinstance(content, str) else str(content)
        raw = payload.encode("utf-8")
        if len(raw) > MAX_WRITE_BYTES:
            return (
                f"Error: Content too large ({_format_size(len(raw))}). "
                f"Limit is {_format_size(MAX_WRITE_BYTES)}."
            )
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(raw)
        except OSError as exc:
            return f"Error: cannot write '{label}': {exc}"
        lines = payload.count("\n") + 1 if payload else 0
        return f"OK: wrote {_format_size(len(raw))} to {label} ({lines} lines)."

    def _delete_file(self, path: str = "") -> str:
        if not str(path or "").strip():
            return "Error: 'path' is required."
        target = self._resolve(path)
        label = self._label(target)
        if not target.exists():
            return f"Error: File not found: {label}"
        if target.is_dir():
            return f"Error: '{label}' is a directory. delete_file works on files only."
        try:
            target.unlink()
        except OSError as exc:
            return f"Error: cannot delete '{label}': {exc}"
        return f"OK: deleted {label}."

    def _run_python(self, code: str = "") -> str:
        source = code if isinstance(code, str) else str(code)
        if not source.strip():
            return "Error: 'code' is required."
        forbidden = is_forbidden_command(source)
        if forbidden:
            return f"Error: Blocked by safety policy (forbidden command: {forbidden})."

        tmp_dir = WORKSPACE_DIR / ".agent_tmp"
        tmp_dir.mkdir(parents=True, exist_ok=True)
        script_path = tmp_dir / f"run_{uuid.uuid4().hex[:8]}.py"

        env = os.environ.copy()
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUNBUFFERED"] = "1"
        env.pop("PYTHONSTARTUP", None)

        try:
            script_path.write_text(source, encoding="utf-8")
        except OSError as exc:
            return f"Error: cannot prepare script: {exc}"

        proc = None
        try:
            proc = subprocess.Popen(
                [sys.executable, "-u", str(script_path)],
                cwd=str(WORKSPACE_DIR),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                creationflags=CREATE_NO_WINDOW,
                env=env,
            )
            with self._proc_lock:
                self.active_process = proc
            stdout, stderr = proc.communicate(timeout=RUN_TIMEOUT_SECONDS)
        except subprocess.TimeoutExpired:
            self.kill_active()
            return "Error: Execution timed out (15s)."
        except OSError as exc:
            return f"Error: cannot start Python: {exc}"
        finally:
            with self._proc_lock:
                if self.active_process is proc:
                    self.active_process = None
            try:
                script_path.unlink()
            except OSError:
                pass

        parts: list[str] = []
        if stdout and stdout.strip():
            parts.append(stdout.rstrip())
        if stderr and stderr.strip():
            parts.append("[stderr]\n" + stderr.rstrip())
        if not parts:
            parts.append("(no output)")
        if proc is not None and proc.returncode not in (0, None):
            parts.insert(0, f"[exit code: {proc.returncode}]")
        return "\n".join(parts)
