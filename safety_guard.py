"""safety_guard.py — sandbox, permission traffic light and token-aware truncation.

Module A of the Controlled ReAct Agent Loop (spec v2.1).

Responsibilities
----------------
1. Workspace sandbox: every path is resolved against ``BASE_DIR / "workspace"``
   and anything outside it is rejected (path traversal, absolute paths,
   symlinks pointing outside).
2. Permission traffic light:
   GREEN  -> list_dir, read_file, search_text
   YELLOW -> write_file, delete_file, run_python
   RED    -> everything else, any path outside the workspace, forbidden
             system commands.
3. Token-aware truncation of tool output via ``engine.count_tokens``.

The module has no third-party dependencies and no import-time side effects.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

__all__ = [
    "BASE_DIR",
    "WORKSPACE_DIR",
    "PERMISSION_GREEN",
    "PERMISSION_YELLOW",
    "PERMISSION_RED",
    "GREEN_TOOLS",
    "YELLOW_TOOLS",
    "SandboxViolation",
    "ToolBlocked",
    "ensure_workspace",
    "resolve_workspace_path",
    "relative_to_workspace",
    "permission_for",
    "is_forbidden_command",
    "output_token_cap",
    "truncate_text",
    "truncate_tool_output",
    "TRUNCATION_MARKER",
    "SafetyGuard",
]

BASE_DIR = (
    Path(sys.executable).resolve().parent
    if getattr(sys, "frozen", False)
    else Path(__file__).resolve().parent
)
WORKSPACE_DIR = BASE_DIR / "workspace"

PERMISSION_GREEN = "GREEN"
PERMISSION_YELLOW = "YELLOW"
PERMISSION_RED = "RED"

GREEN_TOOLS = frozenset({"list_dir", "read_file", "search_text"})
YELLOW_TOOLS = frozenset({"write_file", "delete_file", "edit_file", "run_python"})

TOOL_OUTPUT_MAX_TOKENS = 600
TOOL_OUTPUT_CONTEXT_RATIO = 0.15
TRUNCATION_MARKER = "\n...[TRUNCATED]"

# Conservative denylist. Only unambiguous, system-destructive commands.
FORBIDDEN_COMMAND_PATTERNS = (
    re.compile(r"\bformat(?:\.com)?\s+[a-z]:", re.IGNORECASE),
    re.compile(r"\bdiskpart\b", re.IGNORECASE),
    re.compile(r"\bbcdedit\b", re.IGNORECASE),
    re.compile(r"\bvssadmin\b", re.IGNORECASE),
    re.compile(r"\bcipher\s+/w\b", re.IGNORECASE),
    re.compile(r"\breg\s+delete\b", re.IGNORECASE),
    re.compile(r"\b(?:shutdown|logoff)\b", re.IGNORECASE),
    re.compile(r"\bnet\s+user\b.*\s/add\b", re.IGNORECASE),
    re.compile(r"\b(?:icacls|takeown)\b", re.IGNORECASE),
    re.compile(r"\b(?:rd|rmdir)\s+/s\b", re.IGNORECASE),
    re.compile(r"\bdel\s+/[fq]\b", re.IGNORECASE),
)


class SandboxViolation(PermissionError):
    """Raised when a tool tries to leave the workspace sandbox."""


class ToolBlocked(PermissionError):
    """Raised when a tool is refused by the traffic light policy."""


def ensure_workspace() -> Path:
    """Create the sandbox directory if missing and return it."""
    WORKSPACE_DIR.mkdir(parents=True, exist_ok=True)
    return WORKSPACE_DIR


def _is_relative_to(path: Path, base: Path) -> bool:
    try:
        path.relative_to(base)
        return True
    except ValueError:
        return False


def resolve_workspace_path(path: str | Path) -> Path:
    """Resolve *path* inside the workspace or raise :class:`SandboxViolation`."""
    raw = str(path if path is not None else "").strip()
    if not raw:
        raw = "."
    candidate = Path(raw)
    if not candidate.is_absolute():
        candidate = WORKSPACE_DIR / candidate
    try:
        resolved = candidate.resolve()
    except OSError as exc:
        raise SandboxViolation(f"Access denied: cannot resolve '{raw}' ({exc}).") from exc
    root = WORKSPACE_DIR.resolve()
    if not _is_relative_to(resolved, root):
        raise SandboxViolation(
            f"Access denied: '{raw}' is outside the workspace sandbox."
        )
    return resolved


def relative_to_workspace(path: Path | str) -> str:
    """Return a workspace-relative display path (``.`` for the root)."""
    try:
        rel = Path(path).resolve().relative_to(WORKSPACE_DIR.resolve())
    except (ValueError, OSError):
        return str(path)
    text = rel.as_posix()
    return text or "."


def permission_for(tool_name: str) -> str:
    """Return GREEN / YELLOW / RED for a tool name."""
    name = (tool_name or "").strip()
    if name in GREEN_TOOLS:
        return PERMISSION_GREEN
    if name in YELLOW_TOOLS:
        return PERMISSION_YELLOW
    return PERMISSION_RED


def is_forbidden_command(code: str) -> str | None:
    """Return the matched forbidden pattern as text, or ``None`` if clean."""
    if not code:
        return None
    for pattern in FORBIDDEN_COMMAND_PATTERNS:
        match = pattern.search(code)
        if match:
            return match.group(0)
    return None


def output_token_cap(engine=None, n_ctx: int | None = None) -> int:
    """Per-tool output cap: ``min(600, int(n_ctx * 0.15))`` tokens."""
    if n_ctx is None:
        n_ctx = getattr(engine, "n_ctx", None)
    try:
        n_ctx = int(n_ctx) if n_ctx is not None else 4096
    except (TypeError, ValueError):
        n_ctx = 4096
    if n_ctx <= 0:
        n_ctx = 4096
    return max(32, min(TOOL_OUTPUT_MAX_TOKENS, int(n_ctx * TOOL_OUTPUT_CONTEXT_RATIO)))


def _count_tokens(engine, text: str) -> int:
    counter = getattr(engine, "count_tokens", None)
    if callable(counter):
        try:
            return int(counter(text))
        except Exception:
            pass
    # Rough fallback: ~4 characters per token.
    return max(1, len(text) // 4)


def truncate_text(text: str, engine=None, n_ctx: int | None = None) -> str:
    """Truncate *text* to the token cap using ``engine.count_tokens``.

    A binary search over character length keeps the result just under the cap
    without calling the tokenizer once per character.
    """
    if text is None:
        return ""
    text = str(text)
    if not text:
        return text

    cap = output_token_cap(engine, n_ctx)
    if _count_tokens(engine, text) <= cap:
        return text

    # Search the final string (body + marker), so the marker is paid for
    # exactly and the result can never overshoot the cap.
    def fits(length: int) -> bool:
        body = text[:length].rstrip()
        return _count_tokens(engine, body + TRUNCATION_MARKER) <= cap

    low, high = 0, len(text)
    while low < high:
        mid = (low + high + 1) // 2
        if fits(mid):
            low = mid
        else:
            high = mid - 1

    if low <= 0:
        return TRUNCATION_MARKER.strip()
    return text[:low].rstrip() + TRUNCATION_MARKER


def truncate_tool_output(text: str, engine=None, n_ctx: int | None = None) -> str:
    """Alias used by :class:`agent_tools.ToolExecutor`."""
    return truncate_text(text, engine=engine, n_ctx=n_ctx)


class SafetyGuard:
    """Thin object wrapper around the module-level helpers."""

    def __init__(self, engine=None, workspace: Path | str | None = None):
        self.engine = engine
        self.workspace = Path(workspace).resolve() if workspace else WORKSPACE_DIR
        self.workspace.mkdir(parents=True, exist_ok=True)

    def resolve(self, path: str | Path) -> Path:
        raw = str(path if path is not None else "").strip() or "."
        candidate = Path(raw)
        if not candidate.is_absolute():
            candidate = self.workspace / candidate
        try:
            resolved = candidate.resolve()
        except OSError as exc:
            raise SandboxViolation(
                f"Access denied: cannot resolve '{raw}' ({exc})."
            ) from exc
        root = self.workspace.resolve()
        if not _is_relative_to(resolved, root):
            raise SandboxViolation(
                f"Access denied: '{raw}' is outside the workspace sandbox."
            )
        return resolved

    def relative(self, path: str | Path) -> str:
        try:
            rel = Path(path).resolve().relative_to(self.workspace.resolve())
        except (ValueError, OSError):
            return str(path)
        text = rel.as_posix()
        return text or "."

    def permission(self, tool_name: str) -> str:
        return permission_for(tool_name)

    def check_command(self, code: str) -> None:
        hit = is_forbidden_command(code)
        if hit:
            raise ToolBlocked(f"Blocked by safety policy (forbidden command: {hit}).")

    def truncate(self, text: str, n_ctx: int | None = None) -> str:
        return truncate_text(text, engine=self.engine, n_ctx=n_ctx)

    def output_cap(self, n_ctx: int | None = None) -> int:
        return output_token_cap(self.engine, n_ctx)
