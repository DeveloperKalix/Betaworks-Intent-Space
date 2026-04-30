export async function api(path, options = {}) {
  const response = await fetch(path, {
    headers: { "content-type": "application/json" },
    ...options,
  });
  const data = await response.json();
  if (!response.ok) {
    const error = new Error(data.error || "Request failed");
    error.code = data.code;
    throw error;
  }
  return data;
}

export function loadState() {
  return api("/api/state");
}

export function loadCachedState() {
  return api("/api/cache");
}

export function advanceSimulation() {
  return api("/api/advance", { method: "POST", body: "{}" });
}

export function forceAutonomyTick() {
  return api("/api/autonomy/tick", { method: "POST", body: "{}" });
}

export function forceGamemasterTick() {
  return api("/api/gamemaster/tick", { method: "POST", body: "{}" });
}

export function postWorldUpdate({ content, turn, severity }) {
  return api("/api/world-update", {
    method: "POST",
    body: JSON.stringify({ content, turn, severity }),
  });
}

export function refreshToken() {
  return api("/api/refresh-token", { method: "POST", body: "{}" });
}
