"""LLM engine wrapper around llama.cpp.

llama_cpp is imported lazily: a broken DLL, missing AVX or a damaged wheel
must not kill the application during import. The GUI can then show a readable
error instead of a silent console traceback.
"""

import os
import re
import gc
import sys
import json
import threading
from collections import OrderedDict

if getattr(sys, "frozen", False):
    BASE_DIR = os.path.dirname(os.path.abspath(sys.executable))
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))
MODELS_DIR = os.path.join(BASE_DIR, "Models AI")

# Filled by ensure_llama_cpp() on first use.
Llama = None
llama_backend_free = None


def ensure_llama_cpp():
    """Import llama_cpp on first use (raises ImportError/OSError upward)."""
    global Llama, llama_backend_free
    if Llama is not None:
        return
    from llama_cpp import Llama as _Llama

    try:
        from llama_cpp import llama_backend_free as _backend_free
    except ImportError:  # older llama-cpp-python builds
        _backend_free = None

    Llama = _Llama
    llama_backend_free = _backend_free


def _free_backend():
    """Best-effort llama.cpp cleanup. Never raises."""
    gc.collect()
    if llama_backend_free is None:
        return
    try:
        llama_backend_free()
    except Exception:
        pass


class AIEngine:
    def __init__(self, config_path="config.json"):
        path = config_path
        if not os.path.isabs(path):
            path = os.path.join(BASE_DIR, path)
        if not os.path.exists(path):
            # PyInstaller one-dir builds may keep bundled data in _internal.
            meipass = getattr(sys, "_MEIPASS", None)
            if meipass:
                alt = os.path.join(meipass, os.path.basename(config_path))
                if os.path.exists(alt):
                    path = alt
        with open(path, "r", encoding="utf-8") as f:
            self.config = json.load(f)
        self.llm = None
        self.model_filename = None
        self.lora_path = None
        self.lora_scale = 1.0
        self.n_ctx = int(self.config.get("n_ctx", 4096))
        self.n_gpu_layers = int(self.config.get("n_gpu_layers", -1))
        self.n_threads = None
        self.flash_attn_active = False
        self.kv_cache_type = None
        self._token_cache = OrderedDict()
        self._token_cache_limit = 512
        self._token_cache_lock = threading.RLock()

    # -- lifecycle ----------------------------------------------------------
    def _reset_state(self):
        """Forget every trace of a loaded model so telemetry never lies."""
        self.model_filename = None
        self.lora_path = None
        self.lora_scale = 1.0
        self.n_ctx = int(self.config.get("n_ctx", 4096))
        self.n_gpu_layers = int(self.config.get("n_gpu_layers", -1))
        self.n_threads = None
        self.flash_attn_active = False
        self.kv_cache_type = None
        cache = getattr(self, "_token_cache", None)
        if cache is not None:
            cache.clear()

    def load_model(self, model_filename, n_ctx=None, lora_path=None, lora_scale=1.0,
                   n_gpu_layers=None, n_threads=None):
        """Загружает модель, освобождая память от предыдущей.

        n_ctx         — размер контекста (None = значение из config.json)
        lora_path     — путь к LoRA-адаптеру (None = без адаптера)
        lora_scale    — сила адаптера
        n_gpu_layers  — слоёв на GPU (-1 = все, None = из config.json)
        n_threads     — потоков CPU (None = авто)
        """
        ensure_llama_cpp()

        # Never `del` the attribute: other methods must always see self.llm.
        if self.llm is not None:
            self.llm = None
            _free_backend()
        self.llm = None
        self._reset_state()

        model_path = model_filename
        if not os.path.isabs(model_path):
            model_path = os.path.join(MODELS_DIR, model_filename)

        ctx = int(n_ctx) if n_ctx else int(self.config.get("n_ctx", 4096))
        gpu_layers = (
            int(n_gpu_layers)
            if n_gpu_layers is not None
            else int(self.config.get("n_gpu_layers", -1))
        )
        print(f"Загрузка модели: {model_path} (n_ctx={ctx}, gpu_layers={gpu_layers})")

        kwargs = dict(
            model_path=model_path,
            n_ctx=ctx,
            n_gpu_layers=gpu_layers,
            verbose=False,
        )
        if n_threads:
            kwargs["n_threads"] = int(n_threads)
        if lora_path:
            kwargs["lora_path"] = str(lora_path)
            kwargs["lora_scale"] = float(lora_scale)
            print(f"LoRA: {lora_path} (scale={lora_scale})")

        # Flash Attention + 8-bit KV cache (type_k/type_v=8 => GGML_TYPE_Q8_0).
        # Some architectures reject these; fall back to plain defaults then.
        fast_kwargs = dict(kwargs, flash_attn=True, type_k=8, type_v=8)
        try:
            self.llm = Llama(**fast_kwargs)
            self.flash_attn_active = True
            self.kv_cache_type = "Q8_0 (type_k=8, type_v=8)"
        except Exception as exc:
            print(
                "Flash Attention / 8-bit KV cache недоступны "
                f"({exc}); загрузка с параметрами по умолчанию."
            )
            self.llm = None
            _free_backend()
            try:
                self.llm = Llama(**kwargs)
            except Exception:
                # Keep the engine usable for error reporting and retry:
                # no half-loaded model and no stale telemetry values.
                self.llm = None
                self._reset_state()
                _free_backend()
                raise
            self.flash_attn_active = False
            self.kv_cache_type = None

        self.model_filename = model_filename
        self.lora_path = str(lora_path) if lora_path else None
        self.lora_scale = float(lora_scale)
        self.n_ctx = ctx
        self.n_gpu_layers = gpu_layers
        self.n_threads = int(n_threads) if n_threads else None
        return True

    def unload_model(self):
        """Выгружает модель и освобождает VRAM."""
        if self.llm is not None:
            self.llm = None
            _free_backend()
        self.llm = None
        self._reset_state()
        return True

    # -- inference ----------------------------------------------------------
    def count_tokens(self, text):
        """Приблизительное число токенов (точно, если модель загружена).

        Результаты кэшируются (LRU), чтобы повторный подсчёт истории не
        запускал токенизатор llama.cpp заново для каждого сообщения.
        """
        if not text:
            return 0
        cache = self._token_cache
        lock = self._token_cache_lock
        with lock:
            cached = cache.get(text)
            if cached is not None:
                cache.move_to_end(text)
                return cached
        if self.llm is None:
            value = max(1, len(text) // 4)
        else:
            try:
                value = len(self.llm.tokenize(text.encode("utf-8"), add_bos=False))
            except Exception:
                value = max(1, len(text) // 4)
        with lock:
            cache[text] = value
            cache.move_to_end(text)
            while len(cache) > self._token_cache_limit:
                cache.popitem(last=False)
        return value

    def generate_stream_events(self, messages, max_tokens=1024, temperature=0.7,
                               top_p=0.95, top_k=40, repeat_penalty=1.1,
                               stop_event=None, stop=None, tools=None, tool_choice=None):
        """Потоковая генерация с типизированными событиями.

        yield ("content", text)   — обычный текст ответа
        yield ("reasoning", text) — «размышления» моделей вроде DeepSeek R1

        ``stop`` — список стоп-последовательностей (Agent Mode передаёт
        ["</tool>"]), уходит прямо в llama.cpp.
        """
        if self.llm is None:
            yield ("content", "Ошибка: Модель не загружена.")
            return

        # Clamp max_tokens so the request never exceeds the context window.
        n_ctx = int(getattr(self, "n_ctx", 0) or 0)
        if n_ctx <= 0:
            try:
                n_ctx = int(self.llm.n_ctx())
            except Exception:
                n_ctx = 0
        if n_ctx > 0:
            prompt_tokens = 0
            try:
                for _m in messages:
                    _content = _m.get("content") if isinstance(_m, dict) else ""
                    if not isinstance(_content, str):
                        _content = str(_content or "")
                    prompt_tokens += self.count_tokens(_content)
            except Exception:
                prompt_tokens = 0
            budget = n_ctx - prompt_tokens - 64
            if budget < 32:
                yield (
                    "content",
                    "Ошибка: контекст переполнен — промпт занимает всё окно "
                    f"модели ({prompt_tokens} из {n_ctx} токенов). "
                    "Сократи историю кнопкой «Сжать» или убери вложения.",
                )
                return
            max_tokens = max(1, min(int(max_tokens), budget))

        call_kwargs = dict(
            messages=messages,
            stream=True,
            max_tokens=int(max_tokens),
            temperature=float(temperature),
            top_p=float(top_p),
            top_k=int(top_k),
            repeat_penalty=float(repeat_penalty),
        )
        if tools:
            call_kwargs["tools"] = [dict(t) for t in tools]
            call_kwargs["tool_choice"] = tool_choice if tool_choice is not None else "auto"
        if stop:
            call_kwargs["stop"] = list(stop)
        response = self.llm.create_chat_completion(**call_kwargs)

        try:
            for chunk in response:
                if stop_event is not None and stop_event.is_set():
                    break
                # Foreign/unexpected chunks must be skipped, not crash us.
                if not isinstance(chunk, dict):
                    continue
                choices = chunk.get("choices") or []
                if not choices or not isinstance(choices[0], dict):
                    continue
                delta = choices[0].get("delta")
                if not isinstance(delta, dict):
                    continue

                reasoning = delta.get("reasoning_content") or delta.get("reasoning")
                if reasoning:
                    yield ("reasoning", reasoning)

                content = delta.get("content")
                if content:
                    yield ("content", content)
        finally:
            close = getattr(response, "close", None)
            if close:
                try:
                    close()
                except Exception:
                    pass

    def generate_stream(self, messages, max_tokens=1024, temperature=0.7,
                        top_p=0.95, top_k=40, repeat_penalty=1.1,
                        stop_event=None, stop=None):
        """Совместимый поток только с текстом ответа."""
        for kind, text in self.generate_stream_events(
            messages,
            max_tokens=max_tokens,
            temperature=temperature,
            top_p=top_p,
            top_k=top_k,
            repeat_penalty=repeat_penalty,
            stop_event=stop_event,
            stop=stop,
        ):
            if kind == "content":
                yield text

    # -- code blocks --------------------------------------------------------
    CODE_BLOCK_RE = re.compile(
        r"```(?:python|py)[ \t]*\r?\n(.*?)```",
        re.DOTALL | re.IGNORECASE,
    )

    def parse_code_blocks(self, text):
        """Все ```python / ```py блоки, с поддержкой CRLF."""
        if not text:
            return []
        blocks = []
        for block in self.CODE_BLOCK_RE.findall(text):
            code = block.strip("\r\n")
            if code.strip():
                blocks.append(code)
        return blocks

    def parse_and_execute(self, text):
        """Свой Regex-парсер для поиска Python-кода."""
        blocks = self.parse_code_blocks(text)
        if not blocks:
            return None
        # Пока возвращаем первый найденный блок (для безопасности).
        return blocks[0]
