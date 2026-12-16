export const cn = (...parts) => parts.filter(Boolean).join(" ");

const intFormat = new Intl.NumberFormat("en-US");
const compactFormat = new Intl.NumberFormat("en-US", {
  notation: "compact",
  maximumFractionDigits: 1,
});

export const fmtInt = (n) => (Number.isFinite(n) ? intFormat.format(n) : "–");

export function fmtCompact(n) {
  if (!Number.isFinite(n)) return "–";
  return Math.abs(n) < 1000 ? String(Math.round(n)) : compactFormat.format(n);
}

export function fmtRate(n) {
  if (!Number.isFinite(n)) return "–";
  return n >= 10 ? String(Math.round(n)) : String(Math.round(n * 10) / 10);
}

export function fmtMs(ms) {
  if (!Number.isFinite(ms)) return "–";
  if (ms >= 1000) return `${(ms / 1000).toFixed(ms >= 10000 ? 0 : 1)} s`;
  return `${Math.round(ms)} ms`;
}

export function fmtDuration(ms) {
  if (!Number.isFinite(ms) || ms < 0) return "–";
  const total = Math.round(ms / 1000);
  if (total < 60) return `${total}s`;
  const minutes = Math.floor(total / 60);
  if (minutes < 60) return `${minutes}m ${total % 60}s`;
  const hours = Math.floor(minutes / 60);
  return `${hours}h ${minutes % 60}m`;
}

export function timeAgo(value, now = Date.now()) {
  const t = new Date(value).getTime();
  if (!Number.isFinite(t)) return "–";
  const s = Math.max(0, Math.round((now - t) / 1000));
  if (s < 5) return "just now";
  if (s < 60) return `${s}s ago`;
  const m = Math.floor(s / 60);
  if (m < 60) return `${m}m ago`;
  const h = Math.floor(m / 60);
  if (h < 24) return `${h}h ago`;
  const d = Math.floor(h / 24);
  if (d < 30) return `${d}d ago`;
  return new Date(t).toLocaleDateString();
}

export const shortId = (id) => (id ? String(id).slice(0, 8) : "");

export const titleCase = (s) =>
  s ? String(s).charAt(0).toUpperCase() + String(s).slice(1) : "";

export const plural = (n, one, many = `${one}s`) =>
  `${fmtInt(n)} ${n === 1 ? one : many}`;
