async function request(path, options = {}) {
  const response = await fetch(`/api${path}`, {
    ...options,
    headers: {
      "Content-Type": "application/json",
      ...options.headers,
    },
  });

  const data = await response.json();

  if (!response.ok) {
    throw new Error(
      typeof data.detail === "string"
        ? data.detail
        : `Request failed: ${response.status}`
    );
  }

  return data;
}

export const api = {
  health: () => request("/health"),

  metrics: () => request("/metrics"),

  listSessions: (params = {}) =>
    request(`/sessions?${new URLSearchParams(params)}`),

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