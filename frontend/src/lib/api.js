const BASE = import.meta.env.VITE_API_BASE ?? "/api";

function errorMessage(data, status) {
  const detail = data?.detail;

  if (typeof detail === "string") return detail;

  // FastAPI validation errors arrive as a list of { loc, msg }
  if (Array.isArray(detail)) {
    return detail
      .map((item) => {
        const field = Array.isArray(item.loc)
          ? item.loc.filter((part) => part !== "body").join(".")
          : "";
        return field ? `${field}: ${item.msg}` : item.msg;
      })
      .join(". ");
  }

  if (status >= 500) {
    return `The runtime API isn't responding (HTTP ${status}).`;
  }

  return `Request failed (HTTP ${status})`;
}

async function request(path, options = {}) {
  let response;

  try {
    response = await fetch(`${BASE}${path}`, {
      ...options,
      headers: {
        "Content-Type": "application/json",
        ...options.headers,
      },
    });
  } catch {
    throw new Error("Can't reach the runtime API.");
  }

  let data = null;
  try {
    data = await response.json();
  } catch {
    // Non-JSON body, handled below
  }

  if (!response.ok) {
    throw new Error(errorMessage(data, response.status));
  }

  return data;
}

export const api = {
  health: () => request("/health"),

  profiles: () => request("/profiles"),
  
  metrics: () => request("/metrics"),

  listSessions: (params = {}) => {
    const query = new URLSearchParams();
    for (const [key, value] of Object.entries(params)) {
      if (value !== undefined && value !== null) query.set(key, value);
    }
    return request(`/sessions?${query}`);
  },

  getSession: (id) => request(`/sessions/${id}`),

  createSession: (body) =>
    request("/sessions", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  cancelSession: (id) =>
    request(`/sessions/${id}/cancel`, {
      method: "POST",
    }),
};
