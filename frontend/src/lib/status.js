import { plural } from "./format";

export const TONES = {
  ok: { text: "text-ok", bg: "bg-ok", hex: "#52d0a0" },
  run: { text: "text-run", bg: "bg-run", hex: "#6ba8ff" },
  wait: { text: "text-wait", bg: "bg-wait", hex: "#e6b566" },
  bad: { text: "text-bad", bg: "bg-bad", hex: "#ff7d7d" },
  idle: { text: "text-idle", bg: "bg-idle", hex: "#8a93a0" },
};

export const STATUS = {
  queued: { label: "Queued", tone: "wait" },
  assigned: { label: "Assigned", tone: "wait" },
  running: { label: "Running", tone: "run", live: true },
  verifying: { label: "Verifying", tone: "run", live: true },
  recovering: { label: "Recovering", tone: "wait", live: true },
  completed: { label: "Completed", tone: "ok" },
  failed: { label: "Failed", tone: "bad" },
  cancelled: { label: "Cancelled", tone: "idle" },
};

export const TERMINAL = ["completed", "failed", "cancelled"];

// Categorical colours for providers. Green and amber are left out on purpose,
// they mean "ok" and "waiting" everywhere else.
const PROVIDER_COLORS = ["#6ba8ff", "#c49bff", "#4dc9d6", "#ff9f7a", "#d6d36a"];

export function providerColor(name, names) {
  const index = Math.max(0, names.indexOf(name));
  return PROVIDER_COLORS[index % PROVIDER_COLORS.length];
}

/** Turns the raw /metrics payload into safe numbers the UI can rely on. */
export function normalizeMetrics(raw) {
  if (!raw) return null;

  const n = (v) => (Number.isFinite(v) ? v : 0);

  const providers = Object.entries(raw.gateways ?? {})
    .map(([name, g]) => ({
      name,
      attempts: n(g.total_attempts),
      successful: n(g.successful_attempts),
      failed: n(g.failed_attempts),
      retries: n(g.retries),
      latency:
        n(g.successful_attempts) > 0 && Number.isFinite(g.average_latency_ms)
          ? g.average_latency_ms
          : null,
      tokensIn: n(g.prompt_tokens),
      tokensOut: n(g.completion_tokens),
    }))
    .sort((a, b) => a.name.localeCompare(b.name));

  const s = raw.sandbox ?? {};
  const q = raw.queue ?? {};

  return {
    providers,
    workers: {
      running: n(raw.running_workers),
      configured: n(raw.configured_workers),
    },
    reconcilerRunning: Boolean(raw.reconciler_running),
    queue: { pending: n(q.pending_jobs), stream: n(q.stream_length) },
    sandbox: {
      active: n(s.active_executions),
      maxConcurrency: n(s.max_concurrency),
      waiting: n(s.waiting_executions),
      maxQueue: n(s.max_queue_size),
      completed: n(s.completed_executions),
      peak: n(s.peak_active_executions),
      cancelled: n(s.cancelled_executions),
    },
  };
}

/** A plain-language read on whether the runtime is fit to take work. */
export function deriveHealth(metrics, error) {
  if (!metrics) {
    return error
      ? {
          level: "offline",
          headline: "Can't reach the runtime",
          summary: error,
          issues: [
            "Check that the API is running and that the dev proxy points at it.",
          ],
          providerWarnings: [],
        }
      : {
          level: "connecting",
          headline: "Connecting to the runtime",
          summary: "Waiting for the first metrics snapshot.",
          issues: [],
          providerWarnings: [],
        };
  }

  const {
    workers,
    queue,
    sandbox,
    providers,
    reconcilerRunning,
  } = metrics;

  const issues = [];
  const providerWarnings = [];

  // Current infrastructure health

  if (error) {
    issues.push(
      "Metrics refresh failed. Showing the last available snapshot."
    );
  }

  if (workers.configured > 0 && workers.running === 0) {
    issues.push(
      "No workers are running, so no session can make progress."
    );
  } else if (workers.running < workers.configured) {
    const down = workers.configured - workers.running;

    issues.push(
      `${down} of ${workers.configured} workers ${
        down === 1 ? "is" : "are"
      } down. Capacity is reduced.`
    );
  }

  if (!reconcilerRunning) {
    issues.push(
      "The reconciler is stopped. Automatic repair of missing queue jobs is unavailable."
    );
  }

  if (
    sandbox.maxQueue > 0 &&
    sandbox.waiting >= sandbox.maxQueue
  ) {
    issues.push(
      "The sandbox queue is full. New code executions may be rejected."
    );
  }

  // Historical provider reliability

  const attempts = providers.reduce(
    (sum, p) => sum + p.attempts,
    0
  );

  const failed = providers.reduce(
    (sum, p) => sum + p.failed,
    0
  );

  if (attempts >= 5 && failed / attempts > 0.25) {
    providerWarnings.push(
      `${failed} of ${attempts} model attempts (${Math.round(
        (failed / attempts) * 100
      )}%) have failed since the runtime started.`
    );
  }

  const sentence = [
    `${workers.running} of ${workers.configured} ${
      workers.configured === 1
        ? "worker is"
        : "workers are"
    } running.`,

    `${plural(queue.pending, "job")} pending.`,

    sandbox.maxConcurrency > 0
      ? `The sandbox is using ${sandbox.active} of ${sandbox.maxConcurrency} slots.`
      : null,
  ]
    .filter(Boolean)
    .join(" ");

  if (workers.configured > 0 && workers.running === 0) {
    return {
      level: "critical",
      headline: "Runtime is not processing work",
      summary: sentence,
      issues,
      providerWarnings,
    };
  }

  if (issues.length) {
    return {
      level: "degraded",
      headline: "Runtime infrastructure is degraded",
      summary: sentence,
      issues,
      providerWarnings,
    };
  }

  return {
    level: "healthy",
    headline: "Runtime infrastructure is healthy",
    summary: sentence,
    issues,
    providerWarnings,
  };
}