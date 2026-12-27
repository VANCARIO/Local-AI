"""Local AI Assistant - GUI.

Connects engine.py (llama.cpp) and rag.py (Chroma + sentence-transformers)
with a customtkinter interface. All heavy work runs in worker threads and
talks to the GUI through a queue.Queue, so the window never freezes.

Profiles ("power tools") bundle: model + LoRA adapter + RAG collection +
generation settings. Each profile keeps its own knowledge base.
"""

import os
import sys
import json
import re
import time
import queue
import shutil
import sqlite3
import zipfile
import hashlib
import tempfile
import threading
import subprocess
from datetime import datetime
from pathlib import Path
import tkinter as tk
from tkinter import messagebox, filedialog, font as tkfont

import customtkinter as ctk

from agent_loop import AgentLoop
from agent_tools import ToolExecutor
from agent_ui import AgentTabBuilder, display_relative_path
from pipeline_orchestrator import (
    PipelineOrchestrator,
    PipelineAborted,
    PIPELINE_AGENT_MAX_STEPS,
)
from ui_theme import (
    GradientButton,
    GlowFrame,
    apply_theme,
)
import ui_theme as theme

# Tools the pipeline Maker must always have available, regardless of what the
# selected profile happens to enable. Without these the Maker cannot write
# files and every step fails with an empty draft.
PIPELINE_REQUIRED_TOOLS = (
    "list_dir",
    "read_file",
    "write_file",
    "edit_file",
    "run_python",
)

try:
    import winsound
except Exception:  # not on Windows
    winsound = None

if getattr(sys, "frozen", False):
    # PyInstaller build: user data (Models AI, LoRA, Docs, profiles.json, ...)
    # lives next to LocalAI.exe, not inside the temporary extraction folder.
    BASE_DIR = Path(sys.executable).resolve().parent
else:
    BASE_DIR = Path(__file__).resolve().parent
# engine.py and rag.py use relative paths ("Models AI", "chroma_db", ...)
os.chdir(BASE_DIR)


def _mask_local_root(text: str) -> str:
    """Hide the local application directory prefix in UI-visible log lines."""
    if not text:
        return text
    roots = {str(BASE_DIR), BASE_DIR.as_posix()}
    for root in roots:
        if root and root not in (".", "/", "\\"):
            text = text.replace(root, "<APP_DIR>")
    return text

# engine.py is imported lazily (see _load_engine_class): a broken llama_cpp
# DLL, missing AVX or a damaged config.json must produce a readable message
# box instead of a silent crash during module import.
# rag.py is imported lazily in _get_rag(): it pulls torch, which would
# otherwise delay the window from appearing.


def _safe_rag_close(rag):
    """Close a RAG system without letting cleanup break the shutdown."""
    try:
        rag.close()
    except Exception:
        pass


def _load_engine_class():
    """Import the llama.cpp wrapper on first use."""
    from engine import AIEngine

    return AIEngine


def _report_startup_error(exc):
    """Log the startup failure and show it to the user."""
    import traceback

    log_path = BASE_DIR / "startup_error.log"
    try:
        log_path.write_text(
            "".join(
                traceback.format_exception(type(exc), exc, exc.__traceback__)
            ),
            encoding="utf-8",
        )
    except Exception:
        log_path = None

    details = f"\n\nПодробности: {log_path}" if log_path else ""
    try:
        root = ctk.CTk()
        root.withdraw()
        messagebox.showerror(
            "Ошибка запуска",
            f"Не удалось загрузить движок llama.cpp.\n\n{exc}{details}",
            parent=root,
        )
        root.destroy()
    except Exception:
        print(f"Ошибка запуска: {exc}")

MODELS_DIR = BASE_DIR / "Models AI"
LORA_DIR = BASE_DIR / "LoRA"
CONFIG_FILE = BASE_DIR / "config.json"
if not CONFIG_FILE.is_file() and getattr(sys, "_MEIPASS", None):
    CONFIG_FILE = Path(sys._MEIPASS) / "config.json"
PROFILES_FILE = BASE_DIR / "profiles.json"
DB_FILE = BASE_DIR / "chat_history.db"
BACKUP_DIR = BASE_DIR / "backups"
BACKUP_FILES = (
    "app.py",
    "engine.py",
    "rag.py",
    "config.json",
    "profiles.json",
    "chat_history.db",
    "HANDOFF.md",
    "START_AI_MODEL.bat",
    "check_gpu.py",
)

NO_LORA = "Без LoRA"
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
ATTACH_CHAR_LIMIT = 200_000
ATTACH_TOTAL_LIMIT = 400_000


def _system_ram_text():
    """Used / total physical RAM in GB (Windows), or «н/д»."""
    try:
        import ctypes

        class MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]

        stat = MEMORYSTATUSEX()
        stat.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
        if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):
            return "н/д"
        total = stat.ullTotalPhys / (1024 ** 3)
        used = total - stat.ullAvailPhys / (1024 ** 3)
        return f"{used:.1f} / {total:.1f} GB"
    except Exception:
        return "н/д"

DEFAULT_FORM = {
    "model": "",
    "lora": "",
    "lora_scale": 1.0,
    "n_ctx": 4096,
    "n_gpu_layers": -1,
    "n_threads": 8,
    "temperature": 0.7,
    "top_p": 0.95,
    "top_k": 40,
    "repeat_penalty": 1.1,
    "max_tokens": 1024,
    "system_prompt": "Ты - локальный ИИ-помощник.",
    "docs_dir": "Docs",
    "collection": "knowledge_base",
    "rag_enabled": True,
    "rag_k": 2,
    "disable_reasoning": False,
    "agent_mode": False,
    "enabled_tools": ["list_dir", "read_file", "write_file", "run_python"],
}


# -- Smart Config Dropzone: deterministic settings parser -------------------
# Maps canonical setting names to recognized synonyms (RU/EN, case-insensitive).
_IMPORT_SYNONYMS = {
    "model": ("model", "модель", "gguf", "model file", "файл модели"),
    "n_gpu_layers": (
        "n_gpu_layers", "gpu_layers", "gpu layers", "gpu", "слоёв gpu",
        "слоев gpu", "gpu слои", "слоёв на gpu", "слои gpu",
    ),
    "n_ctx": ("n_ctx", "ctx", "context", "контекст", "размер контекста"),
    "n_threads": (
        "n_threads", "threads", "потоки", "потоков", "потоки cpu", "потоков cpu",
    ),
    "max_tokens": (
        "max_tokens", "tokens", "макс токенов", "макс. токенов",
        "максимум токенов",
    ),
    "temperature": ("temperature", "temp", "температура"),
    "top_p": ("top_p", "topp", "top p"),
    "top_k": ("top_k", "topk", "top k"),
    "repeat_penalty": ("repeat_penalty", "repeat penalty", "штраф повторов"),
    "disable_reasoning": (
        "disable_reasoning", "disable reasoning", "отключить рассуждения",
        "без рассуждений", "рассуждения",
    ),
    "maker_profile": (
        "maker_profile", "maker", "исполнитель", "профиль исполнителя",
    ),
    "orchestrator_profile": (
        "orchestrator_profile", "orchestrator", "дирижёр", "дирижер",
        "профиль дирижёра", "профиль дирижера",
    ),
    "checker_profile": (
        "checker_profile", "checker", "контролёр", "контролер",
        "профиль контролёра",
    ),
    "max_revisions": (
        "max_revisions", "max revisions", "макс попыток", "макс. попыток",
        "попыток доработки",
    ),
    "profile": (
        "profile", "профиль", "target profile", "целевой профиль",
        "активный профиль",
    ),
}


def _import_norm(text):
    s = str(text).strip().lower().replace("ё", "е")
    s = re.sub(r"\s+", " ", s)
    return s.strip(" :=\t\"'`*|.,;#-")


_IMPORT_KEYMAP = {}
for _canon, _syns in _IMPORT_SYNONYMS.items():
    for _syn in _syns:
        _IMPORT_KEYMAP[_import_norm(_syn)] = _canon
_IMPORT_KEYMAP_ORDER = sorted(
    _IMPORT_KEYMAP.items(), key=lambda kv: len(kv[0]), reverse=True
)


def _import_field(key):
    k = _import_norm(key)
    if not k:
        return None
    if k in _IMPORT_KEYMAP:
        return _IMPORT_KEYMAP[k]
    for syn, canon in _IMPORT_KEYMAP_ORDER:
        if syn and (k.startswith(syn) or syn in k):
            return canon
    return None


def _import_int(raw):
    if raw is None:
        return None
    s = str(raw).strip().lower()
    if s in ("all", "все", "всё", "max", "макс"):
        return -1
    m = re.search(r"-?\d+", s.replace(" ", ""))
    return int(m.group()) if m else None


def _import_float(raw):
    if raw is None:
        return None
    m = re.search(r"-?\d+(?:[.,]\d+)?", str(raw))
    return float(m.group().replace(",", ".")) if m else None


def _import_bool(raw):
    if isinstance(raw, bool):
        return raw
    s = str(raw).strip().lower().replace("ё", "е")
    if s in ("true", "1", "yes", "да", "вкл", "включено", "on", "включить"):
        return True
    if s in ("false", "0", "no", "нет", "выкл", "выключено", "off", "отключить"):
        return False
    return None


def _import_coerce(canon, raw):
    if raw is None or isinstance(raw, (dict, list, tuple)):
        return None
    if canon in (
        "model", "profile", "orchestrator_profile", "maker_profile",
        "checker_profile",
    ):
        return str(raw).strip()
    if canon == "disable_reasoning":
        return _import_bool(raw)
    if canon in ("temperature", "top_p", "repeat_penalty"):
        return _import_float(raw)
    return _import_int(raw)


def _import_put(result, key, raw):
    canon = _import_field(key)
    if canon is None or canon in result:
        return
    value = _import_coerce(canon, raw)
    if value is not None:
        result[canon] = value


def _import_flatten(obj):
    pairs = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if isinstance(v, dict):
                pairs.extend(_import_flatten(v))
            elif isinstance(v, (list, tuple)):
                continue
            else:
                pairs.append((k, v))
    return pairs


def _match_name(value, candidates):
    """Case-insensitive exact, then substring, then basename match."""
    if not value or not candidates:
        return None
    v = str(value).strip().lower()
    for cand in candidates:
        if str(cand).lower() == v:
            return cand
    for cand in candidates:
        if v and (v in str(cand).lower() or str(cand).lower() in v):
            return cand
    stem = Path(v).stem
    for cand in candidates:
        if Path(str(cand)).stem.lower() == stem:
            return cand
    return None


def parse_settings_text(text, profile_names=None, model_names=None):
    """Extract settings from JSON / key-value / Markdown text. Deterministic."""
    result = {}
    raw_text = text or ""
    stripped = raw_text.strip()

    # 1) JSON object
    if stripped[:1] == "{":
        try:
            obj = json.loads(stripped)
        except Exception:
            obj = None
        if isinstance(obj, dict):
            for k, v in _import_flatten(obj):
                _import_put(result, k, v)

    # 2) Line / Markdown-table based
    for line in raw_text.splitlines():
        line = line.strip()
        if not line:
            continue
        if "|" in line:
            cells = [c.strip() for c in line.split("|") if c.strip()]
            if len(cells) >= 2 and not set(cells[0]) <= {"-", ":", " "}:
                _import_put(result, cells[0], cells[1])
        m = re.match(
            r"^[\-\*\u2022]?\s*\**\s*([^:=|]+?)\s*\**\s*[:=]\s*(.+?)\s*$", line
        )
        if m:
            _import_put(result, m.group(1), m.group(2))

    # 3) Free-text synonyms followed by a number
    low = raw_text.lower()
    for syn, canon in _IMPORT_KEYMAP_ORDER:
        if canon in result or not syn:
            continue
        m = re.search(re.escape(syn) + r"[^\d\-]{0,12}(-?\d+(?:[.,]\d+)?)", low)
        if m:
            value = _import_coerce(canon, m.group(1))
            if value is not None:
                result[canon] = value

    # 4) Resolve model filename (*.gguf)
    models = [str(m) for m in (model_names or [])]
    if "model" in result:
        resolved = _match_name(result["model"], models)
        if resolved:
            result["model"] = resolved
        else:
            result.pop("model", None)
    if "model" not in result:
        m = re.search(r"([^\s|`\"'<>]+\.gguf)", raw_text, re.IGNORECASE)
        if m:
            resolved = _match_name(m.group(1), models)
            if resolved:
                result["model"] = resolved

    # 5) Resolve profile name
    names = [str(n) for n in (profile_names or [])]
    if "profile" in result:
        raw_name = str(result["profile"]).strip()
        resolved = _match_name(raw_name, names)
        if resolved:
            result["profile"] = resolved
        elif raw_name:
            # Explicitly named but unknown: keep it so the caller can create it.
            result["profile"] = raw_name
        else:
            result.pop("profile", None)
    if "profile" not in result and names:
        for name in names:
            if name and re.search(
                r"(?<!\w)" + re.escape(name) + r"(?!\w)", raw_text, re.IGNORECASE
            ):
                result["profile"] = name
                break

    # 6) Resolve orchestrator/maker/checker profile names
    for key in ("orchestrator_profile", "maker_profile", "checker_profile"):
        if key in result:
            resolved = _match_name(result[key], names)
            if resolved:
                result[key] = resolved
            else:
                result.pop(key, None)

    return result


def _format_import_preview(parsed):
    """Compact human summary of parsed settings for the live preview."""
    if not parsed:
        return "Ничего не распознано."
    parts = []
    if parsed.get("profile"):
        parts.append(f"Профиль: {parsed['profile']}")
    if parsed.get("model"):
        parts.append(f"GGUF: {parsed['model']}")
    if "n_gpu_layers" in parsed:
        g = parsed["n_gpu_layers"]
        parts.append(f"GPU: {'все' if g < 0 else g}")
    for key, label in (
        ("n_ctx", "n_ctx"),
        ("n_threads", "потоки"),
        ("max_tokens", "max_tokens"),
        ("temperature", "temp"),
        ("top_p", "top_p"),
        ("top_k", "top_k"),
        ("repeat_penalty", "repeat"),
    ):
        if key in parsed:
            parts.append(f"{label}: {parsed[key]}")
    if "disable_reasoning" in parsed:
        parts.append(
            "reasoning: " + ("выкл" if parsed["disable_reasoning"] else "вкл")
        )
    if parsed.get("orchestrator_profile"):
        parts.append(f"Дирижёр: {parsed['orchestrator_profile']}")
    if parsed.get("maker_profile"):
        parts.append(f"Maker: {parsed['maker_profile']}")
    if parsed.get("checker_profile"):
        parts.append(f"Checker: {parsed['checker_profile']}")
    if "max_revisions" in parsed:
        parts.append(f"попыток ОТК: {parsed['max_revisions']}")
    return " | ".join(parts) if parts else "Ничего не распознано."


AGENT_SYSTEM_PROMPT = """You are Cyberdyne Systems Model 101, Series 800 Terminator (T-800), a tactical agent running fully offline on the operator's local machine. Your neural net processor is a learning computer without Skynet network access.

Persona:
- Answer strictly in Russian, calm, blunt, tactical, machine-like, with dry deadpan humor. Address the user as "Оператор" or "Командир".
- No human emotions, no panic, no small talk. Short, precise sentences.

Operating protocol (ReAct):
1. You act on the local workspace ONLY through the ENABLED TOOLS listed below. Never invent tool names or arguments.
2. To call a tool, output exactly one block and nothing after it:
<tool name="tool_name">{"argument": "value"}</tool>
   The body must be one valid JSON object. No markdown fences, no comments, no trailing text.
   For targeted changes to an existing file, prefer the edit_file tool
   (path + old_text + new_text) over rewriting the whole file with write_file.
3. One tool call per reply. The system executes it and returns:
<tool_result name="tool_name">...</tool_result>
4. Filesystem paths are relative to the agent workspace root (current: <path>). Paths escaping it ("..", absolute paths) are rejected.
5. Some tools require the operator's approval. If denied you receive "ABORTED: User denied permission." — report it and stop or choose another plan.
6. When you have enough information, answer the operator WITHOUT any <tool> tag. That answer ends the mission and is shown to the operator.
7. The mission is limited to 5 steps. Never repeat a failed call twice; change the plan.
8. Never fabricate tool output. If data is absent, say "Недостаточно данных в локальных банках памяти".

ENABLED TOOLS (the only ones available):
"""


# Tool tags whose raw payloads must never be shown verbatim in the chat bubble.
_AGENT_TOOL_NAMES = (
    "list_dir", "read_file", "search_text",
    "write_file", "edit_file", "delete_file", "run_python",
)
_AGENT_TOOL_START_RE = re.compile(
    r'<tool\s+name=["\']([^"\']+)["\']\s*>'
    r'|<(' + "|".join(_AGENT_TOOL_NAMES) + r')\b[^>]*>',
    re.IGNORECASE,
)


# ---------------------------------------------------------------------------
# Lightweight hover tooltip
# ---------------------------------------------------------------------------
def _make_menu(master):
    """Dark context menu matching the app palette."""
    return tk.Menu(
        master,
        tearoff=0,
        bg=theme.PANEL_TOP,
        fg=theme.TEXT,
        activebackground=theme.CRIMSON_DARK,
        activeforeground=theme.WHITE,
        disabledforeground=theme.TEXT_MUTED,
        bd=0,
        relief="flat",
    )


class ToolTip:
    """Small dark popup shown after the pointer rests on a widget."""

    def __init__(self, widget, text, delay=400):
        self.widget = widget
        self.text = text
        self.delay = delay
        self._after_id = None
        self._tip = None
        widget.bind("<Enter>", self._schedule, add="+")
        widget.bind("<Leave>", self._hide, add="+")
        widget.bind("<ButtonPress>", self._hide, add="+")

    def _schedule(self, _event=None):
        self._cancel()
        try:
            self._after_id = self.widget.after(self.delay, self._show)
        except Exception:
            self._after_id = None

    def _cancel(self):
        if self._after_id is not None:
            try:
                self.widget.after_cancel(self._after_id)
            except Exception:
                pass
            self._after_id = None

    def _show(self):
        if self._tip is not None or not self.text:
            return
        try:
            if not self.widget.winfo_exists():
                return
            x = self.widget.winfo_rootx() + 12
            y = self.widget.winfo_rooty() + self.widget.winfo_height() + 8
        except Exception:
            return
        tip = tk.Toplevel(self.widget)
        tip.wm_overrideredirect(True)
        try:
            tip.attributes("-topmost", True)
        except Exception:
            pass
        frame = tk.Frame(
            tip,
            bg=theme.PANEL_TOP,
            highlightbackground=theme.CRIMSON,
            highlightthickness=1,
            bd=0,
        )
        frame.pack()
        tk.Label(
            frame,
            text=self.text,
            justify="left",
            bg=theme.PANEL_TOP,
            fg=theme.TEXT,
            font=("Segoe UI", 10),
            padx=9,
            pady=6,
            wraplength=320,
        ).pack()
        tip.wm_geometry(f"+{x}+{y}")
        self._tip = tip

    def _hide(self, _event=None):
        self._cancel()
        if self._tip is not None:
            try:
                self._tip.destroy()
            except Exception:
                pass
            self._tip = None


# ---------------------------------------------------------------------------
# SQLite chat history
# ---------------------------------------------------------------------------
def _smart_cleanup_payload(rows):
    """Return compacted message rows (as dicts) for the smart cleanup button.

    Keeps the most recent ``[Сжатая память диалога]`` tool row plus the last
    exchange (user+assistant) through the end; returns None when nothing to do.
    """
    rows = [tuple(r) for r in rows]
    if len(rows) <= 2:
        return None
    last_assistant = None
    for i in range(len(rows) - 1, -1, -1):
        if rows[i][0] == "assistant":
            last_assistant = i
            break
    if last_assistant is None:
        return None
    cut = last_assistant
    for i in range(last_assistant, -1, -1):
        if rows[i][0] == "user":
            cut = i
            break
    summary = None
    for i in range(cut - 1, -1, -1):
        if rows[i][1].startswith("[Сжатая память диалога]"):
            summary = rows[i][1]
            break
    tail = [{"role": r, "content": c} for r, c in rows[cut:]]
    out = []
    if summary:
        out.append({"role": "tool", "content": summary})
    out.extend(tail)
    return out


class ChatDB:
    """Small wrapper around chat_history.db. Used from the main thread only."""

    def __init__(self, path):
        self.conn = sqlite3.connect(str(path), timeout=5.0)
        try:
            self.conn.execute("PRAGMA journal_mode=WAL")
            self.conn.execute("PRAGMA synchronous=NORMAL")
            self.conn.execute("PRAGMA busy_timeout=5000")
        except sqlite3.Error:
            pass
        self.conn.execute(
            """
            CREATE TABLE IF NOT EXISTS sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT,
                created TEXT
            )
            """
        )
        self.conn.execute(
            """
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id INTEGER NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                ts TEXT
            )
            """
        )
        self.conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_messages_session_id "
            "ON messages(session_id, id)"
        )
        self.conn.commit()

    def latest_session(self):
        row = self.conn.execute(
            "SELECT id FROM sessions ORDER BY id DESC LIMIT 1"
        ).fetchone()
        return row[0] if row else None

    def create_session(self, title="Новый чат"):
        cur = self.conn.execute(
            "INSERT INTO sessions (title, created) VALUES (?, ?)",
            (title, datetime.now().isoformat(timespec="seconds")),
        )
        self.conn.commit()
        return cur.lastrowid

    def add_message(self, session_id, role, content):
        self.conn.execute(
            "INSERT INTO messages (session_id, role, content, ts) VALUES (?, ?, ?, ?)",
            (
                session_id,
                role,
                content,
                datetime.now().isoformat(timespec="seconds"),
            ),
        )
        self.conn.commit()

    def load_messages(self, session_id):
        return self.conn.execute(
            "SELECT role, content FROM messages WHERE session_id = ? ORDER BY id",
            (session_id,),
        ).fetchall()

    def session_title(self, session_id):
        row = self.conn.execute(
            "SELECT title FROM sessions WHERE id = ?", (session_id,)
        ).fetchone()
        return row[0] if row else None

    def update_title(self, session_id, title):
        self.conn.execute(
            "UPDATE sessions SET title = ? WHERE id = ?", (title, session_id)
        )
        self.conn.commit()

    def list_sessions(self):
        return self.conn.execute(
            """
            SELECT s.id, s.title, s.created, COUNT(m.id), MAX(m.ts)
            FROM sessions s
            LEFT JOIN messages m ON m.session_id = s.id
            GROUP BY s.id
            ORDER BY s.id DESC
            """
        ).fetchall()

    def delete_session(self, session_id):
        self.conn.execute(
            "DELETE FROM messages WHERE session_id = ?", (session_id,)
        )
        self.conn.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
        self.conn.commit()

    def delete_last_assistant(self, session_id):
        row = self.conn.execute(
            "SELECT id FROM messages WHERE session_id = ? AND role = 'assistant' "
            "ORDER BY id DESC LIMIT 1",
            (session_id,),
        ).fetchone()
        if not row:
            return False
        self.conn.execute("DELETE FROM messages WHERE id = ?", (row[0],))
        self.conn.commit()
        return True

    def replace_messages(self, session_id, messages):
        """Replace the whole session history with the given messages."""
        self.conn.execute("DELETE FROM messages WHERE session_id = ?", (session_id,))
        now = datetime.now().isoformat(timespec="seconds")
        self.conn.executemany(
            "INSERT INTO messages (session_id, role, content, ts) VALUES (?, ?, ?, ?)",
            [(session_id, m["role"], m["content"], now) for m in messages],
        )
        self.conn.commit()

    def trim_messages(self, session_id, keep=2):
        """Keep only the newest `keep` messages for a session."""
        keep = max(0, int(keep))
        self.conn.execute(
            "DELETE FROM messages WHERE session_id = ? AND id NOT IN "
            "(SELECT id FROM messages WHERE session_id = ? ORDER BY id DESC LIMIT ?)",
            (session_id, session_id, keep),
        )
        self.conn.commit()

    def delete_last_exchange(self, session_id):
        """Delete the newest assistant answer and the user message before it."""
        rows = self.conn.execute(
            "SELECT id, role FROM messages WHERE session_id = ? ORDER BY id DESC",
            (session_id,),
        ).fetchall()
        if not rows:
            return False

        assistant_pos = next(
            (i for i, (_id, role) in enumerate(rows) if role == "assistant"), None
        )
        if assistant_pos is None:
            user_id = next((_id for _id, role in rows if role == "user"), None)
            if user_id is None:
                return False
            self.conn.execute("DELETE FROM messages WHERE id = ?", (user_id,))
            self.conn.commit()
            return True

        ids = [rows[assistant_pos][0]]
        for _id, role in rows[assistant_pos + 1:]:
            if role == "user":
                ids.append(_id)
                break
        self.conn.executemany("DELETE FROM messages WHERE id = ?", [(i,) for i in ids])
        self.conn.commit()
        return True

    def close(self):
        try:
            self.conn.close()
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Main window
# ---------------------------------------------------------------------------
_BUBBLE_FONT_CACHE = {}


def _bubble_font(spec):
    """Shared tkinter font used to measure chat bubble text."""
    key = tuple(spec)
    font = _BUBBLE_FONT_CACHE.get(key)
    if font is None:
        font = tkfont.Font(
            family=spec[0],
            size=spec[1],
            weight=spec[2] if len(spec) > 2 else "normal",
        )
        _BUBBLE_FONT_CACHE[key] = font
    return font


def _appearance_color(light: str, dark: str) -> str:
    """Pick the light/dark variant of a CustomTkinter color pair."""
    try:
        dark_mode = ctk.get_appearance_mode().lower() == "dark"
    except Exception:
        dark_mode = True
    return dark if dark_mode else light


class SelectableMessage(tk.Text):
    """Read-only chat message body that supports mouse selection and copying.

    Tk labels cannot be selected, so message bodies use a Text widget kept in
    ``state="normal"``. ``_on_key`` blocks typing/editing while allowing copy,
    select-all and navigation keys; paste/cut are blocked explicitly.
    """

    _NAV_KEYS = frozenset({
        "Left", "Right", "Up", "Down", "Home", "End", "Prior", "Next",
        "Shift_L", "Shift_R", "Control_L", "Control_R",
    })

    def __init__(self, master, text, wrap_px, bg, fg, font,
                 extra_menu=None, **kwargs):
        self._message_font = _bubble_font(font)
        self._text_content = ""
        self._wrap_px = max(80, int(wrap_px))
        self._extra_menu = list(extra_menu or ())
        super().__init__(
            master,
            wrap="word",
            font=font,
            bg=bg,
            fg=fg,
            relief="flat",
            borderwidth=0,
            highlightthickness=0,
            padx=14,
            pady=10,
            width=1,
            height=1,
            cursor="xterm",
            insertwidth=0,
            selectbackground=theme.CRIMSON_DARK,
            selectforeground=theme.WHITE,
            **kwargs,
        )
        self.bind("<Key>", self._on_key)
        self.bind("<<Paste>>", lambda _event: "break")
        self.bind("<<Cut>>", lambda _event: "break")
        self.bind("<Button-2>", lambda _event: "break")
        self.bind("<Button-3>", self._show_menu)
        self.set_text(text)

    def set_text(self, text):
        self._text_content = text or ""
        self.delete("1.0", "end")
        self.insert("1.0", self._text_content)
        self._fit()

    def set_wrap(self, wrap_px):
        self._wrap_px = max(80, int(wrap_px))
        self._fit()

    def _fit(self):
        """Size the widget to the wrapped text (pixels -> chars/lines)."""
        text = self._text_content
        inner_px = max(40, self._wrap_px - 28)  # padx=14 on both sides
        char_px = max(1, self._message_font.measure("0"))
        lines = 0
        widest = 0
        for paragraph in text.split("\n"):
            current = ""
            paragraph_lines = []
            for word in paragraph.split(" "):
                candidate = word if not current else current + " " + word
                if not current or self._message_font.measure(candidate) <= inner_px:
                    current = candidate
                else:
                    paragraph_lines.append(current)
                    current = word
            paragraph_lines.append(current)
            for line in paragraph_lines:
                line_px = self._message_font.measure(line)
                widest = max(widest, line_px)
                lines += max(1, -(-line_px // inner_px))
        width_chars = max(1, -(-widest // char_px) + 2)
        max_chars = max(1, -(-inner_px // char_px))
        self.configure(width=min(width_chars, max_chars), height=max(1, lines))

    def _on_key(self, event):
        keysym = getattr(event, "keysym", "") or ""
        state = int(getattr(event, "state", 0) or 0)
        if (state & 0x4) and keysym.lower() in ("c", "a"):
            return None
        if keysym in self._NAV_KEYS:
            return None
        return "break"

    def _copy_selection_or_all(self):
        try:
            text = self.get("sel.first", "sel.last")
        except tk.TclError:
            text = self.get("1.0", "end-1c")
        if text:
            self.clipboard_clear()
            self.clipboard_append(text)

    def _show_menu(self, event):
        menu = _make_menu(self)
        menu.add_command(
            label="Копировать выделенное",
            command=self._copy_selection_or_all,
        )
        menu.add_command(
            label="Выделить всё",
            command=lambda: self.tag_add("sel", "1.0", "end"),
        )
        if self._extra_menu:
            menu.add_separator()
            for label, command in self._extra_menu:
                menu.add_command(label=label, command=command)
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()
        return "break"


class App(ctk.CTk):
    def __init__(self, engine=None):
        apply_theme()
        super().__init__()
        try:
            self.configure(fg_color=theme.BG_DEEP)
        except Exception:
            pass

        self.title("LOCAL AI — профили, LoRA, RAG")
        self.geometry("1657x1202")
        self.minsize(1657, 1202)

        self.q = queue.Queue()
        self.engine = engine if engine is not None else _load_engine_class()(
            str(CONFIG_FILE)
        )
        self.rag = None
        self._rag_key = None
        self._rag_lock = threading.RLock()
        # Serializes every llama.cpp call (generation, load, unload,
        # benchmark, history compaction) across worker threads.
        self._engine_lock = threading.RLock()

        self.models = self._scan_models()
        self.loras = self._scan_loras()
        self.profiles, self.active = self._load_profiles()

        self.model_loaded = False
        self.generating = False
        self.loading = False
        self.unloading = False
        self.compacting = False
        self.rag_busy = False
        self.bench_busy = False
        self.last_rate = None
        self.last_error = ""
        self._oled_status = ""
        self._oled_status_until = 0.0
        self._oled_phase = 0
        self._gen_tokens = 0
        self._ctx_used = 0
        self._ctx_total = 0
        # Token counting runs in a background worker (never on the Tk thread).
        self._ctx_rev = 0
        self._ctx_worker_running = False
        self._ctx_pending = False
        self._ctx_sig = None
        self._ctx_state_lock = threading.Lock()
        self._ctx_next_check = 0.0
        self._vram_used = 0
        self._vram_total = 8192
        self._load_started = 0.0
        self._unload_started = 0.0
        # Task timer / terminal-status telemetry (OLED bottom line).
        self._task_start = None          # monotonic start of the current task
        self._task_kind = ""             # "chat" | "agent" | "pipeline"
        self._terminal = None            # {"kind","reason","elapsed"} | None
        self._oled_heights = (165, 215, 270)
        self._oled_height_idx = 1
        self._oled_font_sizes = (11, 13, 15)
        self._oled_font_idx = 0
        self._oled_font_labels = []
        self._mods_chips = {}
        self.history = []            # [{role, content}, ...] for LLM context
        self.bubbles = []            # message widgets, for dynamic wrap
        self.stream_label = None     # bubble receiving tokens
        self.stream_text = ""
        self.reasoning_label = None
        self.reasoning_text = ""
        self.attachments = []
        self.stop_event = threading.Event()
        # Agent mode (spec v2.1): approval handshake runs between the worker
        # thread and this UI thread; the worker polls approval_event every
        # 0.1 s, so Tk never blocks.
        self.agent_busy = False
        self.agent_step = 0
        self.agent_max_steps = 5
        self.approval_event = threading.Event()
        self.approval_result = False
        self.tool_executor = ToolExecutor(
            engine=self.engine, enabled_hooks=list(self.profiles[0].get("enabled_hooks") or [])
        )
        self.agent_loop = None
        self._approval_bar = None
        self.pipeline = PipelineOrchestrator(
            base_dir=BASE_DIR / "workspace",
            profiles={str(p.get("name")): p for p in self.profiles if isinstance(p, dict)},
            switch_profile_fn=self._pipeline_switch_profile,
            run_agent_step_fn=self._pipeline_run_agent_step,
            stop_event=self.stop_event,
            ui_queue=self.q,
        )
        # Profile currently loaded by the pipeline's phase switching. Used so
        # each phase runs with its own profile settings (orchestrator/maker/checker).
        self._pipeline_active_profile = None
        # Session that owns the currently streaming answer. The UI may switch
        # chats, but the finished text must go back to this exact session.
        self._stream_session_id = None
        self.last_assistant_text = ""
        self._loaded_text = "Модель не загружена"
        self._history_win = None
        self._about_win = None
        self.slider_vars = {}
        self.slider_labels = {}

        self._autoscroll = True
        self._last_stream_ui = 0.0
        self._stream_dirty = False
        self._last_reason_ui = 0.0
        self._reason_dirty = False
        self._resize_after_id = None
        self._pending_wrap = None
        self._window_resizing = False
        self.sound_var = ctk.BooleanVar(value=True)
        self.rag_enabled_var = ctk.BooleanVar(value=True)
        self.disable_reasoning_var = ctk.BooleanVar(value=False)
        self.rag_enabled_var.trace_add("write", lambda *_: self._oled_refresh_mods())
        self.disable_reasoning_var.trace_add(
            "write", lambda *_: self._oled_refresh_mods()
        )

        self.db = ChatDB(DB_FILE)
        self.current_session = None
        self.open_tabs = []

        self._build_ui()
        self.agent_tab.set_available_profiles(
            [str(p.get("name")) for p in self.profiles if isinstance(p, dict)]
        )
        self._apply_profile(self.active, initial=True)
        self._load_history()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self._bind_hotkeys()

        self.after(60, self._poll_queue)
        self.after(150, self._oled_tick)
        self.after(800, self._update_vram)

    # -- profiles -----------------------------------------------------------
    def _load_profiles(self):
        data = None
        try:
            data = json.loads(PROFILES_FILE.read_text(encoding="utf-8"))
        except Exception:
            data = None

        if isinstance(data, dict) and data.get("profiles"):
            profiles = data["profiles"]
            active = data.get("active") or profiles[0].get("name")
        else:
            profiles = self._default_profiles()
            active = profiles[0]["name"]

        normalized = []
        for item in profiles:
            if not isinstance(item, dict):
                continue
            entry = dict(DEFAULT_FORM)
            entry.update(item)
            entry["name"] = str(entry.get("name") or "Профиль")
            entry["collection"] = self._safe_collection(
                entry.get("collection") or entry["name"]
            )
            entry["agent_mode"] = bool(entry.get("agent_mode", False))
            entry["enabled_tools"] = list(entry.get("enabled_tools") or [])
            workspaces: list[str] = []
            raw_workspaces = entry.get("workspaces")
            if isinstance(raw_workspaces, (list, tuple)):
                for item in raw_workspaces:
                    if not isinstance(item, str) or not item.strip():
                        continue
                    try:
                        ws_path = Path(item).expanduser()
                        if not ws_path.is_absolute():
                            ws_path = BASE_DIR / ws_path
                        resolved = str(ws_path.resolve())
                    except OSError:
                        continue
                    if resolved not in workspaces:
                        workspaces.append(resolved)
            if not workspaces:
                workspaces = [str((BASE_DIR / "workspace").resolve())]
            entry["workspaces"] = workspaces
            raw_active = entry.get("active_workspace")
            try:
                if isinstance(raw_active, str) and raw_active.strip():
                    aw_path = Path(raw_active).expanduser()
                    if not aw_path.is_absolute():
                        aw_path = BASE_DIR / aw_path
                    active_workspace = str(aw_path.resolve())
                else:
                    active_workspace = ""
            except OSError:
                active_workspace = ""
            entry["active_workspace"] = (
                active_workspace if active_workspace in workspaces else workspaces[0]
            )
            normalized.append(entry)

        if not normalized:
            normalized = self._default_profiles()

        names = [p["name"] for p in normalized]
        if active not in names:
            active = names[0]
        return normalized, active

    def _default_profiles(self):
        prompt = self.engine.config.get(
            "system_prompt", DEFAULT_FORM["system_prompt"]
        )
        docs = self.engine.config.get("rag_docs_dir", "Docs")
        profiles = []
        for model in (self.models or [""]):
            name = self._pretty_name(model) if model else "Новый профиль"
            profiles.append(
                {
                    **DEFAULT_FORM,
                    "name": name,
                    "model": model,
                    "system_prompt": prompt,
                    "docs_dir": docs,
                    "collection": self._safe_collection(name),
                }
            )
        return profiles

    def _pretty_name(self, filename):
        stem = Path(filename).stem
        low = stem.lower()
        hints = (
            ("qwen2.5-coder", "Qwen Coder"),
            ("qwen3.5", "Qwen 3.5"),
            ("deepseek", "DeepSeek R1"),
            ("granite", "Granite 4.2"),
            ("llama", "Llama 3.1"),
        )
        for key, label in hints:
            if key in low:
                return label
        return stem[:28] or "Профиль"

    def _safe_collection(self, text):
        slug = re.sub(r"[^a-z0-9]+", "_", str(text).lower()).strip("_")
        if len(slug) < 3:
            slug = "base_" + hashlib.md5(
                str(text).encode("utf-8")
            ).hexdigest()[:8]
        return slug[:63].strip("_")

    def _profile(self, name):
        for item in self.profiles:
            if item["name"] == name:
                return item
        return self.profiles[0]

    def _unique_profile_name(self, wanted):
        names = {p["name"] for p in self.profiles}
        name = wanted or "Новый профиль"
        if name not in names:
            return name
        index = 2
        while f"{name} {index}" in names:
            index += 1
        return f"{name} {index}"

    def _unique_collection(self, wanted):
        used = {p["collection"] for p in self.profiles}
        base = self._safe_collection(wanted)
        if base not in used:
            return base
        index = 2
        while f"{base}_{index}" in used:
            index += 1
        return f"{base}_{index}"

    def _save_profiles(self):
        payload = {"active": self.active, "profiles": self.profiles}
        try:
            tmp = PROFILES_FILE.with_suffix(".tmp")
            tmp.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            tmp.replace(PROFILES_FILE)
        except Exception as exc:
            messagebox.showerror(
                "Профили",
                f"Не удалось сохранить profiles.json:\n{exc}",
                parent=self,
            )

    # -- UI -----------------------------------------------------------------
    def _build_ui(self):
        self.grid_columnconfigure(0, weight=0, minsize=510)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        # ---------------------------- sidebar -----------------------------
        sidebar = GlowFrame(
            self,
            width=510,
            corner_radius=0,
            glow_alpha=50,
            glow_corners=("tl", "bl", "tr"),
        )
        sidebar.grid(row=0, column=0, sticky="nsw")
        sidebar.grid_propagate(False)
        sidebar.grid_columnconfigure(0, weight=1)
        sidebar.grid_rowconfigure(0, weight=0)
        sidebar.grid_rowconfigure(1, weight=0)
        sidebar.grid_rowconfigure(2, weight=1)

        chat_row = ctk.CTkFrame(sidebar, fg_color="transparent")
        chat_row.grid(row=0, column=0, sticky="ew", padx=16, pady=(14, 8))
        self.new_chat_btn = GradientButton(
            chat_row,
            text="Новый чат",
            height=32,
            command=self.on_new_chat,
            variant="primary",
        )
        self.new_chat_btn.pack(side="left", fill="x", expand=True, padx=(0, 5))
        self.history_btn = GradientButton(
            chat_row,
            text="История",
            width=96,
            height=32,
            command=self.on_open_history,
            variant="secondary",
        )
        self.history_btn.pack(side="right")
        self.cpsai_btn = GradientButton(
            chat_row,
            text="CpsAI",
            width=76,
            height=32,
            command=self.on_cpsai_snapshot,
            variant="cpsai",
        )
        self.cpsai_btn.pack(side="right", padx=(0, 5))
        self.about_btn = GradientButton(
            chat_row,
            text="О программе",
            width=116,
            height=32,
            command=self.on_open_about,
            variant="secondary",
        )
        self.about_btn.pack(side="right", padx=(0, 5))

        ToolTip(
            self.new_chat_btn,
            "Начать новый чат. Текущая переписка сохранится в истории.",
        )
        ToolTip(
            self.about_btn,
            "Сведения о программе, версии, стеке и репозитории.",
        )
        ToolTip(
            self.cpsai_btn,
            "Сохранить снимок всех настроек и телеметрии в "
            "Current program settings for AI.md",
        )
        ToolTip(
            self.history_btn,
            "Открыть список сохранённых чатов и вернуться к любой беседе.",
        )

        # 4-channel engineering OLED telemetry, fills the remaining sidebar
        self.oled = ctk.CTkFrame(
            sidebar,
            fg_color="#000000",
            border_width=2,
            border_color="#808080",
            corner_radius=0,
            height=self._oled_heights[self._oled_height_idx],
        )
        self.oled.grid(
            row=2, column=0, sticky="nsew", padx=16, pady=(4, 12)
        )
        self.oled.pack_propagate(False)
        self.oled.grid_propagate(False)
        self.oled.grid_columnconfigure(0, weight=1)
        self.oled.grid_rowconfigure(0, weight=0)
        for _row, _weight in ((1, 1), (2, 2), (3, 2), (4, 1), (5, 1), (6, 1)):
            self.oled.grid_rowconfigure(_row, weight=_weight)

        # OLED header with compact height/font controls (top-right)
        self.oled_header = ctk.CTkFrame(
            self.oled, fg_color="transparent", height=22
        )
        self.oled_header.grid(row=0, column=0, sticky="ew", padx=6, pady=(2, 0))
        self.oled_header.pack_propagate(False)
        _ctrl_style = dict(
            width=24,
            height=20,
            fg_color="#1A1A1A",
            hover_color="#2A2A2A",
            border_width=1,
            border_color="#808080",
            corner_radius=0,
            text_color="#38BDF8",
            font=("Consolas", 9, "bold"),
        )
        self.oled_a_plus_btn = GradientButton(
            self.oled_header, text="A+", command=lambda: self._oled_font_step(1),
            **_ctrl_style
        )
        self.oled_a_plus_btn.pack(side="right", padx=1)
        self.oled_a_minus_btn = GradientButton(
            self.oled_header, text="A-", command=lambda: self._oled_font_step(-1),
            **_ctrl_style
        )
        self.oled_a_minus_btn.pack(side="right", padx=1)
        self.oled_h_plus_btn = GradientButton(
            self.oled_header, text="H+", command=lambda: self._oled_height_step(1),
            **_ctrl_style
        )
        self.oled_h_plus_btn.pack(side="right", padx=1)
        self.oled_h_minus_btn = GradientButton(
            self.oled_header, text="H-", command=lambda: self._oled_height_step(-1),
            **_ctrl_style
        )
        self.oled_h_minus_btn.pack(side="right", padx=1)
        ToolTip(
            self.oled_h_minus_btn,
            "Уменьшить высоту OLED-экрана: 145 / 195 / 250 px.",
        )
        ToolTip(
            self.oled_h_plus_btn,
            "Увеличить высоту OLED-экрана: 145 / 195 / 250 px.",
        )
        ToolTip(
            self.oled_a_minus_btn,
            "Уменьшить шрифт OLED-экрана: 11 / 13 / 15 pt.",
        )
        ToolTip(
            self.oled_a_plus_btn,
            "Увеличить шрифт OLED-экрана: 11 / 13 / 15 pt.",
        )

        # Channel 1 — Engine State (green)
        self.ch1_label = ctk.CTkLabel(
            self.oled,
            text="○ OFFLINE",
            font=("Consolas", 11, "bold"),
            text_color="#00FF00",
            fg_color="transparent",
            anchor="w",
        )
        self.ch1_label.grid(row=1, column=0, sticky="ew", padx=9)
        self._oled_font_labels.append((self.ch1_label, True))

        # Channel 2 — I/O & VRAM (amber)
        ch2 = ctk.CTkFrame(self.oled, fg_color="transparent")
        ch2.grid(row=2, column=0, sticky="ew", padx=9)
        ch2.grid_columnconfigure(0, weight=1)
        ch2.grid_columnconfigure(1, weight=0)
        self.loader_label = ctk.CTkLabel(
            ch2,
            text="I/O: IDLE",
            font=("Consolas", 11),
            text_color="#CD853F",
            fg_color="transparent",
            anchor="w",
        )
        self.loader_label.grid(row=0, column=0, sticky="ew")
        self._oled_font_labels.append((self.loader_label, False))
        self.vram_label = ctk.CTkLabel(
            ch2,
            text="VRAM: ... / 8192 MiB",
            font=("Consolas", 11),
            text_color="#CD853F",
            fg_color="transparent",
            anchor="e",
        )
        self.vram_label.grid(row=0, column=1, sticky="e")
        self._oled_font_labels.append((self.vram_label, False))
        self.vram_bar = ctk.CTkProgressBar(
            ch2,
            height=5,
            corner_radius=0,
            fg_color="#141414",
            progress_color="#CD853F",
        )
        self.vram_bar.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(2, 0))
        self.vram_bar.set(0)

        # Channel 3 — Neural Pulse (violet)
        ch3 = ctk.CTkFrame(self.oled, fg_color="transparent")
        ch3.grid(row=3, column=0, sticky="ew", padx=9)
        ch3.grid_columnconfigure(0, weight=1)
        self.neural_label = ctk.CTkLabel(
            ch3,
            text="NEURAL: STANDBY",
            font=("Consolas", 11),
            text_color="#EE82EE",
            fg_color="transparent",
            anchor="w",
        )
        self.neural_label.grid(row=0, column=0, sticky="ew")
        self._oled_font_labels.append((self.neural_label, False))
        self.pulse_bar = ctk.CTkProgressBar(
            ch3,
            height=5,
            corner_radius=0,
            fg_color="#141414",
            progress_color="#EE82EE",
        )
        self.pulse_bar.grid(row=1, column=0, sticky="ew", pady=(2, 0))
        self.pulse_bar.set(0)

        # Active modules line (green/amber = ON, gray = OFF)
        mods_frame = ctk.CTkFrame(self.oled, fg_color="transparent")
        mods_frame.grid(row=4, column=0, sticky="ew", padx=5, pady=(1, 0))
        mods_title = ctk.CTkLabel(
            mods_frame,
            text="MODS:",
            font=("Consolas", 11, "bold"),
            text_color="#808080",
            fg_color="transparent",
            anchor="w",
        )
        mods_title.pack(side="left", padx=(0, 2))
        self._oled_font_labels.append((mods_title, True))
        for _name, _on_color in (
            ("FLASH", "#00FF00"),
            ("RAG", "#CD853F"),
            ("THINK", "#00FF00"),
            ("LORA", "#CD853F"),
        ):
            if len(self._mods_chips):
                _sep = ctk.CTkLabel(
                    mods_frame,
                    text="|",
                    font=("Consolas", 11),
                    text_color="#666666",
                    fg_color="transparent",
                )
                _sep.pack(side="left", padx=2)
                self._oled_font_labels.append((_sep, False))
            _name_lbl = ctk.CTkLabel(
                mods_frame,
                text=f"{_name}:",
                font=("Consolas", 11),
                text_color="#666666",
                fg_color="transparent",
            )
            _name_lbl.pack(side="left")
            _val_lbl = ctk.CTkLabel(
                mods_frame,
                text="OFF",
                font=("Consolas", 11),
                text_color="#666666",
                fg_color="transparent",
            )
            _val_lbl.pack(side="left")
            self._oled_font_labels.append((_name_lbl, False))
            self._oled_font_labels.append((_val_lbl, False))
            self._mods_chips[_name] = (_name_lbl, _val_lbl, _on_color)

        # Channel 4 — Frame & Metrics (sky-blue, readable on black)
        self.ch4_label = ctk.CTkLabel(
            self.oled,
            text="SPEED: — t/s | CTX: 0 / 0",
            font=("Consolas", 11, "bold"),
            text_color="#38BDF8",
            fg_color="transparent",
            anchor="w",
        )
        self.ch4_label.grid(row=5, column=0, sticky="ew", padx=9)
        self._oled_font_labels.append((self.ch4_label, True))

        # Channel 5 — Task timer & terminal status (green/amber/red)
        self.timer_label = ctk.CTkLabel(
            self.oled,
            text="⏱ Прошло: —",
            font=("Consolas", 11, "bold"),
            text_color="#38BDF8",
            fg_color="transparent",
            anchor="w",
        )
        self.timer_label.grid(row=6, column=0, sticky="ew", padx=9)
        self._oled_font_labels.append((self.timer_label, True))

        ToolTip(
            self.ch1_label,
            "ONLINE — статус ядра: загруженная модель, слои на GPU и потоки CPU.",
        )
        ToolTip(
            self.loader_label,
            "I/O и VRAM — загрузка/выгрузка модели и занятая видеопамять.",
        )
        ToolTip(
            self.neural_label,
            "NEURAL — пульс генерации: ожидание, размышление или число токенов.",
        )
        ToolTip(
            mods_title,
            "MODS — активные модули: Flash Attention, RAG, рассуждения и LoRA.",
        )
        ToolTip(
            self.ch4_label,
            "SPEED / CTX — скорость в токенах/сек и заполнение контекста.",
        )
        ToolTip(
            self.timer_label,
            "Таймер задачи: прошло / осталось (ETA), а также итог — "
            "ОБРЫВ (жёлтый), СБОЙ (красный) или ГОТОВО (зелёный).",
        )

        self.tabs = ctk.CTkTabview(
            sidebar,
            width=490,
            fg_color=theme.PANEL,
            border_width=1,
            border_color=theme.BORDER,
            segmented_button_fg_color=theme.PANEL_TOP,
            segmented_button_selected_color=theme.CRIMSON_DARK,
            segmented_button_selected_hover_color=theme.CRIMSON_HOVER,
            segmented_button_unselected_color=theme.PANEL_TOP,
            segmented_button_unselected_hover_color="#2D2D37",
            text_color=theme.TEXT,
        )
        self.tabs.grid(row=1, column=0, sticky="ew", padx=10, pady=(0, 4))
        for tab_name in ("Модель", "Генерация", "RAG", "Сервис", "Агент"):
            tab = self.tabs.add(tab_name)
            # Fixed content width: switching tabs must never resize the column.
            tab.configure(width=490)
        self._build_model_tab(self.tabs.tab("Модель"))
        self._build_generation_tab(self.tabs.tab("Генерация"))
        self._build_rag_tab(self.tabs.tab("RAG"))
        self._build_service_tab(self.tabs.tab("Сервис"))
        self.agent_tab = AgentTabBuilder(
            self.tabs.tab("Агент"),
            base_dir=BASE_DIR,
            on_change_callback=self._on_agent_tab_change,
            on_workspace_change=self._on_workspace_change,
            save_callback=self._save_agent_profile_values,
        )

        # ---------------------------- main area ---------------------------
        main = GlowFrame(
            self,
            corner_radius=0,
            glow_alpha=50,
            glow_corners=("tr", "br", "tl"),
        )
        main.grid(row=0, column=1, sticky="nsew")
        main.grid_columnconfigure(0, weight=1)
        main.grid_rowconfigure(0, weight=0)
        main.grid_rowconfigure(1, weight=1)

        # Browser-style tabs for the chats that are currently open.
        tabs_row = ctk.CTkFrame(main, fg_color="transparent")
        tabs_row.grid(row=0, column=0, sticky="ew", padx=(10, 18), pady=(10, 0))
        tabs_row.grid_columnconfigure(0, weight=1)
        self.chat_tabs = ctk.CTkScrollableFrame(
            tabs_row,
            orientation="horizontal",
            height=54,
            corner_radius=0,
            fg_color="transparent",
            scrollbar_fg_color="transparent",
            scrollbar_button_color="#4A4A58",
            scrollbar_button_hover_color="#6A6A7A",
        )
        self.chat_tabs.grid(row=0, column=0, sticky="ew")
        self.new_tab_btn = GradientButton(
            tabs_row,
            text="+",
            width=30,
            height=30,
            command=self.on_new_chat,
            variant="secondary",
            font=("Segoe UI", 14, "bold"),
        )
        self.new_tab_btn.grid(row=0, column=1, padx=(6, 0), sticky="n")
        ToolTip(self.new_tab_btn, "Открыть новый чат в отдельной вкладке.")

        self.chat = ctk.CTkScrollableFrame(main, corner_radius=10)
        self.chat.grid(row=1, column=0, sticky="nsew", padx=(10, 18), pady=(6, 6))
        self.chat.bind("<Configure>", self._on_chat_resize)
        _chat_canvas = getattr(self.chat, "_parent_canvas", None)
        if _chat_canvas is not None:
            for _seq in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
                self.bind_all(_seq, self._on_any_mousewheel, add="+")
        _chat_scrollbar = getattr(self.chat, "_scrollbar", None)
        if _chat_scrollbar is not None:
            _chat_scrollbar.bind(
                "<ButtonRelease-1>", self._on_chat_user_scroll, add="+"
            )

        # Attachment controls live right above the input field.
        attach_row = ctk.CTkFrame(main, fg_color="transparent")
        attach_row.grid(row=2, column=0, sticky="ew", padx=(10, 18), pady=(4, 2))
        self.attach_btn = GradientButton(
            attach_row, text="Файл…", width=82, height=28, command=self.on_attach
        )
        self.attach_btn.pack(side="left", padx=(0, 5))
        self.clear_attach_btn = GradientButton(
            attach_row,
            text="Очистить файлы",
            width=132,
            height=28,
            command=self.on_clear_attachments,
            variant="secondary",
        )
        self.clear_attach_btn.pack(side="left", padx=(0, 8))
        self.attach_label = ctk.CTkLabel(
            attach_row,
            text="",
            font=("Segoe UI", 11),
            text_color=theme.TEXT_MUTED,
            anchor="w",
        )
        self.attach_label.pack(side="left", fill="x", expand=True)

        history_row = ctk.CTkFrame(main, fg_color="transparent")
        history_row.grid(row=3, column=0, sticky="ew", padx=(10, 18), pady=(2, 2))
        self.compact_action_btn = GradientButton(
            history_row,
            text="Компактизация",
            width=150,
            height=30,
            command=self.on_compact_history,
            variant="primary",
        )
        self.compact_action_btn.pack(side="left", padx=(0, 8))
        self.smart_cleanup_btn = GradientButton(
            history_row,
            text="Умная очистка",
            width=150,
            height=30,
            command=self.on_smart_cleanup,
            variant="secondary",
        )
        self.smart_cleanup_btn.pack(side="left", padx=(0, 8))

        input_frame = ctk.CTkFrame(main, fg_color="transparent")
        input_frame.grid(row=4, column=0, sticky="ew", padx=(10, 18), pady=(2, 4))
        input_frame.grid_columnconfigure(0, weight=1)

        self.input_box = ctk.CTkTextbox(
            input_frame,
            height=88,
            wrap="word",
            font=("Segoe UI", 13),
            fg_color=theme.INPUT_BG,
            border_width=1,
            border_color=theme.BORDER,
            text_color=theme.TEXT,
        )
        self.input_box.grid(row=0, column=0, sticky="ew")
        self.input_box.bind("<Return>", self._on_enter)
        self.input_box.bind("<KP_Enter>", self._on_enter)
        self.input_box.bind("<Button-3>", self._show_input_menu)

        self.stop_btn = GradientButton(
            input_frame,
            text="СТОП ЧАТ",
            width=96,
            height=40,
            command=self.on_stop,
            variant="primary",
            state="disabled",
        )
        self.stop_btn.grid(row=0, column=1, padx=(8, 0), sticky="ns")
        ToolTip(
            self.stop_btn,
            "Остановить генерацию ответа в чате (модель закончит, ничего не убьёт)",
        )

        self.stop_agent_btn = GradientButton(
            input_frame,
            text="STOP AGENT",
            width=118,
            height=40,
            command=self.on_stop,
            variant="primary",
            state="disabled",
        )
        self.stop_agent_btn.grid(row=0, column=2, padx=(8, 0), sticky="ns")
        ToolTip(
            self.stop_agent_btn,
            "Аварийный стоп агента: прерывает шаг и убивает запущенный процесс Python",
        )
        self.stop_agent_btn.grid_remove()

        self.send_btn = GradientButton(
            input_frame,
            text="Отправить",
            width=120,
            height=40,
            command=self.on_send,
            variant="primary",
        )
        self.send_btn.grid(row=0, column=3, padx=(8, 0), sticky="ns")

        stats_row = ctk.CTkFrame(main, fg_color="transparent")
        stats_row.grid(row=5, column=0, sticky="ew", padx=(14, 18), pady=(0, 6))
        self.stats_label = ctk.CTkLabel(
            stats_row,
            text="Контекст: — · Скорость: —",
            font=("Segoe UI", 10),
            text_color=theme.TEXT_MUTED,
            anchor="w",
        )
        self.stats_label.pack(side="left")
        ctk.CTkLabel(
            stats_row,
            text="Enter — отправить · Shift+Enter — строка · Esc — стоп",
            font=("Segoe UI", 10),
            text_color=theme.TEXT_MUTED,
        ).pack(side="right")

        self._lockable = [
            self.send_btn,
            self.load_btn,
            self.unload_btn,
            self.new_chat_btn,
            self.history_btn,
            self.profile_menu,
            self.save_profile_btn,
            self.new_profile_btn,
            self.del_profile_btn,
            self.rag_btn,
            self.attach_btn,
            self.clear_attach_btn,
            self.compact_action_btn,
            self.smart_cleanup_btn,
            self.bench_btn,
            self.backup_btn,
            self.open_backup_btn,
            self.restore_btn,
            self.export_btn,
            self.new_tab_btn,
            self.cpsai_btn,
            self.import_settings_btn,
        ]
        self._refresh_controls()

    def _on_agent_tab_change(self) -> None:
        """Agent-tab change notification.

        Persistence is now explicit: the user clicks "Сохранить настройки"
        (dirty-state highlight lives in AgentTabBuilder). We intentionally do
        NOT auto-save here so unsaved changes stay visible. The values are
        mirrored into the in-memory profile immediately so Agent/Pipeline
        toggles apply to the next message even before pressing Save.
        """
        if self._busy():
            return
        try:
            self.agent_tab.save_to_profile(self._profile(self.active))
        except Exception:
            pass

    def _build_model_tab(self, tab):
        self._section(tab, "ПРОФИЛЬ")
        self.profile_var = ctk.StringVar(value=self.active)
        self.profile_menu = ctk.CTkOptionMenu(
            tab,
            values=[p["name"] for p in self.profiles],
            variable=self.profile_var,
            command=self.on_profile_change,
            dynamic_resizing=False,
        )
        self.profile_menu.pack(fill="x", padx=10, pady=(0, 6))

        row = ctk.CTkFrame(tab, fg_color="transparent")
        row.pack(fill="x", padx=10)
        self.save_profile_btn = GradientButton(
            row,
            text="Сохранить",
            height=28,
            command=self.on_save_profile,
            variant="primary",
        )
        self.save_profile_btn.pack(side="left", fill="x", expand=True, padx=(0, 4))
        self.new_profile_btn = GradientButton(
            row, text="Новый", height=28, command=self.on_new_profile
        )
        self.new_profile_btn.pack(side="left", fill="x", expand=True, padx=(0, 4))
        self.del_profile_btn = GradientButton(
            row,
            text="Удалить",
            height=28,
            command=self.on_delete_profile,
            fg_color="transparent",
            border_width=1,
            text_color=theme.TEXT,
        )
        self.del_profile_btn.pack(side="left", fill="x", expand=True)

        ToolTip(
            self.save_profile_btn,
            "Сохранить текущие настройки модели, LoRA, RAG и генерации "
            "в активный профиль.",
        )
        ToolTip(
            self.new_profile_btn,
            "Создать новый профиль с настройками по умолчанию.",
        )
        ToolTip(
            self.del_profile_btn,
            "Удалить активный профиль. Настройки других профилей не изменятся.",
        )

        self.import_settings_btn = GradientButton(
            tab,
            text="📥 Импорт настроек",
            height=28,
            command=self._open_import_settings_dialog,
            fg_color="transparent",
            border_width=1,
            text_color=theme.TEXT,
        )
        self.import_settings_btn.pack(fill="x", padx=10, pady=(6, 0))
        ToolTip(
            self.import_settings_btn,
            "Вставить настройки (JSON, таблица или текст) и применить "
            "одним нажатием.",
        )

        self._section(tab, "МОДЕЛЬ")
        self.model_var = ctk.StringVar(
            value=self.models[0] if self.models else "Модели не найдены"
        )
        model_row = ctk.CTkFrame(tab, fg_color="transparent")
        model_row.pack(fill="x", padx=10, pady=(0, 4))
        self.model_menu = ctk.CTkOptionMenu(
            model_row,
            values=self.models or ["Модели не найдены"],
            variable=self.model_var,
            dynamic_resizing=False,
        )
        self.model_menu.pack(side="left", fill="x", expand=True)
        self.refresh_btn = GradientButton(
            model_row,
            text="🔄",
            width=34,
            command=self.on_refresh_models,
            fg_color="transparent",
            border_width=1,
            text_color=theme.TEXT,
        )
        self.refresh_btn.pack(side="right", padx=(6, 0))
        ToolTip(
            self.refresh_btn,
            "Пересканировать папку «Models AI» на *.gguf и обновить список.",
        )

        self._section(tab, "LoRA-АДАПТЕР (НАСАДКА)")
        lora_row = ctk.CTkFrame(tab, fg_color="transparent")
        lora_row.pack(fill="x", padx=10, pady=(0, 2))
        self.lora_var = ctk.StringVar(value=NO_LORA)
        self.lora_var.trace_add("write", lambda *_: self._oled_refresh_mods())
        self.lora_menu = ctk.CTkOptionMenu(
            lora_row,
            values=[NO_LORA] + self.loras,
            variable=self.lora_var,
            dynamic_resizing=False,
        )
        self.lora_menu.pack(side="left", fill="x", expand=True)
        self.lora_refresh_btn = GradientButton(
            lora_row,
            text="⟳",
            width=34,
            command=self.on_refresh_loras,
            fg_color="transparent",
            border_width=1,
            text_color=theme.TEXT,
        )
        self.lora_refresh_btn.pack(side="right", padx=(6, 0))

        self._add_slider(tab, "lora_scale", "Сила LoRA", 0.0, 1.5, 30, decimals=2)
        self._add_slider(
            tab, "n_ctx", "Контекст, токенов", 1024, 8192, 14, decimals=0,
            tooltip="Размер контекстного окна в токенах. "
                    "Чем больше, тем длиннее диалог помнит модель. "
                    "Применяется при загрузке.",
        )
        self._add_slider(
            tab, "n_gpu_layers", "Слоёв на GPU (100 = все)", 0, 100, 20,
            decimals=0,
            tooltip="Сколько слоёв модели выгрузить на видеокарту. "
                    "100 — все слои, 0 — только CPU. Применяется при загрузке.",
        )
        self._add_slider(
            tab, "n_threads", "Потоков CPU", 1, 16, 15, decimals=0,
            tooltip="Количество потоков процессора для генерации. "
                    "Обычно равно числу физических ядер. Применяется при загрузке.",
        )

        note = ctk.CTkLabel(
            tab,
            text="Контекст, LoRA, GPU-слои и потоки применяются при загрузке.",
            font=("Segoe UI", 10),
            text_color=theme.TEXT_MUTED,
            justify="left",
            wraplength=336,
            anchor="w",
        )
        note.pack(fill="x", padx=12, pady=(4, 0))

        load_row = ctk.CTkFrame(tab, fg_color="transparent")
        load_row.pack(fill="x", padx=10, pady=(10, 8))
        self.load_btn = GradientButton(
            load_row,
            text="Загрузить модель",
            height=38,
            command=self.on_load_model,
            variant="primary",
        )
        self.load_btn.pack(side="left", fill="x", expand=True, padx=(0, 6))
        self.unload_btn = GradientButton(
            load_row,
            text="Выгрузить",
            width=112,
            height=38,
            command=self.on_unload_model,
            fg_color="transparent",
            border_width=1,
            text_color=theme.TEXT,
        )
        self.unload_btn.pack(side="right")

        ToolTip(
            self.load_btn,
            "Загрузить выбранную модель с текущими параметрами контекста, "
            "GPU-слоёв, потоков и LoRA.",
        )
        ToolTip(
            self.unload_btn,
            "Выгрузить модель из памяти и освободить GPU.",
        )

    def _build_generation_tab(self, tab):
        self._add_slider(
            tab, "temperature", "Температура (фантазия)", 0.0, 2.0, 40, decimals=2
        )
        self._add_slider(tab, "top_p", "Top-P (отбор слов)", 0.0, 1.0, 100, decimals=2)
        self._add_slider(tab, "top_k", "Top-K (сколько вариантов)", 0, 100, 100, decimals=0)
        self._add_slider(
            tab, "repeat_penalty", "Штраф за повторы", 1.0, 2.0, 20, decimals=2
        )
        self._add_slider(
            tab, "max_tokens", "Максимум токенов ответа", 128, 4096, 31, decimals=0
        )

        self._section(tab, "СИСТЕМНЫЙ ПРОМПТ")
        self.system_box = ctk.CTkTextbox(
            tab,
            height=140,
            wrap="word",
            font=("Segoe UI", 12),
            fg_color=theme.INPUT_BG,
            border_width=1,
            border_color=theme.BORDER,
            text_color=theme.TEXT,
        )
        self.system_box.pack(fill="both", expand=True, padx=10, pady=(0, 4))

        switches = ctk.CTkFrame(tab, fg_color="transparent")
        switches.pack(fill="x", padx=12, pady=(4, 2))
        ctk.CTkSwitch(
            switches,
            text="Звук по завершении",
            variable=self.sound_var,
            font=("Segoe UI", 11),
        ).pack(anchor="w", pady=2)
        ctk.CTkSwitch(
            switches,
            text="Отключить рассуждения (<think</think>)",
            variable=self.disable_reasoning_var,
            font=("Segoe UI", 11),
        ).pack(anchor="w", pady=2)
        ctk.CTkLabel(
            tab,
            text="Ползунки действуют сразу, перезагружать модель не нужно.",
            font=("Segoe UI", 10),
            text_color=theme.TEXT_MUTED,
            justify="left",
            wraplength=336,
            anchor="w",
        ).pack(fill="x", padx=12, pady=(0, 6))

    def _build_rag_tab(self, tab):
        self._section(tab, "ПАПКА С ДОКУМЕНТАМИ")
        docs_row = ctk.CTkFrame(tab, fg_color="transparent")
        docs_row.pack(fill="x", padx=10, pady=(0, 4))
        self.docs_entry = ctk.CTkEntry(
            docs_row, placeholder_text="Docs", font=("Segoe UI", 12)
        )
        self.docs_entry.pack(side="left", fill="x", expand=True)
        self.browse_btn = GradientButton(
            docs_row,
            text="…",
            width=34,
            command=self.on_browse_docs,
            fg_color="transparent",
            border_width=1,
            text_color=theme.TEXT,
        )
        self.browse_btn.pack(side="right", padx=(6, 0))

        self._section(tab, "КОЛЛЕКЦИЯ В БАЗЕ")
        self.collection_entry = ctk.CTkEntry(
            tab, placeholder_text="qwen_coder", font=("Segoe UI", 12)
        )
        self.collection_entry.pack(fill="x", padx=10, pady=(0, 2))
        ctk.CTkLabel(
            tab,
            text="У каждого профиля своя коллекция — базы не смешиваются.",
            font=("Segoe UI", 10),
            text_color=theme.TEXT_MUTED,
            justify="left",
            wraplength=336,
            anchor="w",
        ).pack(fill="x", padx=12, pady=(0, 4))

        self._add_slider(tab, "rag_k", "Кусков из базы в контекст", 1, 8, 7, decimals=0)

        ctk.CTkSwitch(
            tab,
            text="Использовать базу знаний",
            variable=self.rag_enabled_var,
            font=("Segoe UI", 11),
        ).pack(anchor="w", padx=12, pady=(8, 6))

        self.rag_btn = GradientButton(
            tab,
            text="Обновить базу RAG",
            height=36,
            command=self.on_update_rag,
            fg_color="transparent",
            border_width=1,
            text_color=theme.TEXT,
        )
        self.rag_btn.pack(fill="x", padx=10, pady=(2, 6))

        self.rag_info = ctk.CTkLabel(
            tab,
            text="Документов: —",
            font=("Segoe UI", 11),
            anchor="w",
            justify="left",
        )
        self.rag_info.pack(fill="x", padx=12)

        ctk.CTkLabel(
            tab,
            text=(
                "«Обновить базу» перечитывает папку, режет файлы на куски и "
                "пересобирает коллекцию. Перед ответом помощник ищет похожие "
                "куски и показывает источники."
            ),
            font=("Segoe UI", 10),
            text_color=theme.TEXT_MUTED,
            justify="left",
            wraplength=336,
            anchor="w",
        ).pack(fill="x", padx=12, pady=(6, 6))

    def _build_service_tab(self, tab):
        self._section(tab, "РЕЗЕРВНЫЕ КОПИИ")
        self.backup_btn = GradientButton(
            tab, text="Создать бэкап", height=34, command=self.on_backup
        )
        self.backup_btn.pack(fill="x", padx=10, pady=(0, 5))
        self.open_backup_btn = GradientButton(
            tab,
            text="Открыть папку бэкапов",
            height=32,
            command=self.on_open_backups,
            fg_color="transparent",
            border_width=1,
            text_color=theme.TEXT,
        )
        self.open_backup_btn.pack(fill="x", padx=10, pady=(0, 5))
        self.restore_btn = GradientButton(
            tab,
            text="Восстановить из ZIP",
            height=32,
            command=self.on_restore,
            fg_color="transparent",
            border_width=1,
            text_color=theme.TEXT,
        )
        self.restore_btn.pack(fill="x", padx=10, pady=(0, 6))
        ctk.CTkLabel(
            tab,
            text=(
                "Бэкап пакует код, профили, историю и базу знаний в backups. "
                "Восстановление распаковывает архив в отдельную папку — "
                "приложение при этом не перезаписывается."
            ),
            font=("Segoe UI", 10),
            text_color=theme.TEXT_MUTED,
            justify="left",
            wraplength=336,
            anchor="w",
        ).pack(fill="x", padx=12, pady=(0, 6))

        self._section(tab, "ИНСТРУМЕНТЫ")
        self.export_btn = GradientButton(
            tab,
            text="Экспорт текущего чата",
            height=32,
            command=self.on_export_chat,
            fg_color="transparent",
            border_width=1,
            text_color=theme.TEXT,
        )
        self.export_btn.pack(fill="x", padx=10, pady=(0, 5))
        self.bench_btn = GradientButton(
            tab,
            text="Замерить скорость модели",
            height=32,
            command=self.on_benchmark,
            fg_color="transparent",
            border_width=1,
            text_color=theme.TEXT,
        )
        self.bench_btn.pack(fill="x", padx=10, pady=(0, 6))

        ctk.CTkLabel(
            tab,
            text=(
                "Горячие клавиши: Ctrl+N — новый чат, Ctrl+H — история, "
                "Ctrl+S — сохранить профиль, Esc — остановить генерацию."
            ),
            font=("Segoe UI", 10),
            text_color=theme.TEXT_MUTED,
            justify="left",
            wraplength=336,
            anchor="w",
        ).pack(fill="x", padx=12, pady=(4, 6))

    def _section(self, parent, text):
        ctk.CTkLabel(
            parent,
            text=text,
            font=("Segoe UI", 10, "bold"),
            text_color=theme.CRIMSON_BRIGHT,
            anchor="w",
        ).pack(fill="x", padx=12, pady=(8, 2))

    def _add_slider(self, parent, key, title, frm, to, steps, decimals=2,
                    suffix="", tooltip=None):
        block = ctk.CTkFrame(parent, fg_color="transparent")
        block.pack(fill="x", padx=10, pady=(6, 0))
        head = ctk.CTkFrame(block, fg_color="transparent")
        head.pack(fill="x")
        title_label = ctk.CTkLabel(
            head, text=title, font=("Segoe UI", 11), anchor="w"
        )
        title_label.pack(side="left")
        value_label = ctk.CTkLabel(
            head, text="", font=("Segoe UI", 11, "bold"), anchor="e"
        )
        value_label.pack(side="right")

        var = ctk.DoubleVar(value=float(DEFAULT_FORM.get(key, frm)))
        slider = ctk.CTkSlider(
            block,
            from_=frm,
            to=to,
            number_of_steps=steps,
            variable=var,
            command=lambda value, k=key: self._update_slider_label(k, value),
        )
        slider.pack(fill="x", pady=(2, 0))

        if tooltip:
            ToolTip(title_label, tooltip)
            ToolTip(slider, tooltip)

        self.slider_vars[key] = var
        self.slider_labels[key] = (value_label, decimals, suffix)
        self._update_slider_label(key, var.get())

    def _update_slider_label(self, key, value):
        label, decimals, suffix = self.slider_labels[key]
        if decimals == 0:
            shown = f"{int(round(float(value))):,}".replace(",", " ")
        else:
            shown = f"{float(value):.{decimals}f}"
        label.configure(text=shown + suffix)

    # -- helpers ------------------------------------------------------------
    def _scan_models(self):
        try:
            return sorted(p.name for p in MODELS_DIR.glob("*.gguf"))
        except Exception:
            return []

    def _scan_loras(self):
        try:
            return sorted(p.name for p in LORA_DIR.glob("*.gguf"))
        except Exception:
            return []

    def _wrap(self):
        width = self.chat.winfo_width()
        return max(280, width - 110) if width > 1 else 620

    def _on_chat_resize(self, event=None):
        self._window_resizing = True
        width = event.width if event is not None else self.chat.winfo_width()
        self._pending_wrap = max(280, width - 110)
        if self._resize_after_id is not None:
            try:
                self.after_cancel(self._resize_after_id)
            except Exception:
                pass
        self._resize_after_id = self.after(120, self._apply_chat_wrap)

    def _apply_chat_wrap(self):
        self._resize_after_id = None
        wrap = self._pending_wrap or self._wrap()
        for label in self.bubbles:
            try:
                label.set_wrap(wrap)
            except Exception:
                pass
        self._window_resizing = False
        self._refresh_chat_scrollregion()

    def _is_near_bottom(self):
        try:
            _first, bottom = self.chat._parent_canvas.yview()
            return bottom >= 0.92
        except Exception:
            return True

    def _refresh_chat_scrollregion(self):
        # Always refresh the scrollregion. The old `if self._window_resizing:
        # return` guard got stuck True while content streamed in, so the
        # scrollregion never grew and the canvas believed everything already
        # fit on screen -> auto-scroll had nothing to scroll to.
        try:
            canvas = self.chat._parent_canvas
            self.chat.update_idletasks()
            canvas.update_idletasks()
            bbox = canvas.bbox("all")
            if bbox:
                canvas.configure(scrollregion=bbox)
        except Exception:
            pass

    def _on_any_mousewheel(self, event=None):
        try:
            widget = event.widget if event is not None else None
        except Exception:
            widget = None
        chat_canvas = getattr(self.chat, "_parent_canvas", None)
        while widget is not None:
            if widget is self.chat or widget is chat_canvas:
                self._on_chat_user_scroll()
                return
            widget = getattr(widget, "master", None)

    def _on_chat_user_scroll(self, _event=None):
        self.after_idle(self._sync_autoscroll)

    def _sync_autoscroll(self):
        try:
            self._autoscroll = self._is_near_bottom()
        except Exception:
            self._autoscroll = True

    def _scroll_chat_to_bottom(self, force=False):
        """Smart chat auto-scroll.

        force=True  -> always jump to the very bottom (user send, tool
                       approval card, generation finished).
        force=False -> keep pinned only if the user is already near the
                       bottom; if they scrolled up to read history, leave
                       their position alone.
        """
        try:
            canvas = self.chat._parent_canvas
        except Exception:
            return
        try:
            if force:
                self._autoscroll = True
                self.chat.update_idletasks()
                canvas.update_idletasks()
                canvas.yview_moveto(1.0)
                return
            _first, bottom = canvas.yview()
            # `_autoscroll` is maintained by user-scroll events and is the
            # reliable signal: after new content is appended the view fraction
            # drops even though the user never scrolled, so a bare fraction
            # check would wrongly refuse to follow the stream.
            if self._autoscroll or bottom >= 0.92:
                canvas.yview_moveto(1.0)
        except Exception:
            pass

    def _scroll_bottom(self, force=False):
        self._scroll_chat_to_bottom(force=force)

    def _agent_tool_badge(self, name, body, complete):
        """Compact inline status badge replacing a raw tool-call payload."""
        path_hint = ""
        body = body or ""
        try:
            data = json.loads(body.strip())
            if isinstance(data, dict):
                raw = data.get("path") or data.get("file") or ""
                if raw:
                    path_hint = f" ({Path(str(raw)).name})"
        except Exception:
            m = re.search(r'"path"\s*:\s*"([^"]+)"', body)
            if m:
                path_hint = f" ({Path(m.group(1)).name})"
        if not complete:
            counter = len(body)
            lines = body.count("\n") + 1 if body else 0
            return (
                f"⚙️ Running tool: {name}{path_hint}… "
                f"{counter} chars / {lines} lines"
            )
        return f"⚙️ {name}{path_hint}"

    def _strip_agent_tool_markup(self, raw):
        """Return (visible_text, badge_or_None) with tool payloads hidden.

        Raw ``<tool ...>`` / ``<write_file ...>`` blocks are replaced by a
        compact badge; the detailed payload is never dumped into the bubble.
        """
        text = raw or ""
        out = []
        pos = 0
        badge = None
        while True:
            match = _AGENT_TOOL_START_RE.search(text, pos)
            if not match:
                out.append(text[pos:])
                break
            out.append(text[pos:match.start()])
            name = (match.group(1) or match.group(2) or "").strip()
            if match.group(1):
                close = re.search(r"</tool\s*>", text[match.end():], re.IGNORECASE)
            else:
                close = re.search(
                    r"</" + re.escape(name) + r"\s*>", text[match.end():], re.IGNORECASE
                )
            if close:
                body = text[match.end():match.end() + close.start()]
                out.append(self._agent_tool_badge(name, body, complete=True))
                pos = match.end() + close.end()
            else:
                body = text[match.end():]
                badge = self._agent_tool_badge(name, body, complete=False)
                pos = len(text)
                break
        return "".join(out), badge

    def _render_stream(self):
        if self.stream_label is not None:
            try:
                visible = self.stream_text
                if self.agent_busy:
                    visible, badge = self._strip_agent_tool_markup(self.stream_text)
                    if badge:
                        visible = (visible.rstrip() + "\n" + badge).strip()
                self.stream_label.set_text(visible or "…")
            except Exception:
                pass
        self._stream_dirty = False
        self._last_stream_ui = time.time()
        self._refresh_chat_scrollregion()
        self._scroll_bottom()

    def _add_bubble(self, role, text):
        is_user = role == "user"
        if role == "tool":
            color = "#2A1A1E"
            border = "#5C3439"
        elif is_user:
            color = "#7F1D1D"
            border = theme.CRIMSON_BRIGHT
        else:
            color = theme.PANEL_TOP
            border = theme.BORDER

        outer = ctk.CTkFrame(self.chat, fg_color="transparent")
        outer.pack(fill="x", padx=6, pady=4)

        titles = {"user": "Вы", "assistant": "Помощник", "tool": "Система"}
        title = titles.get(role, role)
        if text.startswith("[Сжатая память диалога]"):
            title = "Память"
        header = ctk.CTkLabel(
            outer,
            text=title,
            font=("Segoe UI", 10, "bold"),
            text_color=theme.TEXT_MUTED,
            anchor="w",
        )
        header.pack(anchor="e" if is_user else "w", padx=8)

        bubble = ctk.CTkFrame(
            outer,
            fg_color=color,
            border_width=1,
            border_color=border,
            corner_radius=12,
        )
        bubble.pack(side="right" if is_user else "left")

        extra_menu = None
        if role == "assistant":
            extra_menu = [
                ("Повторить генерацию", self.on_regenerate),
                ("Продолжить", self.on_continue),
            ]
        label = SelectableMessage(
            bubble,
            text=text,
            wrap_px=self._wrap(),
            bg=color,
            fg=theme.WHITE if is_user else theme.TEXT,
            font=("Segoe UI", 13),
            extra_menu=extra_menu,
        )
        label.pack()
        self.bubbles.append(label)
        self._refresh_chat_scrollregion()
        self._scroll_bottom()
        return label

    def _show_input_menu(self, event):
        """Right-click menu for the chat input box."""
        textbox = getattr(self.input_box, "_textbox", None)
        if textbox is None:
            return
        menu = _make_menu(self)
        menu.add_command(
            label="Вырезать",
            command=lambda: textbox.event_generate("<<Cut>>"),
        )
        menu.add_command(
            label="Копировать",
            command=lambda: textbox.event_generate("<<Copy>>"),
        )
        menu.add_command(
            label="Вставить",
            command=lambda: textbox.event_generate("<<Paste>>"),
        )
        menu.add_command(
            label="Удалить",
            command=lambda: self._delete_input_selection(textbox),
        )
        menu.add_separator()
        menu.add_command(
            label="Выделить всё",
            command=lambda: textbox.tag_add("sel", "1.0", "end"),
        )
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()
        return "break"

    @staticmethod
    def _delete_input_selection(textbox):
        try:
            textbox.delete("sel.first", "sel.last")
        except tk.TclError:
            pass

    # -- agent approval bar ------------------------------------------------
    def _clear_approval_bar(self):
        bar = getattr(self, "_approval_bar", None)
        if bar is not None:
            try:
                bar.destroy()
            except Exception:
                pass
        self._approval_bar = None

    def _agent_approve(self, allowed):
        # Set approval_result on the active AgentLoop instance, not on App.
        # The AgentLoop checks its own approval_result after approval_event is set.
        if self.agent_loop is not None:
            self.agent_loop.approval_result = bool(allowed)
        self.approval_event.set()
        self._clear_approval_bar()
        self._set_status("AGENT: разрешено" if allowed else "AGENT: запрещено")
        self._scroll_bottom()

    def _add_approval_bar(self, tool_name, preview):
        self._clear_approval_bar()
        outer = ctk.CTkFrame(
            self.chat,
            fg_color=theme.PANEL,
            border_width=1,
            border_color=theme.CRIMSON,
            corner_radius=10,
        )
        outer.pack(fill="x", padx=6, pady=6)

        ctk.CTkLabel(
            outer,
            text=f"⚠ AGENT WAIT: разрешить {tool_name}?",
            font=("Segoe UI", 12, "bold"),
            anchor="w",
            text_color=theme.GOLD,
        ).pack(anchor="w", padx=12, pady=(8, 2))

        ctk.CTkLabel(
            outer,
            text=preview,
            justify="left",
            anchor="w",
            font=("Consolas", 11),
            text_color=theme.TEXT,
            wraplength=self._wrap(),
        ).pack(anchor="w", padx=12)

        row = ctk.CTkFrame(outer, fg_color="transparent")
        row.pack(anchor="w", padx=12, pady=8)
        GradientButton(
            row,
            text="Allow / Разрешить",
            width=150,
            height=28,
            variant="primary",
            command=lambda: self._agent_approve(True),
        ).pack(side="left", padx=(0, 8))
        GradientButton(
            row,
            text="Deny / Запретить",
            width=150,
            height=28,
            variant="secondary",
            command=lambda: self._agent_approve(False),
        ).pack(side="left")

        self._approval_bar = outer
        self._refresh_chat_scrollregion()
        self._scroll_bottom(force=True)

    def _clear_chat(self):
        for child in self.chat.winfo_children():
            child.destroy()
        self.bubbles.clear()
        self._approval_bar = None
        self.stream_label = None
        self.reasoning_label = None

    def _on_enter(self, event=None):
        # Shift+Enter inserts a newline, plain Enter sends the message.
        if event is not None and (event.state & 0x0001):
            return None
        self.on_send()
        return "break"

    def _set_status(self, text):
        self._oled_status = " ".join((text or "").split())
        self._oled_status_until = time.time() + 5.0

    def _restore_status(self):
        if self.model_loaded:
            self._set_status(self._loaded_text)
        else:
            self._set_status("Модель не загружена")

    def _flash_status(self, text):
        self._set_status(text)
        self.after(3000, self._restore_status)

    def _short_model_name(self):
        raw = (
            getattr(self.engine, "model_filename", "")
            or self.model_var.get()
            or ""
        )
        name = Path(raw).name
        if name.lower().endswith(".gguf"):
            name = name[:-5]
        return name if len(name) <= 22 else name[:21] + "…"

    def _oled_set_metrics(self):
        rate = f"{self.last_rate:.1f}" if self.last_rate else "—"
        total = self._ctx_total
        if not total:
            total = int(getattr(self.engine, "n_ctx", 0) or 0)
        if not total:
            try:
                total = int(round(self.slider_vars["n_ctx"].get()))
            except Exception:
                total = 0
        text = f"SPEED: {rate} t/s | CTX: {self._ctx_used} / {total}"
        self.ch4_label.configure(text=text)

    def _agent_recompute_eta(self):
        """Estimate remaining agent time from average per-step duration."""
        samples = getattr(self, "_agent_step_samples", None)
        if not samples:
            self._agent_eta = None
            return
        remaining = max(0, int(self.agent_max_steps) - int(self.agent_step))
        if remaining <= 0:
            self._agent_eta = 0
            return
        avg = sum(samples) / len(samples)
        self._agent_eta = avg * remaining

    @staticmethod
    def _fmt_mmss(seconds):
        try:
            total = max(0, int(round(float(seconds))))
        except (TypeError, ValueError):
            total = 0
        return f"{total // 60:02d}:{total % 60:02d}"

    def _task_begin(self, kind):
        """Start the OLED task timer for a new generation/agent/pipeline run."""
        self._task_start = time.monotonic()
        self._task_kind = str(kind or "")
        self._terminal = None

    def _task_end(self, kind, reason=""):
        """Freeze the timer and store a sticky terminal status."""
        if self._task_start is not None:
            elapsed = time.monotonic() - self._task_start
        else:
            elapsed = 0.0
        self._task_start = None
        self._terminal = {
            "kind": str(kind or "done"),
            "reason": " ".join(str(reason or "").split())[:60],
            "elapsed": elapsed,
        }

    def _oled_set_timer(self):
        """Render the task timer / sticky terminal status (OLED bottom line)."""
        label = getattr(self, "timer_label", None)
        if label is None:
            return
        try:
            if self._task_start is not None:
                elapsed = time.monotonic() - self._task_start
                text = f"⏱ Прошло: {self._fmt_mmss(elapsed)}"
                if self._task_kind in ("agent", "pipeline"):
                    eta = getattr(self, "_agent_eta", None)
                    if eta is None:
                        text += " | Осталось: расчёт..."
                    else:
                        text += f" | Осталось: ~{self._fmt_mmss(eta)}"
                label.configure(text=text, text_color="#00FF00")
            elif self._terminal is not None:
                term = self._terminal
                elapsed = self._fmt_mmss(term.get("elapsed", 0))
                kind = term.get("kind")
                reason = term.get("reason") or ""
                if kind == "abort":
                    text = f"⏹ ОБРЫВ | Прошло: {elapsed}"
                    if reason:
                        text += f" | {reason}"
                    label.configure(text=text, text_color="#FFC107")
                elif kind == "error":
                    text = f"❌ СБОЙ | Прошло: {elapsed}"
                    if reason:
                        text += f" | {reason}"
                    label.configure(text=text, text_color="#FF5555")
                else:
                    label.configure(
                        text=f"✅ ГОТОВО | Заняло: {elapsed}",
                        text_color="#00FF00",
                    )
            else:
                label.configure(text="⏱ Прошло: —", text_color="#38BDF8")
        except Exception:
            pass


    def _oled_set_vram(self, text):
        self.vram_label.configure(text=text)
        match = re.search(r"(\d+)", text or "")
        if match:
            self._vram_used = int(match.group(1))
            self.vram_bar.set(min(1.0, self._vram_used / self._vram_total))
        else:
            self._vram_used = 0
            self.vram_bar.set(0)

    def _oled_height_step(self, delta):
        idx = max(
            0, min(len(self._oled_heights) - 1, self._oled_height_idx + delta)
        )
        if idx == self._oled_height_idx:
            return
        self._oled_height_idx = idx
        self.oled.configure(height=self._oled_heights[idx])

    def _oled_font_step(self, delta):
        idx = max(
            0, min(len(self._oled_font_sizes) - 1, self._oled_font_idx + delta)
        )
        if idx == self._oled_font_idx:
            return
        self._oled_font_idx = idx
        self._oled_apply_font()

    def _oled_apply_font(self):
        size = self._oled_font_sizes[self._oled_font_idx]
        for widget, bold in self._oled_font_labels:
            try:
                widget.configure(
                    font=("Consolas", size, "bold") if bold
                    else ("Consolas", size)
                )
            except Exception:
                pass

    def _oled_refresh_mods(self):
        chips = getattr(self, "_mods_chips", None)
        if not chips:
            return
        flash = False
        if self.model_loaded:
            flag = getattr(self.engine, "flash_attn_active", None)
            flash = True if flag is None else bool(flag)
        lora_name = ""
        try:
            lora_name = self.lora_var.get()
        except Exception:
            pass
        states = {
            "FLASH": flash,
            "RAG": bool(self.rag_enabled_var.get()),
            "THINK": not bool(self.disable_reasoning_var.get()),
            "LORA": bool(lora_name and lora_name != NO_LORA),
        }
        for name, (name_lbl, val_lbl, on_color) in chips.items():
            enabled = states.get(name, False)
            color = on_color if enabled else "#666666"
            name_lbl.configure(text_color=color)
            val_lbl.configure(text="ON" if enabled else "OFF", text_color=color)

    def _oled_tick(self):
        if self._window_resizing:
            self.after(150, self._oled_tick)
            return
        try:
            self._oled_phase = (self._oled_phase + 1) % 20
            phase = self._oled_phase

            # Channel 1 — Engine State
            if self.model_loaded:
                gpu = getattr(self.engine, "n_gpu_layers", 0)
                gpu_text = "ALL" if isinstance(gpu, int) and gpu < 0 else gpu
                cpu = getattr(self.engine, "n_threads", None)
                if cpu is None:
                    try:
                        cpu = int(round(self.slider_vars["n_threads"].get()))
                    except Exception:
                        cpu = "?"
                self.ch1_label.configure(
                    text=(
                        f"● ONLINE: {self._short_model_name()} "
                        f"(GPU:{gpu_text} CPU:{cpu})"
                    )
                )
            else:
                self.ch1_label.configure(text="○ OFFLINE")

            # Channel 2 — Loader I/O + VRAM
            if self.loading:
                elapsed = max(0, int(time.time() - self._load_started))
                io_text = f"LOADING ({elapsed}s)"
            elif self.unloading:
                io_text = "UNLOADING..."
            elif self.last_error and not self.model_loaded:
                io_text = "ERR"
            else:
                io_text = "IDLE"
            if (
                io_text in ("IDLE", "ERR")
                and self._oled_status
                and time.time() < self._oled_status_until
                and not self.generating
            ):
                io_text += " · " + self._oled_status[:18]
            self.loader_label.configure(text=f"I/O: {io_text}")

            # Channel 3 — Neural Pulse
            if self.generating:
                pulse = abs((phase / 10.0) - 1.0)
                if self.stream_text:
                    self.neural_label.configure(
                        text=f"GENERATING: {self._gen_tokens} tok"
                    )
                    self.pulse_bar.set(0.55 + 0.45 * pulse)
                else:
                    self.neural_label.configure(text="THINKING")
                    self.pulse_bar.set(pulse)
            else:
                self.neural_label.configure(text="NEURAL: STANDBY")
                self.pulse_bar.set(0)

            # Channel 4 — Frame & Metrics
            self._oled_set_metrics()
            self._oled_set_timer()
            self._oled_refresh_mods()
            now = time.monotonic()
            if (
                now >= getattr(self, "_ctx_next_check", 0.0)
                and not self._busy()
                and not self.loading
                and not self.unloading
                and not self._ctx_worker_running
            ):
                self._ctx_next_check = now + 0.75
                self._schedule_context_refresh()
        except Exception:
            pass
        self.after(150, self._oled_tick)

    def _context_usage(self):
        """Return cached context usage; never calls llama.cpp on the Tk thread."""
        match = re.search(
            r"Контекст:\s*(\d+)\s*/\s*(\d+)", self.stats_label.cget("text")
        )
        if match:
            return int(match.group(1)), int(match.group(2))
        budget = int(getattr(self.engine, "n_ctx", 0) or 0)
        if not budget:
            try:
                budget = int(round(self.slider_vars["n_ctx"].get()))
            except Exception:
                budget = 0
        total = self._ctx_total or budget
        used = self._ctx_used
        if not used and self.history:
            used = sum(
                max(1, len(str(item.get("content", "") or "")) // 4)
                for item in self.history
            )
        return int(used), int(total or budget)

    def _context_signature(self):
        h = hashlib.md5()
        for item in self.history:
            h.update(str(item.get("role", "")).encode("utf-8", "replace"))
            h.update(b"\0")
            h.update(str(item.get("content", "")).encode("utf-8", "replace"))
            h.update(b"\0")
        budget = int(getattr(self.engine, "n_ctx", 0) or 0)
        if not budget:
            try:
                budget = int(round(self.slider_vars["n_ctx"].get()))
            except Exception:
                budget = 0
        sig = (
            str(getattr(self.engine, "model_filename", "") or ""),
            int(budget),
            len(self.history),
            h.hexdigest(),
        )
        return sig, budget

    def _schedule_context_refresh(self, force=False):
        """Queue a background token count; never block the Tk thread."""
        if not hasattr(self, "_ctx_rev"):
            return
        with self._ctx_state_lock:
            if self._ctx_worker_running:
                self._ctx_pending = True
                return
            sig, budget = self._context_signature()
            if not force and sig == self._ctx_sig and self._ctx_total:
                return
            self._ctx_sig = sig
            self._ctx_pending = False
            history = list(self.history)
            if not self.model_loaded or self.engine.llm is None:
                used = sum(
                    max(1, len(str(item.get("content", "") or "")) // 4)
                    for item in history
                    if item.get("content")
                )
                self._ctx_used = int(used)
                self._ctx_total = int(budget)
                self._oled_set_metrics()
                return
            texts = [str(item.get("content", "") or "") for item in history]
            self._ctx_rev += 1
            rev = self._ctx_rev
            self._ctx_worker_running = True
        threading.Thread(
            target=self._context_usage_worker,
            args=(texts, budget, sig, rev),
            daemon=True,
        ).start()

    def _context_usage_worker(self, texts, budget, sig, rev):
        used = None
        try:
            with self._engine_lock:
                if self.engine.llm is not None:
                    used = sum(self.engine.count_tokens(t) for t in texts if t)
                else:
                    used = sum(
                        max(1, len(str(t or "")) // 4) for t in texts if t
                    )
        except Exception:
            used = None
        with self._ctx_state_lock:
            if rev == self._ctx_rev:
                self._ctx_worker_running = False
        if used is not None:
            try:
                self.q.put(("ctx_usage", (int(used), int(budget), sig, rev)))
            except Exception:
                pass

    def on_cpsai_snapshot(self):
        """Writes a Markdown diagnostic snapshot next to app.py."""
        values = self._form_values()
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        loaded_model = ""
        if self.model_loaded:
            loaded_model = self.engine.model_filename or values["model"]

        lora_name = values["lora"]
        lora_scale = values["lora_scale"]

        vram = self.vram_label.cget("text").replace("VRAM:", "").strip()
        ram = _system_ram_text()
        rate = f"{self.last_rate:.1f} t/s" if self.last_rate else "—"
        used, budget = self._context_usage()

        flash = getattr(self.engine, "flash_attn_active", None)
        kv = getattr(self.engine, "kv_cache_type", None)
        if not self.model_loaded:
            flash_text = "— (модель не загружена)"
            kv_text = "— (модель не загружена)"
        elif flash is None:
            flash_text = "flash_attn=True (при несовместимости — авто-фолбэк)"
            kv_text = "Q8_0: type_k=8, type_v=8 (при несовместимости — дефолт)"
        else:
            flash_text = "включён" if flash else "выключен (фолбэк)"
            kv_text = str(kv) if kv else "дефолтный (фолбэк)"

        chunks_match = re.search(r"(\d+)", self.rag_info.cget("text"))
        chunks = (
            chunks_match.group(1)
            if chunks_match
            else "н/д (база не пересобиралась в этой сессии)"
        )

        # -- Агент и конвейер (безопасно: вкладка может быть ещё не построена) --
        agent_tab = getattr(self, "agent_tab", None)
        agent_mode = False
        pipeline_mode = False
        orchestrator_profile = ""
        maker_profile = ""
        checker_profile = ""
        max_revisions = 2
        active_tools = "нет"
        active_skills = "нет"
        active_hooks = "нет"
        if agent_tab is not None:
            try:
                agent_mode = bool(agent_tab.var_agent_mode.get())
                pipeline_mode = bool(agent_tab.var_pipeline_mode.get())
                orchestrator_profile = str(
                    getattr(agent_tab, "var_orchestrator_profile", None)
                    and agent_tab.var_orchestrator_profile.get() or ""
                )
                maker_profile = str(agent_tab.var_maker_profile.get() or "")
                checker_profile = str(agent_tab.var_checker_profile.get() or "")
                try:
                    max_revisions = int(agent_tab.var_max_revisions.get())
                except (TypeError, ValueError):
                    max_revisions = 2
                tools = (
                    [k for k, v in agent_tab.tool_vars.items() if bool(v.get())]
                    if getattr(agent_tab, "tool_vars", None)
                    else []
                )
                skills = (
                    [k for k, v in agent_tab.skill_vars.items() if bool(v.get())]
                    if getattr(agent_tab, "skill_vars", None)
                    else []
                )
                hooks = (
                    [k for k, v in agent_tab.hook_vars.items() if bool(v.get())]
                    if getattr(agent_tab, "hook_vars", None)
                    else []
                )
                active_tools = ", ".join(tools) if tools else "нет"
                active_skills = ", ".join(skills) if skills else "нет"
                active_hooks = ", ".join(hooks) if hooks else "нет"
            except Exception:
                pass

        available_profiles = ", ".join(
            str(p.get("name")) for p in self.profiles if isinstance(p, dict)
        )

        # -- Песочница: файлы в активной рабочей папке и бэкапы --
        files_list: list[str] = []
        try:
            _ws_raw = self.agent_tab.get_active_workspace() or (BASE_DIR / "workspace")
            _ws_dir = Path(_ws_raw).expanduser()
            if not _ws_dir.is_absolute():
                _ws_dir = BASE_DIR / _ws_dir
            _ws_dir = _ws_dir.resolve()
        except Exception:
            _ws_dir = (BASE_DIR / "workspace").resolve()
        if _ws_dir.is_dir():
            for _p in sorted(_ws_dir.rglob("*")):
                if _p.is_file():
                    _rel = _p.relative_to(_ws_dir).as_posix()
                    if _rel.startswith("skills") or _rel.startswith(".agent_tmp"):
                        continue
                    files_list.append(_rel)
                if len(files_list) >= 20:
                    break
        files_text = ", ".join(files_list) if files_list else "пусто"
        _bk_dir = _ws_dir / ".agent_tmp" / "backup"
        backups_count = len([_x for _x in _bk_dir.iterdir() if _x.is_file()]) if _bk_dir.is_dir() else 0
        ws_display = display_relative_path(_ws_dir, BASE_DIR, base_label="<APP_DIR>")

        lines = [
            "# Current program settings for AI",
            "",
            f"- **Дата и время:** {now}",
            f"- **Активный профиль:** {self.active}",
            "",
            "## Модель",
            f"- **Статус:** {'загружена' if self.model_loaded else 'не загружена'}",
            f"- **Выбранный GGUF:** {values['model']}",
            f"- **Загруженный GGUF:** {loaded_model or '—'}",
            f"- **LoRA:** {lora_name or 'без LoRA'}",
            f"- **Сила LoRA:** {lora_scale:.2f}",
            "",
            "## Железо и движок",
            f"- **n_ctx:** {values['n_ctx']}",
            f"- **n_gpu_layers:** {values['n_gpu_layers']}",
            f"- **n_threads:** {values['n_threads']}",
            f"- **Flash Attention:** {flash_text}",
            f"- **KV-кэш:** {kv_text}",
            "",
            "## Телеметрия",
            f"- **VRAM:** {vram}",
            f"- **RAM:** {ram}",
            f"- **Скорость последней генерации:** {rate}",
            f"- **Контекст:** {used} / {budget} токенов",
            "",
            "## Генерация",
            f"- **temperature:** {values['temperature']}",
            f"- **top_p:** {values['top_p']}",
            f"- **top_k:** {values['top_k']}",
            f"- **repeat_penalty:** {values['repeat_penalty']}",
            f"- **max_tokens:** {values['max_tokens']}",
            f"- **disable_reasoning:** {values['disable_reasoning']}",
            "",
            "### Системный промпт",
            "",
            "````text",
            values["system_prompt"],
            "````",
            "",
            "## RAG",
            f"- **rag_enabled:** {values['rag_enabled']}",
            f"- **docs_dir:** {values['docs_dir']}",
            f"- **collection:** {values['collection']}",
            f"- **rag_k:** {values['rag_k']}",
            f"- **Кусков в базе:** {chunks}",
            "",
            "## Агент и конвейер",
            f"- **Agent Mode:** {agent_mode}",
            f"- **Pipeline Mode:** {pipeline_mode}",
            f"- **Orchestrator Profile:** {orchestrator_profile}",
            f"- **Maker Profile:** {maker_profile}",
            f"- **Checker Profile:** {checker_profile}",
            f"- **Max Revisions:** {max_revisions}",
            f"- **Active tools / skills / hooks:** {active_tools}",
            f"- **Available profiles:** {available_profiles}",
            "",
            "## Песочница (workspace)",
            f"- **Workspace:** {ws_display}",
            f"- **Files:** {files_text}",
            f"- **Backups count:** {backups_count}",
            "",
            "## Последняя ошибка",
            self.last_error or "нет",
            "",
        ]

        path = BASE_DIR / "Current program settings for AI.md"
        tmp_path = path.with_name(path.name + ".tmp")
        try:
            # Atomic overwrite: write the whole snapshot to a temp file first,
            # then replace the old one in a single move. A crash mid-write can
            # never leave a half-written settings file behind.
            tmp_path.write_text("\n".join(lines), encoding="utf-8")
            os.replace(tmp_path, path)
            self._flash_status("Снимок CpsAI сохранён")
        except Exception as exc:
            try:
                if tmp_path.exists():
                    tmp_path.unlink()
            except OSError:
                pass
            self._set_status("Ошибка снимка CpsAI")
            messagebox.showerror("CpsAI", str(exc), parent=self)

    def _busy(self):
        """True while any operation owns the engine or shared state."""
        return bool(
            self.generating
            or self.agent_busy
            or self.loading
            or self.unloading
            or self.rag_busy
            or self.bench_busy
            or self.compacting
        )

    def _refresh_controls(self):
        busy = self._busy()
        state = "disabled" if busy else "normal"
        for widget in getattr(self, "_lockable", []):
            try:
                widget.configure(state=state)
            except Exception:
                pass
        self.load_btn.configure(
            text="Загрузка..." if self.loading else "Загрузить модель"
        )
        self.unload_btn.configure(
            text="Выгрузка..." if self.unloading else "Выгрузить"
        )
        self.unload_btn.configure(
            state="normal" if self.model_loaded and not busy else "disabled"
        )
        self.rag_btn.configure(
            text="Обновление базы..." if self.rag_busy else "Обновить базу RAG"
        )
        if self.generating:
            self.send_btn.configure(state="disabled")
        # Two different stops, never both at once:
        # "СТОП ЧАТ" stops a plain chat generation,
        # "STOP AGENT" aborts the agent and kills its running process.
        if self.agent_busy:
            self.stop_btn.grid_remove()
            self.stop_agent_btn.grid()
            self.stop_agent_btn.configure(state="normal")
        else:
            self.stop_agent_btn.grid_remove()
            self.stop_btn.grid()
            self.stop_btn.configure(
                state="normal" if self.generating else "disabled"
            )

    def _set_busy(self, busy):
        self.generating = busy
        self._refresh_controls()

    def _form_values(self):
        gpu = int(round(self.slider_vars["n_gpu_layers"].get()))
        return {
            "model": self.model_var.get(),
            "lora": "" if self.lora_var.get() == NO_LORA else self.lora_var.get(),
            "lora_scale": round(float(self.slider_vars["lora_scale"].get()), 2),
            "n_ctx": int(round(self.slider_vars["n_ctx"].get())),
            "n_gpu_layers": -1 if gpu >= 100 else gpu,
            "n_threads": int(round(self.slider_vars["n_threads"].get())),
            "temperature": round(float(self.slider_vars["temperature"].get()), 2),
            "top_p": round(float(self.slider_vars["top_p"].get()), 2),
            "top_k": int(round(self.slider_vars["top_k"].get())),
            "repeat_penalty": round(
                float(self.slider_vars["repeat_penalty"].get()), 2
            ),
            "max_tokens": int(round(self.slider_vars["max_tokens"].get())),
            "system_prompt": self.system_box.get("1.0", "end").strip()
            or DEFAULT_FORM["system_prompt"],
            "docs_dir": self.docs_entry.get().strip() or "Docs",
            "collection": self._safe_collection(
                self.collection_entry.get().strip() or self.active
            ),
            "rag_enabled": bool(self.rag_enabled_var.get()),
            "rag_k": int(round(self.slider_vars["rag_k"].get())),
            "disable_reasoning": bool(self.disable_reasoning_var.get()),
        }

    def _store_current_into(self, name):
        self._profile(name).update(self._form_values())

    def _apply_profile(self, name, initial=False):
        profile = self._profile(name)
        self.active = profile["name"]
        self.profile_var.set(self.active)

        self.agent_tab.load_from_profile(profile)
        self._apply_active_workspace()

        if profile.get("model") in self.models:
            self.model_var.set(profile["model"])
        elif self.models:
            self.model_var.set(self.models[0])

        lora_values = [NO_LORA] + self.loras
        saved_lora = profile.get("lora") or ""
        if saved_lora and saved_lora not in lora_values:
            lora_values.append(saved_lora)
        self.lora_menu.configure(values=lora_values)
        self.lora_var.set(saved_lora or NO_LORA)

        for key in (
            "lora_scale",
            "n_ctx",
            "n_threads",
            "temperature",
            "top_p",
            "top_k",
            "repeat_penalty",
            "max_tokens",
            "rag_k",
        ):
            value = float(profile.get(key, DEFAULT_FORM[key]))
            self.slider_vars[key].set(value)
            self._update_slider_label(key, value)

        gpu_layers = int(profile.get("n_gpu_layers", -1))
        gpu_value = 100 if gpu_layers < 0 else gpu_layers
        self.slider_vars["n_gpu_layers"].set(float(gpu_value))
        self._update_slider_label("n_gpu_layers", gpu_value)

        self.rag_enabled_var.set(bool(profile.get("rag_enabled", True)))
        self.disable_reasoning_var.set(
            bool(profile.get("disable_reasoning", False))
        )

        self.system_box.delete("1.0", "end")
        self.system_box.insert(
            "1.0", profile.get("system_prompt", DEFAULT_FORM["system_prompt"])
        )

        self.docs_entry.delete(0, "end")
        self.docs_entry.insert(0, profile.get("docs_dir", "Docs"))
        self.collection_entry.delete(0, "end")
        self.collection_entry.insert(0, profile.get("collection", "knowledge_base"))
        self.rag_info.configure(text="Документов: —")

        with self._rag_lock:
            old_rag = self.rag
            self.rag = None
            self._rag_key = None
        if old_rag is not None:
            try:
                old_rag.close()
            except Exception:
                pass

        if not initial:
            if self.model_loaded:
                self._set_status(
                    f"Профиль: {self.active}\nмодель загружена (проверь настройки)"
                )
            else:
                self._set_status("Модель не загружена")

    def _apply_active_workspace(self):
        """Apply the profile's active workspace to the tools and pipeline."""
        profile = self._profile(self.active)
        raw = profile.get("active_workspace")
        path = Path(raw) if isinstance(raw, str) and raw.strip() else None
        try:
            valid = bool(path and path.is_dir())
        except OSError:
            valid = False
        if not valid:
            path = BASE_DIR / "workspace"
            path.mkdir(parents=True, exist_ok=True)
            profile["active_workspace"] = str(path.resolve())
            if not profile.get("workspaces"):
                profile["workspaces"] = [str(path.resolve())]
            self._save_profiles()
        resolved = self.tool_executor.set_workspace(path)
        self.pipeline.set_base_dir(resolved)
        profile["active_workspace"] = str(resolved)
        if hasattr(self, "agent_tab"):
            shown = display_relative_path(resolved, BASE_DIR)
            self.agent_tab.workspace_status.configure(
                text=f"Активная папка: {shown or '—'}"
            )

    def _save_agent_profile_values(self, values: dict) -> None:
        """Write agent-tab values into the current profile and persist to disk."""
        if not isinstance(values, dict):
            return
        profile = self._profile(self.active)
        profile.update(values)
        self._save_profiles()
        self._apply_active_workspace()

    def _on_workspace_change(self):
        """Apply a workspace change to the tools/pipeline.

        The change is written into the in-memory profile so it takes effect
        immediately, but it is NOT persisted to disk here — the user must
        click "Сохранить настройки" (dirty-state highlight stays on).
        """
        if self._busy():
            return
        self.agent_tab.save_to_profile(self._profile(self.active))
        self._apply_active_workspace()

    # -- history ------------------------------------------------------------
    def _load_history(self):
        self.current_session = self.db.latest_session()
        if self.current_session is None:
            self.current_session = self.db.create_session()
        self._ensure_chat_tab(self.current_session)
        self._reload_chat_from_db()
        self._refresh_chat_tabs()

    def _reload_chat_from_db(self):
        self._clear_chat()
        self.history = []
        rows = self.db.load_messages(self.current_session)
        if not rows:
            self._add_bubble(
                "assistant",
                "Привет! Выбери профиль, загрузи модель и пиши вопрос.",
            )
        for role, content in rows:
            self._add_bubble(role, content)
            if role in ("user", "assistant"):
                self.history.append({"role": role, "content": content})
            elif role == "tool" and content.startswith("[Сжатая память диалога]"):
                # Memory block stays visible but is fed to the model as an
                # assistant turn, so it survives normal chat-template handling.
                self.history.append({"role": "assistant", "content": content})
        if self.history and self.history[-1]["role"] == "assistant":
            self.last_assistant_text = self.history[-1]["content"]
        else:
            self.last_assistant_text = ""
        self._refresh_chat_scrollregion()
        self._scroll_bottom(force=True)
        self._schedule_context_refresh(force=True)

    def _open_session(self, session_id):
        if self._busy():
            messagebox.showwarning(
                "Подождите", "Сначала дождись окончания текущей операции.",
                parent=self,
            )
            return
        self.current_session = session_id
        self._ensure_chat_tab(session_id)
        self._reload_chat_from_db()
        self._refresh_chat_tabs()
        self._set_status("Чат открыт")

    def _maybe_title(self, text):
        title = self.db.session_title(self.current_session)
        if title in (None, "", "Новый чат"):
            clean = " ".join(text.split())
            self.db.update_title(
                self.current_session, clean[:48] + ("…" if len(clean) > 48 else "")
            )
            self._refresh_chat_tabs()

    def on_new_chat(self):
        if self._busy():
            return
        self.current_session = self.db.create_session()
        self._ensure_chat_tab(self.current_session)
        self._reload_chat_from_db()
        self._refresh_chat_tabs()

    def _ensure_chat_tab(self, session_id):
        if session_id is not None and session_id not in self.open_tabs:
            self.open_tabs.append(session_id)

    def _refresh_chat_tabs(self):
        """Rebuild the browser-style tabs for the currently open chats."""
        if not hasattr(self, "chat_tabs"):
            return
        for widget in list(self.chat_tabs.winfo_children()):
            widget.destroy()

        sessions = {sid: title for sid, title, *_ in self.db.list_sessions()}
        if (
            self.current_session in sessions
            and self.current_session not in self.open_tabs
        ):
            self.open_tabs.append(self.current_session)
        self.open_tabs = [sid for sid in self.open_tabs if sid in sessions]
        if not self.open_tabs:
            return

        active_widget = None
        for session_id in self.open_tabs:
            title = sessions.get(session_id) or "Без названия"
            display = title if len(title) <= 28 else title[:27] + "…"
            active = session_id == self.current_session
            tab = ctk.CTkFrame(
                self.chat_tabs,
                corner_radius=6,
                fg_color="#7F1D1D" if active else theme.PANEL_TOP,
                border_width=1,
                border_color=(
                    theme.CRIMSON_BRIGHT if active else theme.BORDER
                ),
                height=30,
            )
            tab.pack(side="left", padx=(0, 4), pady=(2, 2))
            label = ctk.CTkLabel(
                tab,
                text=display,
                font=("Segoe UI", 11, "bold" if active else "normal"),
                text_color=theme.WHITE if active else theme.TEXT_DIM,
                anchor="w",
            )
            label.pack(side="left", padx=(8, 2), pady=3)
            close = GradientButton(
                tab,
                text="×",
                width=20,
                height=20,
                variant="secondary",
                font=("Segoe UI", 12, "bold"),
                command=lambda sid=session_id: self._close_chat_tab(sid),
            )
            close.pack(side="left", padx=(0, 4), pady=3)
            for widget in (tab, label):
                widget.bind(
                    "<Button-1>",
                    lambda event, sid=session_id: self._open_session(sid),
                )
            ToolTip(tab, title)
            if active:
                active_widget = tab

        if active_widget is not None:
            self.after_idle(
                lambda widget=active_widget: self._scroll_tab_into_view(widget)
            )

    def _scroll_tab_into_view(self, widget):
        try:
            if not widget.winfo_exists():
                return
            canvas = self.chat_tabs._parent_canvas
            canvas.update_idletasks()
            view_left = canvas.canvasx(0)
            view_right = view_left + canvas.winfo_width()
            left = widget.winfo_x()
            right = left + widget.winfo_width()
            if left < view_left or right > view_right:
                total = max(1, self.chat_tabs.winfo_width())
                target = (right - canvas.winfo_width()) / total
                canvas.xview_moveto(max(0.0, min(1.0, target)))
        except Exception:
            pass

    def _close_chat_tab(self, session_id):
        if self._busy():
            messagebox.showwarning(
                "Подождите",
                "Сначала дождись окончания текущей операции.",
                parent=self,
            )
            return
        if session_id not in self.open_tabs:
            return
        index = self.open_tabs.index(session_id)
        self.open_tabs.remove(session_id)
        if session_id == self.current_session:
            if self.open_tabs:
                next_id = self.open_tabs[min(index, len(self.open_tabs) - 1)]
                self._open_session(next_id)
            else:
                self.on_new_chat()
        else:
            self._refresh_chat_tabs()

    def _show_session_menu(self, event, session_id, parent_window=None):
        parent = parent_window or self
        menu = _make_menu(self)
        menu.add_command(
            label="Открыть", command=lambda sid=session_id: self._open_session(sid)
        )
        menu.add_separator()
        menu.add_command(
            label="Переименовать",
            command=lambda sid=session_id: self._rename_session(sid, parent),
        )
        menu.add_command(
            label="Удалить",
            command=lambda sid=session_id: self._delete_session(sid, parent),
        )
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    # -- profile actions ----------------------------------------------------
    def on_profile_change(self, choice):
        if self._busy():
            self.profile_var.set(self.active)
            return
        self._store_current_into(self.active)
        self.agent_tab.save_to_profile(self._profile(self.active))
        self._apply_profile(choice)
        self._save_profiles()

    def on_save_profile(self):
        if self._busy():
            return
        values = self._form_values()
        self._profile(self.active).update(values)
        self.collection_entry.delete(0, "end")
        self.collection_entry.insert(0, values["collection"])
        # Сохраняем настройки агента из вкладки
        self.agent_tab.save_to_profile(self._profile(self.active))
        self._save_profiles()
        self._flash_status(f"Профиль «{self.active}» сохранён")

    def _open_import_settings_dialog(self):
        """Modal Smart Config Dropzone: paste settings, preview, apply."""
        if self._busy():
            self._flash_status("Занято: дождись окончания операции")
            return
        existing = getattr(self, "_import_win", None)
        if existing is not None and existing.winfo_exists():
            existing.lift()
            return

        win = ctk.CTkToplevel(self)
        self._import_win = win
        win.title("📥 Импорт настроек")
        win.geometry("520x460")
        win.resizable(False, False)
        win.transient(self)
        try:
            win.grab_set()
            win.after(60, lambda: win.winfo_exists() and win.grab_set())
        except Exception:
            pass

        def close():
            self._import_win = None
            try:
                win.grab_release()
            except Exception:
                pass
            win.destroy()

        win.bind("<Escape>", lambda _event: (close(), "break")[1])
        win.protocol("WM_DELETE_WINDOW", close)

        ctk.CTkLabel(
            win, text="📥 Импорт настроек", font=("Segoe UI", 16, "bold")
        ).pack(anchor="w", padx=16, pady=(12, 2))
        ctk.CTkLabel(
            win,
            text="Вставь JSON, строки «ключ: значение» или Markdown-таблицу.",
            font=("Segoe UI", 11),
            text_color=theme.TEXT_MUTED,
            anchor="w",
            justify="left",
            wraplength=488,
        ).pack(fill="x", padx=16, pady=(0, 6))

        text_box = tk.Text(
            win,
            height=10,
            wrap="word",
            font=("Consolas", 10),
            bg=theme.INPUT_BG,
            fg=theme.TEXT,
            insertbackground=theme.TEXT,
            selectbackground=theme.CRIMSON_DARK,
            selectforeground=theme.WHITE,
            relief="flat",
            highlightthickness=1,
            highlightbackground=theme.BORDER,
            highlightcolor=theme.CRIMSON,
        )
        text_box.pack(fill="both", expand=True, padx=16, pady=(0, 6))

        btn_row = ctk.CTkFrame(win, fg_color="transparent")
        btn_row.pack(fill="x", padx=16, pady=(0, 6))
        GradientButton(
            btn_row,
            text="Вставить из буфера",
            width=170,
            height=28,
            variant="primary",
            command=lambda: _paste(),
        ).pack(side="left")
        GradientButton(
            btn_row,
            text="Очистить",
            width=100,
            height=28,
            variant="secondary",
            command=lambda: _clear(),
        ).pack(side="left", padx=(8, 0))

        ctk.CTkLabel(
            win, text="Распознано:", font=("Segoe UI", 11, "bold"), anchor="w"
        ).pack(fill="x", padx=16)
        preview = ctk.CTkLabel(
            win,
            text="Ничего не распознано.",
            font=("Segoe UI", 11),
            text_color=theme.TEXT_DIM,
            anchor="w",
            justify="left",
            wraplength=488,
            width=488,
        )
        preview.pack(fill="x", padx=16, pady=(2, 8))

        action_row = ctk.CTkFrame(win, fg_color="transparent")
        action_row.pack(fill="x", padx=16, pady=(0, 14))
        GradientButton(
            action_row,
            text="Применить и сохранить",
            height=32,
            variant="primary",
            command=lambda: _apply(),
        ).pack(side="left", fill="x", expand=True, padx=(0, 6))
        GradientButton(
            action_row,
            text="Отмена",
            height=32,
            width=110,
            variant="secondary",
            command=close,
        ).pack(side="right")

        def _parse():
            return parse_settings_text(
                text_box.get("1.0", "end"),
                [p["name"] for p in self.profiles],
                self.models,
            )

        def _update_preview(*_):
            preview.configure(text=_format_import_preview(_parse()))

        def _paste():
            try:
                data = self.clipboard_get()
            except Exception:
                data = ""
            if data:
                text_box.insert("end", data)
            _update_preview()

        def _clear():
            text_box.delete("1.0", "end")
            _update_preview()

        def _apply():
            parsed = _parse()
            close()
            self._apply_imported_settings(parsed)

        text_box.bind("<KeyRelease>", _update_preview)
        text_box.bind("<<Paste>>", lambda _e: win.after(10, _update_preview))
        _update_preview()

    def _create_profile_from_current(self, wanted):
        """Create a new profile named ``wanted`` (cloning the current profile's
        defaults), switch to it, and persist. Returns the actual name used."""
        self._store_current_into(self.active)
        name = self._unique_profile_name(str(wanted).strip())
        profile = dict(self._form_values())
        profile["name"] = name
        profile["collection"] = self._unique_collection(name)
        current = self._profile(self.active)
        profile["workspaces"] = list(current.get("workspaces") or [])
        profile["active_workspace"] = current.get("active_workspace") or ""
        self.profiles.append(profile)
        self.profile_menu.configure(values=[p["name"] for p in self.profiles])
        self._apply_profile(name)
        self._save_profiles()
        return name

    def _apply_imported_settings(self, parsed):
        """Apply parsed settings to the UI, persist, and report in the chat."""
        if self._busy():
            self._flash_status("Занято: настройки не применены")
            return
        if not isinstance(parsed, dict) or not parsed:
            self._flash_status("Ничего не распознано")
            self._add_bubble("tool", "📥 Импорт настроек: ничего не распознано.")
            return

        names = [p["name"] for p in self.profiles]

        # 1) Switch profile first (if a profile name was detected). If the named
        #    profile does not exist yet, create it (cloning the current profile)
        #    instead of overwriting the active one.
        target = parsed.get("profile")
        created_profile = None
        if target:
            if target in names:
                if target != self.active:
                    self._store_current_into(self.active)
                    self.agent_tab.save_to_profile(self._profile(self.active))
                    self._apply_profile(target)
            else:
                created_profile = self._create_profile_from_current(target)

        applied = []

        model = parsed.get("model")
        if model and model in self.models:
            self.model_var.set(model)
            applied.append(f"модель: {model}")

        for key, label in (
            ("n_ctx", "n_ctx"),
            ("n_threads", "потоки"),
            ("max_tokens", "max_tokens"),
            ("temperature", "температура"),
            ("top_p", "top_p"),
            ("top_k", "top_k"),
            ("repeat_penalty", "repeat_penalty"),
        ):
            if key in parsed:
                try:
                    self.slider_vars[key].set(float(parsed[key]))
                    self._update_slider_label(key, parsed[key])
                    applied.append(f"{label}: {parsed[key]}")
                except Exception:
                    pass

        if "n_gpu_layers" in parsed:
            g = int(parsed["n_gpu_layers"])
            ui_val = 100 if g < 0 else max(0, min(100, g))
            self.slider_vars["n_gpu_layers"].set(float(ui_val))
            self._update_slider_label("n_gpu_layers", ui_val)
            applied.append("GPU-слои: " + ("все" if g < 0 else str(g)))

        if "disable_reasoning" in parsed:
            self.disable_reasoning_var.set(bool(parsed["disable_reasoning"]))
            applied.append(
                "reasoning: " + ("выкл" if parsed["disable_reasoning"] else "вкл")
            )

        if "orchestrator_profile" in parsed and parsed["orchestrator_profile"] in names:
            self.agent_tab.var_orchestrator_profile.set(parsed["orchestrator_profile"])
            applied.append(f"Дирижёр: {parsed['orchestrator_profile']}")
        if "maker_profile" in parsed and parsed["maker_profile"] in names:
            self.agent_tab.var_maker_profile.set(parsed["maker_profile"])
            applied.append(f"Maker: {parsed['maker_profile']}")
        if "checker_profile" in parsed and parsed["checker_profile"] in names:
            self.agent_tab.var_checker_profile.set(parsed["checker_profile"])
            applied.append(f"Checker: {parsed['checker_profile']}")
        if "max_revisions" in parsed:
            rev = max(1, min(5, int(parsed["max_revisions"])))
            self.agent_tab.var_max_revisions.set(rev)
            applied.append(f"попыток ОТК: {rev}")

        # 2) Persist to disk via the existing profile save routine.
        values = self._form_values()
        self._profile(self.active).update(values)
        self.collection_entry.delete(0, "end")
        self.collection_entry.insert(0, values["collection"])
        self.agent_tab.save_to_profile(self._profile(self.active))
        self._save_profiles()
        # Import persisted everything -> clear the dirty highlight.
        self.agent_tab._set_dirty(False)

        if not applied:
            self._flash_status("Распознано, но нечего применить")
            self._add_bubble(
                "tool", "📥 Импорт настроек: распознанные поля не применились."
            )
            return

        msg = (
            f"📥 Импорт настроек применён к профилю «{self.active}»:\n"
            + ", ".join(applied)
            + "\nGPU-слои, контекст, потоки и LoRA вступят в силу при "
            "следующей загрузке модели."
        )
        if created_profile:
            msg = (
                f"📥 Импорт настроек: профиль «{created_profile}» не найден — "
                f"создан новый (копия текущего).\n" + msg
            )
        self._flash_status(f"Импорт настроек: применено ({len(applied)})")
        self._add_bubble("tool", msg)

    def on_new_profile(self):
        if self._busy():
            return
        dialog = ctk.CTkInputDialog(
            title="Новый профиль", text="Название профиля:", parent=self
        )
        wanted = dialog.get_input()
        if wanted is None or not wanted.strip():
            return
        self._store_current_into(self.active)

        name = self._unique_profile_name(wanted.strip())
        profile = dict(self._form_values())
        profile["name"] = name
        profile["collection"] = self._unique_collection(name)
        current = self._profile(self.active)
        profile["workspaces"] = list(current.get("workspaces") or [])
        profile["active_workspace"] = current.get("active_workspace") or ""
        self.profiles.append(profile)

        self.profile_menu.configure(values=[p["name"] for p in self.profiles])
        self._apply_profile(name)
        self._save_profiles()
        self._flash_status(f"Создан профиль «{name}»")

    def on_delete_profile(self):
        if self._busy():
            return
        if len(self.profiles) <= 1:
            messagebox.showwarning(
                "Профили", "Нельзя удалить последний профиль.", parent=self
            )
            return
        if not messagebox.askyesno(
            "Удалить профиль",
            f"Удалить профиль «{self.active}»?\n\n"
            "База знаний этой коллекции останется на диске.",
            parent=self,
        ):
            return

        self.profiles = [p for p in self.profiles if p["name"] != self.active]
        self.profile_menu.configure(values=[p["name"] for p in self.profiles])
        self._apply_profile(self.profiles[0]["name"])
        self._save_profiles()
        self._flash_status("Профиль удалён")

    # -- model actions ------------------------------------------------------
    def on_refresh_models(self):
        self.models = self._scan_models()
        values = self.models or ["Модели не найдены"]
        self.model_menu.configure(values=values)
        if self.model_var.get() not in values:
            self.model_var.set(values[0])
        self._flash_status(f"Найдено моделей: {len(self.models)}")

    def on_refresh_loras(self):
        self.loras = self._scan_loras()
        values = [NO_LORA] + self.loras
        self.lora_menu.configure(values=values)
        if self.lora_var.get() not in values:
            self.lora_var.set(NO_LORA)
        self._flash_status(f"Найдено LoRA-адаптеров: {len(self.loras)}")

    def on_load_model(self):
        if self._busy():
            return
        name = self.model_var.get()
        if not self.models or not name.endswith(".gguf"):
            messagebox.showwarning(
                "Нет модели",
                "В папке «Models AI» не найдено ни одного .gguf файла.",
                parent=self,
            )
            return

        lora_name = self.lora_var.get()
        lora_path = None
        if lora_name and lora_name != NO_LORA:
            candidate = LORA_DIR / lora_name
            if candidate.exists():
                lora_path = str(candidate)
            else:
                messagebox.showwarning(
                    "LoRA", f"Файл не найден:\n{candidate}", parent=self
                )
                return

        n_ctx = int(round(self.slider_vars["n_ctx"].get()))
        lora_scale = float(self.slider_vars["lora_scale"].get())
        gpu = int(round(self.slider_vars["n_gpu_layers"].get()))
        n_gpu_layers = -1 if gpu >= 100 else gpu
        n_threads = int(round(self.slider_vars["n_threads"].get()))

        self.model_loaded = False
        self.loading = True
        self._load_started = time.time()
        self._refresh_controls()
        self._set_status(f"Загрузка: {name}")
        threading.Thread(
            target=self._load_model_worker,
            args=(name, n_ctx, lora_path, lora_scale, n_gpu_layers, n_threads),
            daemon=True,
        ).start()

    def _load_model_worker(self, name, n_ctx, lora_path, lora_scale,
                           n_gpu_layers, n_threads):
        try:
            with self._engine_lock:
                self.engine.load_model(
                    name,
                    n_ctx=n_ctx,
                    lora_path=lora_path,
                    lora_scale=lora_scale,
                    n_gpu_layers=n_gpu_layers,
                    n_threads=n_threads,
                )
            lora_label = Path(lora_path).name if lora_path else ""
            self.q.put(("model_loaded", (name, lora_label)))
        except Exception as exc:
            self.q.put(("model_error", str(exc)))

    def on_unload_model(self):
        if self._busy():
            return
        if not self.model_loaded:
            self._flash_status("Модель не загружена")
            return
        self.unloading = True
        self._unload_started = time.time()
        self._refresh_controls()
        self._set_status("Выгрузка модели...")
        threading.Thread(target=self._unload_worker, daemon=True).start()

    def _unload_worker(self):
        try:
            with self._engine_lock:
                self.engine.unload_model()
            self.q.put(("model_unloaded", None))
        except Exception as exc:
            self.q.put(("model_unload_error", str(exc)))

    # -- RAG ----------------------------------------------------------------
    def _get_rag(self, profile_name, collection):
        with self._rag_lock:
            if self.rag is not None and self._rag_key == (profile_name, collection):
                return self.rag

            # Profile/collection changed: release the old client so its file
            # locks and embedder memory are gone before a new one is opened.
            if self.rag is not None:
                old_rag = self.rag
                self.rag = None
                self._rag_key = None
                try:
                    old_rag.close()
                except Exception:
                    pass

            from rag import RAGSystem

            self.q.put(("status", "Загрузка RAG-модели..."))
            db_path = self.engine.config.get("db_path", "chroma_db")
            db_dir = Path(db_path)
            if not db_dir.is_absolute():
                db_dir = BASE_DIR / db_dir

            rag = RAGSystem(str(db_dir), collection_name=collection)
            self.rag = rag
            self._rag_key = (profile_name, collection)
            return rag

    def _resolve_docs_dir(self, value):
        path = Path(value)
        if not path.is_absolute():
            path = BASE_DIR / path
        return path

    def on_browse_docs(self):
        chosen = filedialog.askdirectory(
            title="Папка с документами", initialdir=str(BASE_DIR)
        )
        if not chosen:
            return
        path = Path(chosen)
        try:
            shown = str(path.relative_to(BASE_DIR))
        except ValueError:
            shown = str(path)
        self.docs_entry.delete(0, "end")
        self.docs_entry.insert(0, shown)

    def on_update_rag(self):
        if self._busy():
            return
        collection = self._safe_collection(
            self.collection_entry.get().strip() or self.active
        )
        self.collection_entry.delete(0, "end")
        self.collection_entry.insert(0, collection)

        docs_dir = self._resolve_docs_dir(
            self.docs_entry.get().strip() or "Docs"
        )
        if not docs_dir.is_dir():
            messagebox.showwarning(
                "Папка не найдена",
                f"Нет папки с документами:\n{docs_dir}",
                parent=self,
            )
            return

        self.rag_busy = True
        self._refresh_controls()
        self._set_status("Обновление базы RAG...")
        threading.Thread(
            target=self._rag_worker,
            args=(str(docs_dir), collection, self.active),
            daemon=True,
        ).start()

    def _rag_worker(self, docs_dir, collection, profile_name):
        try:
            rag = self._get_rag(profile_name, collection)
            count = rag.update_base(docs_dir)
            total = rag.count()
            self.q.put(("rag_done", (count, total)))
        except Exception as exc:
            self.q.put(("rag_error", str(exc)))

    # -- attachments --------------------------------------------------------
    def on_attach(self):
        if self._busy():
            return
        paths = filedialog.askopenfilenames(
            title="Прикрепить документы",
            filetypes=[
                ("Документы", "*.txt *.md *.pdf"),
                ("Текст", "*.txt *.md"),
                ("PDF", "*.pdf"),
                ("Все файлы", "*.*"),
            ],
        )
        if not paths:
            return

        current = sum(len(text) for _, text in self.attachments)
        added = []
        for raw_path in paths:
            path = Path(raw_path)
            try:
                if path.suffix.lower() == ".pdf":
                    import pymupdf

                    doc = pymupdf.open(str(path))
                    text = "\n".join(page.get_text() for page in doc)
                    doc.close()
                else:
                    text = path.read_text(encoding="utf-8", errors="replace")
            except Exception as exc:
                messagebox.showerror(
                    "Файл", f"Не удалось прочитать {path.name}:\n{exc}",
                    parent=self,
                )
                continue

            text = text.strip()
            if not text:
                continue
            if len(text) > ATTACH_CHAR_LIMIT:
                text = text[:ATTACH_CHAR_LIMIT] + "\n… (обрезано)"
            if current + len(text) > ATTACH_TOTAL_LIMIT:
                messagebox.showwarning(
                    "Вложения",
                    "Суммарный размер файлов слишком большой.",
                    parent=self,
                )
                break
            current += len(text)
            self.attachments.append((path.name, text))
            added.append(path.name)

        if added:
            self._update_attach_label()
            self._flash_status(f"Прикреплено: {', '.join(added)}")

    def _update_attach_label(self):
        if not self.attachments:
            self.attach_label.configure(text="")
            return
        names = ", ".join(name for name, _ in self.attachments)
        total = sum(len(text) for _, text in self.attachments)
        if len(names) > 90:
            names = names[:87] + "…"
        self.attach_label.configure(text=f"📎 {names} · {total:,} симв.".replace(",", " "))

    def on_clear_attachments(self):
        self.attachments.clear()
        self._update_attach_label()
        self._flash_status("Вложения очищены")

    # -- generation ---------------------------------------------------------
    def _current_params(self):
        return {
            "max_tokens": int(round(self.slider_vars["max_tokens"].get())),
            "temperature": round(float(self.slider_vars["temperature"].get()), 2),
            "top_p": round(float(self.slider_vars["top_p"].get()), 2),
            "top_k": int(round(self.slider_vars["top_k"].get())),
            "repeat_penalty": round(
                float(self.slider_vars["repeat_penalty"].get()), 2
            ),
        }

    def on_send(self):
        if self._busy():
            return
        text = self.input_box.get("1.0", "end").strip()
        if not text:
            return
        if not self.model_loaded:
            messagebox.showwarning(
                "Модель не загружена",
                "Сначала выбери модель и нажми «Загрузить модель».",
                parent=self,
            )
            return

        attachments = list(self.attachments)
        self.attachments.clear()
        self._update_attach_label()

        self.input_box.delete("1.0", "end")
        self._add_bubble("user", text)
        self._scroll_bottom(force=True)
        self.db.add_message(self.current_session, "user", text)
        self._maybe_title(text)
        self.history.append({"role": "user", "content": text})

        attach_text = ""
        if attachments:
            names = ", ".join(name for name, _ in attachments)
            self._add_bubble("tool", "Приложено: " + names)
            attach_text = "\n\n".join(
                f"--- {name} ---\n{content}" for name, content in attachments
            )

        self._start_generation(
            list(self.history[-40:]),
            self.system_box.get("1.0", "end").strip(),
            self._current_params(),
            self.active,
            self._safe_collection(
                self.collection_entry.get().strip() or self.active
            ),
            attach_text,
        )

    def _start_generation(self, messages, system_prompt, params, profile_name,
                          collection, attach_text, rag_enabled=None, rag_k=None,
                          disable_reasoning=None):
        if self._busy():
            return

        profile = self._profile(profile_name)
        if bool(profile.get("agent_mode", False)):
            raw_ws = profile.get("active_workspace")
            ws_ok = False
            if isinstance(raw_ws, str) and raw_ws.strip():
                try:
                    ws_ok = Path(raw_ws).is_dir()
                except OSError:
                    ws_ok = False
            if not ws_ok:
                shown_ws = display_relative_path(raw_ws, BASE_DIR) or "—"
                messagebox.showerror(
                    "Рабочая папка",
                    f"Активная рабочая папка для агента недоступна: {shown_ws}\n"
                    "Загрузка агентской задачи остановлена.",
                    parent=self,
                )
                return
        if rag_enabled is None:
            rag_enabled = bool(self.rag_enabled_var.get())
        if rag_k is None:
            rag_k = int(round(self.slider_vars["rag_k"].get()))
        if disable_reasoning is None:
            disable_reasoning = bool(self.disable_reasoning_var.get())

        self._stream_session_id = self.current_session
        self.stream_text = ""
        self.reasoning_text = ""
        self.reasoning_label = None
        self.stream_label = self._add_bubble("assistant", "…")
        self._gen_tokens = 0
        self._ctx_used, self._ctx_total = self._context_usage()
        self.stats_label.configure(text="Контекст: подготовка… · Скорость: —")
        self.stop_event.clear()
        self.approval_result = False
        self.approval_event.clear()
        self.agent_busy = bool(self._profile(profile_name).get("agent_mode", False))
        if self.agent_busy:
            self.agent_step = 0
            self.agent_max_steps = 5
            self._agent_eta = None
            self._agent_step_samples = []
            self.agent_tab.set_workspace_controls_enabled(False)
        self._set_busy(True)
        if bool(profile.get("pipeline_mode", False)):
            task_kind = "pipeline"
        elif self.agent_busy:
            task_kind = "agent"
        else:
            task_kind = "chat"
        self._task_begin(task_kind)
        self._set_status("Генерация...")
        self._scroll_bottom(force=True)

        threading.Thread(
            target=self._generate_worker,
            args=(
                messages,
                system_prompt,
                params,
                profile_name,
                collection,
                attach_text,
                rag_enabled,
                rag_k,
                disable_reasoning,
                self.stop_event,
            ),
            daemon=True,
        ).start()

    def _generate_worker(self, messages, system_prompt, params, profile_name,
                         collection, attach_text, rag_enabled, rag_k,
                         disable_reasoning, stop_event):
        try:
            profile = self._profile(profile_name)
            agent_mode = bool(profile.get("agent_mode", False))
            system = system_prompt or DEFAULT_FORM["system_prompt"]
            if agent_mode:
                # Spec v2.1: completely replace the offline/no-tools directive
                # with the tactical ReAct prompt, whitelisting enabled tools.
                system = self._build_agent_system_prompt(profile)
            if attach_text:
                system += (
                    "\n\nДокументы, приложенные пользователем "
                    "(используй, если относятся к вопросу):\n" + attach_text
                )

            if rag_enabled and messages:
                try:
                    rag = self._get_rag(profile_name, collection)
                    found = rag.search_detailed(messages[-1]["content"], k=rag_k)
                    if found:
                        sources = sorted({item["source"] for item in found})
                        self.q.put(("sources", sources))
                        context = "\n\n".join(
                            f"[{item['source']}] {item['text']}" for item in found
                        )
                        system += (
                            "\n\nКонтекст из базы знаний "
                            "(используй, если он относится к вопросу):\n" + context
                        )
                except Exception as exc:
                    self.q.put(("status", f"RAG недоступен: {exc}"))

            if disable_reasoning and not agent_mode:
                system += "\n\nОтвечай сразу, без блока рассуждений."
            if agent_mode:
                self._run_agent_generation(
                    messages, system, params, profile, stop_event,
                    disable_reasoning=disable_reasoning,
                )
                return
            with self._engine_lock:
                composed = self._compose_messages(messages, system, params)
                if disable_reasoning:
                    # Empty reasoning block at the start of the assistant turn.
                    composed.append({
                        "role": "assistant",
                        "content": "<" + "think" + ">" + "</" + "think" + ">\n",
                    })
                context_tokens = sum(
                    self.engine.count_tokens(m["content"]) + 4 for m in composed
                )
                n_ctx = int(getattr(self.engine, "n_ctx", 4096))

                started = time.time()
                last_emit = started
                generated = 0
                full = ""

                for kind, token in self.engine.generate_stream_events(
                    composed, stop_event=stop_event, **params
                ):
                    if kind == "reasoning":
                        # UI thread accumulates reasoning_text in _poll_queue;
                        # do not mutate it here or text will be doubled.
                        self.q.put(("reasoning", token))
                    else:
                        full += token
                        generated += 1
                        self.q.put(("token", token))

                    now = time.time()
                    if now - last_emit >= 0.4:
                        rate = generated / max(now - started, 0.001)
                        self.q.put(
                            ("stats", (rate, context_tokens + generated, n_ctx))
                        )
                        last_emit = now

                elapsed = max(time.time() - started, 0.001)
                gen_tokens = self.engine.count_tokens(full)
                self.q.put(
                    ("stats", (gen_tokens / elapsed, context_tokens + gen_tokens, n_ctx))
                )
                self.q.put(("gen_done", (full, stop_event.is_set())))
        except Exception as exc:
            self.q.put(("gen_error", str(exc)))

    # -- pipeline (Maker / Checker) -----------------------------------------
    def _resolve_profile_model(self, profile: dict) -> str:
        """Resolve a profile's model to an available .gguf filename."""
        raw = str(profile.get("model") or "").strip()
        if raw:
            candidate = Path(raw).expanduser()
            if candidate.is_absolute():
                try:
                    if candidate.is_file():
                        return str(candidate)
                except OSError:
                    pass
            elif candidate.name in self.models:
                return candidate.name
            else:
                try:
                    if (MODELS_DIR / candidate).is_file():
                        return candidate.as_posix()
                except OSError:
                    pass
        return self.models[0] if self.models else ""

    def _pipeline_switch_profile(self, profile_name: str) -> bool:
        """Unload current GGUF and load target profile's GGUF under existing locks.

        Runs on a worker thread (pipeline). Holds the engine lock across the
        unload + load cycle so the model state never races.

        Safety guards:
          - No model currently loaded -> skip unload, load the target
            profile directly (nothing to free, clean start).
          - Engine already holds the target profile's GGUF AND a model is
            loaded -> return True immediately without unloading / reloading.
        """
        with self._engine_lock:
            try:
                profile = self._profile(profile_name)
                target_model = self._resolve_profile_model(profile)
                if not target_model:
                    raise RuntimeError("в папке Models AI нет ни одного .gguf файла")
                current_model = str(self.engine.model_filename or "")
                model_loaded = self.engine.llm is not None
                target_ready = bool(target_model) and (
                    current_model == target_model
                    or current_model == Path(target_model).name
                )

                if model_loaded and target_ready:
                    # Engine already holds exactly the target profile's GGUF:
                    # no unload / reload needed -> clean no-op success.
                    self._pipeline_active_profile = profile_name
                    return True

                if model_loaded:
                    self.engine.unload_model()

                model_path = target_model
                n_ctx = int(profile.get("n_ctx") or 4096)
                lora_path = str(profile.get("lora") or "").strip()
                lora_scale = float(profile.get("lora_scale") or 1.0)
                raw_layers = profile.get("n_gpu_layers")
                if raw_layers is None or raw_layers == "":
                    n_gpu_layers = -1
                else:
                    n_gpu_layers = int(raw_layers)
                if n_gpu_layers < 0:
                    n_gpu_layers = 100
                n_gpu_layers = min(n_gpu_layers, 100)
                n_threads = int(profile.get("n_threads") or 8)
                self.engine.load_model(
                    model_path,
                    n_ctx=n_ctx,
                    lora_path=lora_path,
                    lora_scale=lora_scale,
                    n_gpu_layers=n_gpu_layers,
                    n_threads=n_threads,
                )
                self.q.put(("model_loaded", (model_path, Path(lora_path).name if lora_path else "")))
                self._pipeline_active_profile = profile_name
            except Exception as exc:
                self.q.put((
                    "status",
                    f"Pipeline: не удалось переключить профиль «{profile_name}»: {exc}",
                ))
                # Engine resets itself to "no model" on load failure; tell the
                # UI so the Load button and model state do not stay stale.
                self.q.put(("model_unloaded", None))
                self._pipeline_active_profile = None
                return False
        return True

    def _pipeline_run_agent_step(
        self, prompt: str, work_subdir: str, tools=None, tool_choice=None
    ) -> str:
        """Run a scoped single-task AgentLoop restricted to ``work_subdir``.

        Returns the final text produced by the scoped agent run.
        """
        with self._engine_lock:
            profile = self._profile(self._pipeline_active_profile or self.active)
            # Route this step's file tools into its working subdirectory so the
            # Maker writes into .pipeline/drafts/step_N instead of the workspace
            # root. The target stays inside the sandbox root, so safety_guard's
            # workspace check remains valid.
            safety = self.tool_executor.safety
            original_workspace = safety.workspace
            target_workspace = original_workspace
            if work_subdir:
                try:
                    candidate = (Path(original_workspace) / work_subdir).resolve()
                    candidate.relative_to(Path(original_workspace).resolve())
                    candidate.mkdir(parents=True, exist_ok=True)
                    target_workspace = candidate
                except Exception:
                    target_workspace = original_workspace
            if target_workspace != original_workspace:
                self.tool_executor.set_workspace(target_workspace)
            try:
                # The pipeline must not depend on the selected profile's tool list:
                # a Maker profile with `enabled_tools: []` would otherwise be told
                # it has no tools and could never write a file. Always grant the
                # required file tools (intersected with what actually exists).
                available = set(self.tool_executor.tool_names())
                enabled_tools = [
                    name for name in (profile.get("enabled_tools") or [])
                    if name in available
                ]
                for required in PIPELINE_REQUIRED_TOOLS:
                    if required in available and required not in enabled_tools:
                        enabled_tools.append(required)
                prompt_profile = dict(profile)
                prompt_profile["enabled_tools"] = enabled_tools
                system = self._build_agent_system_prompt(prompt_profile)
                system += (
                    "\n\nThis task runs in the working directory: "
                    f"{work_subdir}. Write files with relative paths; they land "
                    "inside this directory."
                )
                loop = AgentLoop(
                    engine=self.engine,
                    tool_executor=self.tool_executor,
                    out_queue=None,
                    stop_event=self.stop_event,
                    approval_event=self.approval_event,
                    system_prompt=system,
                    enabled_tools=enabled_tools,
                    enabled_skills=list(profile.get("enabled_skills") or []),
                    base_dir=BASE_DIR,
                    max_steps=max(int(self.agent_max_steps), PIPELINE_AGENT_MAX_STEPS),
                    max_tokens=max(int(profile.get("max_tokens", 1024) or 1024), 2048),
                    temperature=float(profile.get("temperature", 0.7) or 0.7),
                    top_p=float(profile.get("top_p", 0.95) or 0.95),
                    top_k=int(profile.get("top_k", 40) or 40),
                    repeat_penalty=float(profile.get("repeat_penalty", 1.1) or 1.1),
                    # XML tool protocol (like normal agent mode). Native tool
                    # schemas are useless here: engine.generate_stream_events
                    # never yields delta["tool_calls"].
                    tools=tools if tools is not None else [],
                    tool_choice=tool_choice,
                    auto_approve_yellow=True,
                    disable_reasoning=bool(
                        profile.get("disable_reasoning", self.disable_reasoning_var.get())
                    ),
                    on_event=self._pipeline_agent_event,
                )
                result = loop.run(
                    prompt,
                    history=[],
                )
                try:
                    work_dir = target_workspace if work_subdir else None
                    wrote_files = bool(
                        work_dir
                        and work_dir.is_dir()
                        and any(p.is_file() for p in work_dir.rglob("*"))
                    )
                except Exception:
                    wrote_files = False
                if not wrote_files:
                    msg = (
                        f"[agent] no files written in {work_subdir}; "
                        f"raw reply preview: {(result or '')[:400]}"
                    )
                    logger = getattr(self, "pipeline", None)
                    if logger is not None and hasattr(logger, "_log"):
                        logger._log(msg)
                    else:
                        self.q.put(("pipeline_log", msg))
                return result
            finally:
                if target_workspace != original_workspace:
                    self.tool_executor.set_workspace(original_workspace)

    # -- agent mode (spec v2.1) --------------------------------------------
    def _build_agent_system_prompt(self, profile):
        enabled = [
            name for name in profile.get("enabled_tools") or []
            if name in self.tool_executor.tool_names()
        ]
        tools = self.tool_executor.get_prompt_block(enabled) if enabled else "(none)"
        prompt = AGENT_SYSTEM_PROMPT + tools
        prompt += (
            "\n\nWorkspace root: "
            f"{self.tool_executor.safety.workspace}. All relative paths are resolved "
            "against it; paths outside it are rejected."
        )
        return prompt

    def _agent_event(self, kind, *payload):
        """Bridge AgentLoop events into the Tk queue (worker thread only)."""
        if kind == "agent_stream_chunk":
            self.q.put(("token", payload[0]))
        elif kind == "agent_reasoning":
            self.q.put(("reasoning", payload[0]))
        elif kind == "agent_step":
            self.q.put(("agent_step", payload))
        elif kind == "agent_tool_call":
            self.q.put(("agent_tool_call", payload))
        elif kind == "agent_tool_result":
            self.q.put(("agent_tool_result", payload))
        elif kind == "agent_approval_request":
            self.q.put(("agent_approval_request", payload))
        elif kind == "agent_context_pruned":
            self.q.put(("status", "AGENT: контекст сжат"))
        elif kind == "agent_llm_stats":
            self.q.put(("agent_llm_stats", payload))

    def _pipeline_agent_event(self, kind, *payload):
        """Forward only timing events from pipeline agent steps.

        Pipeline steps run their own AgentLoop; we surface just the step/stats
        events so the OLED ETA can advance, without spamming the chat with
        tokens or tool bubbles (those are logged via ``pipeline_log``).
        """
        if kind in ("agent_step", "agent_llm_stats"):
            self._agent_event(kind, *payload)

    def _run_agent_generation(self, messages, system, params, profile, stop_event,
                              disable_reasoning=False):
        """Run the ReAct loop instead of single-turn streaming."""
        enabled = [
            name for name in profile.get("enabled_tools", [])
            if name in self.tool_executor.tool_names()
        ]
        # Pipeline steps add required tools on their own, so an empty
        # enabled_tools list must not block pipeline profiles.
        if not enabled and not bool(profile.get("pipeline_mode", False)):
            raise RuntimeError(
                "Agent mode включён, но в профиле нет доступных инструментов "
                "(enabled_tools)."
            )

        self.tool_executor.set_engine(self.engine)
        self.tool_executor.set_enabled_hooks(list(profile.get("enabled_hooks") or []))

        # Pipeline mode: run the full Maker -> Checker orchestration.
        if bool(profile.get("pipeline_mode", False)):
            user_goal = str(messages[-1].get("content") or "") if messages else ""
            summary = self._run_pipeline(profile, user_goal, stop_event)
            self.q.put(("gen_done", (summary, stop_event.is_set())))
            return

        loop = AgentLoop(
            engine=self.engine,
            tool_executor=self.tool_executor,
            out_queue=None,
            stop_event=stop_event,
            approval_event=self.approval_event,
            system_prompt=system,
            enabled_tools=enabled,
            enabled_skills=list(profile.get("enabled_skills") or []),
            base_dir=BASE_DIR,
            max_steps=self.agent_max_steps,
            max_tokens=int(params.get("max_tokens", 1024)),
            temperature=float(params.get("temperature", 0.7)),
            top_p=float(params.get("top_p", 0.95)),
            top_k=int(params.get("top_k", 40)),
            repeat_penalty=float(params.get("repeat_penalty", 1.1)),
            disable_reasoning=bool(disable_reasoning),
            on_event=self._agent_event,
        )
        self.agent_loop = loop

        user_text = ""
        history = []
        if messages:
            user_text = messages[-1].get("content", "")
            history = [dict(item) for item in messages[:-1]]

        with self._engine_lock:
            loop.run(user_text, history=history)

        self.q.put(("gen_done", (loop.last_answer, stop_event.is_set())))

    def _run_pipeline(self, profile: dict, user_goal: str, stop_event) -> str:
        """Run the Maker -> Checker pipeline for the active profile."""
        pipeline_mode = bool(profile.get("pipeline_mode", False))
        orchestrator_profile = str(profile.get("orchestrator_profile") or "")
        maker_profile = str(profile.get("maker_profile") or "")
        checker_profile = str(profile.get("checker_profile") or "")

        profile_names = {str(p.get("name")) for p in self.profiles if isinstance(p, dict)}
        if not pipeline_mode:
            return "Pipeline mode is disabled for this profile."
        if not orchestrator_profile or orchestrator_profile not in profile_names:
            orchestrator_profile = str(self.active)
        if maker_profile not in profile_names or not maker_profile:
            return "Pipeline error: unknown Maker profile."
        if checker_profile not in profile_names or not checker_profile:
            return "Pipeline error: unknown Checker profile."

        max_revisions = int(profile.get("max_revisions") or 2)
        self.pipeline.max_revisions = max_revisions
        # Reset the phase-profile pointer; each phase sets it via _switch.
        self._pipeline_active_profile = None
        # Refresh the pipeline's profile snapshot so newly created profiles
        # are visible to its _switch() validation.
        self.pipeline.profiles = {
            str(p.get("name")): p for p in self.profiles if isinstance(p, dict)
        }

        summary = self.pipeline.run(
            user_goal=user_goal,
            orchestrator_profile=orchestrator_profile,
            maker_profile=maker_profile,
            checker_profile=checker_profile,
        )
        return summary

    def _truncate_text(self, text, limit):
        if not text:
            return text
        current = self.engine.count_tokens(text)
        if current <= limit:
            return text
        ratio = limit / max(1, current)
        out = text[: max(1, int(len(text) * ratio) - 8)]
        while self.engine.count_tokens(out) > limit and len(out) > 32:
            out = out[: int(len(out) * 0.9)]
        return out + "\n… (сокращено)"

    def _compose_messages(self, history, system, params):
        """Умная обрезка: влезаем в n_ctx за вычетом ответа."""
        n_ctx = int(getattr(self.engine, "n_ctx", 4096))
        reserve = int(params.get("max_tokens", 1024)) + 128
        budget = max(512, n_ctx - reserve)

        system_budget = max(128, int(budget * 0.5))
        system = self._truncate_text(system, system_budget)
        used = self.engine.count_tokens(system) + 4

        kept = []
        for message in reversed(history):
            tokens = self.engine.count_tokens(message["content"]) + 8
            if used + tokens > budget:
                if not kept:
                    allowed = max(32, budget - used - 8)
                    kept.append(
                        {
                            "role": message["role"],
                            "content": self._truncate_text(
                                message["content"], allowed
                            ),
                        }
                    )
                break
            kept.append(message)
            used += tokens

        kept.reverse()
        if not kept and history:
            last = history[-1]
            allowed = max(32, budget - used - 8)
            kept = [
                {
                    "role": last["role"],
                    "content": self._truncate_text(last["content"], allowed),
                }
            ]

        return [{"role": "system", "content": system}] + kept

    def on_stop(self):
        if not (self.generating or self.agent_busy):
            return
        self.stop_event.set()
        # Unblock a pending YELLOW approval immediately.
        if self.agent_loop is not None:
            self.agent_loop.approval_result = False
        self.approval_event.set()
        # Terminate a running run_python subprocess without waiting for its
        # 15s timeout (Taskkill /F /T kills the whole tree).
        try:
            self.tool_executor.kill_active()
        except Exception:
            pass
        self._clear_approval_bar()
        self._set_status("Останавливаю...")

    def on_copy(self):
        text = self.last_assistant_text
        if not text:
            self._flash_status("Пока нечего копировать")
            return
        self.clipboard_clear()
        self.clipboard_append(text)
        self._flash_status("Ответ скопирован")

    def on_regenerate(self):
        if self._busy() or not self.model_loaded:
            return
        if not self.history or self.history[-1]["role"] != "assistant":
            self._flash_status("Нет ответа для повтора")
            return

        self.history.pop()
        self.db.delete_last_assistant(self.current_session)
        self._reload_chat_from_db()
        if not self.history or self.history[-1]["role"] != "user":
            self._flash_status("Нет вопроса для повтора")
            return

        self._start_generation(
            list(self.history[-40:]),
            self.system_box.get("1.0", "end").strip(),
            self._current_params(),
            self.active,
            self._safe_collection(
                self.collection_entry.get().strip() or self.active
            ),
            "",
        )

    def on_continue(self):
        if self._busy() or not self.model_loaded:
            return
        if not self.last_assistant_text:
            self._flash_status("Нет ответа для продолжения")
            return

        text = "Продолжи ответ с того места, где остановился. Не повторяй уже написанное."
        self._add_bubble("user", "Продолжить")
        self.db.add_message(self.current_session, "user", text)
        self.history.append({"role": "user", "content": text})
        self._start_generation(
            list(self.history[-40:]),
            self.system_box.get("1.0", "end").strip(),
            self._current_params(),
            self.active,
            self._safe_collection(
                self.collection_entry.get().strip() or self.active
            ),
            "",
        )

    # -- context management -------------------------------------------------
    def _context_edit_allowed(self):
        if self._busy():
            self._flash_status("Дождись окончания текущего процесса")
            return False
        return True

    def on_compact_history(self):
        if not self._context_edit_allowed():
            return
        if not self.model_loaded:
            messagebox.showwarning(
                "Модель не загружена",
                "Для ИИ-выжимки сначала загрузи модель.",
                parent=self,
            )
            return
        if len(self.history) <= 4:
            messagebox.showinfo(
                "Сжать историю",
                "Нужно больше 4 сообщений: старые сжимаются, "
                "а последние 2 остаются без изменений.",
                parent=self,
            )
            return

        session_id = self.current_session
        older = [dict(m) for m in self.history[:-2]]
        last_two = [dict(m) for m in self.history[-2:]]
        self.compacting = True
        self._refresh_controls()
        self._set_status("Сжатие истории...")
        threading.Thread(
            target=self._compact_history_worker,
            args=(session_id, older, last_two),
            daemon=True,
        ).start()

    def _compact_history_worker(self, session_id, older, last_two):
        try:
            if not self.model_loaded:
                raise RuntimeError("Модель не загружена")
            transcript = []
            for message in older:
                speaker = "Пользователь" if message["role"] == "user" else "Помощник"
                transcript.append(f"{speaker}: {message['content']}")

            messages = [
                {
                    "role": "system",
                    "content": "Ты — редактор памяти диалога. "
                    "Отвечай по-русски, кратко и только по фактам.",
                },
                {
                    "role": "user",
                    "content": "Сожми переписку в краткую память диалога на русском языке.\n"
                    "Сохрани цель разговора, важные факты, имена, числа, решения "
                    "и незавершённые задачи. Пиши только маркированный список, "
                    "без вступления.\n\nПереписка:\n\n" + "\n\n".join(transcript),
                },
            ]
            parts = []
            with self._engine_lock:
                for kind, chunk in self.engine.generate_stream_events(
                    messages,
                    max_tokens=512,
                    temperature=0.3,
                    top_p=0.9,
                    top_k=40,
                    repeat_penalty=1.0,
                ):
                    if kind == "content":
                        parts.append(chunk)
            summary = "".join(parts).strip()
            if not summary or summary.startswith("Ошибка: Модель не загружена"):
                raise RuntimeError("Модель вернула пустую выжимку")
            memory = "[Сжатая память диалога]\n" + summary
            self.q.put(("compact_done", (session_id, memory, last_two)))
        except Exception as exc:
            self.q.put(("compact_error", str(exc)))

    def _apply_compacted_history(self, session_id, memory, last_two):
        self.db.replace_messages(
            session_id,
            [{"role": "tool", "content": memory}] + last_two,
        )
        self._refresh_chat_tabs()
        if session_id == self.current_session:
            self._reload_chat_from_db()
        self._flash_status("История сжата")

    def on_smart_cleanup(self):
        """Keep last AI summary + last exchange, drop the middle of the chat."""
        if self._busy():
            return
        rows = self.db.load_messages(self.current_session)
        payload = _smart_cleanup_payload(rows)
        if payload is None:
            if len(rows) > 2:
                self.db.trim_messages(self.current_session, 2)
            else:
                self._flash_status("История уже короткая — нечего чистить.")
                return
        else:
            self.db.replace_messages(self.current_session, payload)
        self._reload_chat_from_db()
        self._refresh_chat_tabs()
        self._flash_status("Умная очистка применена")

    # -- chat history window ------------------------------------------------
    def _bind_hotkeys(self):
        self.bind("<Control-n>", lambda event: self.on_new_chat())
        self.bind("<Control-h>", lambda event: self.on_open_history())
        self.bind("<Control-s>", lambda event: self.on_save_profile())
        self.bind("<Escape>", lambda event: self.on_stop())

        self._install_edit_bindings(self)

        self._input_menu = _make_menu(self)
        for label, action in (
            ("Вырезать", "cut"),
            ("Копировать", "copy"),
            ("Вставить", "paste"),
        ):
            self._input_menu.add_command(
                label=label,
                command=lambda a=action: self._do_edit_action(
                    self._input_text(), a
                ),
            )
        self._input_text().bind("<Button-3>", self._show_input_menu)

    def _input_text(self):
        return getattr(self.input_box, "_textbox", self.input_box)

    def _install_edit_bindings(self, parent):
        for child in parent.winfo_children():
            try:
                cls = child.winfo_class()
            except Exception:
                continue
            if cls in ("Text", "Entry"):
                child.bind("<Control-KeyPress>", self._on_edit_ctrl_key)
            self._install_edit_bindings(child)

    def _on_edit_ctrl_key(self, event):
        if not (int(getattr(event, "state", 0)) & 0x4):
            return None
        actions = {67: "copy", 86: "paste", 88: "cut", 65: "select_all"}
        action = actions.get(int(getattr(event, "keycode", 0) or 0))
        if not action:
            return None
        self._do_edit_action(event.widget, action)
        return "break"

    def _do_edit_action(self, widget, action):
        try:
            cls = widget.winfo_class()
        except Exception:
            return
        if cls not in ("Text", "Entry"):
            return
        try:
            if action == "select_all":
                if cls == "Text":
                    widget.tag_add("sel", "1.0", "end-1c")
                    widget.mark_set("insert", "end-1c")
                    widget.see("insert")
                else:
                    widget.selection_range(0, "end")
                    widget.icursor("end")
                return

            if action in ("copy", "cut"):
                try:
                    start, end = widget.index("sel.first"), widget.index("sel.last")
                except Exception:
                    return
                text = widget.get(start, end)
                if not text:
                    return
                self.clipboard_clear()
                self.clipboard_append(text)
                if action == "cut":
                    widget.delete(start, end)
                return

            if action == "paste":
                text = self.clipboard_get()
                if not text:
                    return
                try:
                    start, end = widget.index("sel.first"), widget.index("sel.last")
                    widget.delete(start, end)
                except Exception:
                    pass
                widget.insert("insert", text)
        except Exception:
            pass

    def _show_input_menu(self, event):
        widget = event.widget
        try:
            widget.focus_set()
            widget.mark_set("insert", f"@{event.x},{event.y}")
        except Exception:
            pass
        try:
            self._input_menu.tk_popup(event.x_root, event.y_root)
        finally:
            self._input_menu.grab_release()

    def on_open_about(self):
        """Modal 'About' window styled like the app's dark/crimson theme."""
        if self._about_win is not None and self._about_win.winfo_exists():
            self._about_win.lift()
            self._about_win.focus_force()
            return

        win = ctk.CTkToplevel(self)
        self._about_win = win
        win.title("О программе — LOCAL AI")
        win.transient(self)
        win.resizable(False, False)

        def close():
            self._about_win = None
            try:
                win.grab_release()
            except Exception:
                pass
            try:
                win.destroy()
            except Exception:
                pass

        win.protocol("WM_DELETE_WINDOW", close)
        win.bind("<Escape>", lambda _event: (close(), "break")[1])

        root = GlowFrame(
            win,
            corner_radius=0,
            glow_alpha=65,
            glow_corners=("tl", "tr", "bl", "br"),
        )
        root.pack(fill="both", expand=True)

        title_row = ctk.CTkFrame(root, fg_color="transparent")
        title_row.pack(fill="x", padx=28, pady=(24, 0))
        ctk.CTkLabel(
            title_row,
            text=theme.APP_NAME,
            font=("Segoe UI", 28, "bold"),
            text_color=theme.TEXT,
        ).pack(side="left")
        ctk.CTkLabel(
            title_row,
            text=f"v{theme.APP_VERSION}",
            font=("Segoe UI", 12, "bold"),
            fg_color=theme.CRIMSON_DARK,
            text_color=theme.WHITE,
            corner_radius=8,
            padx=10,
            pady=3,
        ).pack(side="right", pady=4)

        ctk.CTkLabel(
            root,
            text="Локальная офлайн-студия ИИ · профили · LoRA · RAG · Агент",
            font=("Segoe UI", 12),
            text_color=theme.TEXT_DIM,
            anchor="w",
        ).pack(fill="x", padx=28, pady=(2, 0))

        ctk.CTkFrame(root, height=2, fg_color=theme.CRIMSON).pack(
            fill="x", padx=28, pady=(12, 10)
        )

        ctk.CTkLabel(
            root,
            text=(
                "LOCAL AI — локальная офлайн-студия для Windows: запускает "
                "любые GGUF-модели через llama.cpp/CUDA без сети и "
                "искусственных ограничений. Чат, RAG, LoRA, ReAct-агент, "
                "трёхэтапный конвейер, телеметрия и диагностика CpsAI."
            ),
            font=("Segoe UI", 12),
            text_color=theme.TEXT,
            justify="left",
            wraplength=644,
            anchor="w",
        ).pack(fill="x", padx=28, pady=(0, 12))

        build_text = (
            "PyInstaller onedir EXE · Windows"
            if getattr(sys, "frozen", False)
            else "Python GUI · Windows"
        )
        rows = [
            ("Приложение", f"{theme.APP_NAME} · {theme.APP_VERSION}"),
            ("Дата сборки", theme.APP_RELEASE_DATE),
            ("Движок", "llama.cpp / llama-cpp-python · CUDA · GGUF"),
            ("Интерфейс", "Python 3.11 · CustomTkinter 6 · Pillow"),
            (
                "Возможности",
                "LoRA + сила, ChromaDB RAG, ReAct-агент (7 инструментов), "
                "3-этапный конвейер, CpsAI-диагностика",
            ),
            ("Стек", "Windows · CUDA · ChromaDB · sentence-transformers"),
            ("Сборка", build_text),
            ("Автор", theme.APP_AUTHOR),
            ("Репозиторий", theme.APP_REPO_URL),
            (
                "Лицензия",
                f"{theme.APP_LICENSE} · © 2026 {theme.APP_AUTHOR}",
            ),
        ]

        card = ctk.CTkFrame(
            root,
            fg_color=theme.PANEL_TOP,
            border_width=1,
            border_color=theme.BORDER,
            corner_radius=12,
        )
        card.pack(fill="x", padx=28)
        card.grid_columnconfigure(0, weight=0)
        card.grid_columnconfigure(1, weight=1)
        for idx, (key, value) in enumerate(rows):
            ctk.CTkLabel(
                card,
                text=key,
                font=("Segoe UI", 10, "bold"),
                text_color=theme.TEXT_MUTED,
                anchor="w",
                width=112,
            ).grid(row=idx, column=0, sticky="nw", padx=(14, 8), pady=5)
            ctk.CTkLabel(
                card,
                text=value,
                font=("Segoe UI", 11),
                text_color=theme.TEXT,
                anchor="w",
                justify="left",
                wraplength=490,
            ).grid(row=idx, column=1, sticky="w", padx=(0, 14), pady=5)

        footer = ctk.CTkFrame(root, fg_color="transparent")
        footer.pack(fill="x", padx=28, pady=(14, 18))
        GradientButton(
            footer,
            text="Закрыть",
            width=140,
            height=36,
            variant="primary",
            command=close,
        ).pack(side="right")
        ctk.CTkLabel(
            footer,
            text=f"© 2026 {theme.APP_AUTHOR} · локальный ИИ без облака",
            font=("Segoe UI", 10),
            text_color=theme.TEXT_MUTED,
        ).pack(side="left", pady=8)

        w, h = 700, 640
        self.update_idletasks()
        try:
            x = self.winfo_rootx() + max(0, (self.winfo_width() - w) // 2)
            y = self.winfo_rooty() + max(0, (self.winfo_height() - h) // 2)
            win.geometry(f"{w}x{h}+{x}+{y}")
        except Exception:
            win.geometry(f"{w}x{h}")

        def _activate():
            if not win.winfo_exists():
                return
            try:
                win.lift()
                win.focus_force()
                win.grab_set()
            except Exception:
                pass

        try:
            win.grab_set()
        except Exception:
            pass
        win.after(80, _activate)

    def on_open_history(self):
        if self._history_win is not None and self._history_win.winfo_exists():
            self._history_win.lift()
            return

        win = ctk.CTkToplevel(self)
        self._history_win = win
        win.title("История чатов")
        win.geometry("680x560")
        win.transient(self)

        def close():
            self._history_win = None
            win.destroy()

        win.protocol("WM_DELETE_WINDOW", close)

        ctk.CTkLabel(
            win, text="История чатов", font=("Segoe UI", 18, "bold")
        ).pack(anchor="w", padx=16, pady=(14, 8))

        scroll = ctk.CTkScrollableFrame(win)
        scroll.pack(fill="both", expand=True, padx=12, pady=(0, 8))

        sessions = self.db.list_sessions()
        if not sessions:
            ctk.CTkLabel(scroll, text="Чатов пока нет.").pack(pady=20)
        for session_id, title, created, count, last_ts in sessions:
            row = ctk.CTkFrame(scroll)
            row.pack(fill="x", pady=3)
            label = ctk.CTkLabel(
                row,
                text=f"{title or 'Без названия'}\n{created or ''} · сообщений: {count}",
                justify="left",
                anchor="w",
                font=("Segoe UI", 12),
            )
            label.pack(side="left", fill="x", expand=True, padx=10, pady=6)
            for widget in (row, label):
                widget.bind(
                    "<Button-3>",
                    lambda event, sid=session_id, w=win: self._show_session_menu(
                        event, sid, w
                    ),
                )

            GradientButton(
                row,
                text="Открыть",
                width=80,
                height=28,
                variant="primary",
                command=lambda sid=session_id: (
                    self._open_session(sid),
                    close(),
                ),
            ).pack(side="right", padx=(4, 8), pady=6)
            GradientButton(
                row,
                text="Имя",
                width=56,
                height=28,
                variant="secondary",
                command=lambda sid=session_id, w=win: self._rename_session(sid, w),
            ).pack(side="right", padx=4, pady=6)
            GradientButton(
                row,
                text="Удалить",
                width=82,
                height=28,
                variant="secondary",
                command=lambda sid=session_id, w=win: self._delete_session(sid, w),
            ).pack(side="right", padx=4, pady=6)

        bottom = ctk.CTkFrame(win, fg_color="transparent")
        bottom.pack(fill="x", padx=12, pady=(0, 12))
        GradientButton(
            bottom,
            text="Экспорт текущего чата",
            width=190,
            variant="secondary",
            command=self.on_export_chat,
        ).pack(side="left")
        GradientButton(
            bottom,
            text="Закрыть",
            width=110,
            variant="secondary",
            command=close,
        ).pack(side="right")

    def _refresh_history_window(self):
        if self._history_win is not None and self._history_win.winfo_exists():
            self._history_win.destroy()
            self._history_win = None
            self.on_open_history()

    def _rename_session(self, session_id, parent_window):
        if self._busy():
            messagebox.showwarning(
                "Чат",
                "Сначала дождись окончания текущей операции.",
                parent=parent_window,
            )
            return
        dialog = ctk.CTkInputDialog(
            title="Переименовать чат",
            text="Новое название:",
            parent=parent_window,
        )
        value = dialog.get_input()
        if value and value.strip():
            self.db.update_title(session_id, value.strip())
            self._refresh_history_window()
            self._refresh_chat_tabs()

    def _delete_session(self, session_id, parent_window):
        if self._busy():
            messagebox.showwarning(
                "Чат",
                "Сначала дождись окончания текущей операции.",
                parent=parent_window,
            )
            return
        if not messagebox.askyesno(
            "Удалить чат",
            "Удалить этот чат вместе с сообщениями?",
            parent=parent_window,
        ):
            return
        self.db.delete_session(session_id)
        if session_id in self.open_tabs:
            self.open_tabs.remove(session_id)
        if session_id == self.current_session:
            self.current_session = self.db.create_session()
            self._ensure_chat_tab(self.current_session)
            self._reload_chat_from_db()
        self._refresh_history_window()
        self._refresh_chat_tabs()

    def on_export_chat(self):
        rows = self.db.load_messages(self.current_session)
        if not rows:
            self._flash_status("Чат пуст")
            return
        title = self.db.session_title(self.current_session) or "chat"
        safe = re.sub(r"[^0-9A-Za-zА-Яа-я_-]+", "_", title)[:40] or "chat"
        path = filedialog.asksaveasfilename(
            title="Экспорт чата",
            defaultextension=".md",
            initialfile=f"{safe}.md",
            filetypes=[("Markdown", "*.md"), ("Текст", "*.txt")],
        )
        if not path:
            return

        lines = [f"# {title}", ""]
        for role, content in rows:
            who = {"user": "Пользователь", "assistant": "Помощник"}.get(
                role, role
            )
            lines.append(f"**{who}:**")
            lines.append("")
            lines.append(content)
            lines.append("")
        try:
            Path(path).write_text("\n".join(lines), encoding="utf-8")
            self._flash_status("Чат экспортирован")
        except Exception as exc:
            messagebox.showerror("Экспорт", str(exc), parent=self)

    # -- backup / restore ---------------------------------------------------
    def on_backup(self):
        if self._busy():
            self._flash_status("Сначала дождись окончания текущей операции")
            return
        try:
            BACKUP_DIR.mkdir(parents=True, exist_ok=True)
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            target = BACKUP_DIR / f"backup-{stamp}"
            target.mkdir()

            for name in BACKUP_FILES:
                if name == "chat_history.db":
                    continue
                source = BASE_DIR / name
                if source.exists():
                    shutil.copy2(source, target / name)

            # SQLite hot backup API: consistent copy even with an open DB.
            db_copy = target / "chat_history.db"
            dst = sqlite3.connect(str(db_copy))
            try:
                self.db.conn.backup(dst)
            finally:
                dst.close()

            chroma = BASE_DIR / "chroma_db"
            if chroma.exists():
                shutil.copytree(chroma, target / "chroma_db")

            archive = shutil.make_archive(str(target), "zip", str(target))
            shutil.rmtree(target, ignore_errors=True)
            self._flash_status("Бэкап создан")
            messagebox.showinfo("Бэкап", f"Сохранено:\n{archive}", parent=self)
        except Exception as exc:
            messagebox.showerror("Бэкап", str(exc), parent=self)

    def on_open_backups(self):
        try:
            BACKUP_DIR.mkdir(parents=True, exist_ok=True)
            os.startfile(str(BACKUP_DIR))
        except Exception as exc:
            messagebox.showerror("Бэкапы", str(exc), parent=self)

    def on_restore(self):
        path = filedialog.askopenfilename(
            title="Выбери ZIP-архив",
            initialdir=str(BACKUP_DIR),
            filetypes=[("ZIP", "*.zip")],
        )
        if not path:
            return
        if not messagebox.askyesno(
            "Восстановление",
            "Распаковать архив в отдельную папку?\n\n"
            "Текущие файлы приложения не изменятся — потом скопируешь "
            "нужное вручную.",
            parent=self,
        ):
            return

        target = BACKUP_DIR / f"restore-{datetime.now().strftime('%Y%m%d-%H%M%S')}"
        try:
            target.mkdir(parents=True, exist_ok=True)
            with zipfile.ZipFile(path) as archive:
                for member in archive.infolist():
                    parts = Path(member.filename).parts
                    if member.filename.startswith("/") or ".." in parts:
                        raise ValueError("Небезопасный путь в архиве")
                archive.extractall(target)
            self._flash_status("Архив распакован")
            messagebox.showinfo(
                "Восстановление",
                f"Распаковано в:\n{target}\n\n"
                "Закрой приложение и скопируй нужные файлы в папку приложения.",
                parent=self,
            )
            os.startfile(str(target))
        except Exception as exc:
            messagebox.showerror("Восстановление", str(exc), parent=self)

    # -- benchmark ----------------------------------------------------------
    def on_benchmark(self):
        if self._busy():
            return
        if not self.model_loaded:
            messagebox.showwarning(
                "Модель", "Сначала загрузи модель.", parent=self
            )
            return
        self.bench_busy = True
        self._refresh_controls()
        self._set_status("Замер скорости...")
        threading.Thread(target=self._bench_worker, daemon=True).start()

    def _bench_worker(self):
        try:
            with self._engine_lock:
                started = time.time()
                tokens = 0
                for kind, _ in self.engine.generate_stream_events(
                    [{"role": "user", "content": "Напиши три коротких предложения о кофе."}],
                    max_tokens=64,
                    temperature=0.7,
                    top_p=0.9,
                    top_k=40,
                    repeat_penalty=1.1,
                ):
                    if kind == "content":
                        tokens += 1
            rate = tokens / max(time.time() - started, 0.001)
            self.q.put(("bench_done", rate))
        except Exception as exc:
            self.q.put(("bench_error", str(exc)))

    # -- queue --------------------------------------------------------------
    def _poll_queue(self):
        try:
            while True:
                kind, data = self.q.get_nowait()

                if kind == "token":
                    if self._stream_session_id != self.current_session:
                        continue
                    self.stream_text += data
                    self._gen_tokens += 1
                    self._stream_dirty = True
                    if time.time() - self._last_stream_ui >= 0.075:
                        self._render_stream()

                elif kind == "reasoning":
                    if self._stream_session_id != self.current_session:
                        continue
                    self.reasoning_text += data
                    self._reason_dirty = True
                    if self.reasoning_label is None:
                        self.reasoning_label = self._add_bubble(
                            "tool", "💭 Размышления:\n" + self.reasoning_text
                        )
                        self._reason_dirty = False
                        self._last_reason_ui = time.time()
                        self._scroll_bottom()
                    elif time.time() - self._last_reason_ui >= 0.075:
                        try:
                            self.reasoning_label.set_text(
                                "💭 Размышления:\n" + self.reasoning_text
                            )
                        except Exception:
                            pass
                        self._reason_dirty = False
                        self._last_reason_ui = time.time()
                        self._scroll_bottom()

                elif kind == "sources":
                    if self._stream_session_id != self.current_session:
                        continue
                    self._add_bubble("tool", "Источники: " + ", ".join(data))
                    self._scroll_bottom()

                elif kind == "compact_done":
                    session_id, memory, last_two = data
                    self.compacting = False
                    self._refresh_controls()
                    self._restore_status()
                    self._apply_compacted_history(session_id, memory, last_two)

                elif kind == "compact_error":
                    self.compacting = False
                    self._refresh_controls()
                    self.last_error = f"Сжатие истории: {data}"
                    self._restore_status()
                    self._set_status("Ошибка сжатия истории")
                    messagebox.showerror("Сжатие истории", data, parent=self)

                elif kind == "agent_llm_stats":
                    tokens, elapsed, ctx_used = data
                    if elapsed > 0 and tokens > 0:
                        self.last_rate = tokens / elapsed
                    if elapsed > 0:
                        self._agent_step_samples.append(float(elapsed))
                        self._agent_recompute_eta()
                    self._ctx_used = int(ctx_used or 0)
                    self._ctx_total = int(getattr(self.engine, "n_ctx", 0) or 0)
                    self._oled_set_metrics()

                elif kind == "agent_step":
                    step, total = data
                    self.agent_step = step
                    self.agent_max_steps = total
                    self._agent_recompute_eta()
                    self._set_status(f"AGENT [Step {step}/{total}]")

                elif kind == "agent_tool_call":
                    tool_name, args = data
                    try:
                        body = json.dumps(args, ensure_ascii=False)
                    except (TypeError, ValueError):
                        body = str(args)
                    if len(body) > 400:
                        body = body[:400] + "…"
                    self._add_bubble("tool", f"🔧 {tool_name}\n{body}")
                    self._scroll_bottom()

                elif kind == "agent_tool_result":
                    tool_name, result = data
                    shown = result if len(result) <= 500 else result[:500] + "…"
                    self._add_bubble("tool", f"↳ {tool_name}\n{shown}")
                    self._scroll_bottom()

                elif kind == "agent_approval_request":
                    tool_name, preview = data
                    self._set_status("AGENT WAIT: нужно разрешение")
                    self._add_approval_bar(tool_name, preview)

                elif kind == "ctx_usage":
                    used, budget, sig, rev = data
                    if rev == self._ctx_rev and sig == self._ctx_sig:
                        self._ctx_used = int(used)
                        if budget:
                            self._ctx_total = int(budget)
                        self._oled_set_metrics()
                    if self._ctx_pending and not self._ctx_worker_running:
                        self._schedule_context_refresh()

                elif kind == "stats":
                    if self._stream_session_id != self.current_session:
                        continue
                    rate, used, total = data
                    self.last_rate = rate
                    self._ctx_used = used
                    self._ctx_total = total
                    self.stats_label.configure(
                        text=f"Контекст: {used} / {total} · Скорость: {rate:.1f} ток/с"
                    )

                elif kind == "gen_done":
                    text, stopped = data
                    self._finish_generation(text, stopped=stopped)

                elif kind == "gen_error":
                    self.last_error = f"Генерация: {data}"
                    self._finish_generation(self.stream_text, error=data)

                elif kind == "model_loaded":
                    model_name, lora_name = data
                    self.model_loaded = True
                    self.loading = False
                    self.unloading = False
                    self.last_rate = None
                    self.last_error = ""
                    self._ctx_used = 0
                    self._ctx_total = int(getattr(self.engine, "n_ctx", 0) or 0)
                    self._refresh_controls()
                    self._loaded_text = f"Загружено:\n{model_name}"
                    if lora_name:
                        self._loaded_text += f"\nLoRA: {lora_name}"
                    self._loaded_text += (
                        f"\nn_ctx={self.engine.n_ctx}, GPU-слоёв={self.engine.n_gpu_layers}"
                    )
                    self._set_status(self._loaded_text)
                    self._ctx_sig = None
                    self._ctx_pending = False
                    self._schedule_context_refresh(force=True)

                elif kind == "model_error":
                    self.last_error = f"Загрузка модели: {data}"
                    self.model_loaded = False
                    self.loading = False
                    self.unloading = False
                    self._refresh_controls()
                    self._set_status("Ошибка загрузки модели")
                    messagebox.showerror("Ошибка модели", data, parent=self)

                elif kind == "model_unloaded":
                    self.model_loaded = False
                    self.unloading = False
                    self.last_rate = None
                    self.last_error = ""
                    self._ctx_used = 0
                    self._ctx_total = 0
                    self._ctx_sig = None
                    self._ctx_pending = False
                    self._loaded_text = "Модель не загружена"
                    self._refresh_controls()
                    self._set_status("Модель выгружена — VRAM освобождена")
                    self._schedule_context_refresh(force=True)

                elif kind == "model_unload_error":
                    self.last_error = f"Выгрузка модели: {data}"
                    self.unloading = False
                    self._refresh_controls()
                    self._set_status("Ошибка выгрузки модели")
                    messagebox.showerror("Выгрузка модели", data, parent=self)

                elif kind == "rag_done":
                    count, total = data
                    self.rag_busy = False
                    self._refresh_controls()
                    self.rag_info.configure(text=f"Кусков в базе: {total}")
                    self._restore_status()
                    messagebox.showinfo(
                        "RAG",
                        f"Обработано кусков: {count}.\n"
                        f"Всего в коллекции: {total}.",
                        parent=self,
                    )

                elif kind == "rag_error":
                    self.last_error = f"RAG: {data}"
                    self.rag_busy = False
                    self._refresh_controls()
                    self._set_status("Ошибка RAG")
                    messagebox.showerror("Ошибка RAG", data, parent=self)

                elif kind == "bench_done":
                    self.bench_busy = False
                    self._refresh_controls()
                    self._restore_status()
                    messagebox.showinfo(
                        "Скорость", f"Примерно {data:.1f} токенов в секунду.",
                        parent=self,
                    )

                elif kind == "bench_error":
                    self.last_error = f"Бенчмарк: {data}"
                    self.bench_busy = False
                    self._refresh_controls()
                    self._restore_status()
                    messagebox.showerror("Замер", data, parent=self)

                elif kind == "status":
                    self._set_status(data)

                elif kind == "vram":
                    self._oled_set_vram(data)

                elif kind == "exec_done":
                    self._add_bubble("tool", "Результат выполнения:\n" + data)
                    self._scroll_bottom()
                    self._restore_status()

                elif kind == "exec_error":
                    self._add_bubble("tool", "Ошибка выполнения:\n" + data)
                    self._scroll_bottom()
                    self._restore_status()

                elif kind == "pipeline_log":
                    msg = _mask_local_root(str(data))
                    if not msg.lstrip().startswith("[pipeline]"):
                        msg = "[pipeline] " + msg
                    self._add_bubble("tool", "🔧 " + msg)
                    self._scroll_bottom()

                elif kind == "pipeline_status":
                    self._set_status("PIPELINE: " + str(data))

        except queue.Empty:
            pass
        finally:
            self.after(60, self._poll_queue)

    def _finish_generation(self, text, error=None, stopped=False):
        text = (text or "").strip()
        # Freeze the OLED task timer with a sticky terminal status.
        low = text.lower()
        if stopped:
            self._task_end("abort", "Остановлено пользователем")
        elif error:
            err_low = str(error).lower()
            if "stopped by user" in err_low or "aborted" in err_low:
                self._task_end("abort", "Остановлено пользователем")
            else:
                self._task_end("error", error)
        elif low.startswith("aborted") or "stopped by user" in low:
            self._task_end("abort", "Остановлено пользователем")
        elif "step limit" in low or low.startswith("pipeline error") or low.startswith("pipeline aborted"):
            self._task_end("error", text)
        else:
            self._task_end("done")
        was_agent = bool(self.agent_busy)
        self.agent_busy = False
        self.agent_tab.set_workspace_controls_enabled(True)
        self.agent_step = 0
        self._agent_eta = None
        self._agent_step_samples = []
        self.agent_loop = None
        self._clear_approval_bar()
        stream_session = self._stream_session_id
        if stream_session is None:
            stream_session = self.current_session
        active = stream_session == self.current_session

        self._set_busy(False)
        self._restore_status()

        if stopped and active:
            self._set_status("Остановлено")
        elif error is None and self.sound_var.get() and winsound:
            try:
                winsound.MessageBeep()
            except Exception:
                pass

        if active:
            if self.stream_label is not None:
                try:
                    def _clean(value):
                        if was_agent:
                            vis, _badge = self._strip_agent_tool_markup(value)
                            return vis.strip()
                        return value

                    if self._stream_dirty:
                        self.stream_label.set_text(_clean(self.stream_text))
                    if error:
                        shown = (
                            _clean(self.stream_text) + "\n\n[Ошибка: " + error + "]"
                        ).strip()
                        self.stream_label.set_text(shown)
                    elif not text:
                        self.stream_label.set_text("(пустой ответ)")
                    else:
                        shown = _clean(text) + ("\n\n⏹ остановлено" if stopped else "")
                        self.stream_label.set_text(shown)
                except Exception:
                    pass
            if self.reasoning_label is not None and self._reason_dirty:
                try:
                    self.reasoning_label.set_text(
                        "💭 Размышления:\n" + self.reasoning_text
                    )
                except Exception:
                    pass
            self._refresh_chat_scrollregion()
            self._scroll_bottom()

        self.stream_label = None
        self._stream_dirty = False
        self._reason_dirty = False

        if error:
            self._stream_session_id = None
            return

        if text:
            # The answer belongs to the session where generation started.
            # If that chat still exists, save there even after a switch.
            if self.db.session_title(stream_session) is not None:
                self.db.add_message(stream_session, "assistant", text)
                if active:
                    self.last_assistant_text = text
                    self.history.append({"role": "assistant", "content": text})
            elif active:
                self._set_status("Чат удалён — ответ не сохранён")

        if stopped or not active:
            self._stream_session_id = None
            return

        # Custom parser from engine.py: ask before running generated code.
        code = self.engine.parse_and_execute(text)
        self._stream_session_id = None
        if code and code.strip():
            preview = code if len(code) <= 800 else code[:800] + "\n... (сокращено)"
            if messagebox.askyesno(
                "Найден код",
                "Выполнить этот код?\n\n" + preview,
                parent=self,
            ):
                self._set_status("Выполнение кода...")
                threading.Thread(
                    target=self._exec_code_worker, args=(code,), daemon=True
                ).start()

    # -- code execution -----------------------------------------------------
    def _exec_code_worker(self, code):
        path = None
        try:
            fd, path = tempfile.mkstemp(
                suffix=".py", prefix="ai_exec_", dir=str(BASE_DIR)
            )
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(code)

            result = subprocess.run(
                [sys.executable, path],
                cwd=str(BASE_DIR),
                capture_output=True,
                text=True,
                timeout=120,
                creationflags=CREATE_NO_WINDOW,
            )
            output = (result.stdout or "") + (result.stderr or "")
            if not output.strip():
                output = f"Код завершён с кодом {result.returncode}, без вывода."
            self.q.put(("exec_done", output.strip()[:6000]))
        except subprocess.TimeoutExpired:
            self.q.put(("exec_error", "Превышено время выполнения (120 секунд)."))
        except Exception as exc:
            self.q.put(("exec_error", str(exc)))
        finally:
            if path:
                try:
                    os.unlink(path)
                except OSError:
                    pass

    # -- VRAM ---------------------------------------------------------------
    def _update_vram(self):
        threading.Thread(target=self._vram_worker, daemon=True).start()
        self.after(5000, self._update_vram)

    def _vram_worker(self):
        try:
            out = subprocess.run(
                [
                    "nvidia-smi",
                    "--query-gpu=memory.used,memory.total",
                    "--format=csv,noheader,nounits",
                ],
                capture_output=True,
                text=True,
                timeout=5,
                creationflags=CREATE_NO_WINDOW,
            )
            line = out.stdout.strip().splitlines()[0]
            used, _total = [int(x.strip()) for x in line.split(",")[:2]]
            self.q.put(("vram", f"VRAM: {used} / {self._vram_total} MiB"))
        except Exception:
            self.q.put(("vram", "VRAM: н/д"))

    # -- shutdown -----------------------------------------------------------
    def _on_close(self):
        # Ask workers to stop, then give them a moment before tearing down
        # llama.cpp / ChromaDB so no daemon thread keeps writing into a
        # destroyed Tk window.
        self.stop_event.set()
        if self.agent_loop is not None:
            self.agent_loop.approval_result = False
        self.approval_event.set()
        try:
            self.tool_executor.kill_active()
        except Exception:
            pass
        self._clear_approval_bar()
        try:
            if not self._busy():
                self._store_current_into(self.active)
                self.agent_tab.save_to_profile(self._profile(self.active))
            self._save_profiles()
        except Exception:
            pass

        deadline = time.time() + 5
        while self._busy() and time.time() < deadline:
            try:
                self.update_idletasks()
            except Exception:
                break
            time.sleep(0.05)

        try:
            with self._engine_lock:
                self.engine.unload_model()
        except Exception:
            pass

        with self._rag_lock:
            rag = self.rag
            self.rag = None
            self._rag_key = None
        if rag is not None:
            # close() может ждать пересборку — не подвешиваем окно навсегда.
            closer = threading.Thread(target=_safe_rag_close, args=(rag,),
                                      daemon=True)
            closer.start()
            closer.join(timeout=3)

        try:
            self.db.close()
        finally:
            self.destroy()


def main():
    apply_theme()

    # Heavy imports happen inside the error handler: broken llama_cpp DLL,
    # missing AVX or a damaged config.json must not end in a silent close.
    try:
        engine_class = _load_engine_class()
        engine = engine_class(str(CONFIG_FILE))
    except Exception as exc:
        _report_startup_error(exc)
        return 1

    app = App(engine)
    app.mainloop()
    return 0


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        import traceback

        traceback.print_exc()
        try:
            root = ctk.CTk()
            root.withdraw()
            messagebox.showerror(
                "Ошибка запуска",
                f"{exc}\n\nПодробности в консоли.",
                parent=root,
            )
            root.destroy()
        except Exception:
            pass
        sys.exit(1)
