# Harness100

**A provider-agnostic, fault-tolerant AI agent runtime for bounded, persistent tool execution.**

Harness100 runs independent agent sessions through a shared LLM gateway, schedules work using Redis Streams, persists execution checkpoints in PostgreSQL, and executes trusted computation tools in resource-restricted Docker containers. It can recover interrupted sessions from their last committed checkpoint and exposes runtime state through a FastAPI API and a React operator dashboard.

The goal is to support **100 outstanding logical agent sessions on a single host without requiring 100 concurrent model requests or 100 Docker containers**.

**Status:** v0.1.0 release candidate · local, trusted-user MVP · built by Aadarsh Mishra

[Engineering build log](BUILD_LOG.md) | [Architecture](#architecture) | [Quickstart](#quickstart) | [Benchmarks](#benchmarks) | [Limitations](#limitations)

## Why Harness100?

An LLM can propose an action, but it does not manage the execution guarantees around that action. Harness100 separates the model from the infrastructure that validates tool inputs, admits requests, schedules work, controls resources, records state and recovers from worker failures.

Rather than relying on a prebuilt agent orchestration framework, this project implements these runtime mechanisms directly.

## What it does

- **Provider-independent gateway:** Gemini through an OpenAI-compatible adapter and Groq, with consistent error classification, bounded retries, per-provider request and estimated-token limits, usage reconciliation and concurrency limits. Failover occurs at session start; subsequent responses remain pinned to the selected provider.
- **Persistent execution:** PostgreSQL stores versioned session state, complete message history, committed tool results, provider affinity and terminal outcomes.
- **Recoverable workers:** Redis Streams deliver work. Ownership leases, heartbeats, fencing tokens and transactional checkpoints protect against stale worker writes. A reconciler repairs missing dispatches.
- **Bounded tool execution:** Validated tool schemas, async tool dispatch, separate Docker execution capacity, output limits and cleanup. Calculator tools generate trusted fixed Python code rather than arbitrary model-generated code.
- **Versioned agent profiles:** Durable profile identity determines the available tools and default instructions, including on recovery.
- **Research agent:** Scholarly search, web search, controlled source extraction, evidence-aware context compaction, citation provenance validation, and Markdown reports.
- **Operator dashboard:** Submit sessions, inspect histories and results, request cancellation, see provider and infrastructure metrics, and export research reports.
- **Execution safeguards:** Step limits, tool-call budgets, context budgets and bounded execution ownership claims.

![Harness100 runtime dashboard](docs/screenshots/overview.webp.png)

## Dashboard

### Session management

![Agent session execution](docs/screenshots/sessions.webp.png)

### Research and citation validation

![Research report with citation provenance](docs/screenshots/research-report.webp.png)

### Runtime observability

![Live provider and infrastructure metrics](docs/screenshots/activity.webp.png)


## Architecture

```mermaid
flowchart TD
    UI["React dashboard"] --> API["FastAPI"]
    API --> DB[("PostgreSQL: session state and checkpoints")]
    API --> Q[("Redis Streams: job delivery")]
    REC["Queue reconciler"] --> DB
    REC --> Q
    Q --> W["Bounded persistent workers"]
    W --> LEASE["Redis leases and heartbeats"]
    W --> H["Persistent async harness"]
    H --> DB
    H --> G["Shared LLM gateway"]
    G --> GEM["Gemini"]
    G --> GROQ["Groq"]
    H --> P["Versioned profiles and tool registry"]
    P --> D["Bounded Docker sandbox"]
    P --> A["Crossref and arXiv"]
    P --> T["Tavily search and extraction"]
```

### Execution lifecycle

1. The API validates the requested profile and persists a queued session, then publishes its job ID.
2. A worker obtains a Redis lease, claims database execution ownership and starts heartbeats. A new ownership generation increments the fencing token.
3. The persistent harness loads the session history and profile, projects a budgeted model context and requests a model response through the shared gateway.
4. Requested tools are validated and executed within resource budgets. Tool results and the complete finished iteration are committed atomically.
5. The worker repeats the loop until a terminal result, cancellation or a configured limit is reached. It acknowledges the job only after confirming its durable terminal state (or a confirmed orphan).
6. If a worker dies, its lease eventually expires. Another worker can reclaim the job, advance the fencing token and resume from the last committed checkpoint. Stale ownership cannot overwrite newer state.

The reconciler scans recoverable sessions to repair missing Redis jobs. A deployment must use a consistent database and coordination namespace; benchmarks use separate databases to prevent accidental cross-workload recovery.

## Agent profiles

| Profile | Version | Tools / purpose |
| --- | ---: | --- |
| Calculator | 1 | Validated integer computation through Docker |
| Research | 1 | Academic literature search using arXiv and Crossref |
| Research | 2 | Academic and general web search |
| Research | 3 | Search plus query-focused source extraction and evidence-based Markdown reports |

Research v3 authorizes extraction only for exact URLs retrieved by earlier searches in that session. It distinguishes retrieved abstracts/snippets and extracted passages from full papers. Its citation validator verifies URL provenance, not the factual accuracy or entailment of individual claims.

Profile availability depends on configured dependencies; inspect `GET /profiles` to see what the runtime exposes.

## Tech stack

| Layer | Technology |
| --- | --- |
| Runtime | Python, asyncio, JSON Schema |
| Model APIs | Gemini and Groq, SDK adapters |
| API | FastAPI, Pydantic, Uvicorn |
| Persistence | PostgreSQL, asyncpg, versioned SQL migrations |
| Coordination | Redis Streams, leases, heartbeats |
| Tool execution | Docker |
| Research | Crossref, arXiv, Tavily |
| Dashboard | React, Vite, Tailwind CSS, TanStack Query, Recharts |
| Validation | pytest, pytest-asyncio, deterministic benchmarks, process-crash testing |

## Quickstart

### Prerequisites

- Python 3.13 (development used Python 3.13.15).
- Docker with a running Linux container engine and Docker Compose.
- Node.js and npm for the dashboard.
- Gemini and Groq API credentials and model IDs enabled for your accounts. Tavily credentials enable the web research capabilities.

Run these commands from the cloned repository root using Git Bash or a compatible shell.

### 1. Python environment

```bash
python -m venv .venv

# Windows (Git Bash)
source .venv/Scripts/activate

# Linux/macOS alternative:
# source .venv/bin/activate

python -m pip install -r requirements.txt
[ -f .env ] || cp .env.example .env
```

Edit `.env` with your own configuration. Do not commit real credentials.

```dotenv
GEMINI_API_KEY=
GEMINI_MODEL=
GROQ_API_KEY=
GROQ_MODEL=

HARNESS_DB_HOST=127.0.0.1
HARNESS_DB_PORT=5433
HARNESS_DB_NAME=harness100
HARNESS_DB_USER=harness100
HARNESS_DB_PASSWORD=

HARNESS_REDIS_HOST=127.0.0.1
HARNESS_REDIS_PORT=6380

TAVILY_API_KEY=
CROSSREF_EMAIL=
```

Fill in model IDs supported by your accounts (do not leave the model fields empty). Match the database name, user and password to `compose.yaml`; the host/port values above are the local runtime defaults. `CROSSREF_EMAIL` is optional. The API startup expects the configured LLM credentials. Never share the actual `.env`.

### 2. Infrastructure and database

```bash
docker compose up -d postgres redis
docker compose ps
docker pull python:3.13-slim

python -m persistence.migrate
```

The migration runner applies the SQL files in `persistence/migrations/`. This establishes the session schema, fencing tokens and agent profile columns.

### 3. Start the API

```bash
python -m uvicorn api.main:app --host 127.0.0.1 --port 8000
```

The API lifespan starts the runtime workers and reconciler. Open [Swagger UI](http://127.0.0.1:8000/docs) or check:

```bash
curl -fsS http://127.0.0.1:8000/health
curl -fsS http://127.0.0.1:8000/profiles
```

On Windows, use the command above without `--reload`; reload mode previously caused a subprocess compatibility error during Docker tool execution.

### 4. Start the dashboard

Open another terminal:

```bash
cd frontend
npm install
npm run dev
```

Open the local URL displayed by Vite. The frontend uses its configured development proxy for API requests.

## API examples

Create a calculator session:

```bash
curl -X POST http://127.0.0.1:8000/sessions \
  -H "Content-Type: application/json" \
  -d '{
    "task": "Calculate the sum of integers from 0 to 500",
    "agent_type": "calculator",
    "agent_version": 1,
    "max_steps": 5
  }'
```

Create a research session (requires the research v3 profile to be available):

```bash
curl -X POST http://127.0.0.1:8000/sessions \
  -H "Content-Type: application/json" \
  -d '{
    "task": "Compare approaches to failure recovery in LLM agents using scholarly studies and authoritative technical documentation. Cite the sources and explain limitations.",
    "agent_type": "research",
    "agent_version": 3,
    "max_steps": 8
  }'
```

The submission returns HTTP 202 and a session ID; execution happens asynchronously.

```bash
curl -s http://127.0.0.1:8000/sessions/SESSION_ID | python -m json.tool
```

Replace `SESSION_ID` with the ID returned by your submission.

| Method | Endpoint | Purpose |
| --- | --- | --- |
| GET | `/health` | API liveness |
| GET | `/metrics` | Runtime, queue, provider and sandbox metrics |
| GET | `/profiles` | Discover available versioned profiles |
| POST | `/sessions` | Submit a session |
| GET | `/sessions` | List sessions, with status filtering and cursor pagination |
| GET | `/sessions/{session_id}` | Inspect a session and its execution history |
| POST | `/sessions/{session_id}/cancel` | Request cancellation |

## Repository layout

```text
Harness100/
|-- agents/          # Versioned agent profiles and registry factories
|-- api/             # FastAPI, schemas and runtime lifecycle
|-- benchmarks/      # Integrated load, chaos and research evaluation
|-- coordination/    # Redis queue, leases, heartbeat and reconciliation
|-- example/         # Development demonstrations and live smoke tests
|-- frontend/        # React operator dashboard
|-- gateway/         # Providers, rate limits, retry and failover
|-- persistence/     # PostgreSQL repository and migrations
|-- research/        # Citation provenance and source policy
|-- runtime/         # Harness, worker, tool registry and context budget
|-- sandbox/         # Docker executor and bounded execution pool
|-- tests/           # Unit and integration tests
|-- tools/           # Computation and research tools
|-- compose.yaml
|-- requirements.txt
|-- .env.example
|-- BUILD_LOG.md
`-- README.md
```

## Tests

The release-candidate regression run reported **339 passing tests**, including opt-in database and coordination cases.

```bash
# Unit / offline tests
python -m pytest -q

# Include real PostgreSQL and Redis integration tests
RUN_DB_TESTS=1 RUN_COORD_TESTS=1 python -m pytest -q

# Dashboard checks
(cd frontend && npm run lint && npm run build)
```

Start PostgreSQL and Redis and apply the migrations before running integration tests. Use a development/test database, not valuable production data.

## Benchmarks

Results below come from the local release-candidate runs on 20 December 2026. These tests use a deterministic simulated LLM and **real PostgreSQL, Redis, persistent workers and Docker tool execution**. They measure runtime infrastructure, not live-model performance.

### Integrated load — 100 logical sessions

| Metric | Result |
| --- | ---: |
| Submitted / verified | 100 / 100 |
| Worker tasks / peak observed running sessions | 10 / 10 |
| Peak concurrent provider calls | 5 |
| Peak occupied sandbox slots | 4 |
| Successful simulated provider attempts | 200 / 200 |
| Successful Docker executions | 100 |
| Wall time | 65.53 s |
| Throughput | 1.526 sessions/s |
| Mean session latency | 35.51 s |
| P50 / P95 / P99 session latency | 35.12 / 62.26 / 65.11 s |
| Peak traced Python allocations | 21.20 MiB |
| Unexpected ownership transfers / cancelled executions | 0 / 0 |
| Remaining pending jobs / execution leases | 0 / 0 |

### Chaos — 100 sessions with a terminated worker process

| Metric | Result |
| --- | ---: |
| Submitted / verified | 100 / 100 |
| Deliberately terminated worker processes | 1 |
| Victim recovery time | 6.557 s |
| Victim fencing token | 1 -> 2 |
| Victim checkpoint version | 2 -> 4 |
| Original victim / surviving runtime Docker executions | 1 / 99 |
| Surviving runtime simulated provider calls | 199 |
| Repeated committed tool executions | 0 |
| Post-crash workload duration | 54.280 s |
| Remaining pending jobs / execution leases | 0 / 0 |

The worker was killed after its first durable tool-result checkpoint. Recovery preserved that committed history and finished the session without repeating the committed tool in this scenario. Both final runs passed resource-cleanup assertions.

Earlier runs also exposed cross-workload database/Redis namespace contamination and intermittent lease loss. Isolated benchmark databases removed the observed cross-provider contamination; an isolated run still experienced seven unexpected ownership transfers before a subsequent clean pass. The precise trigger of that transient lease-loss event remains unresolved. See the [build log](BUILD_LOG.md) for the investigation.

### Reproduce safely

Stop the application API while benchmarking. Keep Docker, PostgreSQL and Redis running. The reconciler scans recoverable sessions in its connected database, so use a fresh database exclusively for each benchmark. Do not use the application's database or flush the application's Redis state.

In Git Bash, define the helper below. It assumes the PostgreSQL Compose user owns the local schema. If creation or migration fails, stop and inspect the error.

```bash
prepare_benchmark_db() {
  local db="$1"

  docker compose exec -T postgres sh -c \
    'createdb -U "$POSTGRES_USER" "$1"' sh "$db" || return 1

  for migration in persistence/migrations/*.sql; do
    docker compose exec -T postgres sh -c \
      'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$1"' \
      sh "$db" < "$migration" || return 1
  done
}

mkdir -p benchmarks/results
set -o pipefail

LOAD_DB="harness100_bench_load_$(date +%s)"
prepare_benchmark_db "$LOAD_DB" &&
HARNESS_DB_NAME="$LOAD_DB" python -u -m benchmarks.integrated_load \
  --sessions 100 --sandbox-concurrency 4 \
  2>&1 | tee benchmarks/results/release_load_100.log
```

After the load run succeeds, use a different fresh database for the chaos run:

```bash
CHAOS_DB="harness100_bench_chaos_$(date +%s)"
prepare_benchmark_db "$CHAOS_DB" &&
HARNESS_DB_NAME="$CHAOS_DB" python -u -m benchmarks.chaos_load \
  --sessions 100 \
  2>&1 | tee benchmarks/results/release_chaos_100.log

docker ps -a --filter "label=managed-by=harness100"
```

The scripts create unique Redis namespaces and clean their own workload resources. The database creation helper intentionally leaves the dedicated databases in place; remove them manually only after confirming their names and that they contain no data you need. The `--sessions 10` option is useful for a quicker smoke run.

## Limitations

- This release targets a local trusted-user environment. Authentication, tenant authorization, network exposure and operational high availability require additional work before public deployment.
- The 100-session benchmarks demonstrate outstanding logical sessions, not 100 simultaneous live LLM requests. Quotas and provider availability determine live performance. Traced Python allocation figures exclude total process RSS, database memory, Redis and container memory.
- Mid-session cross-provider migration is not supported; provider-specific history may not be compatible with another model.
- Docker restrictions are defense in depth for trusted, allowlisted tool code. They are not proof of safe execution of arbitrary hostile code.
- Checkpoint recovery does not guarantee exactly-once external side effects. A tool effect that occurs before its checkpoint commits may be repeated.
- Resource limits are process-local; this is not a globally coordinated multi-host quota system. Separate coordination namespaces must not share a database of recoverable sessions.
- The execution claim cap limits ownership generations; it is not a general session deadline or dead-letter system.
- Citation validation checks URLs against retrieved evidence; it does not independently validate every claim, source quality, peer-review status or full-text access.
- Repeated healthy operation under all failure modes has not been established. The earlier intermittent lease-loss event remains a known limitation.
- The dashboard's sampled activity history resets on reload.

## Roadmap

The v0.1.0 scope is deliberately frozen around the local runtime and research agent. Future improvements may include stronger evidence-to-claim evaluation, idempotent external tools, distributed quota coordination, operational security and richer failure-injection coverage.

For the chronological development journey, design decisions, debugging investigations and measured evidence, see [BUILD_LOG.md](BUILD_LOG.md).

---

Built by **Aadarsh Mishra**.
