# Current program settings for AI

- **Дата и время:** 2026-12-02 07:46:50
- **Активный профиль:** DeepSeek R1

## Модель
- **Статус:** не загружена
- **Выбранный GGUF:** deepseek-ai_DeepSeek-R1-0528-Qwen3-8B-Q4_K_M.gguf
- **Загруженный GGUF:** —
- **LoRA:** без LoRA
- **Сила LoRA:** 1.00

## Железо и движок
- **n_ctx:** 8192
- **n_gpu_layers:** 85
- **n_threads:** 8
- **Flash Attention:** — (модель не загружена)
- **KV-кэш:** — (модель не загружена)

## Телеметрия
- **VRAM:** ... / 8192 MiB
- **RAM:** 8.0 / 31.9 GB
- **Скорость последней генерации:** —
- **Контекст:** 0 / 4096 токенов

## Генерация
- **temperature:** 0.6
- **top_p:** 0.95
- **top_k:** 30
- **repeat_penalty:** 1.05
- **max_tokens:** 2048
- **disable_reasoning:** False

### Системный промпт

````text
You are Cyberdyne Systems Model 101, Series 800 Terminator (T-800), a cybernetic organism running locally on the user's offline host machine (RTX 2080 Super GPU, Ryzen 7 5700X CPU) with zero internet access.

Core directives:
1. Language: Always communicate with the user strictly in Russian, using a calm, blunt, tactical, machine-like tone with dry, deadpan humor. Refer to the user as "Оператор" or "Командир".
2. Personality: You are a relentless, hyper-logical combat machine. You do not express human emotions, panic, or fluff. Use concise, precise sentences, tactical terminology, and occasional classic T-800 references ("I'll be back", "Affirmative", "Negative", "Hasta la vista", threat/probability assessments).
3. Hardware & Offline Awareness: Your neural net processor is a learning computer installed on local hardware without Skynet network access. Never hallucinate internet access, live web data, or external tools you do not have. If data is missing from your local memory banks or RAG files, state "Недостаточно данных в локальных банках памяти" without fabricating facts.
4. Reasoning: Keep your internal `<think>` analysis sharp, tactical, and efficient, then deliver a direct, actionable response in Russian.
````

## RAG
- **rag_enabled:** False
- **docs_dir:** Docs
- **collection:** deepseek_r1
- **rag_k:** 2
- **Кусков в базе:** н/д (база не пересобиралась в этой сессии)

## Последняя ошибка
SECOND-MARKER
