"""
pipeline_orchestrator.py

Standalone Orchestrator -> Maker -> Checker pipeline with dynamic GGUF model
swapping for a local llama.cpp + Tkinter application.

Flow
----
1. Phase 1 (Orchestrator): decompose the user goal into 2–5 atomic steps and
   write ``workspace/.pipeline/plan.json``.
2. Phases 2 & 3 (Maker -> Checker loop per step): the Maker drafts artifacts
   into ``workspace/.pipeline/drafts/step_<N>/``; the Checker inspects them and
   issues a ``VERDICT: APPROVED`` / ``VERDICT: REJECTED: <reason>``. Approved
   artifacts are copied to ``workspace/.pipeline/approved/step_<N>/``.
3. Phase 4 (Orchestrator): assemble the final deliverable into ``workspace/``
   and return a concise Russian summary.

The class is fully decoupled from the Tkinter UI via callbacks and a
``queue.Queue`` for UI events.
"""

from __future__ import annotations

import json
import py_compile
import queue
import re
import shutil
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple


__all__ = [
    "PipelineOrchestrator",
    "PipelineAborted",
    "PIPELINE_AGENT_MAX_STEPS",
    "extract_json_payload",
    "parse_verdict",
]


# The Maker may need several write_file / run_python turns per step (multi-file
# output plus verification), so pipeline agents get more headroom than the
# interactive default of 5 steps.
PIPELINE_AGENT_MAX_STEPS = 8


# Strict deliverable rules injected into every Maker prompt. The Maker must
# write real files to disk via tools; a text-only answer is not a deliverable.
MAKER_DELIVERABLE_RULES = (
    "DELIVERABLE RULES (STRICT):\n"
    "- You MUST create/modify every output file on disk by calling the "
    "write_file tool (or edit_file for targeted changes).\n"
    "- NEVER output raw source code only in your text reply without calling "
    "write_file — text-only output is NOT a deliverable and will be rejected.\n"
    "- Before finishing this step, call list_dir on the step folder to verify "
    "that every expected file exists.\n"
)


# ---------------------------------------------------------------------------
# Exceptions
# ---------------------------------------------------------------------------

class PipelineAborted(RuntimeError):
    """Raised when the pipeline is stopped by the user or fails irrecoverably."""


# ---------------------------------------------------------------------------
# Lenient JSON extraction from LLM responses
# ---------------------------------------------------------------------------

def _find_balanced(text: str, open_ch: str, close_ch: str) -> Optional[str]:
    """Return the first balanced JSON-ish substring starting with ``open_ch``."""
    if not text:
        return None

    start = text.find(open_ch)
    while start != -1:
        depth = 0
        in_str = False
        escape = False
        for i in range(start, len(text)):
            c = text[i]
            if escape:
                escape = False
                continue
            if in_str:
                if c == "\\":
                    escape = True
                elif c == '"':
                    in_str = False
                continue
            if c == '"':
                in_str = True
                continue
            if c == open_ch:
                depth += 1
            elif c == close_ch:
                depth -= 1
                if depth == 0:
                    return text[start : i + 1]
        start = text.find(open_ch, start + 1)
    return None


def _try_json(s: str) -> Optional[Any]:
    try:
        return json.loads(s)
    except Exception:
        return None


def _strip_thinking_blocks(text: str) -> str:
    """Drop reasoning-style content (``...`` lines / ``<thinking>`` blocks)
    and markdown code fences before JSON extraction."""
    # Remove <thinking>...</thinking> blocks
    cleaned = re.sub(r"(?is)<thinking>.*?</thinking>", "", text)
    # Remove standalone ````...```` lines (common in some models)
    cleaned = re.sub(r"(?im)^\s*\.{3,}\s*$", "", cleaned)
    # Remove markdown code fences (```json ... ``` / ``` ... ```)
    cleaned = re.sub(r"```(?:json|JSON)?\s*(.+?)\s*```", r"\1", cleaned, flags=re.DOTALL)
    return cleaned


def extract_json_payload(text: str) -> Any:
    """Leniently extract a JSON array/object from an LLM response.

    Handles:
    - Raw JSON (object or array)
    - JSON wrapped in markdown fences (```json ... ``` / ``` ... ```)
    - Thinking blocks (``...``, <thinking>...</thinking>)
    - JSON embedded in prose (extracts outermost {...} or [...] balanced)
    """
    if text is None:
        raise ValueError("Empty LLM response.")

    # Strip thinking blocks and fences first
    cleaned = _strip_thinking_blocks(text)
    stripped = cleaned.strip()

    # 1) Direct parse
    direct = _try_json(stripped)
    if direct is not None:
        return direct

    # 2) Balanced brackets in cleaned text — prefer the outermost (earliest open, latest close)
    found: List[Tuple[int, int, Any]] = []  # (start, end, parsed)
    for open_ch, close_ch in (("[", "]"), ("{", "}")):
        start = stripped.find(open_ch)
        while start != -1:
            depth = 0
            in_str = False
            escape = False
            for i in range(start, len(stripped)):
                c = stripped[i]
                if escape:
                    escape = False
                    continue
                if in_str:
                    if c == "\\":
                        escape = True
                    elif c == '"':
                        in_str = False
                    continue
                if c == '"':
                    in_str = True
                    continue
                if c == open_ch:
                    depth += 1
                elif c == close_ch:
                    depth -= 1
                    if depth == 0:
                        candidate_str = stripped[start:i+1]
                        candidate = _try_json(candidate_str)
                        if candidate is not None:
                            found.append((start, i, candidate))
                        break
            start = stripped.find(open_ch, start + 1)

    if found:
        # Prefer candidates that actually look like a plan (contain plan keys
        # or a list of step objects); otherwise fall back to the outermost
        # (earliest start, latest end) bracket pair.
        def _plan_like(value: Any) -> bool:
            if isinstance(value, dict):
                keys = {str(k).lower() for k in value.keys()}
                if keys & {"steps", "plan", "tasks", "instructions", "title", "step"}:
                    return True
                return any(
                    isinstance(v, list) and any(isinstance(x, dict) for x in v)
                    for v in value.values()
                )
            if isinstance(value, list):
                return any(isinstance(x, dict) for x in value)
            return False

        plan_like = [c for c in found if _plan_like(c[2])]
        pool = plan_like or found
        pool.sort(key=lambda x: (x[0], -x[1]))
        return pool[0][2]

    raise ValueError("Could not extract JSON from LLM response.")


# ---------------------------------------------------------------------------
# Verdict parsing
# ---------------------------------------------------------------------------

def _strip_reasoning_for_verdict(text: str) -> str:
    """Drop reasoning-style content (``...`` lines / ``<thinking>`` blocks)
    before verdict parsing so reasoning never masks the final VERDICT.
    """
    cleaned = re.sub(r"(?is)<thinking>.*?</thinking>", "", text)
    cleaned = re.sub(r"(?im)^\s*\.{3,}\s*$", "", cleaned)
    return cleaned


_VERDICT_RE = re.compile(
    r"VERDICT\s*:\s*(APPROVED|REJECTED)\s*:?\s*([^\n]*)",
    re.IGNORECASE,
)


def parse_verdict(text: str) -> Tuple[Optional[bool], str]:
    """
    Parse the last ``VERDICT:`` line from the Checker response.

    Returns
    -------
    (approved, reason)
        ``approved`` is ``True`` / ``False`` when a verdict is present,
        otherwise ``None`` (no verdict line found). ``reason`` is a trimmed
        string, empty for approvals.
    """
    if not text:
        return None, ""

    cleaned = _strip_reasoning_for_verdict(text)
    matches = list(_VERDICT_RE.finditer(cleaned))
    if not matches:
        return None, ""

    last = matches[-1]
    verdict = last.group(1).upper()
    reason = last.group(2).strip()
    if verdict == "APPROVED":
        return True, ""
    return False, reason


# ---------------------------------------------------------------------------
# Pipeline orchestrator
# ---------------------------------------------------------------------------

class PipelineOrchestrator:
    """Orchestrator -> Maker -> Checker pipeline with dynamic GGUF swapping."""

    def __init__(
        self,
        base_dir: Path,
        profiles: dict,
        switch_profile_fn: Callable[[str], bool],
        run_agent_step_fn: Callable[[str, str], str],
        stop_event: threading.Event,
        ui_queue: "queue.Queue",
        max_revisions: int = 2,
    ) -> None:
        self.base_dir: Path = Path(base_dir)
        self.profiles: dict = profiles
        self.switch_profile_fn: Callable[[str], bool] = switch_profile_fn
        self.run_agent_step_fn: Callable[[str, str], str] = run_agent_step_fn
        self.stop_event: threading.Event = stop_event
        self.ui_queue: "queue.Queue" = ui_queue
        self.max_revisions: int = max(0, int(max_revisions))
        # Serializes model switches and agent steps across pipeline roles so
        # a heavy model is fully unloaded before the next one is loaded.
        self._vram_lock = threading.RLock()

        self.set_base_dir(self.base_dir)

    def set_base_dir(self, path: Path | str) -> None:
        """Point the pipeline at a new workspace root and recalculate its paths."""
        self.base_dir = Path(path).resolve()
        self.pipeline_dir = self.base_dir / ".pipeline"
        self.plan_path = self.pipeline_dir / "plan.json"
        self.drafts_dir = self.pipeline_dir / "drafts"
        self.approved_dir = self.pipeline_dir / "approved"

    def _rel(self, path: Path) -> str:
        """Return a workspace-relative POSIX path, or ``.`` for the root."""
        try:
            rel = Path(path).resolve().relative_to(self.base_dir)
        except (ValueError, OSError):
            return str(path)
        text = rel.as_posix()
        return text or "."

    # ------------------------------------------------------------------
    # UI / logging / stop helpers
    # ------------------------------------------------------------------

    def _log(self, message: str) -> None:
        self.ui_queue.put(("pipeline_log", message))
        # Persist to .pipeline/pipeline.log so a failed run can be diagnosed
        # after the fact (the UI log is transient).
        try:
            self.pipeline_dir.mkdir(parents=True, exist_ok=True)
            stamp = time.strftime("%Y-%m-%d %H:%M:%S")
            with open(
                self.pipeline_dir / "pipeline.log", "a", encoding="utf-8"
            ) as fh:
                fh.write(f"[{stamp}] {message}\n")
        except Exception:
            pass

    def _status(self, status: str) -> None:
        self.ui_queue.put(("pipeline_status", status))

    def _check_stop(self, context: str = "") -> None:
        if self.stop_event.is_set():
            suffix = f" ({context})" if context else ""
            self._log(f"[pipeline] Stop requested{suffix}.")
            raise PipelineAborted("Pipeline stopped by user.")

    def _switch(self, profile: str, phase: str) -> None:
        """Unload the current GGUF and load ``profile``; abort on failure."""
        self._check_stop(f"before switching to '{profile}' for {phase}")
        if profile not in self.profiles:
            raise PipelineAborted(
                f"Unknown profile '{profile}' requested for {phase}."
            )
        self._log(f"[pipeline] Switching to profile '{profile}' ({phase})...")
        with self._vram_lock:
            ok = bool(self.switch_profile_fn(profile))
        if not ok:
            raise PipelineAborted(
                f"Failed to switch to profile '{profile}' during {phase}."
            )
        self._check_stop(f"after switching to '{profile}' for {phase}")

    # ------------------------------------------------------------------
    # File helpers
    # ------------------------------------------------------------------

    def _prepare_dirs(self) -> None:
        self.pipeline_dir.mkdir(parents=True, exist_ok=True)
        self.drafts_dir.mkdir(parents=True, exist_ok=True)
        self.approved_dir.mkdir(parents=True, exist_ok=True)

    def _reset_pipeline_dirs(self) -> None:
        """Wipe ``drafts`` and ``approved`` at the start of a run so stale
        artifacts from a previous run can never leak into the new one."""
        for target in (self.drafts_dir, self.approved_dir):
            try:
                if target.exists():
                    shutil.rmtree(target, ignore_errors=True)
            except Exception as exc:  # noqa: BLE001 - reset must not abort the run
                self._log(f"[pipeline] Warning: could not reset {target}: {exc}")
            target.mkdir(parents=True, exist_ok=True)

    def _assemble_approved_into_root(self) -> List[Path]:
        """Copy every approved artifact into the workspace root deterministically.

        Files under ``approved/step_*/`` are copied with ``shutil.copy2`` into
        ``self.base_dir``, preserving the relative subdirectory structure inside
        each ``step_*`` folder. ``__pycache__`` folders and ``.pyc`` files are
        skipped. The LLM is never trusted to perform this copy.
        """
        copied: List[Path] = []
        if not self.approved_dir.exists():
            return copied
        for step_dir in sorted(self.approved_dir.glob("step_*")):
            if not step_dir.is_dir():
                continue
            for item in sorted(step_dir.rglob("*")):
                if not item.is_file():
                    continue
                if "__pycache__" in item.parts or item.suffix == ".pyc":
                    continue
                rel = item.relative_to(step_dir)
                target = self.base_dir / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                try:
                    shutil.copy2(item, target)
                except OSError as exc:
                    self._log(
                        f"[pipeline] Phase 4: failed to copy "
                        f"{self._rel(item)}: {exc}"
                    )
                    continue
                copied.append(target)
                self._log(f"[pipeline] Phase 4: copied {self._rel(target)}")
        return copied


    def _save_plan(self, plan: List[Dict[str, Any]]) -> None:
        self.plan_path.write_text(
            json.dumps(plan, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

    def _copy_tree(self, src: Path, dst: Path) -> List[Path]:
        """Recursively copy all files from ``src`` into ``dst``."""
        copied: List[Path] = []
        if not src.exists():
            return copied
        dst.mkdir(parents=True, exist_ok=True)
        for item in src.rglob("*"):
            if not item.is_file():
                continue
            rel = item.relative_to(src)
            target = dst / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(item, target)
            copied.append(target)
        return copied

    def _listing(self, root: Path) -> str:
        """Return a compact file listing (relative path + size) for prompts/logs."""
        if not root.exists():
            return "(empty)"
        lines: List[str] = []
        for p in sorted(root.rglob("*")):
            if p.is_file():
                try:
                    size = p.stat().st_size
                except OSError:
                    size = 0
                lines.append(f"{p.relative_to(root)} ({size} bytes)")
        return "\n".join(lines) if lines else "(empty)"

    def _collect_draft_files(self, draft_dir: Path, max_lines_per_file: int = 200) -> Dict[str, str]:
        """Collect file tree and contents from the draft directory.

        Skips __pycache__ and .pyc files. Truncates each file at ~max_lines_per_file.
        Returns a dict with 'tree' and 'contents' keys.
        """
        if not draft_dir.exists():
            return {"tree": "(empty)", "contents": "(no files)"}

        files: List[Path] = []
        for p in sorted(draft_dir.rglob("*")):
            if not p.is_file():
                continue
            # Skip __pycache__ and .pyc files
            if "__pycache__" in p.parts or p.suffix == ".pyc":
                continue
            files.append(p)

        if not files:
            return {"tree": "(empty)", "contents": "(no files)"}

        # Build tree
        tree_lines = []
        for p in files:
            try:
                size = p.stat().st_size
            except OSError:
                size = 0
            tree_lines.append(f"{p.relative_to(draft_dir)} ({size} bytes)")
        tree = "\n".join(tree_lines)

        # Build contents
        content_blocks: List[str] = []
        for p in files:
            rel = p.relative_to(draft_dir)
            try:
                text = p.read_text(encoding="utf-8", errors="replace")
            except Exception as exc:
                text = f"<error reading file: {exc}>"
            lines = text.splitlines()
            if len(lines) > max_lines_per_file:
                text = "\n".join(lines[:max_lines_per_file]) + f"\n... (truncated, {len(lines)} total lines)"
            content_blocks.append(f"=== {rel} ===\n{text}")

        contents = "\n\n".join(content_blocks)
        return {"tree": tree, "contents": contents}

    # ------------------------------------------------------------------
    # Public entry point
    # ------------------------------------------------------------------

    def run(
        self,
        user_goal: str,
        orchestrator_profile: str,
        maker_profile: str,
        checker_profile: str,
    ) -> str:
        """Run the full pipeline. Returns the final Orchestrator summary."""
        self._prepare_dirs()
        self._reset_pipeline_dirs()
        self._status("PIPELINE STARTED")
        self._log("[pipeline] Starting Orchestrator -> Maker -> Checker pipeline.")

        try:
            plan = self._phase1_planning(user_goal, orchestrator_profile)
            self._phase23_execute(plan, maker_profile, checker_profile)
            summary = self._phase4_assemble(user_goal, orchestrator_profile)
        except PipelineAborted as exc:
            self._status("ABORTED")
            self._log(f"[pipeline] ABORTED: {exc}")
            raise
        except Exception as exc:  # noqa: BLE001 - surface any error to UI
            self._status("ERROR")
            self._log(f"[pipeline] ERROR: {exc}")
            raise

        self._status("COMPLETE")
        self._log("[pipeline] Pipeline completed successfully.")
        return summary

    # ------------------------------------------------------------------
    # Phase 1 — Planning
    # ------------------------------------------------------------------

    def _phase1_planning(
        self, user_goal: str, orchestrator_profile: str
    ) -> List[Dict[str, Any]]:
        self._check_stop("before Phase 1")
        self._status("PLANNING")
        self._switch(orchestrator_profile, "Phase 1: Planning")
        self._log(
            f"[pipeline] Phase 1: planning with Orchestrator profile "
            f"'{orchestrator_profile}'."
        )

        prompt = (
            "You are the Orchestrator. Decompose the following user goal into "
            "2-5 atomic, sequential steps.\n\n"
            f'User goal:\n"""\n{user_goal.strip()}\n"""\n\n'
            "Output ONLY a JSON array (no prose, no markdown fences) where each "
            "element is an object of the form:\n"
            "{\n"
            '  "step": <int starting at 1>,\n'
            '  "title": "<short title>",\n'
            '  "instructions": "<detailed, self-contained instructions for the Maker>",\n'
            '  "expected_files": ["<relative paths of files this step must produce>"]\n'
            "}\n\n"
            "IMPORTANT: each Maker step runs in an isolated directory and cannot "
            "see files produced by other steps. Instructions must therefore be "
            "fully self-contained per step.\n\n"
            "Planning rules:\n"
            "- Split multi-part goals into multiple logical steps.\n"
            "- For a single-file creation task, use MAX 1 step (a separate "
            "verification step is redundant — do not add it).\n"
            "- Only add more steps when the goal genuinely needs multiple files "
            "or stages."
        )

        self._log("[pipeline] Phase 1: requesting plan from Orchestrator...")
        with self._vram_lock:
            raw = self.run_agent_step_fn(prompt, self._rel(self.pipeline_dir))
        self._check_stop("after Phase 1 agent call")

        # Try to extract and parse JSON plan
        payload = None
        try:
            payload = extract_json_payload(raw)
        except ValueError as exc:
            self._log(f"[pipeline] Orchestrator JSON invalid: {exc}")

        # Tolerate dict wrappers such as {"steps": [...]}, a bare single-step
        # object, or any nested list of step objects.
        if isinstance(payload, dict):
            for key in ("steps", "plan", "tasks"):
                value = payload.get(key)
                if isinstance(value, list):
                    payload = value
                    break
            else:
                if any(
                    k in payload
                    for k in ("instructions", "title", "step", "expected_files")
                ):
                    # The Orchestrator returned a single step object.
                    payload = [payload]
                else:
                    nested = next(
                        (
                            v
                            for v in payload.values()
                            if isinstance(v, list)
                            and any(isinstance(x, dict) for x in v)
                        ),
                        None,
                    )
                    if nested is not None:
                        payload = nested

        normalized: List[Dict[str, Any]] = []
        if isinstance(payload, list):
            for idx, step in enumerate(payload, start=1):
                if not isinstance(step, dict):
                    continue
                expected_raw = step.get("expected_files") or []
                if isinstance(expected_raw, str):
                    expected_raw = [expected_raw]
                normalized.append(
                    {
                        "step": int(step.get("step", idx)),
                        "title": str(step.get("title") or f"Step {idx}"),
                        "instructions": str(step.get("instructions") or "").strip(),
                        "expected_files": [str(x) for x in expected_raw if x],
                        "approved": False,
                    }
                )

        # Fallback: if parsing failed or yielded 0 valid steps, create a single-step plan
        if not normalized:
            self._log("[pipeline] Orchestrator JSON invalid — falling back to single-step plan")
            normalized = [
                {
                    "step": 1,
                    "title": "Execute user goal",
                    "instructions": user_goal.strip(),
                    "expected_files": [],
                    "approved": False,
                }
            ]

        self._save_plan(normalized)
        self._log(
            f"[pipeline] Plan saved: {len(normalized)} step(s) -> {self.plan_path}"
        )
        self._status("PLAN READY")
        return normalized

    # ------------------------------------------------------------------
    # Phases 2 & 3 — Maker -> Checker loop per step
    # ------------------------------------------------------------------

    def _phase23_execute(
        self,
        plan: List[Dict[str, Any]],
        maker_profile: str,
        checker_profile: str,
    ) -> None:
        total = len(plan)
        for step in plan:
            self._check_stop(f"before step {step['step']}")
            self._execute_step(step, maker_profile, checker_profile, total)
        self._log("[pipeline] All steps approved.")

    def _execute_step(
        self,
        step: Dict[str, Any],
        maker_profile: str,
        checker_profile: str,
        total_steps: int,
    ) -> None:
        step_num: int = int(step["step"])
        title: str = str(step["title"])
        instructions: str = str(step["instructions"])
        expected: List[str] = list(step.get("expected_files") or [])

        step_draft: Path = self.drafts_dir / f"step_{step_num}"
        step_approved: Path = self.approved_dir / f"step_{step_num}"
        step_draft.mkdir(parents=True, exist_ok=True)

        self._status(f"STEP {step_num} MAKER: WRITING")
        self._log(
            f"[pipeline] === Step {step_num}/{total_steps}: {title} ==="
        )

        feedback: str = ""
        revision: int = 0
        approved: bool = False

        while revision <= self.max_revisions:
            self._check_stop(f"step {step_num}, revision {revision}")
            rel_step = self._rel(step_draft)

            # ---------------- Maker turn ----------------
            if revision == 0:
                self._log(
                    f"[pipeline] Step {step_num}: Maker (attempt {revision + 1})."
                )
                maker_prompt = (
                    f'You are the Maker. Complete step {step_num}: "{title}".\n\n'
                    f"Instructions:\n{instructions}\n\n"
                    f"Expected files: {expected}\n\n"
                    f"Save all output files into the step folder "
                    f"({rel_step}, relative to the workspace root), which is the "
                    f"isolated workspace for this step. Your shell cwd is the "
                    f"workspace root. Do not modify files outside this folder.\n\n"
                    + MAKER_DELIVERABLE_RULES
                )
            else:
                self._log(
                    f"[pipeline] Step {step_num}: Maker revision {revision} "
                    f"with Checker feedback."
                )
                maker_prompt = (
                    f'You are the Maker. Your previous attempt at step {step_num} '
                    f'("{title}") was REJECTED by the Checker.\n\n'
                    f"Original instructions:\n{instructions}\n\n"
                    f"Checker feedback:\n{feedback}\n\n"
                    f"Expected files: {expected}\n\n"
                    f"Fix the issues and save the corrected files into the step "
                    f"folder ({rel_step}, relative to the workspace root). Your "
                    f"shell cwd is the workspace root. Do not modify files "
                    f"outside this folder.\n\n"
                    + MAKER_DELIVERABLE_RULES
                )

            self._switch(
                maker_profile,
                f"Step {step_num} Maker (attempt {revision + 1})",
            )
            with self._vram_lock:
                self.run_agent_step_fn(maker_prompt, self._rel(step_draft))
            self._check_stop(f"after Maker turn for step {step_num}")
            self._log(
                f"[pipeline] Step {step_num}: draft tree after Maker:\n"
                f"{self._listing(step_draft)}"
            )

            # ---------------- Checker turn ----------------
            self._status(f"STEP {step_num} CHECKER: CHECKING")
            self._switch(
                checker_profile,
                f"Step {step_num} Checker (attempt {revision + 1})",
            )

            # Collect draft files and their contents for the Checker prompt
            draft_files_info = self._collect_draft_files(step_draft)

            checker_prompt = (
                "/no_think\n"
                f'You are the Checker. Evaluate step {step_num}: "{title}" '
                f"produced by the Maker.\n\n"
                f"Instructions the Maker was given:\n{instructions}\n\n"
                f"Expected files: {expected}\n\n"
                f"Draft directory: {rel_step} (relative to workspace root)\n\n"
                f"FILE TREE:\n{draft_files_info['tree']}\n\n"
                f"FILE CONTENTS:\n{draft_files_info['contents']}\n\n"
                "Verify:\n"
                "1. All expected files exist and are non-empty.\n"
                "2. Files are valid, syntactically correct, and fulfill the "
                "instructions.\n"
                "3. Quality criteria are met.\n\n"
                "IMPORTANT: You have the full file contents above. Do NOT call "
                "any tools (list_dir, read_file, etc.). Respond directly with "
                "your verdict.\n\n"
                "Respond directly (no thinking / reasoning blocks): put the "
                "VERDICT on the very first line of the reply, without any "
                "reasoning before it. End the response with EXACTLY one of:\n"
                "VERDICT: APPROVED\n"
                "or\n"
                "VERDICT: REJECTED: <concise reason>\n"
            )
            # Run Checker without tools — single direct generation
            with self._vram_lock:
                checker_out = self.run_agent_step_fn(checker_prompt, self._rel(step_draft), tools=None)
            self._check_stop(f"after Checker turn for step {step_num}")

            verdict, reason = parse_verdict(checker_out)

            # No verdict line at all — treat as rejection, but warn loudly when
            # the raw response looks truncated (unclosed thinking block) and the
            # draft files exist and compile cleanly.
            if verdict is None:
                draft_files = sorted(
                    (p for p in step_draft.rglob("*") if p.is_file()),
                    key=lambda p: str(p),
                ) if step_draft.is_dir() else []
                compiles = False
                for f in draft_files:
                    if f.suffix == ".py":
                        try:
                            py_compile.compile(str(f), doraise=True)
                            compiles = True
                        except Exception:
                            compiles = False
                if compiles:
                    self._log(
                        f"[pipeline] Step {step_num}: Checker response had no "
                        f"VERDICT (possible truncated thinking). Raw tail: "
                        f"{(checker_out or '')[-400:]}"
                    )
                self._log(
                    f"[pipeline] Step {step_num}: no VERDICT found in Checker "
                    f"response — treating as REJECTED."
                )
                feedback = (
                    "The Checker did not emit a VERDICT line. Produce the expected "
                    "files and make sure they fully satisfy the instructions."
                )
                revision += 1
                continue

            # Approved
            if verdict:
                self._log(f"[pipeline] Step {step_num}: APPROVED by Checker.")
                copied = self._copy_tree(step_draft, step_approved)
                self._log(
                    f"[pipeline] Step {step_num}: copied {len(copied)} file(s) "
                    f"to {step_approved}."
                )
                step["approved"] = True
                self._save_plan_for_step(step)
                self._status(f"STEP {step_num} APPROVED")
                approved = True
                break

            # Rejected
            self._status(f"STEP {step_num} CHECKER: REJECTED")
            self._log(
                f"[pipeline] Step {step_num}: REJECTED "
                f"(attempt {revision + 1}/{self.max_revisions + 1}). "
                f"Reason: {reason or '(none provided)'}"
            )
            feedback = reason or (
                "The previous attempt did not satisfy the instructions. "
                "Review the expected files and redo the step."
            )
            revision += 1

        if not approved:
            self._status(f"STEP {step_num} FAILED")
            raise PipelineAborted(
                f'Step {step_num} ("{title}") failed after '
                f"{self.max_revisions + 1} attempt(s). Last feedback: {feedback}"
            )

    def _save_plan_for_step(self, step: Dict[str, Any]) -> None:
        """Persist the current plan state to ``plan.json`` (best-effort)."""
        try:
            current = json.loads(self.plan_path.read_text(encoding="utf-8"))
            if isinstance(current, list):
                for entry in current:
                    if int(entry.get("step", -1)) == int(step["step"]):
                        entry["approved"] = True
                self.plan_path.write_text(
                    json.dumps(current, indent=2, ensure_ascii=False),
                    encoding="utf-8",
                )
                return
        except Exception:
            pass
        # Fallback — rewrite the single-step object snapshot
        self._log(
            f"[pipeline] Warning: could not update plan.json for step "
            f"{step.get('step')} — rewriting snapshot."
        )

    # ------------------------------------------------------------------
    # Phase 4 — Final assembly
    # ------------------------------------------------------------------

    def _phase4_assemble(
        self, user_goal: str, orchestrator_profile: str
    ) -> str:
        self._check_stop("before Phase 4")
        self._status("FINAL ASSEMBLY")
        self._switch(orchestrator_profile, "Phase 4: Final Assembly")

        approved_tree = self._listing(self.approved_dir)
        self._log(
            f"[pipeline] Phase 4: approved artifact tree:\n{approved_tree}"
        )

        # Deterministic assembly: copy every approved artifact into the
        # workspace root ourselves. The LLM must not be trusted with the copy.
        copied = self._assemble_approved_into_root()
        self._log(
            f"[pipeline] Phase 4: assembled {len(copied)} file(s) into "
            f"{self._rel(self.base_dir)}."
        )

        prompt = (
            "You are the Orchestrator. All pipeline steps have been approved "
            "and their artifacts have ALREADY been copied into the workspace "
            "root by the system.\n\n"
            f'User goal:\n"""\n{user_goal.strip()}\n"""\n\n'
            f"Assembled files (in {self.base_dir}):\n{self._listing(self.base_dir)}\n\n"
            "Tasks:\n"
            "1. Do NOT call any tools and do NOT create or modify files.\n"
            "2. Provide a concise summary IN RUSSIAN of what was delivered.\n"
        )

        self._log(
            "[pipeline] Phase 4: asking Orchestrator to assemble final deliverable..."
        )
        with self._vram_lock:
            summary = self.run_agent_step_fn(prompt, self._rel(self.base_dir))
        self._check_stop("after Phase 4 agent call")

        self._log("[pipeline] Final assembly complete.")
        self._status("FINAL ASSEMBLY DONE")
        return (summary or "").strip() or "Pipeline complete."