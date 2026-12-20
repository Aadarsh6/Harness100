import { Meter, SectionHeading } from "./ui";
import { cn, fmtCompact, fmtInt, fmtMs, titleCase } from "../lib/format";
import { providerColor } from "../lib/status";

const th = "border-t border-fg py-2.5 pr-4 text-[11px] font-medium uppercase tracking-[0.09em] text-fg-3";
const td = "border-t border-line py-3.5 pr-4";

export default function ProviderTable({ metrics }) {
  const { providers } = metrics;
  const names = providers.map((p) => p.name);

  return (
    <div>
      <SectionHeading
        title="Model providers"
        description="Totals since the runtime process started. Counters reset when it restarts."
      />

      {providers.length === 0 ? (
        <p className="border-t border-fg py-10 text-[13px] text-fg-2">
          No providers are configured on the runtime.
        </p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[720px] text-[14px]">
            <thead>
              <tr className="text-left">
                <th className={th}>Provider</th>
                <th className={cn(th, "text-right")}>Calls</th>
                <th className={cn(th, "w-48 pl-6")}>Success</th>
                <th className={cn(th, "text-right")}>Failed</th>
                <th className={cn(th, "text-right")}>Retries</th>
                <th className={cn(th, "text-right")}>Avg latency</th>
                <th className={cn(th, "text-right")}>Tokens in / out</th>
              </tr>
            </thead>
            <tbody>
              {providers.map((p) => {
                const rate = p.attempts > 0 ? p.successful / p.attempts : null;
                return (
                  <tr key={p.name}>
                    <td className={td}>
                      <span className="flex items-center gap-2.5">
                        <span className="size-2 rounded-full" style={{ background: providerColor(p.name, names) }} />
                        {titleCase(p.name)}
                      </span>
                    </td>
                    <td className={cn(td, "text-right font-mono text-[13px]")}>{fmtInt(p.attempts)}</td>
                    <td className={cn(td, "pl-6")}>
                      <div className="flex items-center gap-3">
                        <Meter value={p.successful} max={p.attempts} tone="ok" className="w-24" />
                        <span className="w-10 font-mono text-[13px] text-fg-2">
                          {rate === null ? "–" : `${Math.round(rate * 100)}%`}
                        </span>
                      </div>
                    </td>
                    <td className={cn(td, "text-right font-mono text-[13px]", p.failed > 0 ? "text-bad" : "text-fg-3")}>
                      {fmtInt(p.failed)}
                    </td>
                    <td className={cn(td, "text-right font-mono text-[13px] text-fg-2")}>{fmtInt(p.retries)}</td>
                    <td className={cn(td, "text-right font-mono text-[13px]")}>
                      {p.latency === null ? <span className="text-fg-3">–</span> : fmtMs(p.latency)}
                    </td>
                    <td className={cn(td, "text-right font-mono text-[13px] text-fg-2")}>
                      {fmtCompact(p.tokensIn)} / {fmtCompact(p.tokensOut)}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}