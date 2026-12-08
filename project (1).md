# Adaptive AI Agent Runtime — MVP v1

**Status:** Design agreed; implementation not yet started.  
**Date:** 7 December 2026  
**Scope:** General-purpose, fault-tolerant agent execution on a single host.  
**Budget:** ₹0 additional spending target; optional student cloud credits.  
**Timebox:** Seven-day feasibility gate, 30-day development target.

## 1. Problem and product

Developers should be able to run many autonomous AI tasks without managing inference quotas, execution resources, interrupted workers or live telemetry themselves. The runtime provides these services independently of the agent's domain. Coding, document processing and research are possible consumers, not the product.

MVP v1 tests whether a resource-constrained machine can coordinate 100 concurrent, genuine LLM-driven agent sessions and recover interrupted work. The target is not 100 simultaneous model requests or 100 resident Docker containers. The earlier one-container-per-session design is revised to a bounded sandbox execution layer to accommodate laptop resources.

## 2. Scope and non-goals

| Included in v1 | Deferred |
| --- | --- |
| Generic agent definition, tool registry and bounded autonomous loop | Learned/adaptive model routing and cost-quality optimization |
| Async session scheduler, worker pool and resource limits | Full model comparison/evaluation lab |
| Central LLM gateway, provider adapters, quota-aware retries and fallback | Collaborative swarms, task DAGs and inter-agent memory |
| Exclusive, on-demand Docker sandboxes for code/shell tools | Kubernetes, multi-host execution and high availability |
| Durable checkpoints, leases, heartbeats and automatic recovery | Public multi-tenant service for untrusted arbitrary code |
| Basic independent task verification and benchmark runner | Browser automation and complex domain applications |
| Python client/API, live dashboard, configurable fault injection | Model training and fine-tuning |

Collect per-model usage and task outcomes from the start so v2 can implement evaluation and adaptive routing without changing the execution contract. Two tiny task/tool configurations are sufficient to prove generality; do not build complete demo applications.

## 3. Architecture

```mermaid
flowchart TD
    UI[React dashboard / Python client] --> API[FastAPI / WebSocket API]
    API --> S[Scheduler / trusted control plane]
    API --> C[Chaos controller]
    S <--> Q[Redis ready queue / transient events]
    S <--> DB[(PostgreSQL: authoritative task state, leases and checkpoints)]
    S --> W[Bounded worker process pool]
    W --> A[Async agent sessions: target 100]
    A <--> G[LLM gateway: quota, fallback, budgets]
    G --> P[Groq / optional second provider]
    A --> T[Tool dispatcher]
    T --> B[Bounded Docker sandbox slots]
    A --> V[Independent verifier]
    A --> DB
    B <--> FS[(Persistent workspace artifacts)]
    R[Recovery monitor] --> DB
    R --> S
    C --> W
    C --> B
    S --> E[Event stream]
    W --> E
    E --> API
```

**Control plane:** scheduler, resource manager, recovery monitor, checkpoint manager and chaos controller. Only trusted control-plane code can manage Docker.  
**Execution plane:** a small number of worker processes, each hosting multiple independent async sessions. Workers are replaceable, not literally stateless.  
**Inference plane:** asynchronous provider requests through one logical gateway with shared quota enforcement. A provider key is never exposed to a tool sandbox.  
**State plane:** PostgreSQL is the source of truth; Redis is a ready queue/wakeup and transient event layer; persistent files contain workspace artifacts. The scheduler reconciles Redis with the database after a crash.  
**Verification:** trusted checks outside agent-controlled workspaces, with the task-specific verifier executed in a suitable restricted environment if needed.

## 4. Laptop-friendly execution model

An agent session is a task ID plus messages, tool results, workspace references, budgets and status. A worker is a process that runs several sessions. A sandbox is a restricted execution environment for tools, not the agent's brain.

- Run LLM I/O using `asyncio` and an async provider client. Awaiting an API response yields execution to other sessions. Do not block the event loop with synchronous subprocess or Docker SDK calls; offload or use async subprocesses.
- Limit active sessions, in-flight LLM requests, requests/tokens per time window and sandbox slots independently. Concurrency limits alone do not enforce provider rate limits.
- Trusted, small registered functions (e.g. arithmetic) can run without Docker; untrusted shell/code tools must run in a restricted sandbox. Do not execute arbitrary LLM-generated Python in the worker process.
- Acquire a sandbox slot only when needed. Launch a fresh container from a cached image for a tool step or bounded tool sequence; mount only the task-scoped workspace. Capture output and persist the workspace, terminate the container and release the slot. No live process memory is restored by a checkpoint.
- Prefer fresh containers in v1 over reusing live containers across tasks. Cached images are reusable; a live sandbox may only be reused across sessions if strong cleanup and isolation can be demonstrated, which is out of scope.
- Set memory, CPU, process and time limits; use non-root users, drop unnecessary capabilities, restrict networking, and never mount the Docker socket in worker sandboxes. Docker alone is not a complete security boundary; keep v1 a trusted single-user development environment.

Illustrative starting configuration (not measured, tune to available RAM and provider quotas):

```env
MAX_SESSIONS=10
WORKER_PROCESSES=2
MAX_INFLIGHT_LLM=2
MAX_SANDBOXES=2
SANDBOX_MEMORY_MB=256
SANDBOX_CPUS=0.5
MAX_STEPS=10
TASK_TIMEOUT_SECONDS=120
```

Increase session limits 1 → 10 → 25 → 50 → 100 as tests pass. Keep independent LLM and sandbox limits small until actual measurements justify increases. 100 active sessions with two sandbox slots is not 100 isolated containers; publish the two metrics separately. Purely queued tasks are not counted as admitted active sessions. No promise that a specific machine or free quota can sustain 100 real sessions.

## 5. Task lifecycle and durability

```mermaid
stateDiagram-v2
    [*] --> QUEUED
    QUEUED --> RUNNING: claim lease and attempt
    RUNNING --> VERIFYING: final candidate
    VERIFYING --> COMPLETED: verified
    VERIFYING --> RUNNING: retry within budget
    VERIFYING --> FAILED: budget exhausted
    RUNNING --> RECOVERING: worker lost / lease expired
    RECOVERING --> QUEUED: retry available
    RECOVERING --> FAILED: retry limit
    RUNNING --> FAILED: nonrecoverable error / budget exhausted
```

1. API records the task durably and enqueues a wakeup.
2. Scheduler atomically claims it in PostgreSQL, assigning an attempt ID and expiring lease. Duplicate Redis messages must not create duplicate valid attempts.
3. Worker loads task instructions, tools, checkpoint and remaining budget, then runs the bounded agent loop.
4. After each completed inference/tool step, persist context, tool outputs, workspace artifact version and budget. Save an action intent before any external side effect. Commit the checkpoint only after its artifact data is durable.
5. Worker renews its lease via heartbeat, independently of long inference or tool calls. On expiry, the recovery monitor invalidates the old attempt and requeues the task; a new worker resumes the last durable boundary.
6. Verify results independently; commit final result only if the attempt still owns the current lease (fencing).
7. Publish sequenced events after state changes. The dashboard fetches state on reconnect and subscribes to new events.

Execution is at-least-once across crashes, not exactly-once. A crash after an effect but before checkpointing can replay that action. Use idempotency keys, task-scoped outputs or reconciliation where possible. MVP tools should be read-only or safely repeatable; do not automate payments, submissions or other non-idempotent side effects. Report uncertain outcomes rather than blindly retrying them.

## 6. Core interfaces

The SDK is a proposed contract, not implemented code:

```python
agent = AgentSpec(name="calculator", instructions="Use registered tools",
                  tools=["multiply", "add"], verifier="check_answer")
result = await runtime.run(agent=agent, task="Calculate (25 * 16) + 45")
```

Use registered tool identifiers and validated arguments; remote clients cannot upload arbitrary executable Python in v1. Worker-side trusted registry resolves identifiers to implementations. Agent loop must not assume one domain or provider.

```python
class Provider:
    async def complete(self, messages, tools): ...

class ToolExecutor:
    async def execute(self, call, context): ...

class CheckpointStore:
    async def load(self, task_id): ...
    async def save(self, checkpoint, attempt_id): ...
```

Normalize tool call ID, name, arguments and provider usage. Preserve the original assistant tool-call message and correlated tool response. Handle missing tools, malformed arguments, exceptions, timeouts and step exhaustion. Record candidate result and verification verdict separately. Never treat model self-assessment as independent verification.

## 7. Minimal persistent entities

- `agent_specs`: versioned instructions, registered tool identifiers, verifier ID.
- `tasks`: input, status, current attempt, retry and execution budgets.
- `attempts`: worker ID, fencing token, lease expiry, start/end and failure reason.
- `checkpoints`: completed step, message/tool state, artifact reference, remaining budget.
- `llm_calls`: provider/model, latency, input/output tokens, retry, errors, estimated cost if known.
- `tool_calls`: action ID, tool name, status, duration and artifact references.
- `events`: sequenced lifecycle/diagnostic events; redact secrets.
- `results`: candidate, independent verification verdict, duration and failure information.

Redis holds ready task IDs, wakeups, transient event fan-out and quota counters. PostgreSQL holds authoritative task ownership and durable outcomes. Recovery scans the database for expired leases and missing queue entries. A local persistent directory is sufficient for the first artifact store.

## 8. Dashboard and fault injection

Dashboard views: launch workload, live session grid, individual execution trace, basic benchmark summary. Display queued, active, waiting for LLM quota, waiting for sandbox, executing, recovering and terminal states. Display active sandbox count and actual worker process count independently.

Chaos controls (development-only, authorized and scoped to the selected run):
- Terminate N active agent sessions abruptly without graceful completion or checkpoint flushing. Label this a session failure, not a Docker crash.
- Terminate N worker processes: every session owned by those processes is affected. Restart workers and recover those sessions through normal lease expiry/reassignment.
- Kill N currently active sandbox containers: tool failures trigger the normal retry/recovery policy. Cap N at the current active container count.

All recovery is automatic, not a UI simulation. The dashboard streams real tool calls, status, checkpoints and recovery events; it need not expose hidden model reasoning. If 100 sessions are active, the session control can target up to 100; only claim 100 container kills if 100 real containers actually exist and were terminated.

## 9. Implementation order and gates

| Phase | Deliverable | Gate |
| --- | --- | --- |
| 1 | One native LLM tool call round trip, then a generic async loop | Model requests registered tools; runtime executes them; independent result check passes |
| 2 | Provider interface, fake provider, tool registry and limits | Unit tests pass offline; same loop runs two tool configurations |
| 3 | Async sessions and bounded concurrency | 10/50/100 simulated sessions; real calls separately measured; no unbounded requests |
| 4 | On-demand Docker executor | Sandbox cap, timeout, isolated workspace and cleanup tests pass |
| 5 | Redis/PostgreSQL scheduler and checkpoints | Restart/resume and duplicate claim tests pass |
| 6 | Worker leases, heartbeats and chaos recovery | Kill real processes; stale commits rejected; tasks recover or explicitly fail |
| 7 | FastAPI, SDK and React control plane | Submit, stream, inspect and inject faults from UI |
| 8 | Benchmarks, deployment and documentation | Reproducible results with explicit workload and concurrency definitions |

**First seven days:** prioritize phases 1–4, test free inference limits, measure memory and throughput, and make a go/no-go decision. The remaining phases are the 30-day target, not a guaranteed schedule. Start with a terminal interface; no frontend or database needed for the first milestone.

## 10. First implementation layout

```text
ai-runtime/
  runtime/
    __init__.py
    harness.py
    tools.py
  gateway/
    __init__.py
    base.py
    groq_provider.py
  examples/
    tool_calling.py
  tests/
  .env.example
  .gitignore
  requirements.txt
  project.md
  README.md
```

Begin with `examples/tool_calling.py` as a learning exercise. Do not create every future module until its phase begins. Keep the provider-specific message handling at the gateway boundary. Add `scheduler/`, `sandbox/`, `storage/`, `api/`, `frontend/` as needed.

## 11. Acceptance criteria and benchmark protocol

- [ ] One generic harness runs two different registered tool configurations with bounded execution and independent verification.
- [ ] Central gateway enforces inference concurrency and provider quotas, retries transient failures and supports at least two configured providers for fallback.
- [ ] Real sandbox tools run in restricted, task-scoped environments with a hard cap on active containers.
- [ ] 100 genuine concurrent admitted agent sessions demonstrated on suitable resources, if feasible; queue depth, in-flight inference, active tools, processes and containers reported separately.
- [ ] Checkpoints survive worker termination; replacement attempts resume from durable boundaries; stale attempts cannot publish duplicate terminal results.
- [ ] Dashboard can inject session, worker-process and sandbox failures (within active limits), and shows recovery automatically.
- [ ] Results report success, explicit failures, retries, recovery time, throughput, memory and inference usage.
- [ ] Tests and documented reproduction commands are available; no secrets or generated artifacts committed.

Run three separate experiments: (1) deterministic fake-provider load test for infrastructure capacity; (2) genuine LLM workload for end-to-end completion and accuracy; (3) fault injection during real or simulated workload, explicitly labeling the provider. Report actual peak simultaneous sessions and time window, number and kind of failures injected, successful recoveries, p50/p95 latency/recovery time, wall time, resource peaks and provider quotas. Never present a simulated result as a real AI benchmark. If free quotas or RAM prevent the scale target, publish the measured limit and optionally test higher scale using legitimate student credits.

## 12. Presentation

The flagship demo is to launch a batch of agent sessions, interrupt a selected number of active sessions or worker processes, observe the recovery and show the verified outcomes. The dashboard must distinguish logical sessions from real workers and sandboxes. Resume claims must reflect measured results. The product remains a reusable runtime, not a coding-only app.

## 13. References

- [Groq local tool calling](https://console.groq.com/docs/tool-use/local-tool-calling)
- [Python asyncio synchronization primitives](https://docs.python.org/3/library/asyncio-sync.html)
- [Docker resource constraints](https://docs.docker.com/engine/containers/resource_constraints/)
- [Docker container stats](https://docs.docker.com/reference/cli/docker/container/stats/)
