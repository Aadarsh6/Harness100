import { useState } from "react";

const MAX_SAMPLES = 150;

export function useMetricsHistory(metrics, updatedAt) {
  const [samples, setSamples] = useState([]);
  const [lastUpdatedAt, setLastUpdatedAt] = useState(0);

  if (metrics && updatedAt && updatedAt !== lastUpdatedAt) {
    setLastUpdatedAt(updatedAt);

    const gateways = {};

    for (const p of metrics.providers) {
      gateways[p.name] = {
        attempts: p.attempts,
        failed: p.failed,
        latency: p.latency,
        tokensIn: p.tokensIn,
        tokensOut: p.tokensOut,
      };
    }

    const next = [
      ...samples,
      {
        t: updatedAt,
        pending: metrics.queue.pending,
        active: metrics.sandbox.active,
        waiting: metrics.sandbox.waiting,
        gateways,
      },
    ];

    setSamples(next.slice(-MAX_SAMPLES));
  }

  return samples;
}