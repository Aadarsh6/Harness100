# Harness100 — Engineering Build Log

**Author:** Aadarsh Mishra  
**Period:** 9–20 December 2026  
**Last updated:** 20 December 2026  
**Status:** v0.1.0 release candidate — local MVP demonstrated; publication pending

This journal records how I built Harness100, the reasoning behind each design, the bugs and investigations, and the evidence from actual tests. It consolidates the detailed original build log and the shorter December 17 revision. Historical "next step", status, and limitation entries describe the point in time at which they were written, not the present release state. Test counts are the recorded checkpoints, not additive, and different runs may enable different integration cases.

For setup, API usage and the current architecture, see [README.md](README.md).

## Release-candidate evidence at a glance

| Area | Verified result by 20 December |
| --- | --- |
| Regression | 339 passing tests, including opt-in integration tests |
| Live providers | Gemini and Groq; simulated primary -> live backup failover |
| Control workload | 100/100 verified; 65.53 s; 1.526 sessions/s; 10 worker tasks, 5 provider calls and 4 sandbox slots at peak |
| Crash workload | 100/100 verified; one terminated worker; 6.557 s recovery |
| Checkpoint recovery | No repeated committed tool execution in the final chaos scenario |
| Cleanup | No pending jobs or execution leases in either final benchmark; resource checks passed |
| Research | Three versioned research profiles; live searches and extraction; citation provenance checks, Markdown display and report export |
| Known unresolved issue | Intermittent lease loss during an earlier isolated load run; final run clean |

The load and chaos benchmarks deliberately simulate LLM responses while using real PostgreSQL, Redis, Docker and worker orchestration. The memory figures are peak traced Python allocations, not RSS or total infrastructure memory. This is not a claim of production-grade isolation, availability or 100 live API calls in parallel.

## Development journal

## Project vision

Harness100 is a general-purpose, provider-agnostic, fault-tolerant AI agent runtime. Instead of building another task-specific chatbot or agent, I want to build the infrastructure that controls how agents execute tools, consume model resources, manage state, and recover from failures.

The MVP target is 100 concurrent logical agent sessions on a single host, with bounded workers and isolated Docker tool execution. This does not mean 100 simultaneously running containers or 100 simultaneous model requests. The design must respect available hardware and API quotas.

The planned MVP includes a centralized LLM gateway, asynchronous scheduling, isolated tool execution, persistent checkpoints, worker recovery, a dashboard, and measurable load and failure-recovery tests. Adaptive model routing and evaluation are deferred until the core runtime is reliable.

## Development environment

- Python 3.13.15, Windows, Git Bash, virtual environment (`.venv`).
- Repository: `D:\Harness100`.
- Initial live provider: Groq, `openai/gpt-oss-20b`.
- Dependencies include Groq SDK, python-dotenv, jsonschema, pytest, and pytest-asyncio. The second-provider experiment uses the OpenAI SDK.
- API credentials remain in `.env`, outside version control.
- Examples are run from the repository root with `python -m example.<module>`.

## Phase 1 — Core agent harness

### Learning native tool calling

I began with raw SDK calls rather than an agent framework. I learned how to describe Python functions using JSON Schema, inspect model-generated tool requests, deserialize arguments, execute registered functions, and return results using the corresponding `tool_call_id`.

The first demonstration queried a mocked task database. A task with the status `Failed` was initially interpreted by the model as a failure of the tool itself. I replaced ambiguous string results with structured JSON that separates execution success from business-domain status. This made the tool result easier for the model to interpret correctly.

Next, I chained two tools: retrieve a task and then retrieve its worker information. A bounded execution loop allowed the model to make multiple dependent tool calls while the runtime retained control over the maximum number of steps.

### Reusable registry and harness

I separated the execution engine from the example application:

- `runtime/tools.py`: registers functions, publishes tool schemas, and dispatches calls by name.
- `runtime/harness.py`: creates per-run message history, requests model responses, executes tools, returns tool results, and terminates on a final response or step limit.

I added structured handling for malformed JSON, non-object arguments, unknown tools, and exceptions raised by tool functions. I used `Draft202012Validator` from jsonschema to reject incorrect argument types, missing required fields, and extra arguments where forbidden by the schema before running a tool.

**Why:** Python type hints do not enforce types at runtime. Model-generated arguments must be treated as untrusted input. Schema validation is useful but does not provide authorization or sandbox isolation.

### Completion is not correctness

A live model occasionally generated malformed tool requests (including a tool name containing a channel marker, rejected with HTTP 400 `tool_use_failed`). Another response expressed a tool request as text rather than a native tool call. These cases illustrated that a stopped generation does not prove a successful task.

I introduced an optional developer-supplied deterministic verifier. The harness distinguishes `finished`, `verified`, `verification_failed`, `verification_error`, `incomplete`, and `max_steps_reached`.

The mock order-tracking demo uses two dependent tools:

1. `get_order("501")` returns product `Keyboard` and tracking ID `TR-582`.
2. `track_shipment("TR-582")` returns location `Delhi` and status `In transit`.
3. The model returns a final JSON object; the verifier compares it against the expected mock result.

Observed result: `{'status': 'verified', 'output': '{"product":"Keyboard","location":"Delhi"}', 'steps': 3}`.

This proves correctness against a known fixture, not real shipment data or arbitrary agent tasks.

### Offline regression tests

I used pytest, `unittest.mock.Mock`, and `SimpleNamespace` to simulate model responses without spending API tokens. Tests cover registration and execution, schema validation, final response handling, verification, multi-step execution, step limits, and sequential conversation isolation.

Test discovery initially remained at 11 tests because the additional three were not present in the test file. Replacing the complete test file restored discovery of all 14 tests. I also configured `asyncio_default_fixture_loop_scope = function` in `pytest.ini` to resolve the pytest-asyncio warning.

**Evidence:** 14 tests passed in 0.29 seconds. Phase 1 completed. Sequential conversation isolation is not proof of concurrent execution or tool sandbox isolation.

## Phase 2 — LLM Gateway

### Provider abstraction

Initially the harness directly depended on Groq's SDK and response format. I introduced `BaseProvider.complete(messages, tools)`, `ToolCall`, `ModelResponse`, and a serializable `to_message()` method in `gateway/base.py`. `GroqProvider` handles API-specific communication and converts results into the common interface.

**Why:** The core harness should not need to know which model vendor is used. A common interface also provides a foundation for checkpoint serialization and provider-independent gateway policies.

**Regression:** Changing the `Harness` constructor from `client` and `model` to `provider` caused the error demo and all eight harness tests to fail with an unexpected `client` keyword. I migrated their initialization to the new interface and kept the mocked Groq client behind the real adapter.

**Evidence:** Independent provider demo returned a standardized `ModelResponse`; live order tracking remained verified; all 14 tests passed again (0.26 seconds).

### Failure handling and retries

I introduced `ProviderError` with `code`, `retryable`, and `retry_after`, and `LLMGateway`, which implements the same provider interface and wraps a provider.

The Groq adapter classifies connection errors, HTTP 408, 429, 5xx, and the specific HTTP 400 `tool_use_failed` as retryable. Other HTTP 400 errors and authentication/permission errors are treated as permanent. The gateway owns the retry policy, while the adapter owns error classification.

Default policy: three total attempts, exponential backoff of one and two seconds, respect numeric `Retry-After`, and stop if the required wait exceeds 30 seconds. The live demo disables SDK retries (`max_retries=0`) and uses a 20-second SDK timeout. Exhausted classified provider failures produce a structured `provider_error` result rather than escaping the harness.

**Regression:** Adding provider-error handling caused seven harness tests to fail, while all five new gateway tests and six registry tests passed. Final model messages were appended repeatedly until `max_steps_reached`; the multi-step mock exhausted its responses (`StopIteration`); the context test compared two calls from the same run. The likely cause was incorrect indentation/control flow. I replaced the harness with a version that handles final responses outside the exception block and returns immediately when no tools are requested.

**Evidence:** All 19 tests passed after the fix. The live order demo again verified its result in three steps. Error-handling examples continued to work.

**Lesson:** Regression tests protect existing behavior during architectural changes. A passing new feature test does not guarantee the rest of the system still works.

### Observability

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

### Proving provider independence

I added a deterministic `LocalTestProvider` implementing `BaseProvider` without the Groq API. It returns a known answer of `400`, passes through the real gateway and harness, and is independently verified. Gateway metrics are checked as well.

**Evidence:** The new test passed, bringing the expected suite total to 24 passing tests. The exact latest pytest output was not supplied for this run.

This establishes compatibility with an independent implementation of the interface, not yet interoperability with a second real LLM API.

### Second real provider — Gemini (9 December, initial investigation)

I began integrating Google's Gemini API through the OpenAI-compatible Chat Completions endpoint. This approach allows the same SDK-based adapter to serve compatible endpoints where their capabilities and message formats permit. The destination is selected by `base_url`; using the OpenAI SDK does not mean the request is sent to OpenAI.

The proposed extension to `ModelResponse` preserves an optional original assistant-message dictionary so provider-specific tool-call metadata (such as Gemini thought signatures) is not unnecessarily discarded. This needs a real multi-step tool-calling test before it can be considered validated. Cross-provider fallback may also require explicit handling of provider-specific message metadata.

**Observed blocker — 9 December 2026:** Running `python -m example.gemini_demo` ended in `KeyboardInterrupt` while Python was attempting `socket.create_connection()` through the HTTP transport. No HTTP response or API error was shown. The exact cause of the connection delay remains unknown. This does not establish that the model name, credentials, or adapter is incorrect.

**Initial diagnostic commands:**

```bash
curl -I --connect-timeout 10 --max-time 20 https://generativelanguage.googleapis.com
nslookup generativelanguage.googleapis.com
powershell.exe -NoProfile -Command "Test-NetConnection generativelanguage.googleapis.com -Port 443"
```

The initial curl request returned HTTP 404, confirming host HTTPS reachability but not authentication or model availability. The raw HTTPX and HTTPX2 root requests later returned the same status. The diagnostic plan was to use a short SDK timeout and a single gateway attempt to isolate the failure. Investigate network/proxy/DNS issues based on the actual results. Restore normal retry settings once connectivity is established.

**Status at this checkpoint (9 December):** Gemini text response and multi-step tool calling were not yet verified. Do not claim multi-provider live support or automatic fallback at this stage.

## Phase 2 continued — Gateway, second provider and quotas (10 December)

### 2026-12-10 — Gemini Integration and Network-Level Debugging

#### Objective

Integrate a second real LLM provider to validate Harness100's provider-independent architecture.

Google Gemini was selected through its OpenAI-compatible API endpoint.

#### Problem

The initial Gemini SDK request stalled for more than a minute.

The traceback showed that execution was blocked inside Python's `socket.create_connection()` through HTTPX2 and HTTPCore2.

Initially suspected causes included API availability, free-tier restrictions, authentication, SDK compatibility and network connectivity.

#### Investigation

Isolated the system layer by layer:

1. Tested Google's HTTPS endpoint using curl.
2. Tested HTTPX and HTTPX2 independently.
3. Verified the native Gemini generation endpoint.
4. Verified the OpenAI-compatible endpoint directly.
5. Added HTTP request tracing to identify the slow networking stage.
6. Tested IPv4 and IPv6 connectivity independently.
7. Tested every resolved IP address using Python sockets.

#### Findings

- Native Gemini API returned HTTP 200 but took 121.53 seconds.
- OpenAI-compatible API returned HTTP 200 in 41.21 seconds.
- TCP connection establishment consumed 40.09 seconds.
- TLS establishment took approximately 40 milliseconds.
- DNS resolution took approximately 60 milliseconds.
- All eight resolved IPv6 addresses timed out.
- All eight resolved IPv4 addresses connected successfully within 7–26 milliseconds.

The evidence strongly indicated that sequential IPv6 connection failures were responsible for the excessive connection latency.

#### Solution

Configured the Gemini SDK client with a custom HTTPX2 transport using `local_address="0.0.0.0"` to establish IPv4 connections.

The workaround was scoped to the Gemini client rather than modifying global operating system networking settings.

No changes were required to the core harness, gateway or tool registry to resolve the connection issue.

#### Verified Results

| Metric | Result |
|---|---:|
| Previous compatibility endpoint request | 41.21 seconds |
| Provider latency after workaround | 1.06 seconds |
| Observed latency reduction | 97.4% |
| Observed speedup | 38.9x |
| Successful provider attempts | 1/1 |
| Failed attempts | 0 |
| Retries | 0 |
| Reported input tokens | 7 |
| Reported output tokens | 34 |
| Total reported tokens | 41 |

The latency comparison represents individual requests with different prompts and client configurations, not a controlled performance benchmark.

#### Engineering Lessons

- API availability does not guarantee reliable network connectivity.
- HTTP operation timeouts are not necessarily overall execution deadlines.
- Network tracing helps distinguish connection latency from server response latency.
- Provider abstraction allows networking configuration to change independently of agent execution logic.
- A scoped workaround is preferable to unnecessary system-wide changes.

#### Current Status and Limitations

Gemini text generation through the OpenAI SDK, provider adapter and Harness100 gateway is verified.

The underlying cause of the network's IPv6 reachability failure remains unknown. The client-level workaround avoids the affected connection path.

Multi-step tool calling, provider-specific metadata preservation and regression testing following the new provider integration remain pending.

#### Next Step

Execute the existing multi-step order-tracking agent using Gemini without modifying the core runtime.

### 2026-12-10 — Verified Multi-Provider Agent Execution

#### Objective

Validate that Harness100 can execute the same multi-step agent workflow using different real LLM providers without modifying the core runtime.

#### Engineering Decision

Extended the OpenAI-compatible provider adapter to preserve provider-specific assistant and tool-call metadata, including Gemini's thought signatures.

The harness continues to operate on standardized responses while the provider adapter preserves the information required for subsequent API requests.

#### Experiment

Executed the same order-tracking task using Groq GPT-OSS 20B and Gemini 3.5 Flash-Lite.

Both providers used identical tools, task instructions, execution logic and deterministic result verification.

#### Results

| Metric | Gemini | Groq |
|---|---:|---:|
| Agent steps | 3 | 3 |
| Successful requests | 3 | 3 |
| Failed requests | 0 | 0 |
| Retries | 0 | 0 |
| Input tokens | 634 | 743 |
| Output tokens | 55 | 197 |
| Total reported tokens | 689 | 940 |
| Total provider latency | 1.83s | 22.08s |
| Average latency | 610.30ms | 7360.11ms |
| Verification | Passed | Passed |

Gemini demonstrated approximately 12.06x lower total provider latency by ratio and 26.7% fewer reported tokens in these individual runs.

#### Regression Testing

All 24 automated tests passed in 0.86 seconds.

#### Engineering Lessons

- Provider abstraction allows the same agent runtime to operate with different LLM APIs.
- Standardized responses must preserve necessary provider-specific metadata.
- Models can exhibit substantially different latency and reported token consumption while completing identical tasks.
- Independent verification provides a consistent correctness criterion across providers.

#### Limitations

These results represent individual executions rather than a statistically controlled benchmark.

Different tokenization and reasoning mechanisms limit direct token comparisons.

Automatic provider switching within an active agent session, centralized rate limiting and concurrent execution remain unimplemented.

#### Next Step

Add provider-specific regression tests, followed by centralized rate limiting and automatic provider fallback.


### 2026-12-10 — Provider Adapter Regression Testing

#### Objective

Strengthen confidence in multi-provider execution before introducing centralized rate limiting and fallback.

#### Implementation

Added parameterized automated tests for both Groq and OpenAI-compatible provider adapters.

Test coverage includes:

- Retryable and permanent HTTP error classification.
- Connection failures.
- HTTP 429 retry-after handling.
- Groq-specific malformed tool-call errors.
- Gemini assistant-level and tool-call-level metadata preservation.
- JSON serialization of provider-specific messages.

#### Results

All 40 automated tests passed, including 16 newly added provider adapter tests.

The tests run offline without consuming LLM API quota.

#### Engineering Lessons

Testing gateway retry policies independently is insufficient unless provider adapters also correctly classify underlying SDK failures.

Provider-specific metadata must survive message serialization to support continued agent execution and future persistent checkpoints.

#### Next Step

Implement proactive centralized request rate limiting using the sliding window log algorithm, followed by token-budget management and automatic provider fallback.



### 2026-12-10 — Sliding Window Request Rate Limiting

#### Objective

Prevent agent sessions from overwhelming shared LLM provider quotas.

#### Engineering Decision

Evaluated three rate-limiting algorithms:

- Fixed window
- Sliding window
- Token bucket

Selected the sliding window log algorithm for its precise rolling-window enforcement and suitability for relatively small API quotas.

#### Implementation

Implemented a reusable request rate limiter using:

- Python deque for efficient timestamp removal.
- Monotonic clock for reliable elapsed-time measurement.
- Threading lock to protect quota reservations against race conditions.
- Dependency injection for deterministic time-based testing.
- Lock-free waiting outside the critical section.

Integrated the limiter into the gateway so every provider attempt, including retries, must acquire a request slot.

#### Verified Results

- All 46 automated tests passed.
- Six new tests cover rate-limiter behaviour and gateway integration.
- Gemini successfully completed the existing three-step agent workflow.
- All three provider attempts succeeded.
- Zero failures and retries.
- 689 reported tokens.
- Total provider latency: 1613.39 ms.
- Independent verification passed.

#### Limitations

Provider latency excludes rate-limiter waiting time. The live waiting duration is not yet observable.

The limiter is synchronous, in-memory and process-local. FIFO fairness, concurrent stress testing and distributed coordination remain pending.

#### Next Step

Introduce rate-limiter waiting metrics and estimated token-budget enforcement alongside request limits.

### 2026-12-10 — Combined Quota Enforcement and Admission Observability

#### Objective

Extend the request rate limiter to account for estimated LLM token consumption and expose quota-related waiting time.

#### Engineering Decisions

- Used a single sliding window to enforce request and estimated token quotas together.
- Protected both resource reservations within one critical section to ensure atomic admission.
- Maintained a running token total for efficient quota checks.
- Introduced a configurable token estimator using dependency injection.
- Separated provider execution latency from rate-limiter admission time.

#### Problem Encountered

The initial implementation introduced a regression in the gateway's retry mechanism.

Eleven of twelve rate-limiter tests passed, but the retry acquisition test failed because a retryable provider exception escaped without another attempt.

#### Solution

Restored the gateway's execution control flow, ensuring that every retry acquires quota again and that exceptions are propagated only when the retry policy requires it.

#### Verified Results

All 52 automated tests passed.

The live Gemini agent successfully completed its three-step order-tracking workflow.

| Metric | Result |
|---|---:|
| Successful provider attempts | 3/3 |
| Failed attempts | 0 |
| Retries | 0 |
| Reported tokens | 689 |
| Provider execution latency | 1653.06 ms |
| Rate-limit admission time | 3813.32 ms |
| Combined measured time | 5466.38 ms |
| Independent verification | Passed |

#### Engineering Lessons

- Request quotas alone cannot control workloads with varying token consumption.
- Multiple resource reservations should be acquired atomically.
- Separating admission time from provider latency makes performance bottlenecks easier to identify.
- Regression tests protect existing functionality during architectural changes.

#### Limitations

Token consumption is estimated before execution using UTF-8 payload size and an output allowance.

The output allowance is not an enforced generation limit. Estimates do not necessarily match provider-specific quota accounting.

Admission metrics include estimation overhead and do not distinguish request-quota waiting from token-quota waiting.

The limiter remains synchronous and process-local.

#### Next Step

Implement optional token reservation reconciliation using actual reported consumption, followed by safe automatic provider fallback.

### 2026-12-10 — Token Reservation Reconciliation

#### Objective

Improve local token-budget utilization by reconciling estimated reservations with actual provider-reported consumption.

#### Implementation

- Replaced parallel timestamp and token-cost queues with individual Reservation objects.
- Used object identity to distinguish otherwise identical reservations.
- Implemented atomic reconciliation under a threading lock.
- Prevented duplicate, foreign and expired reservation reconciliation.
- Accounted for token consumption exceeding initial estimates.
- Retained estimated reservations when requests fail or usage information is unavailable.
- Made actual-usage reconciliation optional.

#### Problem Encountered

The initial live demonstration reported zero accounted tokens despite successful provider requests consuming 689 tokens.

The issue was resolved by explicitly configuring the token budget, token estimator and reconciliation settings on the shared rate limiter.

#### Verified Results

All 60 automated tests passed.

The corrected


### 2026-12-10 — Session-Level Provider Failover and Fault Injection

#### Objective

Improve agent reliability by allowing automatic fallback to an alternative LLM provider when initial provider selection fails.

#### Engineering Decisions

- Implemented SessionFailoverProvider using the existing BaseProvider interface.
- Maintained independent gateways, metrics, retry policies and quotas for each provider.
- Separated session-specific provider selection from shared gateway state.
- Introduced session affinity after the first successful model response.
- Restricted fallback to retryable failures and local token-budget exhaustion before provider pinning.
- Deferred mid-session provider migration to avoid incompatible conversation metadata and unsafe repetition of tool operations.

#### Automated Testing

Added 10 automated tests covering provider selection, fallback, permanent errors, session affinity, independent sessions, token-budget fallback and gateway retry exhaustion.

All 70 automated tests passed.

#### Fault Injection Experiment

Implemented a FaultyProvider that deliberately raises a retryable HTTP 503-classified error without making external API requests.

The primary gateway exhausted three attempts with exponential backoff intervals of one and two seconds.

The failover controller subsequently selected a real Gemini provider and pinned the session to it.

Gemini successfully completed the existing three-step order-tracking workflow.

#### Verified Results

| Metric | Result |
|---|---:|
| Automated tests | 70/70 |
| Simulated primary attempts | 3 |
| Primary failures | 3 |
| Primary retries | 2 |
| Provider fallbacks | 1 |
| Gemini successful attempts | 3/3 |
| Gemini failures | 0 |
| Gemini retries | 0 |
| Gemini reported tokens | 689 |
| Gemini provider latency | 4472.83 ms |
| Gemini quota admission time | 2483.86 ms |
| Independent verification | Passed |
| Fault injection assertions | Passed |

#### Engineering Lessons

- Retries and failover address different failure scenarios.
- Provider-specific conversation metadata complicates mid-session migration.
- Session affinity provides a conservative mechanism for preserving provider compatibility.
- Fault injection allows deterministic testing of recovery mechanisms.
- Provider abstraction enables simulated failures without modifying the core runtime.
- Shared provider infrastructure must remain separate from individual session state.

#### Limitations

The experiment simulated primary-provider failure rather than observing an actual provider outage.

Fallback is supported only before the first successful model response.

Circuit breakers, overall execution deadlines, mid-session migration and concurrent execution remain unimplemented.

#### Milestone

Completed the synchronous LLM Gateway baseline for Harness100.

#### Next Phase

Asynchronous concurrent agent execution with bounded resource utilization, task scheduling and backpressure.


## Phase 3 — Native async execution and bounded scheduling (10–11 December)

### 2026-12-10 — Phase 3: Asynchronous Concurrency Experiment

#### Objective

Understand asynchronous execution and bounded concurrency before refactoring the existing agent runtime.

#### Experiment

Implemented an independent asyncio demonstration comparing three execution models using five simulated one-second I/O operations.

#### Results

| Execution Model | Time | Speedup |
|---|---:|---:|
| Sequential | 5.07s | 1x |
| Concurrent | 1.02s | 4.99x |
| Bounded concurrent | 3.04s | 1.67x |

All tasks completed successfully and all result assertions passed.

#### Engineering Concepts

- Blocking and non-blocking I/O
- Concurrency versus parallelism
- Coroutines and event loops
- Cooperative scheduling
- Async/await
- Semaphore-based resource limits
- Concurrent task aggregation using asyncio.gather

#### Engineering Decision

Use asynchronous execution for network-bound operations while applying bounded concurrency to protect shared resources.

Preserve the existing synchronous runtime during the initial migration to avoid breaking previously verified functionality.

#### Limitations

The experiment used simulated I/O rather than real API requests. Results do not represent actual agent-runtime throughput.

No changes were made to the existing core runtime.

#### Next Step

Introduce an asynchronous provider interface and implement native asynchronous LLM API communication.

### 2026-12-10 — Native Asynchronous Gemini Integration

#### Objective

Introduce native asynchronous LLM communication while preserving the existing synchronous runtime.

#### Implementation

- Introduced an independent AsyncBaseProvider interface.
- Reused existing ModelResponse, ToolCall and TokenUsage data structures.
- Implemented AsyncOpenAICompatibleProvider using AsyncOpenAI.
- Preserved provider-specific assistant and tool-call metadata.
- Retained standardized error classification.
- Introduced exception chaining to preserve underlying SDK errors.
- Configured asynchronous HTTPX2 transport with the existing IPv4 workaround.
- Used asynchronous context management for HTTP client lifecycle management.

#### Problems Encountered

During migration, missing module and interface definitions caused import errors. These were resolved by restoring the required files and asynchronous base interface.

The first live asynchronous Gemini request returned HTTP 503. The adapter correctly classified the failure as a retryable ProviderError.

A subsequent request succeeded without code changes.

#### Verified Results

| Metric | Result |
|---|---:|
| Automated tests | 80/80 |
| Successful async response | Yes |
| Response time | 1.55s |
| Input tokens | 7 |
| Output tokens | 34 |
| Total reported tokens | 41 |

#### Engineering Lessons

- Declaring a function asynchronous does not automatically make blocking operations non-blocking.
- Native asynchronous SDKs allow cooperative network I/O.
- Incremental migration protects previously verified functionality.
- Exception chaining preserves debugging information across abstraction layers.
- External service failures can occur despite correct client-side implementations.
- Asynchronous context management helps prevent resource leaks.

#### Limitations

The experiment verified a single native asynchronous text request.

Asynchronous multi-step execution, retries, quota enforcement, provider fallback and concurrent agent throughput remain unverified.

#### Next Step

Implement the native asynchronous Groq adapter, followed by the asynchronous rate limiter and gateway.


### 2026-12-10 — Native Asynchronous Groq Integration

#### Objective

Complete the asynchronous provider layer with support for both Groq and Gemini.

#### Implementation

- Implemented AsyncGroqProvider using the native AsyncGroq SDK.
- Preserved the synchronous provider's response format, error classification and token accounting.
- Retained special retry classification for Groq's tool_use_failed error.
- Reused existing standardized response data structures.
- Added ten asynchronous provider regression tests.

#### Verified Results

All 90 automated tests passed.

| Metric | Async Gemini | Async Groq |
|---|---:|---:|
| Response latency | 1.55s | 1.45s |
| Input tokens | 7 | 77 |
| Output tokens | 34 | 106 |
| Total reported tokens | 41 | 183 |
| Live text generation | Passed | Passed |

#### Engineering Lessons

- Behavioural parity is important during synchronous-to-asynchronous migration.
- Provider abstractions allow execution mechanisms to change without changing response contracts.
- Single-request measurements are insufficient for reliable model-performance comparisons.
- Maintaining separate implementations introduces potential implementation drift.

#### Limitations

Both providers have been verified for native asynchronous text generation and offline adapter tests.

Actual asynchronous multi-step agent execution, concurrent throughput, shared quota management and failover remain pending.

#### Next Step

Implement an asynchronous sliding window rate limiter with atomic quota reservations, reconciliation and non-blocking waiting.


### 2026-12-11 — Asynchronous Rate Limiter

Implemented non-blocking request and token quota management using asyncio.Lock and asynchronous waiting.

Preserved atomic reservations, token reconciliation and conservative resource accounting.

Added consistent state snapshots and deterministic concurrency tests covering concurrent admission and cancellation safety.

**Results:** All 100 automated tests passed.

**Limitations:** Process-local coordination, no strict FIFO fairness, immediate reconciliation notifications or overall waiting deadlines.

**Next step:** Integrate the asynchronous rate limiter and native async providers into AsyncLLMGateway.

### 2026-12-11 — Asynchronous LLM Gateway

#### Implementation

- Implemented AsyncLLMGateway using native asynchronous providers.
- Integrated asynchronous request and token quota management.
- Introduced semaphore-based concurrency limits.
- Implemented non-blocking exponential backoff.
- Released semaphore permits during retry backoff.
- Preserved cancellation propagation and conservative token accounting.
- Integrated shared gateway metrics and token reconciliation.

#### Verified Results

- All 110 automated tests passed.
- Live Gemini gateway request completed in 1.31 seconds.
- One successful attempt with zero failures and retries.
- 39 reported tokens, correctly reconciled in the rate limiter.
- Quota admission overhead: approximately 0.086 ms.

#### Limitations

Real concurrent agent throughput, live retry recovery and cross-process coordination remain unverified.

#### Next Step

Implement asynchronous session-level provider failover.

### 2026-12-11 — Asynchronous Session-Level Failover

#### Implementation

- Implemented AsyncSessionFailoverProvider.
- Preserved ordered provider fallback and session-level provider affinity.
- Allowed fallback after retry exhaustion or local token-budget rejection.
- Shared underlying gateways across independent sessions.
- Prevented unsafe provider switching after the first successful response.

#### Verified Results

All 120 automated tests passed, including ten new asynchronous failover tests covering provider selection, retry exhaustion, independent concurrent sessions, permanent failures and provider affinity.

#### Limitations

Live asynchronous failover and complete concurrent agent execution remain unverified. Each failover instance assumes one sequential agent execution loop.

#### Next Step

Implement AsyncHarness and integrate the complete asynchronous agent execution pipeline.


### 2026-12-11 — Asynchronous Agent Harness

Implemented AsyncHarness while preserving the existing agent loop, standardized tool calls, argument validation, deterministic verification and execution budgets.

Added ten automated tests covering multi-step execution, final response handling, provider errors, tool validation, concurrent context isolation and cancellation propagation.

**Results:** All 130 automated tests passed.

**Limitations:** Tools and verifiers still execute synchronously. Complete live asynchronous agent execution and real concurrent throughput remain unverified.

**Next step:** Verify the complete asynchronous pipeline using a real multi-step task, followed by controlled fault injection and concurrent agent execution.


### 2026-12-11 — Live Asynchronous Multi-Step Agent Execution

#### Implementation

Integrated AsyncHarness, AsyncSessionFailoverProvider, AsyncLLMGateway, AsyncSlidingWindowRateLimiter and the native asynchronous Gemini provider into a complete execution pipeline.

#### Verified Results

- All 130 automated tests passed.
- Successfully completed a three-step agent task using a real LLM and simulated local tools.
- Correct tool selection, argument execution and deterministic verification.
- Total execution time: 13.22 seconds.
- Provider latency: 9.74 seconds.
- Quota admission time: 3.48 seconds.
- Token usage: 683 tokens.
- Three successful API requests with zero failures or retries.
- Provider affinity maintained throughout execution.

#### Limitations

Only one agent session was executed. Live asynchronous failover, concurrent throughput and worker recovery remain unverified.

#### Next Step

Controlled asynchronous fault injection followed by concurrent agent execution.

### 2026-12-11 — Live Asynchronous Fault Injection

Successfully injected three simulated HTTP 503 failures into the primary provider.

The asynchronous gateway exhausted its retry budget, applying exponential backoff of one and two seconds. The session failover controller then selected the real Gemini backup and maintained provider affinity.

#### Verified Results

- Primary failures: 3
- Retries: 2
- Successful fallback: 1
- Backup API requests: 3/3 successful
- Agent execution: Verified
- Reported token usage: 684
- Total execution time: 8.48 seconds
- Existing automated tests: 130 passing

#### Limitations

The primary failure was simulated. Actual provider outages, mid-session recovery and concurrent agent throughput remain unverified.

#### Next Step

Execute multiple independent agent sessions concurrently using shared gateway infrastructure.

### 2026-12-11 — Bounded Concurrent Multi-Agent Execution

Executed five independent agent sessions using a deterministic simulated LLM provider.

Each session maintained independent conversation history, tool registry, provider affinity and verification while sharing a centralized asynchronous gateway and rate limiter.

#### Benchmark Results

| Metric | Sequential | Concurrent |
|---|---:|---:|
| Execution time | 3.172s | 1.687s |
| Verified sessions | 5/5 | 5/5 |
| Provider requests | 15 | 15 |
| Peak provider concurrency | 1 | 2 |

- Speedup: 1.88x
- Execution time reduction: 46.8%
- All experiment assertions passed.
- Existing automated tests: 130 passing.

#### Limitations

The provider simulated 200ms network latency per request. These results demonstrate runtime concurrency, not actual LLM performance. Rate-limit saturation was not tested.

#### Next Step

Execute concurrent agent sessions using a real LLM provider.


### 2026-12-11 — Concurrent Real LLM Execution

Three distinct independent order-tracking sessions shared a real Gemini gateway and rate limiter, with separate harnesses, tool registries and provider affinity.

- 3/3 sessions verified; 9/9 real provider attempts succeeded, with no failures or retries.
- Peak actual provider-call concurrency: 2. Shared limiter: 2 requests and 6,000 tokens per 5 seconds.
- Total wall time: 21.07 s. Individual session times: 15.95 s, 20.99 s and 15.63 s.
- Reported usage: 1,677 input + 160 output = 1,837 tokens.
- Total provider latency: 7.89 s; average 876.65 ms; cumulative admission time 29.04 s across overlapping waits.

This tested live asynchronous model loops with simulated local tools, not Docker, and did not compare against a matched sequential real-API run.

### 2026-12-11 — Bounded Asynchronous Session Scheduler

Implemented an in-memory session scheduler using asyncio.Queue, a fixed coroutine worker pool, Futures, bounded queue admission and graceful shutdown.

#### Verified Results

- Five independent agent sessions successfully verified.
- Peak active sessions: 3.
- Peak simulated provider concurrency: 2.
- Successful provider requests: 15/15.
- Total execution time: 1.91 seconds.
- Queue drained successfully.
- Scheduler closed with zero active or queued sessions.

#### Limitations

The demonstration used a simulated LLM provider. The scheduler is process-local and non-persistent. Active cancellation and execution deadlines remain pending.

#### Next Step

Implement session deadlines and running-task cancellation, followed by a controlled 100-session stress test.


### 2026-12-11 — Session Deadlines and Active Cancellation

Implemented end-to-end session deadlines covering queue waiting, provider communication, quota waiting and retry backoff.

Added timer-based deadline enforcement, running-task cancellation, expired-job skipping and worker reuse after cancellation.

#### Verified Results

- All 145 automated tests passed.
- Running-session cancellation verified.
- Queued and running-session deadlines verified.
- Worker availability restored following cancellation.
- Existing scheduler functionality preserved.

#### Limitations

Cancellation remains cooperative. Blocking synchronous tools can delay cancellation. The scheduler remains in-memory and process-local.

#### Next Step

Conduct a controlled 100-session stress test to measure runtime capacity, throughput, memory allocation and correctness.

##############################################################################################################
##############################################################################################################
##############################################################################################################
##############################################################################################################

### 2026-12-11 — 100-Session Stress Test and Phase 3 Completion

#### Objective

Validate the runtime's ability to manage 100 independent logical agent sessions while enforcing centralized resource constraints.

#### Experimental Configuration

- 100 unique agent tasks.
- Three simulated LLM requests per session.
- 200ms simulated provider latency.
- Maximum provider concurrency: 5.
- Bounded session queue.
- Session deadlines: 120 seconds.
- Deterministic output verification.
- Python memory allocation tracing.

#### Benchmark Results

| Metric | 10 Workers | 100 Workers |
|---|---:|---:|
| Verified sessions | 100/100 | 100/100 |
| Provider requests | 300 | 300 |
| Execution time | 12.924s | 13.939s |
| Throughput | 7.74/s | 7.17/s |
| Peak active sessions | 10 | 100 |
| Peak provider concurrency | 5 | 5 |
| P50 latency | 6.960s | 11.943s |
| P95 latency | 12.708s | 13.719s |
| P99 latency | 12.709s | 13.929s |
| Peak traced memory | 0.306 MiB | 1.275 MiB |
| Failures | 0 | 0 |
| Retries | 0 | 0 |

#### Engineering Findings

- Successfully managed 100 concurrently active logical sessions.
- Maintained independent session contexts and correct task results.
- Enforced centralized provider concurrency limits.
- Increasing worker count did not improve throughput when provider capacity remained fixed.
- The bounded 10-worker configuration demonstrated lower memory allocation and better throughput in these runs.
- Both schedulers completed graceful shutdown without pending sessions.

#### Limitations

The experiments used deterministic simulated providers and local tools. Memory measurements represent traced Python allocations rather than total process memory.

Results are from individual benchmark runs and do not establish production capacity or real LLM throughput at 100-session scale.

#### Status

Phase 3 completed.

All 145 automated tests passed, and both 100-session stress experiments passed.

#### Next Phase

Docker-based tool execution, resource isolation and sandbox lifecycle management.

## Phase 4 — Trusted Docker tool execution (12 December)

### 2026-12-12 — Asynchronous Docker Executor

#### Implementation

- Configured Docker Desktop with a Linux engine through WSL2.
- Implemented asynchronous Docker CLI execution using asyncio subprocesses.
- Introduced unique container identities and explicit lifecycle management.
- Configured CPU, memory, process, network and privilege restrictions.
- Implemented execution timeouts and automatic container cleanup.
- Configured bounded Docker log rotation.

#### Problem Encountered

Container startup failed because the local logging driver's default compression conflicted with max-file=1.

Improved error propagation to expose the underlying Docker daemon error and resolved the conflict using compress=false.

#### Verified Results

- Successful Python execution: 4.06 seconds.
- Runtime error capture: 1.85 seconds.
- Infinite-loop timeout: 5.71 seconds.
- No remaining Harness100 containers after execution.
- All three executor demonstration assertions passed.
- Previously verified regression suite: 145 tests.

#### Limitations

Output capture in host memory is currently unbounded. Cancellation during container lifecycle operations and daemon failures require further testing. Hostile-code security has not been established.

#### Next Step

Implement bounded subprocess output capture.

### 2026-12-12 — Bounded Sandbox Output Capture

#### Implementation

- Replaced unbounded subprocess communicate() with incremental stream reading.
- Introduced concurrent stdout and stderr consumption.
- Implemented 4 KiB chunk reads and a shared 64 KiB raw output budget.
- Added output-limit detection, subprocess termination and container cleanup.
- Separated subprocess execution from Docker-specific operations for independent testing.

#### Verified Results

- All 150 automated tests passed.
- All five Docker execution experiments passed.
- Excessive stdout and stderr correctly returned output_limit.
- Exact 65,536-byte capture verified for ASCII test programs.
- Successful container cleanup.

#### Engineering Finding

Container memory limits do not restrict memory consumed by the host process when collecting container output. Independent output budgets are necessary to protect the runtime.

#### Limitations

Docker daemon failure recovery, orphan reconciliation, lifecycle cancellation and hostile-code security remain unverified.

#### Next Step

Implement a bounded sandbox execution pool with concurrency limits, backpressure and observability.


### 2026-12-12 — Bounded Docker Sandbox Execution Pool

#### Implementation

- Introduced a shared asynchronous sandbox execution pool.
- Implemented semaphore-based concurrency control.
- Added bounded admission capacity and backpressure.
- Added cancellation-aware resource accounting.
- Separated infrastructure errors from program execution results.
- Preserved fresh-container execution for each task.

#### Verified Results

- All 156 automated tests passed.
- Five independent Docker workloads completed successfully.
- All five outputs matched expected results.
- Peak occupied sandbox slots: 2.
- Total execution time: 8.98 seconds.
- Five unique container identities.
- Zero executor errors.
- Zero remaining active or waiting executions.
- Successful container cleanup.

#### Limitations

Pool concurrency is process-local. Actual Docker cancellation recovery, daemon failure handling and hostile-code isolation require further verification.

#### Next Step

Introduce asynchronous tool execution in the tool registry and integrate the sandbox pool with AsyncHarness.


### 2026-12-12 — Asynchronous Tool Execution

#### Implementation

- Extended ToolRegistry with asynchronous tool dispatch.
- Used inspect.isawaitable() to support synchronous functions, asynchronous functions and functions returning awaitable objects.
- Preserved existing JSON Schema validation and synchronous runtime compatibility.
- Updated AsyncHarness to await tool execution.

#### Regression and Resolution

Two existing tests failed because their synchronous Mock objects no longer matched the asynchronous registry interface.

Migrated the tests to AsyncMock and await-aware assertions.

#### Verified Results

- All 163 automated tests passed.
- Synchronous tool compatibility preserved.
- Asynchronous tool execution verified.
- Argument validation before execution verified.
- Exception and cancellation propagation verified.
- Unknown-tool handling verified.

#### Limitations

Blocking synchronous tools still block the event loop. End-to-end Docker-backed tool execution through the agent harness remains pending.

#### Next Step

Integrate AsyncHarness with the shared Docker sandbox pool through a controlled tool-calling experiment.

### 2026-12-12 — End-to-End Sandbox Integration

#### Implementation

- Integrated AsyncHarness with the asynchronous tool registry and shared Docker sandbox pool.
- Introduced a sandbox-backed computation tool using dependency injection and closures.
- Restricted computation inputs through JSON Schema and explicit runtime validation.
- Implemented a deterministic simulated provider that derives its final response from actual sandbox output.

#### Verified Results

- All 163 automated tests passed.
- End-to-end execution completed in 2.70 seconds.
- Agent completed in two steps.
- Correct computation result: 5050.
- Two successful simulated provider requests.
- One successful Docker execution.
- Zero executor errors or pending executions.
- Successful container cleanup.

#### Limitations

The provider was simulated, while Docker execution was real. Arbitrary generated code execution and hostile-code isolation remain unverified.

#### Next Step

Connect a real Gemini provider to the sandbox-backed computation tool.

### 2026-12-12 — Live LLM-Driven Sandbox Execution

#### Objective

Verify the complete agent execution pipeline using a real LLM provider and real Docker-backed tool execution.

#### Implementation

- Integrated Gemini with the sandbox-backed computation tool.
- Preserved centralized gateway quotas, token reconciliation and session provider affinity.
- Recorded actual tool results included in model input history.
- Verified both final output correctness and successful sandbox execution.

#### Configuration Issue

The initial demo enabled token reconciliation without supplying a token estimator. Gateway configuration validation rejected the invalid setup before execution.

Resolved by supplying the existing estimate_request_tokens function.

#### Verified Results

- Agent status: verified.
- Correct result: 5050.
- Agent steps: 2.
- End-to-end latency: 3.56 seconds.
- Successful Gemini requests: 2/2.
- Average provider latency: 633.95 ms.
- Input tokens: 375.
- Output tokens: 25.
- Total tokens: 400.
- Active token reservations: 154 + 246 = 400.
- Successful Docker executions: 1.
- Zero provider failures, retries or executor errors.
- Zero pending sandbox executions.

#### Limitations

The tool executes trusted computation code with validated integer inputs. Arbitrary LLM-generated code execution, concurrent sandbox-backed agents and hostile-code isolation remain unverified.

#### Next Step

Test multiple concurrent real LLM-driven agents sharing a bounded Docker sandbox pool.


### 2026-12-12 — Concurrent Live LLM-Driven Sandbox Agents

#### Objective

Validate concurrent real LLM-driven agent execution using shared gateway quotas, bounded scheduling and Docker sandbox resources.

#### Configuration

- Three independent agent sessions.
- Three scheduler workers.
- Maximum provider concurrency: 2.
- Maximum sandbox concurrency: 2.
- Request quota: 2 requests per 5 seconds.
- Token quota: 6,000 tokens per 5 seconds.
- Independent session histories and provider affinity.

#### Verified Results

- All 163 automated tests passed.
- All three agent sessions verified.
- Six successful Gemini requests.
- Three successful Docker executions using unique containers.
- Peak active sessions: 3.
- Peak provider concurrency: 2.
- Peak occupied sandbox slots: 2.
- End-to-end elapsed time: 10.73 seconds.
- Reported token usage: 1,120.
- Zero provider failures, retries or executor errors.
- Zero active or queued sessions after shutdown.
- Successful container cleanup.

#### Engineering Findings

Independent agent sessions can share centralized provider and sandbox resources without exceeding their configured concurrency limits or mixing tool results.

#### Limitations

The workload uses trusted allowlisted computation tools. Production-scale throughput, arbitrary-code security and Docker cancellation recovery remain unverified.

#### Next Step

Verify sandbox isolation, resource-limit configuration and real cancellation behaviour before introducing persistent checkpoints.

### 2026-12-12 — Sandbox Isolation and Resource Configuration Verification

#### Verified Security Restrictions

- Non-root execution with UID and GID 1000.
- Network isolation with only the loopback interface available.
- Read-only filesystem write rejection.
- Zero effective and bounding Linux capabilities.
- No-new-privileges enabled.

#### Verified Resource Configuration

- Memory limit: 128 MiB.
- Additional swap allowance: zero.
- CPU quota: 0.5 CPU.
- Process/thread limit: 64.

#### Container State Isolation

Created a temporary marker inside one container and verified that it was absent from a subsequent independent container.

Both executions used unique container identities.

#### Results

All sandbox isolation demonstration assertions passed.

Latest confirmed regression baseline: 163 automated tests.

#### Limitations

Resource settings were inspected rather than tested under exhaustion. Hostile-code security and real running-container cancellation remain unverified.

#### Next Step

Test cancellation during live Docker execution, container cleanup and sandbox slot recovery.


### 2026-12-12 — Live Sandbox Cancellation and Phase 4 Completion

#### Objective

Verify cancellation propagation, container cleanup and resource recovery during real Docker execution.

#### Verified Results

- Confirmed a running Docker container before cancellation.
- Successfully propagated asyncio.CancelledError.
- Cancellation and cleanup completed in 0.49 seconds.
- Cancelled container successfully removed.
- Sandbox execution slot released.
- Subsequent execution through the same pool succeeded.
- Zero remaining containers.
- Zero executor errors.
- All 163 automated tests passed.

#### Phase 4 Deliverables

- Restricted Docker execution environment.
- Asynchronous Docker subprocess management.
- Explicit container lifecycle management.
- Execution timeouts.
- Bounded stdout and stderr capture.
- Sandbox pooling and backpressure.
- Asynchronous tool registry.
- Real LLM-driven sandbox execution.
- Concurrent sandbox-backed agents.
- Security and resource configuration verification.
- Ephemeral container state isolation.
- Real running-container cancellation and resource recovery.

#### Remaining Limitations

Hostile-code security, resource exhaustion enforcement, Docker daemon crash recovery, interrupted container creation and repeated cancellation require further testing.

#### Status

Phase 4 baseline completed.

#### Next Phase

Persistent execution and durable state.


## Phase 5 — PostgreSQL persistence and checkpoints (12–13 December)

### 2026-12-12 — PostgreSQL Infrastructure and Persistence Verification

#### Implementation

- Configured PostgreSQL 17 using Docker Compose.
- Configured a persistent named Docker volume.
- Restricted database port exposure to localhost.
- Introduced environment-based database configuration and service health checks.

#### Verified Results

- PostgreSQL service operational.
- Database creation and record insertion successful.
- Data survived database container removal and recreation.
- Persistent storage experiment passed.

#### Next Step

Implement asynchronous database connection pooling and transactional database access.

#### Regression Baseline

163 previously verified automated tests.


### 2026-12-12 — Asynchronous PostgreSQL Infrastructure

#### Implementation

- Integrated asyncpg 0.32.0.
- Implemented asynchronous database connection pooling.
- Added context-managed connection lifecycle.
- Configured connection and SQL command timeouts.
- Introduced parameterized SQL queries.

#### Verified Results

- PostgreSQL connectivity successful.
- Previously persisted data retrieved.
- Transaction commit and rollback verified.
- Maximum connection count respected.
- Connection reuse verified.
- All connections returned to the pool.
- Graceful pool shutdown successful.
- All 163 automated tests passed.

#### Next Step

Design the persistent session data model, database schema and versioned migrations.

### 2026-12-12 — Session Schema and Versioned Database Migrations

#### Implementation

- Introduced the persistent sessions table.
- Adopted a hybrid relational-document data model using structured columns and JSONB.
- Added primary keys, check constraints and a composite database index.
- Introduced transactional SQL migrations.
- Implemented migration version tracking.

#### Verified Results

- Initial migration applied successfully.
- Subsequent execution correctly skipped the applied migration.
- Database schema, indexes and constraints independently verified.
- All 163 automated tests passed.

#### Limitations

Concurrent migration execution, session state transitions, optimistic locking and checkpoint recovery remain pending.

#### Next Step

Implement the persistent session repository.


### 2026-12-12 — Persistent Session Repository

#### Implementation

- Introduced SessionRepository to separate persistence from agent execution logic.
- Implemented persistent session creation and retrieval.
- Added JSONB serialization and deserialization.
- Introduced UUID-based session identities.
- Added execution budget validation.

#### Verified Results

- Session creation successful.
- Session state recovered after database pool recreation.
- Conversation history preserved correctly.
- JSONB deserialization verified.
- Unknown-session handling verified.
- Invalid execution budget rejected.
- Demonstration record cleanup successful.
- All 163 automated tests passed.

#### Next Step

Implement atomic session state transitions and optimistic locking to prevent conflicting concurrent updates.git

### 2026-12-12 — Optimistic Locking and Session State Transitions

#### Implementation

- Introduced atomic compare-and-swap database updates.
- Implemented optimistic locking using session version numbers.
- Added session state transition enforcement.
- Introduced structured SessionConflictError handling.

#### Verified Results

- Two concurrent workers attempted to start the same session.
- Exactly one worker successfully acquired the session.
- Conflicting updates rejected.
- Stale versions rejected.
- Invalid state transitions rejected.
- Queued and running session cancellation verified at the database level.
- Rejected updates preserved existing session state.
- Demonstration records cleaned up.
- All 163 automated tests passed.

#### Limitations

Database cancellation is not yet connected to running coroutine cancellation. Distributed ownership and exactly-once tool execution are not established.

#### Next Step

Transactional checkpoint storage and persistent harness integration.

### 2026-12-12 — Transactional Checkpoint Storage

#### Implementation

- Implemented atomic checkpoint storage.
- Added sequential execution-step validation.
- Preserved provider affinity across checkpoints.
- Added optimistic concurrency control to checkpoint writes.
- Combined final result storage and terminal state transition into a single atomic update.

#### Verified Results

- Checkpoint creation and retrieval successful.
- Nested provider metadata preserved through JSONB.
- Skipped execution steps rejected.
- Stale checkpoint writes rejected.
- Provider switching rejected.
- Concurrent checkpoint conflicts handled correctly.
- Final result committed atomically.
- Completed sessions protected against further modification.
- All 163 automated tests passed.

#### Limitations

Checkpoint verification used synthetic conversation history. Automatic checkpointing during actual agent execution and interrupted-session recovery remain pending.

#### Next Step

Integrate persistent checkpointing with the asynchronous agent execution loop.


### 2026-12-12 — Persistent Agent Execution

#### Implementation

- Introduced PersistentAsyncHarness.
- Integrated automatic checkpointing into the agent execution loop.
- Preserved conversation history, tool results and provider affinity.
- Implemented terminal checkpoint storage and provider failure handling.
- Preserved compatibility with the existing runtime.

#### Verified Results

- All 163 automated tests passed.
- Transactional checkpoint demonstration passed.
- Persistent harness integration completed in 3.75 seconds.
- Independently confirmed checkpoint commitment before the next provider request.
- Real Docker computation returned the correct result.
- Final session state, conversation history and verification result persisted successfully.
- Demonstration record cleaned up.

#### Limitations

The provider was simulated. Terminal failure paths, interrupted-session resumption and actual process-crash recovery require separate verification.

#### Next Step

Implement controlled session resumption from the last committed checkpoint.

### 2026-12-12 — Durable Session Resumption

#### Implementation

- Introduced interrupted-session reclamation with optimistic concurrency control.
- Implemented PinnedSessionProvider for restoring provider affinity.
- Extracted a shared execution loop for new and resumed sessions.
- Restored committed conversation history and remaining execution budget from PostgreSQL.

#### Verified Results

- All 163 automated tests passed.
- Persistent harness regression demonstration passed.
- Execution interrupted after the first committed checkpoint.
- Session restored using fresh runtime objects and database connections.
- Execution resumed from step 2.
- Original provider affinity and tool results preserved.
- Zero repeated Docker executions during recovery.
- One successful provider request during recovery.
- Final result verified and committed at session version 4.
- Total recovery experiment elapsed time: 4.71 seconds.

#### Limitations

Interruption was simulated using asyncio cancellation within the same Python process. Actual process termination, automatic dead-worker detection and distributed ownership remain unverified.

#### Next Step

Verify recovery after forced worker-process termination.

### 2026-12-13 — Actual Worker-Process Crash Recovery

#### Objective

Verify durable agent recovery following abrupt operating-system process termination.

#### Verified Results

- Original Python worker PID: 35160.
- Original worker forcibly terminated with exit code 1.
- PostgreSQL checkpoint survived process termination.
- Independent recovery worker PID: 6748.
- Recovery worker completed with exit code 0.
- Execution resumed from the second agent step.
- Original provider affinity and committed conversation history preserved.
- Zero repeated Docker executions.
- One successful simulated provider request during recovery.
- Final session version: 4.
- Final result: verified sum of 5050.
- Total experiment duration: 7.52 seconds.
- Demonstration record cleaned up.

#### Engineering Concepts

- Cross-process durable execution.
- Controlled fault injection.
- Process orchestration.
- Checkpoint-based recovery.
- Crash consistency at committed recovery boundaries.

#### Limitations

The provider was simulated. Recovery was manually orchestrated after a known committed checkpoint. Automatic dead-worker detection, orphaned sandbox recovery and uncertain tool-side effects remain pending.

#### Next Step

Add persistence-specific automated regression tests and verify terminal failure handling before closing Phase 5.

### 2026-12-13 — Persistence Integration Tests and Phase 5 Completion

#### Implementation

- Added eight PostgreSQL-backed integration tests.
- Introduced opt-in integration testing using the RUN_DB_TESTS environment variable.
- Preserved infrastructure-independent regression testing.

#### Verified Results

- Full test suite: 171 passed.
- Default test suite: 163 passed, 8 skipped.
- Terminal session outcomes verified.
- Execution budget exhaustion verified.
- Provider failure before and after checkpoint creation verified.
- Execution interruption preserves committed progress.

#### Phase 5 Status

Durable execution and checkpoint-based cross-process recovery baseline completed.

#### Remaining Limitations

Automatic dead-worker detection, distributed ownership, orphaned sandbox recovery and exactly-once external side effects remain unresolved.

#### Next Phase

Redis-backed scheduling, worker leases, heartbeats, fencing tokens and automatic crash recovery.


## Phase 6 — Redis delivery and worker recovery (13 December)

### 2026-12-13 — Redis Infrastructure Verification

#### Implementation

- Added Redis infrastructure using Docker Compose.
- Configured AOF persistence and a persistent Docker volume.
- Integrated the asynchronous Redis Python client.
- Introduced atomic conditional key acquisition and TTL-based expiration.

#### Verified Results

- Redis 7.4.12 connectivity successful.
- Key-value storage verified.
- Conflicting key acquisition rejected.
- Key expiration observed after 5.04 seconds.
- Expired key successfully acquired by another worker.
- AOF enabled.
- Demonstration keys cleaned up.
- All 171 automated tests passed.

#### Limitations

Complete lease management, ownership-safe renewal, fencing and Redis crash durability remain unverified.

#### Next Step

Redis Streams, consumer groups, acknowledgments and job reclamation.

### 2026-12-13 — Redis Streams and Reliable Job Delivery

#### Implementation

- Introduced Redis Streams and consumer groups.
- Implemented acknowledgment-based job delivery.
- Inspected the Pending Entries List (PEL).
- Implemented idle pending-message reclamation using XAUTOCLAIM.

#### Verified Results

- Three jobs published and acknowledged.
- Unacknowledged job preserved after simulated consumer interruption.
- Pending job successfully reclaimed by another consumer.
- Duplicate delivery independently observed.
- Consumer ownership transferred successfully.
- Zero remaining pending jobs.
- Stream history preserved after acknowledgment.
- Demonstration stream cleaned up.
- All 171 automated tests passed.

#### Limitations

Consumer interruption was simulated. Pending-message reclamation does not yet establish safe execution ownership or automatic worker-crash recovery.

#### Next Step

Implement a reusable RedisJobQueue abstraction.


### 2026-12-13 — Redis Job Queue Abstraction

#### Implementation

- Introduced RedisJobQueue with publishing, receiving, acknowledgment and reclamation operations.
- Introduced immutable Job objects.
- Implemented idempotent consumer group initialization.
- Added cursor-based pending-message scanning and queue metrics.

#### Verified Results

- Three jobs successfully published and acknowledged.
- Abandoned job reclaimed successfully.
- Repeated acknowledgment handled correctly.
- Zero remaining pending jobs.
- Demonstration stream cleaned up.
- All 171 regression tests passed.

#### Next Step

Implement expiring execution leases, ownership-safe renewal and release.

### 2026-12-13 — Redis Lease Management

#### Implementation

- Implemented RedisLeaseManager.
- Added atomic lease acquisition using SET NX PX.
- Introduced unique acquisition tokens.
- Implemented ownership-checked renewal and release using Lua scripts.

#### Verified Results

- Exactly one worker acquired the lease during concurrent acquisition.
- Lease TTL successfully renewed from 4406 ms to 4981 ms.
- Expired lease acquired by a replacement worker.
- Stale renewal and release attempts rejected.
- Same-worker stale acquisition tokens rejected.
- Final lease cleanup successful.
- All 171 automated tests passed.

#### Next Step

Implement automatic lease heartbeats and execution cancellation upon ownership loss.

### 2026-12-13 — Automatic Heartbeats and Lease Supervision

#### Implementation

- Introduced concurrent execution and heartbeat tasks.
- Implemented automatic lease renewal.
- Added fail-closed ownership-loss detection.
- Implemented cooperative execution cancellation.
- Added heartbeat configuration validation and child-task cleanup.

#### Verified Results

- Execution continued beyond the original three-second lease TTL.
- Automatic renewal maintained ownership during 3.52 seconds of execution.
- Competing acquisition rejected.
- Ownership loss detected in 505.42 ms during controlled lease revocation.
- Running operation cancelled successfully.
- Replacement worker ownership preserved.
- All 171 automated tests passed.

#### Limitations

Cancellation remains cooperative. Heartbeats do not independently guarantee worker health or prevent stale database writes. Actual worker-crash detection and recovery remain pending.

#### Next Step

Implement fencing tokens to reject stale ownership generations at the database level.


### 2026-12-13 — Database Fencing and Ownership Protection

#### Implementation

- Introduced monotonically increasing fencing tokens in PostgreSQL.
- Added versioned database migration 002.
- Implemented atomic execution ownership claims.
- Enforced fencing on checkpoint and provider failure updates.
- Prevented legacy recovery from bypassing fenced ownership.

#### Verified Results

- Exactly one competing execution claim succeeded.
- Ownership generation advanced from token 1 to token 2.
- Previously committed progress preserved.
- Stale writes rejected even with the correct session version.
- Stale provider failure updates rejected.
- Legacy execution bypass rejected.
- Completed sessions protected.
- All 171 automated tests passed in 12.95 seconds.

#### Next Step

Integrate Redis job delivery, leases, heartbeats, fenced ownership and persistent agent execution into a unified worker.

### 2026-12-13 — Persistent Worker Integration

#### Implementation

- Integrated Redis job delivery with persistent agent execution.
- Combined execution leases, heartbeat supervision and database fencing.
- Implemented acknowledgment after durable terminal-state commitment.
- Added completed-session duplicate-delivery protection.
- Preserved compatibility with legacy persistent execution.

#### Verified Results

- Competing worker acquisition rejected.
- Interrupted execution preserved its committed checkpoint.
- Unfinished job remained pending.
- Replacement worker acquired fencing token 2.
- Execution resumed without repeating the Docker computation.
- Duplicate job acknowledged without re-execution.
- Zero remaining pending jobs.
- All 171 automated tests passed.

#### Limitations

Recovery was manually triggered following cooperative interruption. Automatic job consumption and recovery after abrupt worker termination remain pending.

#### Next Step

Implement the automatic worker consumption and recovery loop.


### 2026-12-13 — Automatic Worker Consumption and Recovery

#### Implementation

- Implemented continuous worker consumption loop.
- Integrated automatic pending-job reclamation.
- Added error backoff and graceful shutdown.
- Combined new-job execution and recovery within the same worker lifecycle.

#### Verified Results

- Interrupted session automatically discovered and recovered.
- Recovery observation duration: 200.78 ms.
- Zero repeated Docker computations during recovery.
- New session automatically consumed following recovery.
- Worker remained operational after recovery.
- Zero remaining pending jobs or execution leases.
- Graceful worker shutdown successful.
- All 171 automated tests passed.

#### Limitations

The original execution was interrupted cooperatively, allowing its lease to be released. Automatic recovery after abrupt process termination remains unverified.

#### Next Step

Verify automatic cross-process recovery following forced worker termination and Redis lease expiration.

### 2026-12-13 — Automatic Cross-Process Crash Recovery

#### Verified Results

- Original worker PID: 3520.
- Original worker forcibly terminated with exit code 1.
- Recovery worker PID: 16820.
- Recovery worker completed with exit code 0.
- Original lease survived abrupt termination.
- Remaining lease TTL before crash: 7466 ms.
- Automatic recovery worker correctly rejected acquisition attempts while the original lease remained valid.
- Ownership generation advanced from fencing token 1 to 2.
- Execution resumed from the last committed checkpoint.
- Zero repeated Docker executions.
- One successful simulated provider request during recovery.
- Final session version: 4.
- Final result verified: 5050.
- Crash-to-recovery-worker-exit duration: 8.34 seconds.
- Zero remaining pending jobs or execution leases.
- All 171 automated tests passed.

#### Limitations

The LLM provider was simulated. The crash occurred after a committed checkpoint and completed Docker execution. External side-effect idempotency, orphaned sandbox recovery and infrastructure-failure reconciliation remain separate concerns.

#### Next Step

Implement queue and database reconciliation.


### 2026-12-13 — Queue and Database Reconciliation

#### Implementation

- Introduced QueueReconciler.
- Implemented idempotent job publication using Redis Lua scripting.
- Added a Redis hash index for session-to-message mapping.
- Implemented keyset pagination for recoverable PostgreSQL sessions.

#### Verified Results

- Missing jobs repaired successfully.
- Concurrent reconciliation avoided duplicate publication.
- Deleted stream entries restored.
- Managed running sessions recovered.
- Terminal and unmanaged legacy sessions excluded.
- Deleted Redis stream and consumer group restored.
- Repaired jobs successfully delivered.
- All 171 automated tests passed.

#### Limitations

Periodic reconciliation, stream retention and index cleanup remain pending. Redis and PostgreSQL consistency is eventual rather than atomic.

#### Next Step

Implement periodic reconciliation and coordination integration tests before closing Phase 6.


### 2026-12-13 — Phase 6 Complete: Distributed Worker Coordination

#### Implementation

- Redis Streams and consumer groups.
- Reliable job delivery and acknowledgment.
- Execution leases and automatic heartbeats.
- Ownership-safe Redis Lua operations.
- PostgreSQL fencing tokens.
- Persistent worker execution.
- Automatic process-crash recovery.
- Idempotent job publication.
- Periodic queue reconciliation.

#### Verification

- Eight new coordination integration tests passed.
- Full regression suite passed.
- Verified recovery following actual worker process termination.
- Verified acknowledgment failure handling without repeated agent execution.
- Verified automatic repair of missing Redis jobs.

#### Remaining Limitations

- No exactly-once guarantee for external tool side effects.
- Resource limits remain process-local.
- Infrastructure high availability and orphaned sandbox recovery remain future improvements.

#### Next Phase

Phase 7 — Runtime service, FastAPI backend and React dashboard.


## Phase 7 — Runtime service, API and dashboard (13 December)

### 2026-12-13 — Shared Runtime Service

- Integrated workers, reconciliation, shared LLM gateway and sandbox pool into HarnessRuntime.
- Verified durable session submission and automatic missing-job repair.
- Completed two sessions using four simulated LLM requests and two Docker executions.
- Verified shared runtime metrics and graceful shutdown.
- Zero remaining pending jobs.
- All 179 automated tests passed.

Next: FastAPI application and lifespan management.


### 2026-12-13 — FastAPI and Application Lifespan

- Integrated FastAPI 0.168.0 and Uvicorn 0.56.0.
- Connected HarnessRuntime to the FastAPI lifespan.
- Verified automatic worker and reconciler startup.
- Implemented health and runtime metrics endpoints.
- Verified Swagger UI and OpenAPI schema generation.
- Verified graceful shutdown of runtime services and HTTP server.

Next: Session submission and retrieval endpoints with Pydantic validation.

### 2026-12-13 — Live LLM Execution Through HTTP

- Integrated general task submission with FastAPI and Pydantic validation.
- Verified session submission and retrieval using the simulated provider.
- Integrated the real Gemini provider into the shared runtime lifecycle.
- Successfully submitted a live agent task through HTTP.
- Gemini requested the calculate_sum tool with input 200.
- Docker returned the correct result of 20100.
- Two execution checkpoints committed successfully.
- Competing worker acquisition rejected.
- Session completed and Redis job acknowledged.

Next: Multi-provider API integration with Groq fallback.

### 2026-12-13 — Live Gemini HTTP Execution and Multi-Provider Runtime

- Verified real Gemini execution through FastAPI.
- Successfully executed Docker computation with input 200 and result 20100.
- Preserved provider-specific metadata in PostgreSQL.
- Completed two execution steps with zero provider failures or retries.
- Reported token usage: 311 input, 32 output, 343 total.
- Average provider latency: 829.74 ms.
- Database-recorded session duration: 3.27 seconds.
- Initialized both Gemini and Groq gateways within the shared runtime.
- All 179 automated tests passed.

Pending: Confirm completed Groq execution and HTTP-level failover.

Next: Session listing, filtering and pagination.

### 2026-12-13 — Session Listing and Cursor Pagination

- Implemented session summaries without retrieving full message histories.
- Added status filtering and bounded page sizes.
- Implemented cursor pagination using creation timestamps and UUID tie-breakers.
- Verified first-page and subsequent-page retrieval.
- Verified invalid filter and page-size rejection.
- All 179 automated tests passed.

Next: Durable session cancellation and active execution interruption.

### 2026-12-13 — Durable Session Cancellation

- Implemented session cancellation through the runtime service and HTTP API.
- Added PostgreSQL cancellation monitoring.
- Implemented cooperative execution interruption.
- Added optimistic concurrency conflict handling.
- Verified queued and running session cancellation.
- Verified idempotent repeated cancellation.
- Verified completed-session protection and HTTP 409 response.
- Three new cancellation tests passed.
- Full regression suite: 182 passing tests.

Next: Automated HTTP API testing.

### 2026-12-13 — Automated HTTP API Testing

- Introduced the application factory pattern.
- Separated HTTP routes using APIRouter.
- Implemented dependency injection for test runtimes.
- Added automated HTTP testing using FastAPI TestClient and AsyncMock.
- Verified request validation, session submission, retrieval, pagination, cancellation and error handling.
- All 10 API tests passed.
- Full regression suite: 192 passing tests.

Next: React dashboard and frontend integration.

### 2026-12-13 — Frontend Integration and Server-State Management

- Integrated React, Vite and Tailwind CSS.
- Connected the dashboard to FastAPI through a development proxy.
- Introduced TanStack Query for server-state management.
- Implemented automatic metrics and session polling.
- Implemented agent submission through the frontend.
- Verified successful session submission and completed-session display.
- Verified query caching through TanStack Query DevTools.
- Production build passed in 1.28 seconds.
- JavaScript bundle: 266.36 KB, 82.83 KB gzipped.

Next: Session inspection and execution history visualization.


### 2026-12-13 — Frontend Session Management

- Implemented session status filtering and cursor pagination controls.
- Introduced reusable SessionsTable component.
- Integrated session cancellation using TanStack Query mutations.
- Implemented query invalidation following cancellation.
- Verified frontend status filtering.
- Verified cancellation of an active Gemini session after two committed execution steps.
- Previously committed tool results preserved following cancellation.
- Cancellation state displayed correctly in the session inspector.

Next: Provider and infrastructure observability dashboard.

### 2026-12-13 — Infrastructure Observability Dashboard

- Integrated Recharts for provider and infrastructure visualization.
- Visualized provider latency, token consumption and request outcomes.
- Added sandbox utilization, worker availability and Redis delivery metrics.
- Observed 22 successful Gemini requests with zero failures or retries.
- Observed 18 successful Docker executions.
- Recorded 7536 reported tokens and 734.62 ms average provider latency.
- Production build passed in 1.50 seconds.
- ESLint passed.
- Gzipped JavaScript bundle: 85.19 KB.

Next: Integrated 100-session benchmarking and fault-injection experiments.


```bash
RUN_DB_TESTS=1 RUN_COORD_TESTS=1 python -m pytest -q
```


## Phase 8 — First integrated load and chaos tests (15 December)

### 2026-12-15 — Integrated 100-Session Benchmark

#### Configuration

- 100 outstanding logical agent sessions.
- 10 persistent workers.
- Provider concurrency: 5.
- Sandbox concurrency: 2.
- Deterministic simulated provider.
- Real PostgreSQL, Redis and Docker.

#### Verified Results

- 100/100 independently verified session results.
- 200 successful simulated provider requests.
- 100 successful Docker executions.
- Submission duration: 1.162 seconds.
- Total benchmark duration: 83.908 seconds.
- Throughput: 1.192 sessions/second.
- Mean latency: 47.114 seconds.
- P50: 47.895 seconds.
- P95: 79.441 seconds.
- P99: 82.191 seconds.
- Peak traced Python memory: 21.683 MiB.
- All configured concurrency limits respected.
- Zero unexpected ownership changes.
- Zero pending jobs or remaining execution leases.

#### Investigation

The initial 100-session run failed its fencing-token assertion despite all sessions reaching completed state. A subsequent instrumented run passed all assertions. The original ownership anomaly remains unexplained and was not reproduced.

#### Limitations

Provider responses were simulated. Memory measurements represent traced Python allocations rather than total host memory. Results are from individual benchmark runs.

#### Next Step

Compare sandbox concurrency configurations and conduct worker-crash testing under load.

### 2026-12-15 — Sandbox Concurrency Performance Experiment

Increased sandbox concurrency from 2 to 4 while retaining 100 logical sessions, 10 persistent workers, and provider concurrency of 5.

#### Results

- 100/100 independently verified session results.
- 200 simulated provider requests.
- 100 successful Docker executions.
- Total duration reduced from 83.908s to 74.882s.
- Throughput increased from 1.192 to 1.335 sessions/second, approximately 12.05%.
- Mean latency reduced from 47.114s to 40.713s.
- P95 latency reduced from 79.441s to 70.255s.
- Peak traced Python allocations: 21.568 MiB.
- Peak observed running sessions: 10.
- Peak provider concurrency: 5.
- Peak occupied sandbox slots: 4.
- Zero remaining pending jobs or execution leases.
- All benchmark assertions passed.

#### Engineering Observations

Increasing sandbox capacity improved observed throughput but did not produce proportional scaling. Other resource bottlenecks remain possible. Results represent individual benchmark runs, and total host memory was not measured.

Next: Worker process-crash recovery under concurrent workload.

### 2026-12-15 — Process-Crash Recovery Under Concurrent Load

Implemented a chaos benchmark supervisor and independent crash-worker process to validate automatic recovery under concurrent workloads.

#### Verified Results

- Both 10-session and 100-session chaos benchmarks passed.
- Abruptly terminated an independent worker process after its first committed execution checkpoint.
- All 100 session results independently verified.
- Recovery latency: 5.156 seconds for 10 sessions and 5.901 seconds for 100 sessions.
- Post-crash 100-session workload completed in 60.157 seconds.
- Victim fencing token advanced from 1 to 2.
- Victim database version advanced from 2 to 4.
- Original committed execution history preserved.
- 100 total successful Docker executions: one original victim execution and 99 survivor executions.
- 199 simulated provider calls by the surviving runtime.
- Zero repeated committed tool executions.
- Zero lost sessions, pending deliveries or remaining execution leases.
- Peak survivor provider concurrency: 5.
- Peak survivor sandbox occupancy: 4.
- Docker cleanup verified following the smoke test.
- Full regression suite: 192 tests passed in 16.82 seconds.

#### Limitations

The provider was simulated. The process was terminated after a committed checkpoint, not during Docker execution or an uncommitted external side effect. Exactly-once external execution is not guaranteed. The earlier intermittent fencing anomaly remains unresolved.

Next: Integrated live provider and failover validation.

### 2026-12-15 — Integrated Live Groq Validation

- Reversed provider priority to select Groq as the primary provider.
- Verified real Groq execution through FastAPI, persistent workers, Redis, PostgreSQL, Docker and the React dashboard.
- Successfully executed calculate_sum(750), returning 281625.
- Completed two committed execution steps.
- Fencing token: 1; database version: 3.
- Two successful provider requests with zero failures or retries.
- Reported token usage: 523 tokens.
- Average provider latency: 678.42 ms.
- Zero pending Redis deliveries and active sandbox executions.

Both Gemini and Groq are now independently verified through the integrated application.

Next: Controlled primary-provider failure and automatic fallback validation.

### 2026-12-15 — Integrated Provider Failover

- Introduced a temporary fault-injected primary provider returning retryable HTTP 503 errors.
- Submitted an agent session through the FastAPI endpoint.
- Verified three failed primary attempts and two retries.
- Verified automatic fallback to real Gemini.
- Gemini completed two successful requests with zero failures or retries.
- Reported token usage: 326 tokens.
- Average Gemini provider latency: 1025.59 ms.
- One successful Docker execution.
- Zero pending Redis deliveries or active sandbox executions.
- No Groq requests were required.

This experiment verifies controlled primary-provider failure and automatic fallback through the integrated persistent runtime, rather than an actual provider outage.

Final persisted-result verification and post-cleanup regression testing remain pending.

## Phase 9 — Versioned agent profiles (16–17 December)

### 2026-12-16 — Agent Profile Abstraction

- Implemented immutable AgentProfile configurations.
- Implemented AgentProfileRegistry using composite name/version keys.
- Added support for multiple agent types and profile versions.
- Introduced factory-based creation of independent tool registries.
- Added duplicate registration and unknown profile validation.
- All 10 new tests passed.
- Full regression suite increased from 192 to 202 passing tests.
- Reorganized the frontend dashboard into dedicated components, hooks and utility modules.

Agent profiles are currently independent of the persistent runtime.

Next: Register the calculator as the first official agent profile and remove the production application's dependency on example code.

### 2026-12-16 — Built-in Agent Profiles

- Created a dedicated agents package for application-specific configurations.
- Implemented the calculator agent profile and tool registry factory.
- Introduced centralized registration of built-in agent profiles.
- Removed the API's dependency on example code for tool registry creation.
- Preserved independent tool registries for individual sessions.
- All four new profile tests passed.
- Full regression suite: 206 passing tests.

Next: Persist agent profile identity and version in PostgreSQL.


### 2026-12-16 — Agent Profile Database Migration

- Added migration 003_agent_profiles.sql.
- Introduced agent_type and agent_version columns.
- Added database constraints for valid profile identities and positive versions.
- Preserved backward compatibility using calculator v1 as the default.
- Verified successful migration and migration-runner idempotency.
- All 206 regression tests passed.

Next: Integrate profile persistence into SessionRepository.

### 2026-12-16 — Agent Profile Persistence

- Extended SessionRepository to persist agent_type and agent_version.
- Preserved calculator v1 as the backward-compatible default.
- Added profile identity and version validation.
- Included profile information in session listings.
- Verified profile identity survives execution ownership claims.
- Added five parametrized test cases.
- Full regression suite: 211 passing tests.

Next: Dynamic worker profile selection.

### 2026-12-16 — Dynamic Worker Profile Selection

- Integrated AgentProfileRegistry into HarnessRuntime and PersistentWorker.
- Workers resolve tool registries using persisted agent identity and version.
- Preserved backward compatibility with existing calculator benchmarks.
- Prevented silent fallback to an unrelated profile.
- Added six tests covering profile resolution, version selection, registry independence and invalid configurations.
- Full regression suite: 217 passing tests.

Next: Profile-aware session submission and API integration.


### 2026-12-16 — Profile-Aware Session Admission

- Integrated agent profile validation into HarnessRuntime.submit().
- Rejected unknown agent identities and versions before database insertion or Redis publication.
- Added support for profile-specific default instructions.
- Preserved explicit instructions and legacy calculator compatibility.
- Added six automated tests.
- Full regression suite: 223 passing tests.

Next: Expose agent profile discovery and selection through FastAPI.


### 2026-12-16 — Profile-Aware API Integration

- Implemented GET /profiles for dynamic agent discovery.
- Extended POST /sessions to accept agent identity and version.
- Exposed persisted profile information in session listings.
- Verified HTTP 422 rejection of unknown profiles.
- Verified profile-specific default instructions.
- Updated existing API test expectations for the extended contract.
- Full regression suite: 223 passing tests.

#### Live Execution Bug and Resolution

- Encountered NotImplementedError during Docker tool execution when running FastAPI with Uvicorn reload enabled on Windows.
- The LLM independently calculated the correct answer despite tool failure, highlighting the distinction between execution completion and tool success.
- Restarted Uvicorn without reload.
- Subsequent Docker execution succeeded with exit code 0.
- Independently confirmed the correct result of 180300.
- Completed two successful Gemini requests using 330 reported tokens.
- Persisted calculator v1, two completed steps, fencing token 1 and database version 3.
- Session duration: 10.09 seconds.
- Zero pending Redis deliveries or active sandbox executions.

The successful restart supports the suspected Windows asyncio subprocess compatibility issue; the exact event-loop type was not independently confirmed.

Next: Dedicated API profile tests and frontend integration.

### 2026-12-16 to 17 — Profile discovery and dashboard integration

Expanded on the prior profile admission and HTTP work: the asynchronous frontend fetches available profiles from GET /profiles, allows choosing a name/version and uses the profile's default instructions when the optional instructions field is blank. Explicitly selected calculator v1 completed a live Docker-backed sum of 0..600 (180300), and unknown profiles were rejected with HTTP 422. A reported checkpoint reached 218 passing tests and a later collection reported 228 tests. These are historical checkpoints, not the final regression baseline.

### 2026-12-17 — Academic research agent v1

Added research v1 with an async academic search tool adapting useful concepts from my earlier Research-Agent project. Crossref and arXiv retrieval normalize paper metadata, DOI/URL, abstract and source provenance, deduplicate results, bound abstract sizes and tolerate individual source failures. Per-source request pacing limits bursts.

**Evidence:** The academic search demo returned real metadata. Offline academic-search tests and live source retrieval passed; a full regression run reported 241 passing tests. Five research-profile tests subsequently passed. The profile appeared in the dashboard automatically.

A failed research experiment revealed two different problems:
- A multi-search history exceeded the local estimated-token admission limit; the recorded tool-result lengths totaled 16,630 characters before other messages and schemas.
- A separate session was inadvertently submitted as calculator v1 and could not execute search_papers. Explicitly selecting research v1 fixed the mismatch; a single-search research run completed with three retrieved source links in two steps.

These were not evidence of a model context-window limit. The immediate budget was the runtime's local reservation/admission policy.

### 2026-12-17 — Non-destructive research context compaction

**Decision:** Keep complete persisted evidence and create a separate, model-facing projection. Compact JSON serialization and progressively truncate abstracts only when needed, preserving paper identities, URLs, tool-call relationships and provider metadata. If the request cannot fit the configured estimate, return a structured budget error rather than silently omit arbitrary history.

**Regression:** Six context-budget unit tests passed, but two persistent-harness provider-failure tests failed because the original try/except ProviderError handler was removed during integration. Restoring error persistence around both context preparation and model completion fixed the failures. The user confirmed the complete regression suite passed again (expected 252 tests).

**Live evidence:**
- Session af244348-aef7-40eb-865d-575158e0e33c, research v1, Gemini.
- Three search calls, three papers per search, nine unique retrieved URLs.
- Step four: estimated request size fell from 7,121 to 5,698 tokens (1,423 saved, approximately 20% reduction), within the configured 6,000-token budget.
- A transient provider HTTP 503 was retried; the session completed in four steps, final version 5 and fencing token 1. Result status was finished, not verified.
- All nine report citation URLs matched retrieved evidence. Two original tool-log payloads available for comparison matched the persisted JSON exactly; raw persisted result sizes were 5,573, 5,928 and 4,641 characters.

**Limits:** The estimate includes an output allowance and is not an exact tokenizer count. Compaction is scoped to research v1 and the current local budget; it has not been tested across every provider/history shape. Matching URLs does not establish that the evidence supports the corresponding claims or that a paper is peer-reviewed. Deterministic citation checking remains the next research feature.

### 2026-12-17 — Orphaned Redis job handling

**Problem:** During the research run, a different Redis entry (1797505255440-0) was repeatedly reclaimed and failed with RuntimeError. XRANGE identified its session UUID; the session endpoint returned not found. XPENDING showed one stuck job. Adding exception traceback logging located the missing-session exception in runtime/worker.py.

**Fix:** Treat a successful database lookup returning no record as an orphan rather than a retryable execution failure. Independently recheck durable state before acknowledgment, confirm lease ownership on the orphan path, and release the lease safely. A database exception or an existing unfinished session does not authorize acknowledgment. This relies on publication after durable session creation and non-reuse of session UUIDs.

**Evidence:** Five regression cases were added: orphan acknowledgment/no execution, failure on either database lookup, unfinished session preservation and lost lease. The user reported the full suite passed (expected 257 tests; the final exact count was not printed in the supplied output). After restarting the real service, the stuck job was reclaimed, logged as orphaned and acknowledged. Redis XPENDING showed 0. No manual queue clearing was necessary.

**Remaining gap:** This deliberately handles confirmed missing sessions, not every poison-message class. Bounded redelivery/dead-letter handling for other persistent execution failures is still a potential hardening feature.

## Phase 10 — Research quality and release hardening (17–20 December)

### 2026-12-17 to 19 — Citation provenance validation and dashboard reports

**Goal:** Make research results inspectable and distinguish a sourced report from an unsourced model answer.

I added a deterministic citation checker in `research/citations.py`. It walks the persisted assistant tool calls and associated tool results, accepts URLs only from recognized successful retrieval tools, and compares those exact URLs with URLs appearing in the output. It reports matched, unknown and retrieved counts, and statuses for passed, missing citations, no retrieved sources or unknown sources. URL cleanup preserves known exact URLs and handles trailing prose/Markdown punctuation.

I exposed the validation results in the dashboard, with the explicit qualification that this checks provenance, not independent scientific accuracy. A live research v1 report returned two retrieved and matched source URLs with no unknown URLs. An earlier session stopped after Gemini HTTP 503 errors, while later sessions completed; model call failure is reported independently from infrastructure health.

**UI issue and resolution:** Raw Markdown headings, table syntax and source links originally displayed as plain text. The research report component was updated to render Markdown (including GFM), disable raw HTML and remote image embedding, and provide safe link behavior. The dashboard presents provider error rates separately from worker and coordination health. React hook lint issues in dialog focus and metric history were corrected; lint and production build checks passed at that stage.

**Limit:** The validator does not establish whether a cited paper supports the statement, whether the publication is peer-reviewed, or whether the model understood the source.

### 2026-12-17 to 19 — General web search and research v2

**Goal:** The academic-only agent was limited for technical documentation, current information and nonacademic evidence. Reuse useful ideas from the earlier Research-Agent project without importing its full MCP/browser architecture.

**Decision:** Added a bounded asynchronous Tavily search client using a fixed API endpoint and normalized tool responses. Web evidence includes title, URL, retrieved snippet, source metadata and truncation indicators; search output is capped and structured errors remain visible. The academic and web tools use shared async client lifecycle management.

Registered research v2 alongside v1. The new profile preserves scholarly search while adding general search and instructions to compare evidence, prioritize primary sources, distinguish snippets/abstracts from complete documents, and avoid fabricated citations.

**Evidence:**
- Live web search demo returned three results for Redis Streams consumer recovery, including Redis documentation. No LLM was required for the tool demo.
- All 288 regression tests passed at an intermediate context and web tooling checkpoint.
- Five web-research profile tests passed after adding the missing profile factory import; full regression suite reached 293.
- The live `GET /profiles` response listed calculator v1, research v1 and research v2.
- A real Gemini research v2 session used scholarly and general web retrieval, completed in three steps and generated a structured comparison of failure recovery in model systems and Redis consumer-group processing. Citation validation passed: six retrieved URLs, four matched URLs, zero unknown.

**Limit:** Some returned web sources were secondary sources. Link provenance does not establish source authority or factual correctness. Search remains subject to external API availability, quotas and result relevance.

### 2026-12-19 — Query-focused source extraction and research v3

**Goal:** Search snippets and paper abstracts may not contain enough evidence to support a useful technical report.

Added `AsyncPageFetch` using the fixed Tavily extraction endpoint rather than allowing the runtime to fetch an arbitrary model-supplied network destination. The tool requests query-focused selected passages, with bounded response size, content length, concurrency and timeouts. It requires returned content to correspond to the requested URL and applies preliminary public-URL checks. These checks are defense in depth, not a complete SSRF guarantee.

Research v3 extends v2 with `fetch_source`, instructs the model to fetch selectively, disclose incomplete evidence, and avoid claiming to have read a full document when only passages were retrieved. Context projection accounts for web snippets and extracted source text as well as academic abstracts; persisted tool messages are preserved intact while model-facing text may be compacted.

**Evidence:**
- Live source-extraction demo returned a query-focused extract from Redis's XAUTOCLAIM documentation.
- Full backend regression suite reached 306 passing tests after extraction work.
- The profile registry exposed research v3 in addition to the existing versions.
- Live research v3 execution searched two Redis sources, extracted an authorized documentation URL, and generated a report in three steps; citation validation passed. A separate earlier v3 session hit repeated HTTP 503 failures, which were persisted as a terminal provider error rather than being misclassified as a successful report.

**Security boundary:** Retrieved text remains untrusted and must never be treated as execution instructions. The profile uses supported read-only research tools; it does not browse arbitrary authenticated sites or execute page scripts.

### 2026-12-19 to 20 — Research source authorization and evidence exports

A URL that passes a basic public URL check is not automatically authorized for an agent to retrieve. Introduced `research/source_policy.py`: `fetch_source` is allowed only for an exact URL associated with a previously successful search tool result in the session's persisted history. The persistent harness rejects unrecognized or invalid requests before making an extraction call and returns a structured tool error. Both accepted and rejected tool calls receive a committed tool response so assistant/tool history remains coherent.

Regression tests cover allowed URLs, unknown/user-only URLs, and failed retrieval evidence; initially a rejected tool response was not appended after a control-flow change. Correcting the tool-loop indentation restored the expected transcript and the tests passed.

The frontend was extended with Markdown copy/download and a print-oriented export. Research reports carry session ID, profile version, provider, outcome, steps, matched/unknown citation counts and a provenance-only disclaimer. A user-visible export of a completed research v3 report demonstrated the metadata format. Independent final PDF/print layout verification remains separate from the backend evidence.

### 2026-12-19 to 20 — Lightweight research evaluation

**Goal:** Collect reproducible integrity checks on actual research outputs instead of judging their quality only by appearance.

Added `benchmarks/research_eval.py` for saved sessions. It checks completed execution, a successful report outcome, presence of output and citation provenance, and distinguishes citations detected in the report body from citations confined to the source list. Claim accuracy explicitly requires evidence review. Five evaluator tests passed; one run outside the virtual environment produced a pytest configuration warning rather than a test failure.

**Live test:** The task asked how AI tools affect human cognitive abilities. Research v3 completed with four matching citation URLs and no unknown citations. The first evaluation reported seven retrieved sources and zero detected in-body matched URLs. After strengthening instructions for inline evidence links and qualifying claims, a second completed session retrieved eight sources and again matched four with zero unknown, but still had no matched URLs in the body. The model used ordinary textual references rather than inline URLs.

**Lesson:** A clear system instruction does not guarantee model compliance. Citation existence and report completion can be tested deterministically, but factual grounding and evidence quality need further evaluation. We retained the inline-citation warning instead of silently rewriting citations or marking scientific claims as verified.

Raw saved session JSON contains extensive messages, tool results and user task text. Keep private/raw research captures out of version control; retain sanitized aggregate results where appropriate.

### 2026-12-20 — Tool-call budgets and durable failure handling

**Goal:** Prevent a model from issuing unbounded tool batches even when the number of model steps is limited.

Added response and session tool-call budgets to the persistent harness: up to four tool calls per model response and twelve committed requested tool calls per session. A terminal model answer with no tool calls can still finish after the budget is used. If a new tool-call batch exceeds the allowed budget, the runtime does not execute any member of that batch or persist an unmatched assistant tool-call request. It commits a structured `tool_budget_exceeded` terminal outcome instead.

Updated the repository's checkpoint outcome mapping to persist this as a failed session. Automated tests cover oversized batches, aggregate exhaustion, exact limits and final answers after exhaustion. A subsequent PostgreSQL integration test verified that the failed state and result are committed and can be read back.

**Limit:** A session budget counts requests in committed history; work interrupted before its checkpoint may be attempted again. This is not an exactly-once execution or cost guarantee.

### 2026-12-20 — Bounded execution ownership claims

**Problem:** Repeated recovery of a permanently invalid session can continually reclaim a job without making progress. Orphan acknowledgment alone does not handle a persistent configuration error or a session repeatedly failing outside its execution loop.

**Decision:** Bound successful ownership claims to four generations in the persistent worker. Establish the new database ownership before constructing the registry or provider. Confirm the Redis lease before and after the claim. If the newly acquired fencing token exceeds four, durably terminate the session with `execution_claim_limit_exceeded`, preserving its previous messages and step count.

Added a dedicated repository operation constrained by expected version, completed steps, fencing token and running status. Stale ownership cannot use this terminal transition. The limit counts ownership generations, not simply failed attempts, and is not a dead-letter queue or an overall deadline. Failures before a durable claim may still be retried.

**Regression and fix:** Initially the worker tried to read `claimed` before calling `claim_execution()`, producing an undefined-name diagnostic. The execution order was corrected to claim ownership first, then enforce the limit, then construct the provider and registry. Mock checks allowed claims one through four and stopped the fifth before model or tool execution. Real PostgreSQL tests verified failure persistence, stale-fence rejection, history preservation and prevention of subsequent terminal-session claims.

**Evidence:** The complete reported regression suite reached **339 passing tests**, including the execution-claim and tool-budget database tests. No release was made on that basis alone; integrated workloads still had to be rerun.

## Phase 11 — Final release validation and investigations (20 December)

### Initial release benchmark failures

The initial 100-session integrated and chaos runs were executed without Uvicorn; each benchmark constructs its own runtime using real local services and a deterministic model provider.

- Load run: 80 completed, one failed, 11 queued and eight running when the terminal-state assertion aborted the run.
- Chaos run: the intended crash victim recovered in 4.879 s, from fencing token 1 to 2 and database version 2 to 4. The broader workload later aborted after an unexpected terminal result.
- Both logs contained sessions exceeding the ownership claim cap (fencing token 6). The chaos log also contained `KeyError: 'gemini'` while looking up a provider in a runtime configured only with the simulated `benchmark` gateway.
- Docker cleanup was reported clean.

We did not disable the execution claim limit or relax the fencing assertions. The controls exposed a real coordination/isolation issue.

### Workload isolation investigation and fix

The benchmark scripts already use distinct Redis stream and lease prefixes. Investigation of `QueueReconciler` and `SessionRepository.list_recoverable_session_ids()` revealed that the database query selects every eligible queued or managed running session in the connected PostgreSQL database without a workload scope. A different Redis prefix therefore does not by itself isolate recoverable database sessions.

This can cause a benchmark reconciler to publish application sessions into a benchmark queue even when the application API is stopped. A session pinned to Gemini cannot be resumed by the benchmark-only gateway. If independent runtimes are active with different lease namespaces against the same recoverable database, separate Redis leases do not guarantee one global owner.

**Fix for the local release:** stop Uvicorn, create a fresh dedicated PostgreSQL database for each benchmark, apply the three migrations (sessions, fencing token, agent profiles), and select that database through `HARNESS_DB_NAME`. The integrated benchmark includes a preflight guard rejecting a database containing unfinished managed sessions. Keep the unique Redis namespaces and the ownership claim cap. No original application sessions or Redis keys were deleted.

This resolved the observed cross-provider workload contamination. It does not implement a multi-tenant database ownership model; runtime deployments must scope database and coordination infrastructure consistently.

### Isolated chaos benchmark — passed

The isolated 100-session chaos run passed all assertions. One independent worker process was terminated after its first durable tool-result checkpoint, while the surviving runtime continued processing other work.

| Metric | Measured result |
| --- | ---: |
| Submitted sessions | 100 |
| Verified sessions | 100 |
| Worker processes deliberately terminated | 1 |
| Victim recovery time | 6.557334 s |
| Post-crash workload time | 54.279597 s |
| Fencing token, before -> after | 1 -> 2 |
| Checkpoint version, before -> after | 2 -> 4 |
| Original victim Docker executions | 1 |
| Surviving runtime Docker executions | 99 |
| Surviving runtime model calls | 199 |
| Repeated committed tool executions | 0 |
| Peak surviving provider concurrency | 5 |
| Peak surviving sandbox occupancy | 4 |
| Pending jobs / remaining leases | 0 / 0 |

The committed victim history was preserved, all results were verified and benchmark resource cleanup passed.

### Intermittent lease loss during isolated load testing

The first isolated integrated 100-session run completed every session but failed its stricter assertion that the fencing token should remain 1. Exactly seven sessions (the first seven submitted) had token 2 and version 4 rather than token 1 and version 3.

- 207 successful simulated provider attempts rather than 200.
- 100 successful Docker executions, seven cancelled sandbox executions.
- Seven worker lease-loss messages appeared just after the provider barrier opened.
- Zero pending jobs; all sessions reached completion, but the benchmark assertions did not all pass.

The lease TTL is 5 seconds with a 1-second heartbeat interval and a 0.75-second renewal timeout. On an unconfirmed renewal, heartbeat supervision cancels execution, preventing a stale worker from continuing. The exact reason for the seven failed lease confirmations (renewal timeout, lease expiry or scheduling/host delay) was not captured by the previous generic log.

Improved the worker logging to include the LeaseLostError reason and chained exception type. Reviewed Redis client configuration and the asyncio Docker executor; no obvious synchronous Docker `subprocess.run()` call was present. Did not change heartbeat timeouts, increase the claim cap or suppress the assertions.

A fresh isolated 10-session diagnostic run passed: ten verified sessions, 20 simulated provider requests, ten successful Docker executions, zero unexpected ownership transfers or cancellations, four peak sandbox slots, 12.54448 s elapsed, 0.797 sessions/s and 7.13 MiB peak traced allocations. All resources were cleaned.

### Final isolated integrated load benchmark — passed

A subsequent fresh 100-session run passed without ownership anomalies, cancelled sandbox execution or logged lease loss, ownership conflict or worker error.

| Metric | Measured result |
| --- | ---: |
| Submitted / verified sessions | 100 / 100 |
| Initial outstanding sessions | 100 |
| Configured workers / peak running sessions | 10 / 10 |
| Peak simulated provider concurrency | 5 |
| Configured / peak occupied sandbox slots | 4 / 4 |
| Submission time | 1.107694 s |
| Wall time | 65.530771 s |
| Throughput | 1.526001 sessions/s |
| Mean session latency | 35.513576 s |
| P50 | 35.124463 s |
| P95 | 62.261140 s |
| P99 | 65.110204 s |
| Maximum session latency | 65.189309 s |
| Successful simulated provider attempts | 200 / 200 |
| Successful Docker executions | 100 |
| Peak traced Python memory | 21.203863 MiB |
| Unexpected ownership transfers | 0 |
| Cancelled, rejected or errored sandbox executions | 0 |
| Pending jobs / remaining leases | 0 / 0 |

All expected sums, resource limits and cleanup assertions passed. The prior clean 15 December four-slot workload took 74.88 s; the final run took 65.53 s. These individual runs were not a controlled optimization experiment, so the difference cannot be attributed to a specific code improvement.

**Honest interpretation:** The local 100-outstanding-session infrastructure target is demonstrated, and the controlled post-checkpoint process-crash case is demonstrated at this scale. The intermittent lease-loss trigger is still unconfirmed; a clean run is not proof it cannot recur. The result does not demonstrate production capacity, 100 live parallel model calls, exactly-once external side effects or hostile-code safety.

The final runs and the 339-test report form the current release-candidate evidence. Final frontend regression checks, credential/artifact audit, documentation review and publication of the Git tag remain release tasks unless separately confirmed.

## Current design and release scope

- Generic execution engine with versioned calculator and research profiles rather than a single task-specific agent.
- Bounded application runtime, shared independent provider and sandbox admission controls, PostgreSQL transactional checkpoints, Redis Stream delivery/leases, heartbeat supervision, fencing and reconciliation.
- Research v3 uses academic and web search, provenance-restricted query-focused extraction, model-facing context compaction, deterministic URL provenance checks and report export.
- The job-discovery/application agent was explicitly deferred to avoid scope creep. Adaptive routing, cross-host quotas, arbitrary code security and semantic claim evaluation are future work, not v0.1.0 deliverables.
- Benchmark databases must be isolated from application databases. A normal application deployment is a single consistent database/Redis coordination domain.

### Interview revision notes

- A harness is runtime infrastructure, not the model. The model proposes actions; the runtime validates them, applies budgets and persists state.
- Schema validation rejects malformed or invalid tool arguments but does not provide authorization or sandbox security.
- Retry policy, concurrency limits and rate limits solve different problems. Every retry must respect quota admission; provider-reported usage can reconcile an estimated reservation.
- Session-start failover differs from mid-session migration. Provider-specific assistant and tool metadata must be preserved for valid continuation.
- A logical session is not an operating-system process or a Docker container. Model requests, worker tasks and sandbox slots are independently bounded.
- Redis Stream delivery acknowledgment answers whether work is finished; leases answer who owns execution. Fencing tokens protect the database from a stale owner. Optimistic versions protect competing state updates within an ownership generation.
- A transactional checkpoint is the recovery boundary. A side effect completed before a durable save can be replayed; external exactly-once semantics require tool-level idempotency or an appropriate transaction.
- Reconciliation repairs gaps between independent persistence and coordination systems. It must be scoped to the correct workload or it can recover unrelated sessions.
- Context projection preserves the durable evidence while shortening the model-facing version. Tool-call budgets, step limits and execution claim limits are distinct safeguards.
- Provider attempt metrics, infrastructure health and task correctness are different. URL provenance is not factual accuracy.
- Throughput measures verified sessions per unit wall time; latency is time per session. Tracemalloc measures traced Python allocations, not RSS or total Docker/host memory.
- Simulated-provider benchmarks make infrastructure behavior reproducible; live provider tests demonstrate actual API integration. Do not substitute one for the other.
- Passing unit tests does not establish integrated correctness. Record failed benchmark assertions and unresolved hypotheses, not just successful runs.

## References and further reading

These are references carried forward from the original journal, not newly verified external research.

- [Groq tool calling](https://console.groq.com/docs/tool-use)
- [Groq Python SDK](https://github.com/groq/groq-python)
- [JSON Schema validation in Python](https://python-jsonschema.readthedocs.io/)
- [Python unittest.mock](https://docs.python.org/3/library/unittest.mock.html)
- [Python time.perf_counter](https://docs.python.org/3/library/time.html#time.perf_counter)
- [Gemini OpenAI compatibility](https://ai.google.dev/gemini-api/docs/openai)
- [Gemini thought signatures](https://ai.google.dev/gemini-api/docs/thought-signatures)
- [Microsoft Test-NetConnection](https://learn.microsoft.com/powershell/module/nettcpip/test-netconnection)

## Journal maintenance convention

For each meaningful milestone, record the goal, decision, problem and investigation, resolution, evidence, limitations and next step. Preserve actual measurements and identify hypotheses as such. Never store credentials or unnecessary private session contents, and never claim an unexecuted test or release.
