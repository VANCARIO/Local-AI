# SDD ledger - plan: pipeline speed & verdict fixes (2026-12-03 follow-up task)
Task: fix pipeline Checker thinking-tag / missing VERDICT + Orchestrator over-splitting.

- Checker prompt: "/no_think" prepended; VERDICT required on very first line, no reasoning before it.
- parse_verdict: strips <thinking>...</thinking> and standalone "..." lines before regex search.
- no-verdict path: if draft files exist and compile cleanly, log raw tail warning before treating as REJECTED.
- Orchestrator prompt: planning rules - MAX 1 step for single-file creation (no redundant verification step).
- Verified: py_compile pipeline_orchestrator.py OK; parse_verdict checks OK; check_pipeline_paths.py PASS; lazy llama_cpp False.
