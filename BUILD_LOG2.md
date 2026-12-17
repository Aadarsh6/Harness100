# Harness100 — Engineering Build Log

**Author:** Aadarsh Mishra  
**Last updated:** 17 December 2026  
**Status:** Local runtime MVP demonstrated; research-agent reliability and product hardening in progress

This is a living engineering journal, not a release announcement. It records what I built, why I made each decision, what broke, how I investigated it, and what evidence supports the result. Planned features are kept separate from implemented and tested features.

## 1. Project vision

Harness100 is a general-purpose, provider-agnostic, fault-tolerant AI agent runtime. Instead of building another task-specific chatbot or agent, I want to build the infrastructure that controls how agents execute tools, consume model resources, manage state, and recover from failures.

The MVP target is 100 concurrent logical agent sessions on a single host, with bounded workers and isolated Docker tool execution. This does not mean 100 simultaneously running containers or 100 simultaneous model requests. The design must respect available hardware and API quotas.

The planned MVP includes a centralized LLM gateway, asynchronous scheduling, isolated tool execution, persistent checkpoints, worker recovery, a dashboard, and measurable load and failure-recovery tests. Adaptive model routing and evaluation are deferred until the core runtime is reliable.

## 2. Development environment

- Python 3.13.15, Windows, Git Bash, virtual environment (`.venv`).
- Repository: `D:\Harness100`.
- Initial live provider: Groq, `openai/gpt-oss-20b`.
- Dependencies include Groq SDK, python-dotenv, jsonschema, pytest, and pytest-asyncio. The second-provider experiment uses the OpenAI SDK.
- API credentials remain in `.env`, outside version control.
- Examples are run from the repository root with `python -m example.<module>`.

## 3. Phase 1 — Core agent harness

### 3.1 Learning native tool calling

I began with raw SDK calls rather than an agent framework. I learned how to describe Python functions using JSON Schema, inspect model-generated tool requests, deserialize arguments, execute registered functions, and return results using the corresponding `tool_call_id`.

The first demonstration queried a mocked task database. A task with the status `Failed` was initially interpreted by the model as a failure of the tool itself. I replaced ambiguous string results with structured JSON that separates execution success from business-domain status. This made the tool result easier for the model to interpret correctly.

Next, I chained two tools: retrieve a task and then retrieve its worker information. A bounded execution loop allowed the model to make multiple dependent tool calls while the runtime retained control over the maximum number of steps.

### 3.2 Reusable registry and harness

I separated the execution engine from the example application:

- `runtime/tools.py`: registers functions, publishes tool schemas, and dispatches calls by name.
- `runtime/harness.py`: creates per-run message history, requests model responses, executes tools, returns tool results, and terminates on a final response or step limit.

I added structured handling for malformed JSON, non-object arguments, unknown tools, and exceptions raised by tool functions. I used `Draft202012Validator` from jsonschema to reject incorrect argument types, missing required fields, and extra arguments where forbidden by the schema before running a tool.

**Why:** Python type hints do not enforce types at runtime. Model-generated arguments must be treated as untrusted input. Schema validation is useful but does not provide authorization or sandbox isolation.

### 3.3 Completion is not correctness

A live model occasionally generated malformed tool requests (including a tool name containing a channel marker, rejected with HTTP 400 `tool_use_failed`). Another response expressed a tool request as text rather than a native tool call. These cases illustrated that a stopped generation does not prove a successful task.

I introduced an optional developer-supplied deterministic verifier. The harness distinguishes `finished`, `verified`, `verification_failed`, `verification_error`, `incomplete`, and `max_steps_reached`.

The mock order-tracking demo uses two dependent tools:

1. `get_order("501")` returns product `Keyboard` and tracking ID `TR-582`.
2. `track_shipment("TR-582")` returns location `Delhi` and status `In transit`.
3. The model returns a final JSON object; the verifier compares it against the expected mock result.

Observed result: `{'status': 'verified', 'output': '{"product":"Keyboard","location":"Delhi"}', 'steps': 3}`.

This proves correctness against a known fixture, not real shipment data or arbitrary agent tasks.

### 3.4 Offline regression tests

I used pytest, `unittest.mock.Mock`, and `SimpleNamespace` to simulate model responses without spending API tokens. Tests cover registration and execution, schema validation, final response handling, verification, multi-step execution, step limits, and sequential conversation isolation.

Test discovery initially remained at 11 tests because the additional three were not present in the test file. Replacing the complete test file restored discovery of all 14 tests. I also configured `asyncio_default_fixture_loop_scope = function` in `pytest.ini` to resolve the pytest-asyncio warning.

**Evidence:** 14 tests passed in 0.29 seconds. Phase 1 completed. Sequential conversation isolation is not proof of concurrent execution or tool sandbox isolation.

## 4. Phase 2 — LLM Gateway

### 4.1 Provider abstraction

Initially the harness directly depended on Groq's SDK and response format. I introduced `BaseProvider.complete(messages, tools)`, `ToolCall`, `ModelResponse`, and a serializable `to_message()` method in `gateway/base.py`. `GroqProvider` handles API-specific communication and converts results into the common interface.

**Why:** The core harness should not need to know which model vendor is used. A common interface also provides a foundation for checkpoint serialization and provider-independent gateway policies.

**Regression:** Changing the `Harness` constructor from `client` and `model` to `provider` caused the error demo and all eight harness tests to fail with an unexpected `client` keyword. I migrated their initialization to the new interface and kept the mocked Groq client behind the real adapter.

**Evidence:** Independent provider demo returned a standardized `ModelResponse`; live order tracking remained verified; all 14 tests passed again (0.26 seconds).

### 4.2 Failure handling and retries

I introduced `ProviderError` with `code`, `retryable`, and `retry_after`, and `LLMGateway`, which implements the same provider interface and wraps a provider.

The Groq adapter classifies connection errors, HTTP 408, 429, 5xx, and the specific HTTP 400 `tool_use_failed` as retryable. Other HTTP 400 errors and authentication/permission errors are treated as permanent. The gateway owns the retry policy, while the adapter owns error classification.

Default policy: three total attempts, exponential backoff of one and two seconds, respect numeric `Retry-After`, and stop if the required wait exceeds 30 seconds. The live demo disables SDK retries (`max_retries=0`) and uses a 20-second SDK timeout. Exhausted classified provider failures produce a structured `provider_error` result rather than escaping the harness.

**Regression:** Adding provider-error handling caused seven harness tests to fail, while all five new gateway tests and six registry tests passed. Final model messages were appended repeatedly until `max_steps_reached`; the multi-step mock exhausted its responses (`StopIteration`); the context test compared two calls from the same run. The likely cause was incorrect indentation/control flow. I replaced the harness with a version that handles final responses outside the exception block and returns immediately when no tools are requested.

**Evidence:** All 19 tests passed after the fix. The live order demo again verified its result in three steps. Error-handling examples continued to work.

**Lesson:** Regression tests protect existing behavior during architectural changes. A passing new feature test does not guarantee the rest of the system still works.

### 4.3 Observability

I added optional `TokenUsage` to the standardized response, mapped Groq usage into it, and created `GatewayMetrics` for attempts, successful/failed attempts, retries, reported token counts, usage coverage, and latency.

I used `time.perf_counter()` and a `finally` block to measure provider-attempt duration even when a provider raises an exception. Backoff waiting time is excluded. `get_metrics()` exposes a dictionary snapshot for a future dashboard.

Live execution on 9 December 2026:

| Metric | Observed value |
| --- | ---: |
| Provider attempts | 3 |
| Successful attempts | 3 |
| Failed attempts | 0 |
| Retries | 0 |
| Prompt tokens | 743 |
| Completion tokens | 191 |
| Total reported tokens | 934 |
| Responses with usage | 3 |
| Total provider-attempt latency | 22,692.81 ms |
| Average provider-attempt latency | 7,564.27 ms |
| Attempt success rate | 100% |
| Final task status | verified |

**Evidence:** 23 tests passed in 0.63 seconds, including token tracking, retry metrics, latency tracking, and structured provider failure handling.

**Limitations:** These figures come from one live demo, not a benchmark. Failed requests may consume unreported tokens. Metrics are synchronous and in memory; attempt latency is not end-to-end task latency.

### 4.4 Proving provider independence

I added a deterministic `LocalTestProvider` implementing `BaseProvider` without the Groq API. It returns a known answer of `400`, passes through the real gateway and harness, and is independently verified. Gateway metrics are checked as well.

**Evidence:** The new test passed, bringing the expected suite total to 24 passing tests. The exact latest pytest output was not supplied for this run.

This establishes compatibility with an independent implementation of the interface, not yet interoperability with a second real LLM API.

### 4.5 Second real provider — Gemini (initial connection investigation, 9 December)

I began integrating Google's Gemini API through the OpenAI-compatible Chat Completions endpoint. This approach allows the same SDK-based adapter to serve compatible endpoints where their capabilities and message formats permit. The destination is selected by `base_url`; using the OpenAI SDK does not mean the request is sent to OpenAI.

The proposed extension to `ModelResponse` preserves an optional original assistant-message dictionary so provider-specific tool-call metadata (such as Gemini thought signatures) is not unnecessarily discarded. This needs a real multi-step tool-calling test before it can be considered validated. Cross-provider fallback may also require explicit handling of provider-specific message metadata.

**Observed blocker — 9 December 2026:** Running `python -m example.gemini_demo` ended in `KeyboardInterrupt` while Python was attempting `socket.create_connection()` through the HTTP transport. No HTTP response or API error was shown. The exact cause of the connection delay remains unknown. This does not establish that the model name, credentials, or adapter is incorrect.

**Diagnostic plan (not yet executed):**

```bash
curl -I --connect-timeout 10 --max-time 20 https://generativelanguage.googleapis.com
nslookup generativelanguage.googleapis.com
powershell.exe -NoProfile -Command "Test-NetConnection generativelanguage.googleapis.com -Port 443"
```

Temporarily use a 10-second SDK timeout and a single gateway attempt to isolate the failure. Investigate network/proxy/DNS issues based on the actual results. Restore normal retry settings once connectivity is established.

**Status on 9 December:** Gemini support was not yet verified. The next entry records the subsequent resolution.

### 4.6 Gemini connectivity and provider metadata — 10 December 2026

**Problem and investigation:** Initial requests stalled at connection establishment. Forced IPv6 timed out, while forced IPv4 reached the endpoint. DNS resolution was approximately 0.06 seconds, eight IPv6 TCP connection attempts failed, and eight IPv4 attempts succeeded in 7–26 ms. The evidence pointed to a broken IPv6 path, not slow inference; the underlying network cause was not established.

**Fix:** Used an IPv4-bound HTTPX2 transport for the Gemini SDK client, without changing global OS networking. Preserved provider-specific assistant and tool-call metadata in serialized messages, including Gemini thought signatures.

**Evidence:** Groq and Gemini each completed the three-step mock order workflow with verified Keyboard/Delhi output. All 24 tests passed. This was a live integration test, not a controlled latency comparison between models.

### 4.7 Atomic rate limits, reconciliation and session affinity — 10 December 2026

**Decision:** Implemented a sliding-window limiter combining request and estimated-token admission in one reservation. Each retry must acquire its own reservation. Reconcile estimated reservations against provider-reported usage when available; maintain conservative accounting where usage is unavailable.

Added a per-session failover provider that tries configured gateways in order before the first successful response, then pins that provider for the remainder of the session. This avoids blindly sending provider-specific conversation history to another model.

**Evidence:** 60 tests passed after token reconciliation; 70 after failover. A simulated primary returned HTTP 503 three times, exhausted its retries, and switched to real Gemini. The backup completed the verified three-step order task. This did not simulate a real primary-provider outage or prove mid-session migration.

## 5. Phase 3 — Async execution and bounded concurrency (10–11 December)

- Added native asynchronous Gemini and Groq adapters while retaining standardized responses, errors and metadata. Live async text smoke tests passed for both providers.
- Implemented AsyncSlidingWindowRateLimiter with an asyncio.Lock and waits outside the lock; async gateway uses a semaphore, per-attempt admission and backoff outside the semaphore.
- Implemented async session-start failover and an asynchronous tool loop. Per-session message histories stay independent while gateways and resource limits are shared.
- Added a bounded scheduler with queue-inclusive deadlines, running-task cancellation, worker reuse and backpressure.

**Evidence:** Test totals progressed through 90 (adapters), 100 (limiter), 110 (gateway), 120 (failover), 130 (harness) and 145 (scheduler/deadlines). A live async fault-injection demo recovered from a simulated HTTP 503 primary via real Gemini; verified result in three steps, 684 reported tokens, 8.48 s wall time. A controlled five-session simulated-I/O comparison measured 3.17 s sequential versus 1.69 s concurrent, approximately 1.88x speedup with provider concurrency limited to two.

**Tradeoffs:** Async concurrency is not CPU parallelism. Local task cancellation cannot guarantee an upstream API stops work. Process-local semaphores and rate limits are not global distributed quotas.

## 6. Phase 4 — Docker tool sandbox (12 December)

**Goal:** Isolate tool execution and bound its resource consumption separately from the number of logical agent sessions.

**Decision:** Built AsyncSandboxPool with bounded active slots and waiting capacity, fresh containers, cleanup in finally blocks, and execution metrics. Registered a trusted computation tool that creates fixed Python code using a validated bounded integer input. The registry supports awaiting async tool results.

**Evidence:**
- First real Docker pool demo executed five distinct trusted operations successfully; 156 tests passed.
- Full simulated-provider-to-Docker execution and live Gemini-to-Docker execution verified calculate_sum(100) = 5050; 163 regression tests passed.
- Three live concurrent Gemini sessions verified sums 5050, 20100 and 45150 in two steps each, six successful model requests, 1,120 reported tokens, peak provider concurrency two, peak sandbox slot occupancy two, total wall time 10.73 s.
- Isolation demo observed non-root UID/GID 1000, loopback-only networking, read-only filesystem, no effective/bounding capabilities, no-new-privileges, configured 128 MiB memory, 0.5 CPU and 64-process limits.
- Cancellation demo verified a running container was removed and the slot released in 0.49 s; the pool remained usable and final container cleanup passed.

**Limitations:** The tested tools generate trusted fixed code. These experiments do not prove that arbitrary hostile or LLM-generated code is safe. Docker slots are not necessarily independently measured running-container counts.

## 7. Phases 5–6 — Durable state and recoverable workers (12–13 December)

### 7.1 PostgreSQL persistence and transactional checkpoints

Introduced an asyncpg connection pool and PostgreSQL migrations. Repeated migrations safely skip already-applied versions. Sessions persist task, instructions, status, JSONB message history, step counts, provider affinity, result and version.

JSONB accommodates heterogeneous provider/tool message metadata without a separate column for every optional property. State and counters retain relational constraints. Optimistic version checks prevent conflicting updates. Checkpointing commits the complete finished iteration and any terminal result atomically.

**Evidence:** Database pool, transaction commit/rollback, persistent retrieval, concurrency, stale version rejection, metadata preservation and checkpoint demos passed. A real worker process was terminated after its first committed tool iteration; a fresh worker restored provider affinity and completed step two without repeating the committed Docker result. The full suite reached 171 tests, including opt-in database integration tests.

### 7.2 Redis Streams, leases, heartbeats and fencing

Redis Streams deliver job IDs through a consumer group. Delivery and acknowledgment are separate: unacknowledged work stays in the pending entries list (PEL). A replacement worker reclaims idle entries.

Redis execution leases use unique acquisition tokens and TTLs. A periodic heartbeat renews the lease and cancels work on lost ownership. Database fencing tokens increment with new execution claims, so stale workers cannot overwrite state even when they know the latest session version.

**Evidence:** Redis connectivity, stream reclamation, lease expiry, stale renew/release rejection, heartbeat cancellation and database fencing demos passed. The live automatic process-crash experiment recovered from fencing token 1 to 2, preserved the committed history, made one recovery model call, repeated zero committed Docker operations, and ended with zero pending jobs and leases. Recovery worker exit took 8.34 s after the original process was killed with about 7.47 s remaining on its lease.

### 7.3 Reconciliation and service composition

A database commit and Redis publication are not one atomic transaction. The reconciler finds eligible sessions lacking a corresponding job and repairs dispatch. Demonstrations covered missing/deleted stream entries, lost stream recovery, concurrent deduplication, managed running sessions and terminal/legacy exclusions.

HarnessRuntime owns the shared queue, lease manager, database repository, provider gateways, sandbox pool, worker tasks and reconciliation loop. Its lifecycle starts and shuts down services together.

**Evidence:** Runtime service demo automatically processed new submissions and repaired a missing job. 179 tests passed at that stage.

**Important guarantee boundary:** Recovery resumes after a durable checkpoint. If an external effect occurred before the checkpoint committed, a replay can repeat that effect. Exactly-once external writes require explicit idempotency/operation identity or another appropriate transactional mechanism. The current runtime does not promise exactly-once tool execution.

## 8. Phase 7 — API and operator dashboard (13–15 December)

Implemented a FastAPI application with lifespan-managed runtime dependencies, an app factory for tests, and HTTP endpoints for health, metrics, session submission, detail, listing and cancellation. POST /sessions returns 202 Accepted for asynchronous work. Input validation, unknown-session 404s and terminal-session cancellation conflicts are tested.

Cursor pagination orders sessions using a timestamp and UUID tie-breaker. Listing summaries avoid sending full histories on every poll. The React/Vite dashboard uses TanStack Query to manage server state, polling, mutation invalidation, paging and filtering. The operator can submit and inspect runs, review results, see worker/provider/sandbox metrics and request cancellation. Later dashboard refinements added client-sampled activity charts and profile selection.

**Evidence:** Real API requests completed Gemini and Groq-backed calculator sessions. A simulated primary returned three HTTP 503 failures (two retries), then a live Gemini backup completed a two-step sandbox-backed session. Provider affinity and usage metrics were persisted/exposed. Frontend builds and lint checks passed; API regression tests passed.

**Limitations:** Dashboard sample history resets on reload, and runtime counters are process-local. Public deployment security, tenant authorization and durable metric storage are not established.

## 9. Phase 8 — Integrated load and chaos testing (15 December)

**Goal:** Demonstrate 100 outstanding logical sessions without provisioning 100 model calls or Docker containers simultaneously.

**Method:** Used a deterministic benchmark provider and real PostgreSQL, Redis, worker orchestration and Docker computation. Distinct inputs and expected sums allowed every result to be checked. Ten worker tasks, five-model-call concurrency and bounded sandbox slots were used. The provider was simulated deliberately to isolate infrastructure capacity from live API quotas and costs.

| Workload | Verified | Worker count | Peak model concurrency | Peak sandbox slots | Elapsed | Throughput (sessions/s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 10-session integrated | 10/10 | 10 | 5 | 2 | 21.74 s | 0.460 |
| 100-session integrated | 100/100 | 10 | 5 | 2 | 83.91 s | 1.192 |
| 100-session integrated, raised sandbox cap | 100/100 | 10 | 5 | 4 | 74.88 s | 1.335 |

The last run used 200 simulated provider calls, 100 Docker executions, mean session latency 40.71 s, p95 70.25 s, and peak traced Python allocations 21.57 MiB. No pending jobs or remaining execution leases were reported. Tracemalloc measures traced Python allocations, not total RSS or container memory.

**Regression/investigation:** An earlier 100-session run finished but failed the expected fencing-token assertion. Subsequent diagnostic runs reported zero affected sessions and no ownership anomalies; the original anomaly was not independently root-caused. Do not silently dismiss it or assume every extra execution claim indicates a bug.

**Chaos experiment:** The recorded 10-session chaos workload terminated a real worker after a committed first step while other jobs were executing. The victim recovered in 5.156 s, fencing token 1 -> 2 and version 2 -> 4. All ten tasks verified, zero committed tool executions were repeated, and pending jobs and remaining leases were zero. Post-crash workload elapsed time was 8.49 s. Docker cleanup was confirmed, and 192 regression tests passed at that stage.

**Interpretation:** This demonstrates the local 100-logical-session infrastructure target under a controlled workload. It does not establish production capacity, a sustained throughput SLA, or 100 simultaneous live LLM requests.

## 10. Phase 9 — Useful, versioned agent profiles (16–17 December)

### 10.1 Decoupling the runtime from its calculator example

Added versioned AgentProfile and AgentProfileRegistry abstractions. Each profile supplies a name, version, default instructions and tool-registry factory. Sessions persist agent_type and agent_version so newly claimed or recovered work can reconstruct the appropriate tool set. The API exposes GET /profiles and accepts the selected profile at submission; unknown profiles are rejected.

A calculator v1 request initially encountered a NotImplementedError inside a tool, even though the model still produced the correct arithmetic answer itself. After correction, a live calculation of 0..600 produced a real successful Docker output of 180300, demonstrating why model completion should not be confused with tool success. API/default-instruction tests and dashboard profile selection were added. 218 tests passed at one verified checkpoint; 228 were subsequently collected and the suite grew further.

### 10.2 Academic research agent

Added research v1 with an async academic search tool adapting useful concepts from my earlier Research-Agent project. Crossref and arXiv retrieval normalize paper metadata, DOI/URL, abstract and source provenance, deduplicate results, bound abstract sizes and tolerate individual source failures. Per-source request pacing limits bursts.

**Evidence:** The academic search demo returned real metadata. Offline academic-search tests and live source retrieval passed; a full regression run reported 241 passing tests. Five research-profile tests subsequently passed. The profile appeared in the dashboard automatically.

A failed research experiment revealed two different problems:
- A multi-search history exceeded the local estimated-token admission limit; the recorded tool-result lengths totaled 16,630 characters before other messages and schemas.
- A separate session was inadvertently submitted as calculator v1 and could not execute search_papers. Explicitly selecting research v1 fixed the mismatch; a single-search research run completed with three retrieved source links in two steps.

These were not evidence of a model context-window limit. The immediate budget was the runtime's local reservation/admission policy.

### 10.3 Non-destructive research context compaction — 17 December

**Decision:** Keep complete persisted evidence and create a separate, model-facing projection. Compact JSON serialization and progressively truncate abstracts only when needed, preserving paper identities, URLs, tool-call relationships and provider metadata. If the request cannot fit the configured estimate, return a structured budget error rather than silently omit arbitrary history.

**Regression:** Six context-budget unit tests passed, but two persistent-harness provider-failure tests failed because the original try/except ProviderError handler was removed during integration. Restoring error persistence around both context preparation and model completion fixed the failures. The user confirmed the complete regression suite passed again (expected 252 tests).

**Live evidence:**
- Session af244348-aef7-40eb-865d-575158e0e33c, research v1, Gemini.
- Three search calls, three papers per search, nine unique retrieved URLs.
- Step four: estimated request size fell from 7,121 to 5,698 tokens (1,423 saved, approximately 20% reduction), within the configured 6,000-token budget.
- A transient provider HTTP 503 was retried; the session completed in four steps, final version 5 and fencing token 1. Result status was finished, not verified.
- All nine report citation URLs matched retrieved evidence. Two original tool-log payloads available for comparison matched the persisted JSON exactly; raw persisted result sizes were 5,573, 5,928 and 4,641 characters.

**Limits:** The estimate includes an output allowance and is not an exact tokenizer count. Compaction is scoped to research v1 and the current local budget; it has not been tested across every provider/history shape. Matching URLs does not establish that the evidence supports the corresponding claims or that a paper is peer-reviewed. Deterministic citation checking remains the next research feature.

### 10.4 Orphaned Redis job handling — 17 December

**Problem:** During the research run, a different Redis entry (1797505255440-0) was repeatedly reclaimed and failed with RuntimeError. XRANGE identified its session UUID; the session endpoint returned not found. XPENDING showed one stuck job. Adding exception traceback logging located the missing-session exception in runtime/worker.py.

**Fix:** Treat a successful database lookup returning no record as an orphan rather than a retryable execution failure. Independently recheck durable state before acknowledgment, confirm lease ownership on the orphan path, and release the lease safely. A database exception or an existing unfinished session does not authorize acknowledgment. This relies on publication after durable session creation and non-reuse of session UUIDs.

**Evidence:** Five regression cases were added: orphan acknowledgment/no execution, failure on either database lookup, unfinished session preservation and lost lease. The user reported the full suite passed (expected 257 tests; the final exact count was not printed in the supplied output). After restarting the real service, the stuck job was reclaimed, logged as orphaned and acknowledged. Redis XPENDING showed 0. No manual queue clearing was necessary.

**Remaining gap:** This deliberately handles confirmed missing sessions, not every poison-message class. Bounded redelivery/dead-letter handling for other persistent execution failures is still a potential hardening feature.

## 11. Current architecture — 17 December 2026

```mermaid
flowchart TD
    UI[React dashboard] --> API[FastAPI]
    API --> DB[(PostgreSQL: durable sessions)]
    API --> Q[(Redis Streams: jobs)]
    R[Reconciler] --> DB
    R --> Q
    Q --> W[Bounded persistent workers]
    W --> L[Redis leases and heartbeats]
    W --> DB
    W --> H[Persistent async harness and fencing]
    H --> C[Research context projection]
    C --> G[Shared LLM gateway]
    G --> GEM[Gemini]
    G --> GROQ[Groq]
    H --> P[Versioned profile and tool registry]
    P --> D[Bounded Docker sandbox]
    P --> A[Academic search: arXiv / Crossref]
    H --> DB
    UI --> M[Runtime metrics]
    M --> W
    M --> G
    M --> D
```

Workers handle logical sessions; the gateway independently bounds provider admission and the sandbox pool independently bounds Docker execution. A complete iteration is committed before the next model call. Redis is the delivery and coordination layer; PostgreSQL is the durable session authority. Acknowledgment follows confirmed terminal state or the explicitly handled orphan case.

### Evidence at a glance

| Area | Verified result |
| --- | --- |
| Automated tests | All passing reported; 257 expected after latest five additions |
| Provider integration | Live Gemini and Groq; session-start fault-injected fallback |
| Live concurrency | 3 distinct real Gemini/Docker sessions verified |
| Controlled load | 100/100 verified logical sessions, 74.88 s with four sandbox slots |
| Crash recovery | Real worker process killed after checkpoint; no committed tool replay in tested scenario |
| Research agent | 3 searches, 9 papers, 4 steps, all cited URLs found in evidence |
| Context management | 7,121 -> 5,698 estimated tokens |
| Orphan recovery | Actual stuck Redis job acknowledged, PEL reduced from one to zero |

### What this does not yet prove

Arbitrary untrusted code safety; exactly-once external side effects; 100 live model calls in parallel; globally shared quotas across hosts; production security/availability; semantic correctness of generated research reports; recovery from every possible fault. Treat these as engineering boundaries, not as hidden claims.

## 12. Roadmap, next steps and interview revision

### 12.1 Roadmap and scope

| Phase | Current status |
| --- | --- |
| Core agent harness | Complete for local MVP |
| Provider abstraction, retries and quota gateway | Complete for local MVP |
| Bounded async execution | Complete for local MVP |
| Trusted Docker tool sandbox | Demonstrated |
| Durable checkpoints and fencing | Demonstrated |
| Redis delivery, leases and automatic recovery | Demonstrated |
| API and operator dashboard | Working |
| 100-session infrastructure load and crash test | Demonstrated in controlled local workload |
| Versioned agent profiles and academic research | Working |
| Research context-budget management | Live verified |
| Citation validation and research quality evaluation | Next |
| Safe web search/page retrieval; more useful research tools | Planned |
| Job discovery/application-assistance profile | Planned |
| Production deployment/security/operations | Further hardening |

The original local infrastructure MVP objective has been demonstrated. Completing the research profile is a separate application-quality goal, and production readiness is a separate operational goal.

### 12.2 Prioritized next work

1. Implement a deterministic research citation validator using persisted tool evidence; distinguish missing, unknown and supported source identifiers, preserve original output, and explicitly classify verification outcomes. Citation existence is not semantic entailment.
2. Improve research output with source provenance, deduplication, stronger coverage across source types, bounded searches/context, relevant evaluations and (later) controlled page/full-text extraction. Keep retrieved text untrusted.
3. Build a second real-world profile, such as job discovery and resume-to-role matching. Start with read-only search and ranking. Require explicit approval for external applications or other irreversible writes.
4. Harden reliability: investigate the prior ownership anomaly, add bounded handling of other poison jobs, idempotency for externally visible writes, tests for different crash boundaries and quota/limit configuration.
5. Prepare a reproducible release: setup scripts, configuration documentation, architecture and benchmark reports, short demo recording. Public deployment needs auth/access controls, secret management, secure tool permissions and observability; multi-host/global quotas and adaptive routing can be later work.

### 12.3 Interview notes to revise

- A harness is runtime infrastructure, not the model. The model selects actions; the harness controls execution, validates inputs and records state.
- Rate limiting governs admission over time, while a semaphore bounds concurrency. A reservation estimates token use before admission; reconciliation updates accounting afterward.
- Session affinity avoids blindly replaying provider-specific messages against incompatible models.
- Redis Stream acknowledgments and leases answer different questions: job delivery completion versus execution ownership. Heartbeats renew ownership; database fencing rejects stale writes.
- Optimistic versions reject competing updates. Fencing tokens separate ownership generations. Atomic checkpoints preserve coherent completed iterations, not arbitrary external effects.
- Reconciliation repairs a gap between two independent storage systems; orphan detection handles the inverse case when delivery metadata outlives its authoritative record.
- Context projection can preserve durable evidence while bounding model input. Citation identity validation cannot guarantee factual grounding.
- Throughput is completed sessions per wall-clock second; latency is elapsed time per session. Peak traced allocations and peak active slots are scoped measurements, not total memory or proof of stronger isolation.
- A test with a mock provider can verify orchestration and recovery without proving actual model performance. Live tests and deterministic benchmarks establish different properties.

## 13. References

- [Groq tool calling](https://console.groq.com/docs/tool-use)
- [Groq Python SDK](https://github.com/groq/groq-python)
- [JSON Schema validation in Python](https://python-jsonschema.readthedocs.io/)
- [Python unittest.mock](https://docs.python.org/3/library/unittest.mock.html)
- [Python time.perf_counter](https://docs.python.org/3/library/time.html#time.perf_counter)
- [Gemini OpenAI compatibility](https://ai.google.dev/gemini-api/docs/openai)
- [Gemini thought signatures](https://ai.google.dev/gemini-api/docs/thought-signatures)
- [Microsoft Test-NetConnection](https://learn.microsoft.com/powershell/module/nettcpip/test-netconnection)

---

## Journal maintenance convention

For each meaningful milestone, append a dated entry with:

- **Goal:** What problem am I trying to solve?
- **Decision:** What did I implement, and why?
- **Problem / investigation:** What broke, what evidence did I inspect, and what did I learn?
- **Fix:** What changed? Mark hypotheses separately from confirmed causes.
- **Evidence:** Actual commands, test counts, measured results, commit hashes or demo links where available.
- **Limitations and next step:** What remains unverified or unimplemented?

Do not include API keys, private environment values, or invented benchmarks. Update the architecture and roadmap as capabilities are actually verified.
