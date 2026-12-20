import { useCallback, useState } from "react";

const KEY = "harness-theme";

function preferred() {
  try {
    const saved = localStorage.getItem(KEY);
    if (saved === "light" || saved === "dark") return saved;
  } catch { /* storage blocked */ }
  return matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

/** Call once in main.jsx before render to avoid a flash of the wrong theme. */
export function initTheme() {
  document.documentElement.dataset.theme = preferred();
}

export function useTheme() {
  const [theme, setTheme] = useState(
    () => document.documentElement.dataset.theme ?? preferred()
  );

  const toggle = useCallback(() => {
    const next = theme === "dark" ? "light" : "dark";
    document.documentElement.dataset.theme = next;
    try { localStorage.setItem(KEY, next); } catch { /* ignore */ }
    setTheme(next);
  }, [theme]);

  return { theme, toggle };
}