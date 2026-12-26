"""agent_loop.py — resilient ReAct orchestrator for local GGUF models.

Module C of the Controlled ReAct Agent Loop (spec v2.1).

Threading model (must not be simplified):
* ``stop_event``        — set by STOP AGENT / Esc; checked every step and inside
                          the stream loop, so the worker unwinds fast.
* ``approval_event``    — a ``threading.Event`` polled with ``wait(0.1)``; the
                          worker never blocks Tkinter and never sleeps blindly.
* ``approval_result``   — plain bool written by the UI thread, read only after
                          ``approval_event`` is set.
* ``ToolExecutor.kill_active()`` — called on stop so a running subprocess dies
                          immediately instead of waiting for its timeout.

The class has no Tkinter imports; it runs in a worker thread and talks to the
UI through a ``queue.Queue`` (or an ``on_event`` callback).
"""

from __future__ import annotations

import inspect
import json
import queue
import re
import threading
import time
from pathlib import Path

try:  # optional, used only when the hand-written repair fails
    from json_repair import repair_json as _json_repair
except Exception:  # pragma: no cover - optional dependency
    _json_repair = None

from safety_guard import PERMISSION_RED, PERMISSION_YELLOW, permission_for

__all__ = ["AgentLoop", "TOOL_CALL_RE", "parse_tool_call"]

# Spec v2.1: the closing tag is optional because llama.cpp strips stop tokens.
TOOL_CALL_RE = re.compile(
    r'<tool\s+name=["\']([^"\']+)["\']>\s*(\{.*)(?:</tool>)?',
    re.DOTALL,
)

STOP_SEQUENCE = "</tool>"
_TOOL_OPEN = "<tool"

MAX_STEPS = 5
CONTEXT_PRUNE_RATIO = 0.6
KEEP_LAST_TOOL_RESULTS = 2
PRUNED_RESULT = "<tool_result>[PRUNED TO SAVE CONTEXT]</tool_result>"
APPROVAL_POLL_SECONDS = 0.1
ARGS_PREVIEW_LIMIT = 400


# --------------------------------------------------------------------------
# Lenient JSON helpers
# --------------------------------------------------------------------------
_FENCE_RE = re.compile(r"^\s*```(?:json|JSON)?\s*", re.IGNORECASE)
_FENCE_END_RE = re.compile(r"\s*```\s*$")
_TRAILING_COMMA_RE = re.compile(r",\s*([}\]])")
_ATTR_RE = re.compile(
    r"([A-Za-z_][\w.-]*)\s*=\s*(?:\"([^\"]*)\"|'([^']*)'|([^\s\"'>/]+))"
)


def _strip_fences(text: str) -> str:
    text = _FENCE_RE.sub("", text or "")
    return _FENCE_END_RE.sub("", text)


def _balance_trim(text: str) -> str:
    """Cut from the first '{' to its matching '}', closing what is missing.

    Strings and escapes are respected, so braces inside string literals and
    Cyrillic text do not confuse the depth counter.
    """
    start = text.find("{")
    if start == -1:
        return text
    depth = 0
    in_string = False
    escaped = False
    last_complete = -1
    for index in range(start, len(text)):
        char = text[index]
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                last_complete = index
                break
    if last_complete != -1:
        return text[start:last_complete + 1]
    # Unclosed object: append the missing braces (and close an open string).
    tail = '"' if in_string else ""
    return text[start:] + tail + "}" * max(depth, 1)


def _repair_json(text: str):
    """Best-effort JSON decode. Returns (data, error_or_None)."""
    candidate = _strip_fences(text)
    candidate = _balance_trim(candidate)
    candidate = _TRAILING_COMMA_RE.sub(r"\1", candidate)
    try:
        data = json.loads(candidate)
        if isinstance(data, dict):
            return data, None
        return None, "top-level JSON value must be an object"
    except (json.JSONDecodeError, TypeError, ValueError) as exc:
        if _json_repair is not None:
            try:
                data = _json_repair(candidate)
                if isinstance(data, str):
                    data = json.loads(data)
                if isinstance(data, dict):
                    return data, None
            except Exception:
                pass
        return None, str(exc)


def _tool_param_map(tools=None):
    """Map tool name -> set of parameter names for the tools in scope.

    ``tools`` may be None (all built-in tools), a list of tool names, a list
    of OpenAI-style schema dicts, or an already built name -> params mapping.
    """
    known: dict[str, set[str]] = {}
    try:  # local import keeps the module usable without agent_tools present
        from agent_tools import TOOL_DEFINITIONS

        for tool_name, definition in TOOL_DEFINITIONS.items():
            props = (definition.get("parameters") or {}).get("properties") or {}
            known[tool_name] = set(props)
    except Exception:
        pass

    if tools is None:
        return known

    if isinstance(tools, dict):
        entries = list(tools.items())
    else:
        entries = []
        for item in tools:
            if isinstance(item, str):
                entries.append((item, None))
            elif isinstance(item, dict):
                schema = item.get("function") if isinstance(item.get("function"), dict) else item
                name = schema.get("name") if isinstance(schema, dict) else None
                if name:
                    entries.append((str(name), schema))

    result: dict[str, set[str]] = {}
    for tool_name, schema in entries:
        tool_name = str(tool_name)
        if isinstance(schema, (set, list, tuple)):
            params = set(schema)
        elif isinstance(schema, dict):
            props = (schema.get("parameters") or {}).get("properties") or {}
            params = set(props)
        else:
            params = set()
        result[tool_name] = params or known.get(tool_name, set())
    return result


def _parse_attrs(raw: str) -> dict:
    """Parse ``key="value" key='value' key=value`` attribute text."""
    raw = raw.strip()
    if raw.endswith("/"):
        raw = raw[:-1]
    attrs: dict[str, str] = {}
    for match in _ATTR_RE.finditer(raw):
        value = next(
            (group for group in match.groups()[1:] if group is not None), ""
        )
        attrs[match.group(1)] = value
    return attrs


def _find_direct_call(text: str, names):
    """Find the first ``<tool_name ...>body</tool_name>`` tag, if any.

    Returns ``(canonical_name, attributes, body)`` or None. The closing tag is
    optional because llama.cpp may cut the stream, and quoted ``>`` characters
    inside attribute values are handled.
    """
    if not names:
        return None
    canonical = {str(name).lower(): str(name) for name in names}
    pattern = re.compile(
        r"<(" + "|".join(
            re.escape(name) for name in sorted(canonical, key=len, reverse=True)
        ) + r")(?=[\s/>])",
        re.IGNORECASE,
    )
    for match in pattern.finditer(text):
        name = canonical[match.group(1).lower()]
        index = match.end()
        quote = ""
        end = -1
        while index < len(text):
            char = text[index]
            if quote:
                if char == quote:
                    quote = ""
            elif char in "\"'":
                quote = char
            elif char == ">":
                end = index
                break
            index += 1
        if end == -1:
            return None  # unterminated opening tag
        inner = text[match.end():end]
        if inner.rstrip().endswith("/"):
            return name, _parse_attrs(inner), ""
        attrs = _parse_attrs(inner)
        close = re.search(
            r"</" + re.escape(name) + r"\s*>", text[end + 1:], re.IGNORECASE
        )
        body = text[end + 1:end + 1 + close.start()] if close else text[end + 1:]
        return name, attrs, body
    return None


def parse_tool_call(text: str, tools=None):
    """Return (tool_name, arguments_dict, error) from a model response.

    Supported forms:

    1. ASCII tag (v2.1):
       ``<tool name="write_file">{"path": "a.py", "content": "..."}</tool>``
    2. Direct XML tag:
       ``<write_file path="a.py">{"content": "..."}</write_file>``
    3. Bare JSON (OpenAI / Llama style):
       ``{"name": "list_dir", "arguments": {"path": "..."}}``
       ``{"name": "list_dir", "parameters": {"path": "..."}}``

    For forms 1-2, XML attributes are merged with the JSON body (body wins).
    A non-JSON body is stored under ``content`` when that is a valid
    parameter of the tool; an empty body is fine when attributes already
    provide the arguments (e.g. ``<read_file path="x"/>``).

    ``arguments_dict`` is None when no tool call is detected; the caller
    then treats the response as the final answer.
    """
    if not text:
        return None, None, None

    # Form 3: bare JSON object with "name" + "arguments" / "parameters"
    # Try to extract a top-level JSON object first.
    stripped = text.strip()
    if stripped.startswith("{"):
        data, error = _repair_json(stripped)
        if data is not None:
            name = data.get("name")
            if isinstance(name, str) and name:
                # Support both "arguments" and "parameters" keys
                args = data.get("arguments") or data.get("parameters")
                if isinstance(args, dict):
                    return name, args, None
                # Empty arguments is valid for some tools
                if args is None or args == {}:
                    return name, {}, None
                return name, None, f"tool '{name}' has non-dict arguments/parameters"

    # Form 1: ASCII <tool name="..."> tag
    if _TOOL_OPEN in text.lower():
        match = TOOL_CALL_RE.search(text)
        if match:
            name = match.group(1).strip()
            payload, error = _repair_json(match.group(2))
            if payload is None:
                return name, None, error or "invalid JSON"
            return name, payload, None
        if "<tool " in text.lower():
            return None, None, "tool tag without a name or JSON body"

    # Form 2: Direct XML tag <write_file ...>...</write_file>
    params_by_tool = _tool_param_map(tools)
    found = _find_direct_call(text, params_by_tool)
    if found is None:
        return None, None, None

    name, attrs, body = found
    body = (body or "").strip()
    payload: dict = {}
    if body:
        if body.startswith("{") or body.startswith("```"):
            data, error = _repair_json(body)
            if data is None:
                if "content" not in params_by_tool.get(name, set()):
                    return name, None, error or "invalid JSON"
                payload = {"content": body}
            else:
                payload = data
        elif "content" in params_by_tool.get(name, set()):
            payload = {"content": body}
        else:
            return name, None, f"tool '{name}' body is not JSON"

    merged = dict(attrs)
    merged.update(payload)
    if not merged:
        return name, None, "tool call has no arguments"
    return name, merged, None



class AgentLoop:
    """Controlled multi-step ReAct loop: stream -> parse -> approve -> execute."""

    def __init__(
        self,
        engine,
        tool_executor,
        out_queue: queue.Queue | None = None,
        stop_event: threading.Event | None = None,
        approval_event: threading.Event | None = None,
        system_prompt: str = "",
        enabled_tools: list[str] | tuple[str, ...] | None = None,
        enabled_skills: list[str] | tuple[str, ...] | None = None,
        base_dir: str | Path = "",
        max_steps: int = MAX_STEPS,
        max_tokens: int = 1024,
        temperature: float = 0.7,
        top_p: float = 0.95,
        top_k: int = 40,
        repeat_penalty: float = 1.1,
        tools: list[dict] | None = None,
        tool_choice=None,
        auto_approve: bool = False,
        auto_approve_yellow: bool = False,
        disable_reasoning: bool = False,
        on_event=None,
    ):
        self.engine = engine
        self.tool_executor = tool_executor
        self.q = out_queue
        self.stop_event = stop_event if stop_event is not None else threading.Event()
        self.approval_event = (
            approval_event if approval_event is not None
            else threading.Event()
        )
        self.approval_result = False
        self.system_prompt = system_prompt or ""
        self.enabled_tools = list(enabled_tools) if enabled_tools is not None else None
        self.enabled_skills = (
            list(enabled_skills) if enabled_skills is not None else None
        )
        self.base_dir = Path(base_dir) if str(base_dir) else Path.cwd()
        self.max_steps = max(1, int(max_steps))
        self.max_tokens = int(max_tokens)
        self.temperature = float(temperature)
        self.top_p = float(top_p)
        self.top_k = int(top_k)
        self.repeat_penalty = float(repeat_penalty)
        self.tools = [dict(t) for t in tools] if tools is not None else None
        self.tool_choice = tool_choice
        self.auto_approve = bool(auto_approve)
        self.auto_approve_yellow = bool(auto_approve_yellow)
        self.disable_reasoning = bool(disable_reasoning)
        self.on_event = on_event

        self.last_answer = ""
        self.steps_taken = 0
        self.tool_calls: list[tuple[str, dict]] = []
        self._tool_params: dict[str, set[str]] = {}
        self._xml_tool_open: str | None = None
        self._supports_stop = self._detect_stop_support()

    # -------------------------------------------------------------- control
    def request_stop(self) -> None:
        """What the UI STOP button / Esc does, from any thread."""
        self.stop_event.set()
        self.approval_result = False
        self.approval_event.set()
        killer = getattr(self.tool_executor, "kill_active", None)
        if callable(killer):
            killer()

    def set_system_prompt(self, prompt: str) -> None:
        self.system_prompt = prompt or ""

    def set_enabled_tools(self, tools) -> None:
        self.enabled_tools = list(tools) if tools is not None else None

    def _parser_tools(self):
        """Tools whose names the parser may treat as XML tags."""
        if self.tools:
            return self.tools
        if self.enabled_tools is not None:
            return list(self.enabled_tools)
        return None

    def _build_skills_section(self) -> str:
        """Read enabled skills from ``base_dir/workspace/skills/<name>/SKILL.md``
        and return the ``## ACTIVE SKILLS`` text block (empty when no skills)."""
        if not self.enabled_skills:
            return ""
        skills_dir = self.base_dir / "workspace" / "skills"
        blocks: list[str] = []
        for skill_name in self.enabled_skills:
            skill_md = skills_dir / str(skill_name) / "SKILL.md"
            try:
                if not skill_md.is_file():
                    continue
                text = skill_md.read_text(encoding="utf-8").strip()
            except Exception:
                continue
            if text:
                blocks.append(f"**{skill_name}**:\n{text}")
        if not blocks:
            return ""
        return "\n## ACTIVE SKILLS\n" + "\n\n".join(blocks)

    # ------------------------------------------------------------------ run
    def run(self, user_text: str, history: list[dict] | None = None) -> str:
        """Run the loop and return the final text (also emitted as agent_done)."""
        self.last_answer = ""
        self.steps_taken = 0
        self.tool_calls = []
        self._tool_params = _tool_param_map(self._parser_tools())
        self._xml_tool_open = None

        messages: list[dict] = []
        system_content = ""
        if self.system_prompt:
            system_content = str(self.system_prompt)
        if self.enabled_skills:
            skills_section = self._build_skills_section()
            if skills_section:
                system_content = (
                    (system_content + "\n" + skills_section).strip()
                    if system_content
                    else skills_section
                )
        if system_content:
            messages.append({"role": "system", "content": self._fit_system(system_content)})
        for item in history or []:
            role = item.get("role")
            content = item.get("content")
            if role in ("user", "assistant") and content:
                messages.append({"role": role, "content": str(content)})
        messages.append({"role": "user", "content": str(user_text or "")})

        final_text = ""
        for step in range(1, self.max_steps + 1):
            if self.stop_event.is_set():
                return self._abort("ABORTED: Stopped by user.")

            self.steps_taken = step
            self._emit("agent_step", step, self.max_steps)
            self._compress_context(messages)

            reply = self._stream_once(messages)
            if reply is None:
                return self._abort("ABORTED: Stopped by user.")
            final_text = reply.strip()
            if not final_text:
                messages.append({
                    "role": "user",
                    "content": "Your previous reply was empty. Answer the user or emit one <tool> call.",
                })
                continue

            name, arguments, parse_error = parse_tool_call(reply, self._tool_params)

            if name is None and parse_error is None:
                # No tool tag: this is the final answer.
                self.last_answer = final_text
                self._emit("agent_done", final_text)
                return final_text

            messages.append({"role": "assistant", "content": final_text})

            if parse_error is not None:
                messages.append({
                    "role": "user",
                    "content": (
                        "Error: Invalid JSON format in <tool> block. "
                        "Fix syntax and retry."
                    ),
                })
                continue

            result = self._handle_tool_call(name, arguments)
            messages.append({
                "role": "user",
                "content": f'<tool_result name="{name}">\n{result}\n</tool_result>',
            })
            if _is_abort(result):
                self.last_answer = result
                self._emit("agent_done", result)
                return result

        # Step limit reached without a final answer.
        self.last_answer = (
            f"AGENT: step limit ({self.max_steps}) reached, no final answer."
        )
        self._emit("agent_done", self.last_answer)
        return self.last_answer

    # ------------------------------------------------------------- internals
    def _emit(self, kind: str, *payload) -> None:
        if self.on_event is not None:
            try:
                self.on_event(kind, *payload)
            except Exception:
                pass
        if self.q is not None:
            try:
                self.q.put((kind, *payload))
            except Exception:
                pass

    def _abort(self, reason: str) -> str:
        self.last_answer = reason
        self._emit("agent_done", reason)
        return reason

    def _detect_stop_support(self) -> bool:
        try:
            method = getattr(self.engine, "generate_stream_events")
            params = inspect.signature(method).parameters
        except (AttributeError, TypeError, ValueError):
            return False
        return "stop" in params

    def _stream_once(self, messages: list[dict]) -> str | None:
        """Stream one assistant reply. Returns text, or None when stopped."""
        kwargs = dict(
            max_tokens=self.max_tokens,
            temperature=self.temperature,
            top_p=self.top_p,
            top_k=self.top_k,
            repeat_penalty=self.repeat_penalty,
            stop_event=self.stop_event,
        )
        if self.tools:
            kwargs["tools"] = [dict(t) for t in self.tools]
            kwargs["tool_choice"] = (
                self.tool_choice if self.tool_choice is not None else "auto"
            )
        if self._supports_stop:
            kwargs["stop"] = [STOP_SEQUENCE]

        # Reasoning suppression: prefill an empty reasoning block on the
        # assistant turn, mirroring standard chat / checker calls.
        call_messages = messages
        if self.disable_reasoning:
            call_messages = list(messages) + [
                {"role": "assistant", "content": "<" + "think" + ">" + "</" + "think" + ">\n"}
            ]

        started = time.monotonic()
        chunks: list[str] = []
        # Only the generator creation is guarded: a TypeError raised while
        # consuming the stream must not trigger a second generation.
        try:
            stream = self.engine.generate_stream_events(call_messages, **kwargs)
        except TypeError:
            if "stop" not in kwargs:
                raise
            # Engine without `stop=` support: emulate the stop token below.
            self._supports_stop = False
            kwargs.pop("stop")
            chunks.clear()
            stream = self.engine.generate_stream_events(call_messages, **kwargs)
        stopped = self._consume(stream, chunks)
        if stopped:
            return None
        reply = "".join(chunks)
        elapsed = time.monotonic() - started
        try:
            tokens = int(self._count(reply))
            ctx_used = self._context_len(messages)
        except Exception:
            tokens = 0
            ctx_used = 0
        self._emit("agent_llm_stats", tokens, elapsed, ctx_used)
        return reply

    def _context_len(self, messages: list[dict]) -> int:
        """Rough context usage (tokens) of the current conversation."""
        total = 0
        for message in messages or []:
            content = message.get("content") if isinstance(message, dict) else None
            if isinstance(content, list):
                try:
                    content = json.dumps(content, ensure_ascii=False)
                except Exception:
                    content = str(content)
            total += int(self._count(str(content or ""))) + 4
        return int(total)

    def _consume(self, iterator, chunks: list[str]) -> bool:
        """Drain the stream into *chunks*. Returns True when aborted by stop."""
        for kind, chunk in iterator:
            if self.stop_event.is_set():
                return True
            if not chunk:
                continue
            if kind == "reasoning":
                self._emit("agent_reasoning", chunk)
                continue
            if kind != "content":
                continue

            chunks.append(chunk)
            self._emit("agent_stream_chunk", chunk)

            joined = "".join(chunks)
            cut = joined.find(STOP_SEQUENCE)
            if cut != -1:
                chunks[:] = [joined[:cut + len(STOP_SEQUENCE)]]
                break
            # Direct XML tool tag (<write_file ...>...</write_file>): stop as
            # soon as its closing tag arrives instead of burning max_tokens.
            if self._xml_tool_open is None and "<" in joined:
                found = _find_direct_call(joined, self._tool_params)
                if found is not None:
                    self._xml_tool_open = found[0]
            if self._xml_tool_open is not None:
                close_tag = f"</{self._xml_tool_open}>"
                cut = joined.lower().find(close_tag.lower())
                if cut != -1:
                    chunks[:] = [joined[:cut + len(close_tag)]]
                    break
        return self.stop_event.is_set()

    def _handle_tool_call(self, name: str, arguments: dict) -> str:
        self.tool_calls.append((name, arguments))
        self._emit("agent_tool_call", name, arguments)

        if self.enabled_tools is not None and name not in self.enabled_tools:
            result = f"Error: Tool '{name}' is not enabled for this profile."
            self._emit("agent_tool_result", name, result)
            return result

        permission = permission_for(name)
        if permission == PERMISSION_RED:
            result = f"Error: Tool '{name}' is blocked by the safety policy."
            self._emit("agent_tool_result", name, result)
            return result

        if permission == PERMISSION_YELLOW:
            abort = self._await_approval(name, arguments)
            if abort is not None:
                return abort

        result = self.tool_executor.execute(name, arguments, approved=True)
        self._emit("agent_tool_result", name, result)
        return result

    def _await_approval(self, tool_name: str, arguments: dict) -> str | None:
        """Spec v2.1 approval handshake. Returns abort text or None."""
        if self.auto_approve or self.auto_approve_yellow:
            return None
        if self.q is None and self.on_event is None:
            return "ABORTED: User denied permission."

        self.approval_result = False
        self.approval_event.clear()
        self._emit("agent_approval_request", tool_name, self._preview(arguments))

        while not self.approval_event.wait(timeout=APPROVAL_POLL_SECONDS):
            if self.stop_event.is_set():
                return "ABORTED: Stopped by user."
        if self.stop_event.is_set():
            return "ABORTED: Stopped by user."
        if not self.approval_result:
            return "ABORTED: User denied permission."
        return None

    def _preview(self, arguments: dict) -> str:
        try:
            text = json.dumps(arguments, ensure_ascii=False, indent=2)
        except (TypeError, ValueError):
            text = str(arguments)
        if len(text) > ARGS_PREVIEW_LIMIT:
            text = text[:ARGS_PREVIEW_LIMIT] + "..."
        return text

    # ------------------------------------------------------------ compression
    def _count(self, text: str) -> int:
        try:
            return int(self.engine.count_tokens(text))
        except Exception:
            return max(1, len(text or "") // 4)

    def _context_limit(self) -> int:
        try:
            n_ctx = int(getattr(self.engine, "n_ctx", 0) or 4096)
        except (TypeError, ValueError):
            n_ctx = 4096
        if n_ctx <= 0:
            n_ctx = 4096
        return int(n_ctx * CONTEXT_PRUNE_RATIO)

    def _fit_system(self, text: str) -> str:
        """Truncate the system prompt (incl. ACTIVE SKILLS) to the context budget."""
        limit = self._context_limit()
        if self._count(text) <= limit:
            return text
        ratio = limit / max(1, self._count(text))
        out = text[: max(1, int(len(text) * ratio) - 8)]
        while self._count(out) > limit and len(out) > 32:
            out = out[: int(len(out) * 0.9)]
        return out + "\n… (сокращено)"

    def _compress_context(self, messages: list[dict]) -> None:
        """Prune older <tool_result> blocks once the prompt passes 60% of n_ctx."""
        limit = self._context_limit()
        total = sum(self._count(item.get("content", "")) for item in messages)
        if total <= limit:
            return

        result_indexes = [
            index for index, item in enumerate(messages)
            if item.get("role") == "user"
            and str(item.get("content", "")).lstrip().startswith("<tool_result")
        ]
        pruned = 0
        while len(result_indexes) > KEEP_LAST_TOOL_RESULTS and total > limit:
            index = result_indexes.pop(0)
            old = self._count(messages[index].get("content", ""))
            messages[index]["content"] = PRUNED_RESULT
            total -= old - self._count(PRUNED_RESULT)
            pruned += 1
        if pruned:
            self._emit("agent_context_pruned", pruned, total, limit)


def _is_abort(result: str) -> bool:
    """True when a tool result is an abort (stop/deny) rather than output."""
    return isinstance(result, str) and result.startswith("ABORTED:")
