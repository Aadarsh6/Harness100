import { useState } from "react";
import { Check, Copy } from "lucide-react";

import { cn } from "../lib/format";
import { STATUS, TONES } from "../lib/status";

/** Small label used above data: quiet, uppercase, tracked. */
export function K({ className, children }) {
  return (
    <span className={cn("text-[11px] font-medium uppercase tracking-[0.09em] text-fg-3", className)}>
      {children}
    </span>
  );
}

export function Panel({ className, children, ...rest }) {
  return <div className={className} {...rest}>{children}</div>;
}

export function Dot({ tone = "idle", pulse = false, className }) {
  return (
    <span
      aria-hidden="true"
      className={cn("inline-block size-2 shrink-0 rounded-full", TONES[tone].bg, pulse && "pulse", className)}
    />
  );
}

export function StatusBadge({ status }) {
  const config = STATUS[status] ?? { label: status ?? "Unknown", tone: "idle" };
  return (
    <span className={cn("inline-flex items-center gap-2 whitespace-nowrap text-[13px]", TONES[config.tone].text)}>
      <Dot tone={config.tone} pulse={config.live} />
      {config.label}
    </span>
  );
}

const VARIANTS = {
  primary: "border-fg bg-fg text-canvas hover:border-acc hover:bg-acc hover:text-white",
  secondary: "border-line-strong text-fg hover:border-fg",
  ghost: "border-line text-fg hover:border-fg",
  danger: "border-bad/50 text-bad hover:bg-bad/10",
};

export function Button({ variant = "secondary", className, children, ...rest }) {
  return (
    <button
      type="button"
      className={cn(
        "inline-flex h-9 items-center justify-center gap-2 border px-4 text-[13px] font-medium transition-colors disabled:opacity-50",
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
      className={cn("h-[3px] overflow-hidden bg-line", className)}
    >
      <div
        className={cn("h-full transition-[width] duration-500", TONES[tone].bg)}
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
    <div role="img" aria-label={`${value} of ${max} ${label}`} className="flex gap-1">
      {Array.from({ length: max }, (_, i) => (
        <span key={i} className={cn("h-1.5 flex-1", i < value ? TONES[tone].bg : "bg-line")} />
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
      /* clipboard can be blocked on insecure origins */
    }
  }

  return (
    <button
      type="button"
      onClick={copy}
      aria-label={label}
      title={label}
      className={cn("inline-flex size-7 items-center justify-center text-fg-3 transition-colors hover:bg-raised hover:text-fg", className)}
    >
      {done ? <Check size={14} className="text-ok" /> : <Copy size={14} />}
    </button>
  );
}

export function CodeBlock({ value, label, tone, maxHeight = "18rem" }) {
  const text = typeof value === "string" ? value : JSON.stringify(value, null, 2);
  return (
    <div className="overflow-hidden border border-line bg-panel">
      <div className="flex items-center justify-between border-b border-line py-1 pl-3 pr-1.5">
        <span className={cn("text-xs", tone === "bad" ? "text-bad" : "text-fg-3")}>{label}</span>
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
    <div role="radiogroup" aria-label={label} className="inline-flex">
      {options.map((option) => (
        <button
          key={option.value}
          type="button"
          role="radio"
          aria-checked={option.value === value}
          onClick={() => onChange(option.value)}
          className={cn(
            "-ml-px h-9 min-w-11 whitespace-nowrap border px-3 text-[13px] transition-colors first:ml-0",
            option.value === value
              ? "relative border-fg bg-fg text-canvas"
              : "border-line text-fg-2 hover:border-fg hover:text-fg"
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
    <div className="mb-5 flex flex-wrap items-end justify-between gap-3">
      <div>
        <h2 className="font-serif text-[28px] font-normal leading-[1.1] tracking-[-0.01em]">{title}</h2>
        {description && <p className="mt-1.5 max-w-[70ch] text-[13px] text-fg-2">{description}</p>}
      </div>
      {action}
    </div>
  );
}