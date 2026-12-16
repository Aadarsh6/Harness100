import { Meter, Panel, SectionHeading } from "./ui";
import { cn, fmtCompact, fmtInt, fmtMs, titleCase } from "../lib/format";
import { providerColor } from "../lib/status";

function TokenSplit({ input, output }) {
  const total = input + output;
  const share = total > 0 ? (input / total) * 100 : 0;

  return (
    <div className="ml-auto w-36">
      <div className="flex justify-between text-[13px] tabular-nums">
        <span>{fmtCompact(input)} in</span>
        <span className="text-fg-2">{fmtCompact(output)} out</span>
      </div>
      <div className="mt-1.5 flex h-1 overflow-hidden rounded-full bg-raised">
        <div className="h-full bg-[#4dc9d6]" style={{ width: `${share}%` }} />
        <div className="h-full flex-1 bg-[#c49bff]" />
      </div>
    </div>
  );
}

const th = "py-2.5 px-4 text-xs font-normal text-fg-3";

export default function ProviderTable({ metrics }) {
  const { providers } = metrics;
  const names = providers.map((p) => p.name);

  const totals = providers.reduce(
    (sum, p) => ({
      attempts: sum.attempts + p.attempts,
      successful: sum.successful + p.successful,
      failed: sum.failed + p.failed,
      retries: sum.retries + p.retries,
      tokensIn: sum.tokensIn + p.tokensIn,
      tokensOut: sum.tokensOut + p.tokensOut,
    }),
    { attempts: 0, successful: 0, failed: 0, retries: 0, tokensIn: 0, tokensOut: 0 }
  );

  return (
    <div>
      <SectionHeading
        title="Providers"
        description="Totals since the runtime process started. Counters reset when it restarts."
      />

      <Panel className="overflow-x-auto">
        {providers.length === 0 ? (
          <p className="px-6 py-10 text-center text-[13px] text-fg-2">
            No providers are configured on the runtime.
          </p>
        ) : (
          <table className="w-full min-w-[760px] text-[14px]">
            <thead>
              <tr className="text-left">
                <th className={cn(th, "pl-6")}>Provider</th>
                <th className={cn(th, "text-right")}>Calls</th>
                <th className={cn(th, "w-48")}>Success rate</th>
                <th className={cn(th, "text-right")}>Failed</th>
                <th className={cn(th, "text-right")}>Retries</th>
                <th className={cn(th, "text-right")}>Avg latency</th>
                <th className={cn(th, "pr-6 text-right")}>Tokens</th>
              </tr>
            </thead>

            <tbody>
              {providers.map((p) => {
                const rate = p.attempts > 0 ? p.successful / p.attempts : null;
                return (
                  <tr key={p.name} className="border-t border-line">
                    <td className="py-3.5 pl-6 pr-4">
                      <span className="flex items-center gap-2.5">
                        <span
                          aria-hidden="true"
                          className="size-2 rounded-full"
                          style={{ background: providerColor(p.name, names) }}
                        />
                        {titleCase(p.name)}
                      </span>
                    </td>
                    <td className="px-4 text-right tabular-nums">{fmtInt(p.attempts)}</td>
                    <td className="px-4">
                      <div className="flex items-center gap-3">
                        <Meter value={p.successful} max={p.attempts} tone="ok" className="w-24" />
                        <span className="w-10 text-[13px] tabular-nums text-fg-2">
                          {rate === null ? "–" : `${Math.round(rate * 100)}%`}
                        </span>
                      </div>
                    </td>
                    <td
                      className={cn(
                        "px-4 text-right tabular-nums",
                        p.failed > 0 ? "text-bad" : "text-fg-3"
                      )}
                    >
                      {fmtInt(p.failed)}
                    </td>
                    <td className="px-4 text-right tabular-nums text-fg-2">
                      {fmtInt(p.retries)}
                    </td>
                    <td className="px-4 text-right tabular-nums">
                      {p.latency === null ? <span className="text-fg-3">–</span> : fmtMs(p.latency)}
                    </td>
                    <td className="py-3.5 pl-4 pr-6">
                      <TokenSplit input={p.tokensIn} output={p.tokensOut} />
                    </td>
                  </tr>
                );
              })}
            </tbody>

            {providers.length > 1 && (
              <tfoot>
                <tr className="border-t border-line-strong bg-raised/30 text-fg-2">
                  <td className="py-3 pl-6 pr-4">All providers</td>
                  <td className="px-4 text-right tabular-nums">{fmtInt(totals.attempts)}</td>
                  <td className="px-4 text-[13px] tabular-nums">
                    {totals.attempts > 0
                      ? `${Math.round((totals.successful / totals.attempts) * 100)}%`
                      : "–"}
                  </td>
                  <td className="px-4 text-right tabular-nums">{fmtInt(totals.failed)}</td>
                  <td className="px-4 text-right tabular-nums">{fmtInt(totals.retries)}</td>
                  <td className="px-4" />
                  <td className="py-3 pl-4 pr-6">
                    <TokenSplit input={totals.tokensIn} output={totals.tokensOut} />
                  </td>
                </tr>
              </tfoot>
            )}
          </table>
        )}
      </Panel>
    </div>
  );
}
