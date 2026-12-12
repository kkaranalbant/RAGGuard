# Implementation checks

- [x] Reference retrieval, generation, comparison
- [x] Synthetic policies, guards and regression fixtures
- [x] Train and measure detectors
- [x] Graph, persistence and review
- [x] Authenticated API, worker and dashboard
- [x] Benchmarks, tests, screenshots, CI and documentation
- [x] Fresh npm install from the lockfile, TypeScript check, esbuild bundle and Tailwind build
- [x] Backend and frontend Docker images, container health checks and PostgreSQL integration
- [ ] Live OpenAI-compatible server, optional cached MiniLM, real multi-judge validation and remote CI

## Local evidence

- Python 3.14.2, SQLite Alembic upgrade, schema check, downgrade and upgrade.
- 18 pytest cases passed. The installed LangSmith package emits 13 Python deprecation warnings. Project pytest settings exclude unrelated Phoenix and LangSmith plugins.
- The paired Qwen smoke run measured both answer modes with full protection. The Playground selection control was exercised in Chrome. See benchmarks/prompt-comparison.
- The release check passed on Windows with Docker Desktop. All three services became healthy. The HTTP test completed 48 of 48 mock executions through the dashboard proxy and confirmed the pgvector extension, stored embeddings, result rows and LangGraph checkpoint records in PostgreSQL.
- Ruff check and formatting verified. Smoke, full, paired ablations and two-profile Qwen3 smoke summaries are in benchmarks.
- Chrome tested registration, live benchmark, overview, case selection, detectors, custom playground and 390 px layout against the local API. Screenshots were captured from the running UI.
- The initial browser screenshots used the offline dashboard bundle. The standard frontend pipeline passed independently in a clean directory and in Docker.
- The PostgreSQL smoke test verifies checkpoint writes. The automated interrupt and resume test was run locally with SQLite. The PostgreSQL version of that test is configured in CI.
