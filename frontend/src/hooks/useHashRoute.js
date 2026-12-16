import { useCallback, useEffect, useState } from "react";

function read() {
  const raw = window.location.hash.replace(/^#\/?/, "");
  const [path, query = ""] = raw.split("?");

  return {
    view: path === "sessions" ? "sessions" : "overview",
    sessionId: new URLSearchParams(query).get("session"),
  };
}

function write({ view, sessionId }) {
  const query = sessionId ? `?session=${encodeURIComponent(sessionId)}` : "";
  window.location.hash = `#/${view}${query}`;
}

/** Tiny hash router: #/overview, #/sessions, #/sessions?session=<id> */
export function useHashRoute() {
  const [route, setRoute] = useState(read);

  useEffect(() => {
    const onChange = () => setRoute(read());
    window.addEventListener("hashchange", onChange);
    return () => window.removeEventListener("hashchange", onChange);
  }, []);

  const openSession = useCallback(
    (id) => write({ view: read().view, sessionId: id }),
    []
  );

  const closeSession = useCallback(
    () => write({ view: read().view, sessionId: null }),
    []
  );

  return { ...route, openSession, closeSession };
}
