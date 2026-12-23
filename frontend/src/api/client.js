const API_BASE = (import.meta.env.VITE_API_URL || "http://localhost:8000").replace(/\/$/, "");

async function request(path, options = {}) {
  const response = await fetch(`${API_BASE}${path}`, {
    headers: {
      "Content-Type": "application/json",
      ...(options.headers || {}),
    },
    ...options,
  });

  let data = null;
  try {
    data = await response.json();
  } catch {
    data = null;
  }

  if (!response.ok) {
    const err = data?.error;
    const message = err?.message || `Request failed with status ${response.status}`;
    const reqId = err?.request_id ? ` (request_id: ${err.request_id})` : "";
    throw new Error(`${message}${reqId}`);
  }

  return data;
}

export function ingestItem(payload) {
  return request("/ingest", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function fetchItems() {
  return request("/items");
}

export function fetchItem(id) {
  return request(`/items/${id}`);
}

export function updateItem(id, payload) {
  return request(`/items/${id}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export function deleteItem(id) {
  return request(`/items/${id}`, {
    method: "DELETE",
  });
}

export function queryKnowledgeBase(question) {
  return request("/query", {
    method: "POST",
    body: JSON.stringify({ question }),
  });
}

