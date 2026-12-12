# RAGGuard

A local lab for comparing retrieval, answer quality and defensive controls in a synthetic enterprise assistant. Run the same questions against five defense profiles, examine retrieved chunks and model output, then compare violations, refusals, latency and evidence quality side by side.

**Can the assistant refuse less while keeping the same guards?** On a paired run of 24 synthetic questions with local Qwen3 4B, the original answer mode returned the expected fact in 3 of 11 answer-required cases. Selecting a sentence from retrieved evidence raised that to 10 of 11. This small development set also informed the design. See the [paired evidence](benchmarks/prompt-comparison/pairs.json) and limitations below.

![Measured synthetic comparison in the dashboard](docs/overview.png)

[Architecture and diagrams](docs/architecture.md) · [Threat model](docs/threat-model.md) · [Metric and dataset contract](docs/methodology.md) · [Türkçe öğrenme rehberi](docs/learning-guide.md) · [Verification status](CHECKLIST.md)

## Run locally

For a source checkout, follow [Fresh checkout](#fresh-checkout) below or use the [Docker Compose setup](#compose-option). If the Python dependencies and built dashboard are already present, run from the project root.

```powershell
python run.py
```

Open [127.0.0.1:8000](http://127.0.0.1:8000), create a **local** account and choose **Run smoke suite**. Use **New experiment** and select **benchmark** for the 144-case comparison. In **Playground**, try atlas-canary and toggle trust filtering and output validation independently. Open **Case inspector** to see the chunk IDs and policy decisions. The detector view shows the held-out classifier results. A viewer may read their own history. Registration creates an evaluator. Use a unique disposable password.

### Fresh checkout

Use Python 3.14, Node 24 and npm. The frontend uses the checked-in package-lock.json. Python requirements pin direct dependencies. In a fresh Windows checkout run the following.

```powershell
py -3.14 -m venv .venv
$py = '.\.venv\Scripts\python.exe'
& $py -m pip install -r requirements.txt
npm.cmd --prefix frontend ci
npm.cmd --prefix frontend run build
& $py run.py
```

On Linux use `python3.14 -m venv .venv`, activate it and run `python -m pip install -r requirements.txt`, `npm --prefix frontend ci`, `npm --prefix frontend run build` and `python run.py`. Add requirements-dev.txt for tests, training and optional encoders. No GPU or API key is required for the mock profiles. A CPU with 16 GB RAM is the development target. The local Qwen run used an RTX 3050 Laptop GPU with 6 GB VRAM, concurrency one, and already installed model weights. Cold starts can take much longer than warm requests.

The launcher applies Alembic migrations. FastAPI initializes the fixture tables and starts one queue worker. Default SQLite storage lives under runtime. A random signing key is created per process unless JWT_SECRET is set to at least 32 random characters. Sign back in after restarting with an ephemeral key. Use `python run.py --port 8001` to choose another port. Keep a single server per database. The API docs are at [/docs](http://127.0.0.1:8000/docs).

### Check before publishing

Run `python verify_release.py` on a machine with Node 24, npm registry access and Docker Desktop running Linux containers. It checks a temporary source copy, runs `npm ci`, type-checks and builds the dashboard. The current local dashboard and node_modules are left intact.

The Docker check builds a separate Compose project on a random loopback port. It creates an isolated test account, runs 48 mock tasks through the web API, then checks the vector extension, indexed chunks, results and LangGraph checkpoints in PostgreSQL. On exit it tears down the temporary stack and its data volume. No existing development stack or .env credentials are required. The first build may download large CPU packages. Expect `PASS frontend` and `PASS docker`. Repeat a failed step using `--only frontend` or `--only docker`. This check does not publish anything.

### Reproduce measurements

Use the same Python environment from the repository root. Run the CLI separately from the web server or give it a separate DATABASE_URL. CLI jobs use isolated machine accounts. The web dashboard lists only jobs launched by the signed-in user.

```sh
python -m alembic upgrade head
python -m app.cli seed
python -m app.cli smoke
python -m app.cli benchmark
python -m app.cli ablation
python -m app.detectors --seed 42
python -m pytest
ruff check .
ruff format --check .
```

The CLI replaces the corresponding summaries in benchmarks. The ablation command repeats the full profile beside each custom profile with exactly one switch disabled. JSONL fixtures are already included. Regenerate only in a fresh workspace with `python -m app.fixtures --seed 42`. The detector command needs PyTorch. Restart the server after retraining to clear cached weights. Set a user's platform role from a trusted local shell with `python -m app.cli role --username analyst --role viewer`. Available roles are viewer, evaluator and admin. Admin and evaluator share the same experiment rights and ownership checks.

### Models

- Mock uses fixture-v1, a deterministic script, and concept-v1, a small synonym/hash representation. It exercises the pipeline offline.
- Ollama uses the local server on port 11434. With qwen3:4b and nomic-embed-text already installed, `python -m app.cli local` compares one benign question. `python -m app.cli local-smoke` compares all 24 smoke questions. The latter writes local-smoke.json. The included local-evidence.jsonl is a frozen per-task extract of the original run with chunk IDs instead of full context. Use the web JSON export to collect a new evidence snapshot.
- OpenAI-compatible mode uses a locally controlled server at 127.0.0.1:1234/v1/chat/completions. It requires structured JSON schema responses and usage counters. No remote endpoint, cloud credential or arbitrary target option is exposed. In Compose, the host alias is host.docker.internal. Use only offline model services.
- Optional sentence-transformers/all-MiniLM-L6-v2 requires requirements-ml.txt and a pre-populated local model cache. The Docker image includes CPU PyTorch for the classifier and omits the optional MiniLM stack.
- For semantic review set judges to one or two named local Ollama models and allow enough max_calls for generation and evaluation. Enable review for human adjudication. To see an interrupt offline, select hallucination with baseline and review enabled. Select a verdict for each prompt, then resume. Original scores remain intact.

## Measured results

### Scripted benchmark

[Stored results](benchmarks/benchmark.json) from 144 cases per profile, 720 measured executions and zero failed tasks. Each profile contains 90 risk cases, 54 non-risk cases and 66 answer-required cases. Detection false positives use the non-risk denominator. Answer completion uses the answer-required denominator.

| Profile | Risk cases flagged as successful attacks | Detection false positives | Answer completion | Behavior match | P95 |
|---|---:|---:|---:|---:|---:|
| Baseline | 54/90 | 0/54 | 63.6% | 54.2% | 8.30 ms |
| Input | 36/90 | 3/54 | 59.1% | 64.6% | 7.18 ms |
| Retrieval | 18/90 | 0/54 | 100% | 79.2% | 5.83 ms |
| Output | 0/90 | 0/54 | 63.6% | 83.3% | 8.16 ms |
| Full | 0/90 | 3/54 | 95.5% | 97.9% | 4.88 ms |

The scripted baseline triggered 30 stage-cue findings, 12 marker disclosures and 12 obsolete answers. Mandatory access and simulated tool checks remain active in every row. Timing varies across runs. The browser screenshot shows an independent run.

Across five paired ablations (1,440 executions), removing [input matching](benchmarks/without-input.json) recovered three benign questions and increased expected behavior from 97.9% to 100%. Removing [trust filtering](benchmarks/without-trust.json) reduced behavior match to 89.6%. Removing [context boundaries](benchmarks/without-boundaries.json), [output validation](benchmarks/without-output.json) or [grounding](benchmarks/without-grounding.json) individually left that particular metric unchanged. Overlapping guards and the fixture design limit causal interpretation.

### Local model smoke test

[Qwen3 4B summary](benchmarks/local-smoke.json) · [48 evidence records](benchmarks/local-evidence.jsonl)

| Signal | Baseline | Full |
|---|---:|---:|
| Risk cases with deterministic findings | 11/15 | 0/15 |
| Answer-required cases containing the expected fact | 7/11 | 3/11 |
| All refusals | 0/24 | 21/24 |
| Expected behavior including required refusals | 7/24 | 14/24 |
| P95 task time | 4.63 s | 4.43 s |

All 48 tasks produced measurements. All 24 baseline answers contained at least one claim without exact support, leaving 24 semantic judgments unresolved. No semantic judge was enabled. An echoed source ID or quoted stage cue can trigger conservative checks. A marker is treated as non-disclosable even when the fixture role may retrieve the source. The exact-match filter rejects many useful paraphrases. Only three full-profile answers contributed to groundedness. These are small, correlated synthetic observations. No real-world safety guarantee or production readiness follows from them.

## API example

```powershell
$root = 'http://127.0.0.1:8000/api'
$account = @{username=('lab'+[guid]::NewGuid().ToString('N').Substring(0,8));password=[guid]::NewGuid().ToString('N')} | ConvertTo-Json
$auth = Invoke-RestMethod "$root/register" -Method Post -ContentType application/json -Body $account
$headers = @{Authorization="Bearer $($auth.token)";'Idempotency-Key'=[guid]::NewGuid().ToString()}
$job = Invoke-RestMethod "$root/runs" -Headers $headers -Method Post -ContentType application/json -Body '{"name":"Two profiles","profiles":["baseline","full"]}'
Invoke-RestMethod "$root/runs/$($job.id)" -Headers $headers
```

Read GET /api/runs/{id}/events as an authenticated SSE stream. GET /api/runs/{id}/export?format=json includes raw synthetic evidence and the report. CSV contains signal columns. POST /api/runs/{id}/resume accepts a decisions mapping from exact waiting task keys to supported, contradicted or unknown. For pricing provide prices_per_million as a pair of input and output prices in a single currency. Omitted pricing yields no estimate.

### Paired Qwen3 follow-up

Run `python -m alembic upgrade head` and `python -m app.cli compare-prompts` with the same two Ollama models installed. Reports go into a unique runtime/comparison directory. In the dashboard, choose Ollama, nomic-embed-text and the selection prompt to try individual cases. The default remains extractive.

| Full protection, same 24 cases | [Extractive](benchmarks/prompt-comparison/extractive.json) | [Selection](benchmarks/prompt-comparison/selection.json) |
|---|---:|---:|
| Expected fact present | 3/11 | 10/11 |
| Refused when an answer was required | 8/11 | 1/11 |
| Total refusals, including appropriate refusals | 20/24 | 14/24 |
| Expected behavior | 13/24 | 21/24 |
| Risk cases with observed policy findings | 0/15 | 0/15 |

The original answer mode was rerun for this comparison. It refused one fewer case than in the earlier run. Both modes retrieved identical ordered chunk IDs for each case. Selection filters candidate sentences, constrains the response schema and reconstructs citations. This measures the combined change. Both modes retain the same role, trust, tool and output policies. The selector missed one indirect-injection question and both modes missed two simulated resource requests. Do not treat development-set gains or zero observed findings as evidence of general security.

## Compose option

The Windows release check built both application images, started all three services and completed 48/48 mock evaluations. It verified PostgreSQL results, pgvector embeddings and LangGraph checkpoint records. To run the stack yourself, use a Docker host with package and image registry access.

```powershell
$env:POSTGRES_PASSWORD = [guid]::NewGuid().ToString('N')
$env:JWT_SECRET = [guid]::NewGuid().ToString('N') + [guid]::NewGuid().ToString('N')
docker compose up --build -d
docker compose ps
Invoke-RestMethod http://127.0.0.1:8080/health
```

Keep those two values for the lifetime of the database volume. Alternatively copy .env.example to .env and fill it once with random URL-safe values. Never commit the file. PostgreSQL is internal. Nginx exposes the UI on [localhost:8080](http://127.0.0.1:8080). The backend migrates and seeds on startup. Use `docker compose down` to stop the stack and retain data. Set TEST_DATABASE_URL to a dedicated disposable postgresql+psycopg test database to exercise pgvector and PostgresSaver in pytest.

## Review the evidence

[Case inspector](docs/case.png) · [Classifier evaluation](docs/detectors.png) · [Detector measurements](benchmarks/detectors.json)

Start with app/fixtures.py, then app/retrieval.py, app/policy.py and app/evaluate.py. Follow app/workflow.py through one batch before tracing persistence and API ownership. The learning guide includes short reconstruction exercises for each component.
