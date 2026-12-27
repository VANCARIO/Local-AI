"""agent_ui.py

Модуль интеграции вкладки «Агент» в существующее Tkinter-приложение.

Внутри создаются только локальные ttk-стили с префиксом ``Agent.``.
Глобальные ``ttk.Style().theme_use(...)`` и стили класса ``'.'``
не изменяются — основная тема приложения остаётся нетронутой.
"""

from __future__ import annotations

import sys
import tkinter as tk
from pathlib import Path
from tkinter import ttk, filedialog
from typing import Any, Callable, Dict, Iterable, Optional


def display_relative_path(path: Any, base_dir: Any, base_label: str = "") -> str:
    """Format paths inside base_dir without exposing the local drive prefix.

    Returns a path relative to base_dir (for example ``workspace`` or
    ``workspace\\demo``). With ``base_label`` set, the base prefix is replaced
    by that label (for example ``<APP_DIR>/workspace/demo``). Paths outside
    base_dir are returned unchanged.
    """
    raw = str(path or "").strip()
    if not raw:
        return ""
    try:
        base = Path(base_dir).expanduser().resolve()
        candidate = Path(raw).expanduser()
        if not candidate.is_absolute():
            candidate = base / candidate
        rel = candidate.resolve().relative_to(base)
    except (OSError, ValueError):
        return raw
    rel_posix = rel.as_posix()
    if rel_posix in ("", "."):
        return base_label or "."
    if base_label:
        return f"{base_label}/{rel_posix}"
    return str(rel)


# ---------------------------------------------------------------------------
# Палитра (совпадает с основной темой приложения)
# ---------------------------------------------------------------------------
BG_MAIN = "#1E1E24"
BG_CARD = "#22222A"
BG_INPUT = "#18181D"
BORDER_COLOR = "#2C2C35"
BORDER_LIT = "#B56A70"
FG_TEXT = "#F2F2F5"
FG_MUTED = "#8C8C9A"
ACCENT = "#D32F2F"
ACCENT_DARK = "#B71C1C"
ACCENT_BRIGHT = "#FF5252"
FG_GREEN = "#7EE787"
FG_YELLOW = "#FFC107"

PANEL_WIDTH = 510


# Определения инструментов и хуков
TOOLS_GREEN = (
    ("list_dir", "Список файлов"),
    ("read_file", "Чтение файлов"),
    ("search_text", "Поиск текста"),
)
TOOLS_YELLOW = (
    ("write_file", "Запись файлов"),
    ("edit_file", "Редактирование файлов"),
    ("delete_file", "Удаление файлов"),
    ("run_python", "Запуск Python"),
)
HOOKS = (
    ("py_syntax_check", "Auto-Lint: проверять синтаксис .py после записи"),
    ("backup_on_write", "Auto-Backup: сохранять копию файла перед перезаписью"),
)

DEFAULT_ENABLED_TOOLS = ("list_dir", "read_file")
DEFAULT_ENABLED_SKILLS: tuple = ()
DEFAULT_ENABLED_HOOKS = ("py_syntax_check",)


def _normalize_str_set(value: Any, default: Iterable[str]) -> set:
    """Безопасно приводит значение из профиля к множеству строк."""
    if isinstance(value, (list, tuple, set, frozenset)):
        return {str(v) for v in value if isinstance(v, str)}
    return set(default)


class AgentTabBuilder:
    """Строитель вкладки «Агент» для Tkinter-панели шириной 510px."""

    def __init__(
        self,
        parent_frame: tk.Misc,
        base_dir: Any,
        on_change_callback: Optional[Callable[[], None]] = None,
        on_workspace_change: Optional[Callable[[], None]] = None,
        save_callback: Optional[Callable[[dict], None]] = None,
    ) -> None:
        self.parent_frame = parent_frame
        self.base_dir = Path(base_dir) if base_dir else Path.cwd()
        self.on_change_callback = on_change_callback
        self.on_workspace_change = on_workspace_change
        self.save_callback = save_callback
        self.workspace_paths: list[str] = []
        self.active_workspace: str = ""
        # Dirty-state tracking: True while there are unsaved Agent/Pipeline
        # changes. `_loading` suppresses dirty marking during profile loads.
        self._loading = False
        self._dirty = False

        # Локальные стили (префикс Agent. — глобальную тему не трогаем)
        self._style = ttk.Style(self.parent_frame)
        try:
            # Windows vista theme ignores most color options for ttk widgets;
            # the whole app uses ttk only inside the Agent tab.
            self._style.theme_use("clam")
        except tk.TclError:
            pass
        self._setup_styles()
        for pattern, value in (
            ("*TCombobox*Listbox.background", BG_INPUT),
            ("*TCombobox*Listbox.foreground", FG_TEXT),
            ("*TCombobox*Listbox.selectBackground", ACCENT_DARK),
            ("*TCombobox*Listbox.selectForeground", "#FFFFFF"),
        ):
            try:
                self.parent_frame.option_add(pattern, value)
            except tk.TclError:
                pass

        # Переменные состояния
        self.var_agent_mode: tk.BooleanVar = tk.BooleanVar(
            master=self.parent_frame, value=False
        )
        self.tool_vars: Dict[str, tk.BooleanVar] = {}
        self.skill_vars: Dict[str, tk.BooleanVar] = {}
        self.hook_vars: Dict[str, tk.BooleanVar] = {}

        # Построение UI (внутри создаются и переменные конвейера)
        self._build_ui()
        self._refresh_skills(notify=False)

    # ------------------------------------------------------------------
    # Стили
    # ------------------------------------------------------------------
    def _setup_styles(self) -> None:
        s = self._style

        # Фоновые фреймы
        s.configure("Agent.TFrame", background=BG_MAIN, bordercolor=BORDER_COLOR)
        s.configure("Agent.Card.TFrame", background=BG_CARD)

        # Labelframe + его заголовок
        s.configure(
            "Agent.TLabelframe",
            background=BG_MAIN,
            foreground=ACCENT_BRIGHT,
            bordercolor=BORDER_COLOR,
            lightcolor=BORDER_COLOR,
            darkcolor=BORDER_COLOR,
            relief="solid",
            borderwidth=1,
        )
        s.configure(
            "Agent.TLabelframe.Label",
            background=BG_MAIN,
            foreground=ACCENT_BRIGHT,
            font=("Segoe UI", 9, "bold"),
        )

        # Чекбоксы (базовый)
        s.configure(
            "Agent.TCheckbutton",
            background=BG_MAIN,
            foreground=FG_TEXT,
            indicatorbackground=BG_INPUT,
            indicatorforeground=ACCENT_BRIGHT,
            bordercolor=BORDER_COLOR,
            lightcolor=BORDER_COLOR,
            darkcolor=BORDER_COLOR,
            focuscolor=BG_MAIN,
        )
        s.map(
            "Agent.TCheckbutton",
            background=[("active", BG_MAIN)],
            foreground=[("active", ACCENT_BRIGHT)],
            indicatorbackground=[("selected", ACCENT_DARK), ("active", BG_INPUT)],
        )

        # Чекбоксы — «авто-разрешённые» (зелёные)
        s.configure(
            "Agent.Green.TCheckbutton",
            background=BG_MAIN,
            foreground=FG_GREEN,
            indicatorbackground=BG_INPUT,
            indicatorforeground=ACCENT_BRIGHT,
            bordercolor=BORDER_COLOR,
            lightcolor=BORDER_COLOR,
            darkcolor=BORDER_COLOR,
            focuscolor=BG_MAIN,
        )
        s.map(
            "Agent.Green.TCheckbutton",
            background=[("active", BG_MAIN)],
            foreground=[("active", ACCENT_BRIGHT)],
            indicatorbackground=[("selected", ACCENT_DARK), ("active", BG_INPUT)],
        )

        # Чекбоксы — «с подтверждением» (жёлтые)
        s.configure(
            "Agent.Yellow.TCheckbutton",
            background=BG_MAIN,
            foreground=FG_YELLOW,
            indicatorbackground=BG_INPUT,
            indicatorforeground=ACCENT_BRIGHT,
            bordercolor=BORDER_COLOR,
            lightcolor=BORDER_COLOR,
            darkcolor=BORDER_COLOR,
            focuscolor=BG_MAIN,
        )
        s.map(
            "Agent.Yellow.TCheckbutton",
            background=[("active", BG_MAIN)],
            foreground=[("active", ACCENT_BRIGHT)],
            indicatorbackground=[("selected", ACCENT_DARK), ("active", BG_INPUT)],
        )

        # Тёмный Combobox для выбора профилей конвейера
        s.configure(
            "Agent.TCombobox",
            fieldbackground=BG_INPUT,
            background=BG_CARD,
            foreground=FG_TEXT,
            arrowcolor=ACCENT_BRIGHT,
            bordercolor=BORDER_COLOR,
            lightcolor=BORDER_COLOR,
            darkcolor=BORDER_COLOR,
            selectbackground=ACCENT_DARK,
            selectforeground="#FFFFFF",
            padding=3,
        )
        s.map(
            "Agent.TCombobox",
            fieldbackground=[("readonly", BG_INPUT)],
            foreground=[("readonly", FG_TEXT)],
            background=[("active", BG_CARD), ("pressed", ACCENT_DARK)],
            bordercolor=[("focus", ACCENT_BRIGHT)],
            arrowcolor=[("active", FG_YELLOW)],
            selectbackground=[("readonly", ACCENT_DARK)],
            selectforeground=[("readonly", "#FFFFFF")],
        )

        # Кнопка обновления списка (стиль сохранён на случай
        # использования в других местах; визуально используется tk.Button)
        s.configure(
            "Agent.TButton",
            background=BG_CARD,
            foreground=FG_TEXT,
            bordercolor=BORDER_LIT,
            padding=(10, 4),
        )
        s.map(
            "Agent.TButton",
            background=[("active", ACCENT_DARK), ("pressed", ACCENT_DARK)],
            foreground=[("active", "#ffffff"), ("pressed", "#ffffff")],
        )

    # ------------------------------------------------------------------
    # Построение UI
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        self.parent_frame.columnconfigure(0, weight=1)
        self.parent_frame.rowconfigure(0, weight=1)

        # No canvas / scrollbar: sections pack directly into the parent tab
        # frame, just like the other tabs. Content height is content height.
        self._build_sections()

        # Auto-save: any agent-tab variable change goes through the persistence layer.
        self._attach_change_traces()

    # ------------------------------------------------------------------
    # Секции
    # ------------------------------------------------------------------
    def _attach_change_traces(self) -> None:
        variables = [
            self.var_agent_mode,
            self.var_pipeline_mode,
            self.var_orchestrator_profile,
            self.var_maker_profile,
            self.var_checker_profile,
            self.var_max_revisions,
        ]
        variables += list(self.tool_vars.values())
        variables += list(self.skill_vars.values())
        variables += list(self.hook_vars.values())
        for var in variables:
            try:
                var.trace_add("write", lambda *_: self._notify_change())
            except tk.TclError:
                pass

    def save_current_profile(self) -> dict:
        """Build the current agent-tab values into a plain profile dict."""
        values = self.save_to_profile({})
        values["workspaces"] = list(self.workspace_paths)
        values["active_workspace"] = self.active_workspace
        return values

    def _save_now(self) -> None:
        """Explicit save: flush current values to the callback and mark clean."""
        values = self.save_current_profile()
        if self.save_callback is not None:
            try:
                self.save_callback(values)
            except Exception as exc:  # noqa: BLE001
                print(f"[agent_ui] save_callback error: {exc}", file=sys.stderr)
        self._set_dirty(False)

    def _set_dirty(self, dirty: bool) -> None:
        """Update the dirty flag and refresh the save button appearance."""
        self._dirty = bool(dirty)
        self._update_save_button()

    def _update_save_button(self) -> None:
        """Highlight the save button while there are unsaved changes."""
        btn = getattr(self, "_save_now_btn", None)
        if btn is None:
            return
        try:
            if self._dirty:
                btn.configure(
                    text="● Сохранить настройки",
                    bg="#D32F2F",
                    fg="#FFFFFF",
                    activebackground="#B71C1C",
                    activeforeground="#FFFFFF",
                    highlightbackground="#FF5252",
                    highlightcolor="#FF5252",
                    font=("Segoe UI", 9, "bold"),
                )
            else:
                btn.configure(
                    text="✓ Настройки сохранены",
                    bg=BG_CARD,
                    fg=FG_TEXT,
                    activebackground="#3A1F24",
                    activeforeground="#FFFFFF",
                    highlightbackground=BORDER_LIT,
                    highlightcolor=ACCENT_BRIGHT,
                    font=("Segoe UI", 9),
                )
        except tk.TclError:
            pass

    # ------------------------------------------------------------------
    # Секции
    # ------------------------------------------------------------------
    def _build_sections(self) -> None:
        self._build_mode_section()
        self._build_workspace_section()
        self._build_tools_section()
        self._build_skills_section()
        self._build_hooks_section()
        self._build_pipeline_section()

        save_btn = tk.Button(
            self.parent_frame,
            text="✓ Настройки сохранены",
            command=self._save_now,
            bg=BG_CARD,
            fg=FG_TEXT,
            activebackground="#3A1F24",
            activeforeground="#FFFFFF",
            relief="flat",
            bd=0,
            highlightthickness=1,
            highlightbackground=BORDER_LIT,
            highlightcolor=ACCENT_BRIGHT,
            cursor="hand2",
            font=("Segoe UI", 10, "bold"),
            padx=10,
            pady=5,
        )
        self._save_now_btn = save_btn
        save_btn.pack(fill="x", padx=6, pady=(6, 4))
        self._set_dirty(False)

    def _build_mode_section(self) -> None:
        lf = ttk.LabelFrame(
            self.parent_frame, text="Режим", style="Agent.TLabelframe", padding=8
        )
        lf.pack(fill="x", padx=6, pady=(6, 4))

        cb = ttk.Checkbutton(
            lf,
            text="Включить автономный режим агента (Agent Mode)",
            variable=self.var_agent_mode,
            style="Agent.TCheckbutton",
            command=self._notify_change,
        )
        cb.pack(anchor="w", padx=2, pady=2)

    def _build_workspace_section(self) -> None:
        lf = ttk.LabelFrame(
            self.parent_frame, text="Рабочие папки", style="Agent.TLabelframe", padding=8
        )
        lf.pack(fill="x", padx=6, pady=3)

        self.workspace_list = tk.Listbox(
            lf,
            height=4,
            bg=BG_INPUT,
            fg=FG_TEXT,
            selectbackground=ACCENT_DARK,
            selectforeground="#ffffff",
            relief="flat",
            bd=0,
            highlightthickness=1,
            highlightbackground=BORDER_COLOR,
            highlightcolor=ACCENT_BRIGHT,
            activestyle="none",
            exportselection=False,
        )
        self.workspace_list.pack(fill="x", padx=2, pady=(2, 4))
        self.workspace_list.bind("<Double-Button-1>", self._on_workspace_double_click)

        buttons = tk.Frame(lf, bg=BG_MAIN)
        buttons.pack(fill="x", padx=2)
        self._workspace_buttons = []
        for text, command in (
            ("Добавить…", self._on_add_workspace),
            ("Удалить", self._on_remove_workspace),
            ("Сделать активной", self._on_activate_workspace),
        ):
            btn = tk.Button(
                buttons,
                text=text,
                command=command,
                bg=BG_CARD,
                fg=FG_TEXT,
                activebackground=ACCENT_DARK,
                activeforeground="#ffffff",
                relief="flat",
                bd=0,
                highlightthickness=1,
                highlightbackground=BORDER_LIT,
                highlightcolor=ACCENT_BRIGHT,
                cursor="hand2",
                font=("Segoe UI", 9),
                padx=8,
                pady=3,
            )
            btn.pack(side="left", padx=(0, 4))
            self._workspace_buttons.append(btn)

        self.workspace_status = tk.Label(
            lf,
            text="",
            bg=BG_MAIN,
            fg=FG_MUTED,
            anchor="w",
            justify="left",
            wraplength=PANEL_WIDTH - 40,
        )
        self.workspace_status.pack(fill="x", padx=2, pady=(4, 0))

    def _default_workspace(self) -> str:
        return str((self.base_dir / "workspace").resolve())

    def _resolve_workspace_path(self, path: str) -> str:
        """Resolve absolute paths as-is; relative paths against the app base dir."""
        candidate = Path(str(path)).expanduser()
        if not candidate.is_absolute():
            candidate = self.base_dir / candidate
        return str(candidate.resolve())

    def _format_workspace_path(self, path: str) -> str:
        """Display project workspaces relative to the app base directory."""
        return display_relative_path(path, self.base_dir)

    def get_workspaces(self) -> list[str]:
        return list(self.workspace_paths)

    def get_active_workspace(self) -> str:
        return self.active_workspace

    def add_workspace(self, path: str) -> bool:
        try:
            resolved = self._resolve_workspace_path(path)
        except OSError:
            return False
        if not Path(resolved).is_dir():
            return False
        if resolved not in self.workspace_paths:
            self.workspace_paths.append(resolved)
        self.active_workspace = resolved
        self._refresh_workspace_list()
        self._notify_workspace_change()
        return True

    def remove_workspace(self, path: str) -> bool:
        try:
            resolved = self._resolve_workspace_path(path)
        except OSError:
            resolved = str(path)
        if resolved not in self.workspace_paths:
            return False
        self.workspace_paths.remove(resolved)
        if not self.workspace_paths:
            default = self._default_workspace()
            Path(default).mkdir(parents=True, exist_ok=True)
            self.workspace_paths.append(default)
        if self.active_workspace == resolved:
            self.active_workspace = self.workspace_paths[0]
        self._refresh_workspace_list()
        self._notify_workspace_change()
        return True

    def activate_workspace(self, path: str) -> bool:
        try:
            resolved = self._resolve_workspace_path(path)
        except OSError:
            resolved = str(path)
        if resolved not in self.workspace_paths:
            return False
        self.active_workspace = resolved
        self._refresh_workspace_list()
        self._notify_workspace_change()
        return True

    def set_workspace_controls_enabled(self, enabled: bool) -> None:
        state = "normal" if enabled else "disabled"
        try:
            self.workspace_list.configure(state=state)
        except tk.TclError:
            pass
        for btn in self._workspace_buttons:
            try:
                btn.configure(state=state)
            except tk.TclError:
                pass

    def _selected_workspace(self) -> str:
        selection = self.workspace_list.curselection()
        if not selection:
            return ""
        index = int(selection[0])
        if 0 <= index < len(self.workspace_paths):
            return self.workspace_paths[index]
        return ""

    def _refresh_workspace_list(self) -> None:
        self.workspace_list.delete(0, "end")
        for path in self.workspace_paths:
            marker = "● " if path == self.active_workspace else "  "
            self.workspace_list.insert(
                "end", marker + self._format_workspace_path(path)
            )
        if self.active_workspace in self.workspace_paths:
            index = self.workspace_paths.index(self.active_workspace)
            self.workspace_list.selection_set(index)
            self.workspace_list.see(index)
        active_display = (
            self._format_workspace_path(self.active_workspace)
            if self.active_workspace
            else "—"
        )
        self.workspace_status.configure(
            text=f"Активная папка: {active_display}"
        )

    def _notify_workspace_change(self) -> None:
        if not self._loading:
            self._set_dirty(True)
        cb = self.on_workspace_change
        if cb is None:
            return
        try:
            cb()
        except Exception as exc:  # noqa: BLE001 — не роняем UI из-за колбэка
            print(f"[agent_ui] on_workspace_change error: {exc}", file=sys.stderr)

    def _on_add_workspace(self) -> None:
        initial = self.active_workspace or self._default_workspace()
        chosen = filedialog.askdirectory(
            parent=self.parent_frame, initialdir=initial, title="Выберите рабочую папку"
        )
        if chosen:
            self.add_workspace(chosen)

    def _on_remove_workspace(self) -> None:
        path = self._selected_workspace()
        if path:
            self.remove_workspace(path)

    def _on_activate_workspace(self) -> None:
        path = self._selected_workspace()
        if path:
            self.activate_workspace(path)

    def _on_workspace_double_click(self, _event=None) -> None:
        self._on_activate_workspace()

    def _build_tools_section(self) -> None:
        lf = ttk.LabelFrame(
            self.parent_frame, text="Права (инструменты)", style="Agent.TLabelframe", padding=8
        )
        lf.pack(fill="x", padx=6, pady=3)
        lf.columnconfigure(0, weight=1)
        lf.columnconfigure(1, weight=1)

        for row, (key, label) in enumerate(TOOLS_GREEN):
            var = tk.BooleanVar(master=lf, value=False)
            self.tool_vars[key] = var
            cb = ttk.Checkbutton(
                lf,
                text=label,
                variable=var,
                style="Agent.Green.TCheckbutton",
                command=self._notify_change,
            )
            cb.grid(row=row, column=0, sticky="w", padx=4, pady=2)

        for row, (key, label) in enumerate(TOOLS_YELLOW):
            var = tk.BooleanVar(master=lf, value=False)
            self.tool_vars[key] = var
            cb = ttk.Checkbutton(
                lf,
                text=label,
                variable=var,
                style="Agent.Yellow.TCheckbutton",
                command=self._notify_change,
            )
            cb.grid(row=row, column=1, sticky="w", padx=4, pady=2)

    def _build_skills_section(self) -> None:
        lf = ttk.LabelFrame(
            self.parent_frame, text="Скиллы", style="Agent.TLabelframe", padding=8
        )
        lf.pack(fill="x", padx=6, pady=3)

        btn = tk.Button(
            lf,
            text="Обновить список",
            bg=BG_CARD,
            fg=FG_TEXT,
            activebackground=ACCENT_DARK,
            activeforeground="#ffffff",
            relief="flat",
            bd=0,
            highlightthickness=1,
            highlightbackground=BORDER_LIT,
            highlightcolor=ACCENT_BRIGHT,
            font=("Segoe UI", 9, "bold"),
            padx=10,
            pady=4,
            cursor="hand2",
            command=self._refresh_skills,
        )
        btn.pack(anchor="w", padx=2, pady=(2, 6))

        self.skills_container = ttk.Frame(lf, style="Agent.TFrame")
        self.skills_container.pack(fill="x", padx=2, pady=(0, 2))

    def _build_hooks_section(self) -> None:
        lf = ttk.LabelFrame(
            self.parent_frame, text="Хуки", style="Agent.TLabelframe", padding=8
        )
        lf.pack(fill="x", padx=6, pady=(4, 6))

        for key, label in HOOKS:
            var = tk.BooleanVar(master=lf, value=False)
            self.hook_vars[key] = var
            cb = ttk.Checkbutton(
                lf,
                text=label,
                variable=var,
                style="Agent.TCheckbutton",
                command=self._notify_change,
            )
            cb.pack(anchor="w", padx=2, pady=2)

    def _build_pipeline_section(self) -> None:
        # Переменные создаём здесь; _build_sections вызывается внутри
        # _build_ui из __init__, поэтому к моменту load_from_profile
        # они уже существуют.
        self.var_pipeline_mode = tk.BooleanVar(master=self.parent_frame, value=False)
        self.var_orchestrator_profile = tk.StringVar(master=self.parent_frame, value="")
        self.var_maker_profile = tk.StringVar(master=self.parent_frame, value="")
        self.var_checker_profile = tk.StringVar(master=self.parent_frame, value="")
        self.var_max_revisions = tk.IntVar(master=self.parent_frame, value=2)

        lf = ttk.LabelFrame(
            self.parent_frame,
            text="Конвейер (Maker / Checker)",
            style="Agent.TLabelframe",
            padding=8,
        )
        lf.pack(fill="x", padx=6, pady=(4, 6))

        cb = ttk.Checkbutton(
            lf,
            text="Режим конвейера: Дирижёр -> Исполнитель -> ОТК",
            variable=self.var_pipeline_mode,
            style="Agent.TCheckbutton",
            command=self._notify_change,
        )
        cb.pack(anchor="w", padx=2, pady=(0, 6))

        # Orchestrator (Дирижёр)
        row_orch = ttk.Frame(lf, style="Agent.TFrame")
        row_orch.pack(fill="x", padx=2, pady=2)
        tk.Label(
            row_orch,
            text="Профиль Дирижёра (Orchestrator):",
            bg=BG_MAIN,
            fg=FG_TEXT,
            anchor="w",
        ).pack(side="left", padx=(0, 6))
        self.orchestrator_combo = ttk.Combobox(
            row_orch,
            textvariable=self.var_orchestrator_profile,
            state="readonly",
            style="Agent.TCombobox",
            values=[],
            width=18,
        )
        self.orchestrator_combo.pack(side="right", fill="x", expand=True)

        # Maker
        row_maker = ttk.Frame(lf, style="Agent.TFrame")
        row_maker.pack(fill="x", padx=2, pady=2)
        tk.Label(
            row_maker,
            text="Профиль Исполнителя (Maker):",
            bg=BG_MAIN,
            fg=FG_TEXT,
            anchor="w",
        ).pack(side="left", padx=(0, 6))
        self.maker_combo = ttk.Combobox(
            row_maker,
            textvariable=self.var_maker_profile,
            state="readonly",
            style="Agent.TCombobox",
            values=[],
            width=18,
        )
        self.maker_combo.pack(side="right", fill="x", expand=True)

        # Checker
        row_checker = ttk.Frame(lf, style="Agent.TFrame")
        row_checker.pack(fill="x", padx=2, pady=2)
        tk.Label(
            row_checker,
            text="Профиль Контролёра ОТК (Checker):",
            bg=BG_MAIN,
            fg=FG_TEXT,
            anchor="w",
        ).pack(side="left", padx=(0, 6))
        self.checker_combo = ttk.Combobox(
            row_checker,
            textvariable=self.var_checker_profile,
            state="readonly",
            style="Agent.TCombobox",
            values=[],
            width=18,
        )
        self.checker_combo.pack(side="right", fill="x", expand=True)

        # Max revisions
        row_rev = ttk.Frame(lf, style="Agent.TFrame")
        row_rev.pack(fill="x", padx=2, pady=(2, 0))
        tk.Label(
            row_rev,
            text="Макс. попыток доработки ОТК:",
            bg=BG_MAIN,
            fg=FG_TEXT,
            anchor="w",
        ).pack(side="left", padx=(0, 6))
        self.max_revisions_spin = tk.Spinbox(
            row_rev,
            from_=1,
            to=5,
            increment=1,
            textvariable=self.var_max_revisions,
            width=4,
            bg=BG_INPUT,
            fg=FG_TEXT,
            insertbackground=FG_TEXT,
            buttonbackground=BG_CARD,
            relief="flat",
            bd=0,
            highlightthickness=1,
            highlightbackground=BORDER_COLOR,
            highlightcolor=ACCENT_BRIGHT,
        )
        self.max_revisions_spin.pack(side="right")

    def set_available_profiles(self, profile_names: list) -> None:
        """Обновляет списки значений в Combobox Maker/Checker.

        Текущие выбранные значения сохраняются, если они всё ещё есть
        в новом списке; иначе поле очищается, чтобы не оставалось
        «висячее» невалидное имя профиля.
        """
        names = [str(n) for n in (profile_names or []) if isinstance(n, str)]

        for combo, var in (
            (self.orchestrator_combo, self.var_orchestrator_profile),
            (self.maker_combo, self.var_maker_profile),
            (self.checker_combo, self.var_checker_profile),
        ):
            combo.configure(values=names)
            current = var.get()
            if current and current not in names:
                var.set("")

        # Default the Orchestrator to the first available profile when unset.
        if not self.var_orchestrator_profile.get() and names:
            self.var_orchestrator_profile.set(names[0])

    # ------------------------------------------------------------------
    # Скиллы
    # ------------------------------------------------------------------
    def _scan_skills(self) -> list:
        skills_dir = self.base_dir / "workspace" / "skills"
        if not skills_dir.is_dir():
            return []
        result = []
        try:
            entries = sorted(skills_dir.iterdir(), key=lambda p: p.name.lower())
        except OSError as exc:
            print(f"[agent_ui] Не удалось прочитать {skills_dir}: {exc}", file=sys.stderr)
            return []
        for entry in entries:
            try:
                if entry.is_dir() and (entry / "SKILL.md").is_file():
                    result.append(entry.name)
            except OSError:
                continue
        return result

    def _refresh_skills(
        self,
        notify: bool = True,
        initial_states: Optional[Dict[str, bool]] = None,
    ) -> None:
        # Снимок текущих состояний (для сохранения галочек)
        if initial_states is None:
            state: Dict[str, bool] = {}
            for name, var in self.skill_vars.items():
                try:
                    state[name] = bool(var.get())
                except tk.TclError:
                    state[name] = False
        else:
            state = {str(k): bool(v) for k, v in initial_states.items()}

        # Очищаем контейнер
        for child in self.skills_container.winfo_children():
            child.destroy()
        self.skill_vars = {}

        skills = self._scan_skills()
        if not skills:
            hint = tk.Label(
                self.skills_container,
                text="Скиллы в workspace/skills/ не найдены",
                bg=BG_MAIN,
                fg=FG_MUTED,
                anchor="w",
                justify="left",
            )
            hint.pack(fill="x", padx=4, pady=2)
        else:
            for name in skills:
                var = tk.BooleanVar(
                    master=self.skills_container,
                    value=bool(state.get(name, False)),
                )
                self.skill_vars[name] = var
                cb = ttk.Checkbutton(
                    self.skills_container,
                    text=name,
                    variable=var,
                    style="Agent.TCheckbutton",
                    command=self._notify_change,
                )
                cb.pack(anchor="w", padx=4, pady=1)

        if notify:
            self._notify_change()

    # ------------------------------------------------------------------
    # Уведомления
    # ------------------------------------------------------------------
    def _notify_change(self) -> None:
        if self._loading:
            return
        self._set_dirty(True)
        cb = self.on_change_callback
        if cb is None:
            return
        try:
            cb()
        except Exception as exc:  # noqa: BLE001 — не роняем UI из-за колбэка
            print(f"[agent_ui] on_change_callback error: {exc}", file=sys.stderr)

    # ------------------------------------------------------------------
    # Профиль
    # ------------------------------------------------------------------
    def load_from_profile(self, profile_dict: dict) -> None:
        """Загружает настройки из словаря профиля (безопасно, с дефолтами)."""
        if not isinstance(profile_dict, dict):
            profile_dict = {}
        self._loading = True
        try:
            self._load_from_profile_inner(profile_dict)
        finally:
            self._loading = False
            self._set_dirty(False)

    def _load_from_profile_inner(self, profile_dict: dict) -> None:

        # Режим
        try:
            self.var_agent_mode.set(bool(profile_dict.get("agent_mode", False)))
        except tk.TclError:
            self.var_agent_mode.set(False)

        # Рабочие папки
        paths: list[str] = []
        raw_paths = profile_dict.get("workspaces")
        if isinstance(raw_paths, (list, tuple)):
            for item in raw_paths:
                if not isinstance(item, str) or not item.strip():
                    continue
                try:
                    resolved = self._resolve_workspace_path(item)
                except OSError:
                    continue
                if resolved not in paths:
                    paths.append(resolved)
        if not paths:
            default = self._default_workspace()
            Path(default).mkdir(parents=True, exist_ok=True)
            paths = [default]
        self.workspace_paths = paths
        active = profile_dict.get("active_workspace")
        if not isinstance(active, str):
            active = ""
        try:
            active = self._resolve_workspace_path(active) if active else ""
        except OSError:
            active = ""
        self.active_workspace = active if active in paths else paths[0]
        self._refresh_workspace_list()

        # Инструменты
        enabled_tools = _normalize_str_set(
            profile_dict.get("enabled_tools", list(DEFAULT_ENABLED_TOOLS)),
            DEFAULT_ENABLED_TOOLS,
        )
        for key, var in self.tool_vars.items():
            var.set(key in enabled_tools)

        # Хуки
        enabled_hooks = _normalize_str_set(
            profile_dict.get("enabled_hooks", list(DEFAULT_ENABLED_HOOKS)),
            DEFAULT_ENABLED_HOOKS,
        )
        for key, var in self.hook_vars.items():
            var.set(key in enabled_hooks)

        # Конвейер (Maker / Checker)
        try:
            self.var_pipeline_mode.set(
                bool(profile_dict.get("pipeline_mode", False))
            )
        except tk.TclError:
            self.var_pipeline_mode.set(False)

        maker = profile_dict.get("maker_profile", "")
        self.var_maker_profile.set(maker if isinstance(maker, str) else "")

        checker = profile_dict.get("checker_profile", "")
        self.var_checker_profile.set(checker if isinstance(checker, str) else "")

        orch = profile_dict.get("orchestrator_profile", "")
        if not isinstance(orch, str) or not orch:
            names = [
                str(c) for c in (self.orchestrator_combo.cget("values") or [])
            ]
            orch = names[0] if names else ""
        self.var_orchestrator_profile.set(orch)

        try:
            rev = int(profile_dict.get("max_revisions", 2))
        except (TypeError, ValueError):
            rev = 2
        self.var_max_revisions.set(max(1, min(5, rev)))

        # Скиллы — пере-сканируем и выставляем галочки по профилю
        enabled_skills = _normalize_str_set(
            profile_dict.get("enabled_skills", list(DEFAULT_ENABLED_SKILLS)),
            DEFAULT_ENABLED_SKILLS,
        )
        preset = {name: True for name in enabled_skills}
        self._refresh_skills(notify=False, initial_states=preset)

        # Внешний колбэк не вызываем: это загрузка, а не изменение пользователем.

    def save_to_profile(self, profile_dict: dict) -> dict:
        """Записывает актуальное состояние в словарь профиля и возвращает его."""
        if not isinstance(profile_dict, dict):
            profile_dict = {}

        profile_dict["agent_mode"] = bool(self.var_agent_mode.get())
        profile_dict["workspaces"] = list(self.workspace_paths)
        profile_dict["active_workspace"] = self.active_workspace
        profile_dict["enabled_tools"] = [
            k for k, v in self.tool_vars.items() if bool(v.get())
        ]
        profile_dict["enabled_skills"] = [
            k for k, v in self.skill_vars.items() if bool(v.get())
        ]
        profile_dict["enabled_hooks"] = [
            k for k, v in self.hook_vars.items() if bool(v.get())
        ]

        # Конвейер (Maker / Checker)
        profile_dict["pipeline_mode"] = bool(self.var_pipeline_mode.get())
        profile_dict["orchestrator_profile"] = (
            self.var_orchestrator_profile.get() or ""
        )
        profile_dict["maker_profile"] = self.var_maker_profile.get() or ""
        profile_dict["checker_profile"] = self.var_checker_profile.get() or ""
        try:
            rev = int(self.var_max_revisions.get())
        except (tk.TclError, ValueError):
            rev = 2
        profile_dict["max_revisions"] = max(1, min(5, rev))

        return profile_dict


# ---------------------------------------------------------------------------
# Автономный визуальный тест
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    root = tk.Tk()
    root.title("Agent Tab — изолированный тест")
    root.geometry(f"{PANEL_WIDTH}x820")
    root.configure(bg=BG_MAIN)

    container = tk.Frame(root, bg=BG_MAIN, width=PANEL_WIDTH)
    container.pack(fill="both", expand=True)

    builder = AgentTabBuilder(
        container,
        base_dir=str(Path(__file__).resolve().parent),
        on_change_callback=lambda: print(
            "[agent_ui] state ->", builder.save_to_profile({})
        ),
    )

    # Демонстрация списка доступных профилей
    builder.set_available_profiles(["default", "coder", "reviewer", "fast"])

    # Демонстрация загрузки профиля
    demo_profile = {
        "agent_mode": True,
        "enabled_tools": ["list_dir", "read_file", "run_python"],
        "enabled_skills": [],
        "enabled_hooks": ["py_syntax_check", "backup_on_write"],
        "pipeline_mode": True,
        "maker_profile": "coder",
        "checker_profile": "reviewer",
        "max_revisions": 3,
    }
    builder.load_from_profile(demo_profile)

    root.mainloop()