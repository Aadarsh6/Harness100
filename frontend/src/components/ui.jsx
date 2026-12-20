import { useState } from "react";
import { Check, Copy } from "lucide-react";

import { cn } from "../lib/format";
import { STATUS, TONES } from "../lib/status";

export function Panel({ className, children, ...rest }) {
  return (
    <div
      className={cn("rounded-xl border border-line bg-panel", className)}
      {...rest}
    >
      {children}
    </div>
  );
}

export function Dot({ tone = "idle", pulse = false, className }) {
  return (
    <span
      aria-hidden="true"
      className={cn(
        "inline-block size-2 shrink-0 rounded-full",
        TONES[tone].bg,
        pulse && "pulse",
        className
      )}
    />
  );
}

export function StatusBadge({ status }) {
  const config = STATUS[status] ?? {
    label: status ?? "Unknown",
    tone: "idle",
  };

  return (
    <span
      className={cn(
        "inline-flex items-center gap-2 whitespace-nowrap text-[13px]",
        TONES[config.tone].text
      )}
    >
      <Dot tone={config.tone} pulse={config.live} />
      {config.label}
    </span>
  );
}

const VARIANTS = {
  primary: "bg-fg text-canvas hover:bg-run hover:text-white",
  secondary: "border border-line-strong bg-raised text-fg hover:bg-[#272d36]",
  ghost: "text-fg-2 hover:bg-raised hover:text-fg",
  danger: "border border-bad/40 text-bad hover:bg-bad/10",
};

export function Button({
  variant = "secondary",
  className,
  children,
  ...rest
}) {
  return (
    <button
      type="button"
      className={cn(
        "inline-flex h-9 items-center justify-center gap-2 rounded-lg px-3.5 text-[13px] font-medium transition-colors disabled:opacity-50",
        VARIANTS[variant],
        className
      )}
      {...rest}
    >
      {children}
    </button>
  );
}

export function Meter({ value, max, tone = "run", className }) {
  const percent = max > 0 ? Math.min(100, (value / max) * 100) : 0;

  return (
    <div
      role="progressbar"
      aria-valuenow={value}
      aria-valuemin={0}
      aria-valuemax={max}
      className={cn("h-1 overflow-hidden rounded-full bg-raised", className)}
    >
      <div
        className={cn(
          "h-full rounded-full transition-[width] duration-500",
          TONES[tone].bg
        )}
        style={{ width: `${percent}%` }}
      />
    </div>
  );
}

/** One block per slot, so capacity reads as a count rather than a percentage. */
export function SegmentMeter({ value, max, tone = "run", label }) {
  if (!(max > 0)) return null;
  if (max > 24) return <Meter value={value} max={max} tone={tone} />;

  return (
    <div
      role="img"
      aria-label={`${value} of ${max} ${label}`}
      className="flex gap-1"
    >
      {Array.from({ length: max }, (_, i) => (
        <span
          key={i}
          className={cn(
            "h-2 flex-1 rounded-[3px] transition-colors duration-300",
            i < value ? TONES[tone].bg : "bg-raised"
          )}
        />
      ))}
    </div>
  );
}

export function CopyButton({ text, label = "Copy", className }) {
  const [done, setDone] = useState(false);

  async function copy() {
    try {
      await navigator.clipboard.writeText(text);
      setDone(true);
      setTimeout(() => setDone(false), 1400);
    } catch {
      // Clipboard can be blocked on insecure origins
    }
  }

  return (
    <button
      type="button"
      onClick={copy}
      aria-label={label}
      title={label}
      className={cn(
        "inline-flex size-7 items-center justify-center rounded-md text-fg-3 transition-colors hover:bg-raised hover:text-fg",
        className
      )}
    >
      {done ? <Check size={14} className="text-ok" /> : <Copy size={14} />}
    </button>
  );
}

export function CodeBlock({ value, label, tone, maxHeight = "18rem" }) {
  const text =
    typeof value === "string" ? value : JSON.stringify(value, null, 2);

  return (
    <div className="overflow-hidden rounded-lg border border-line bg-sunken">
      <div className="flex items-center justify-between border-b border-line py-1 pl-3 pr-1.5">
        <span className={cn("text-xs", tone === "bad" ? "text-bad" : "text-fg-3")}>
          {label}
        </span>
        <CopyButton text={text} label={`Copy ${label.toLowerCase()}`} className="size-6" />
      </div>

      <pre
        className="overflow-auto whitespace-pre-wrap break-words px-3 py-2.5 font-mono text-[12px] leading-relaxed text-fg-2"
        style={{ maxHeight }}
      >
        {text}
      </pre>
    </div>
  );
}

export function Segmented({ options, value, onChange, label }) {
  return (
    <div
      role="radiogroup"
      aria-label={label}
      className="inline-flex rounded-lg border border-line bg-sunken p-0.5"
    >
      {options.map((option) => (
        <button
          key={option.value}
          type="button"
          role="radio"
          aria-checked={option.value === value}
          onClick={() => onChange(option.value)}
          className={cn(
            "h-7 whitespace-nowrap rounded-md px-3 text-[13px] transition-colors",
            option.value === value
              ? "bg-raised text-fg"
              : "text-fg-3 hover:text-fg-2"
          )}
        >
          {option.label}
        </button>
      ))}
    </div>
  );
}

export function SectionHeading({ title, description, action }) {
  return (
    <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
      <div>
        <h2 className="text-[17px] font-semibold tracking-[-0.01em]">
          {title}
        </h2>
        {description && (
          <p className="mt-0.5 max-w-[70ch] text-[13px] text-fg-2">
            {description}
          </p>
        )}
      </div>
      {action}
    </div>
  );
}
