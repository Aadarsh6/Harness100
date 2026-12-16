import { useEffect, useState } from "react";

const MAX_SAMPLES = 150; // about five minutes at a 2 second poll

/**
 * /metrics only returns a snapshot, so the charts are built from samples
 * collected in this browser while the page is open.
 */
export function useMetricsHistory(metrics, updatedAt) {
  const [samples, setSamples] = useState([]);

  useEffect(() => {
    if (!metrics || !updatedAt) return;

    setSamples((previous) => {
      if (previous.length && previous[previous.length - 1].t === updatedAt) {
        return previous;
      }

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
        ...previous,
        {
          t: updatedAt,
          pending: metrics.queue.pending,
          active: metrics.sandbox.active,
          waiting: metrics.sandbox.waiting,
          gateways,
        },
      ];

      return next.length > MAX_SAMPLES ? next.slice(-MAX_SAMPLES) : next;
    });
  }, [metrics, updatedAt]);

  return samples;
}
