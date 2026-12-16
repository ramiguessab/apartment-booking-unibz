const noticeEl = document.getElementById("notice");
const errorEl = document.getElementById("error");

export function escapeHtml(value) {
  return String(value).replace(/[&<>"']/g, (char) => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#39;",
  })[char]);
}

export function clearMessages() {
  noticeEl.hidden = true;
  noticeEl.textContent = "";
  errorEl.hidden = true;
  errorEl.textContent = "";
}

export function showNotice(message) {
  clearMessages();
  noticeEl.textContent = message;
  noticeEl.hidden = false;
}

export function showError(message) {
  clearMessages();
  errorEl.textContent = message;
  errorEl.hidden = false;
}

export async function api(path, options = {}) {
  const request = { ...options, headers: { ...(options.headers || {}) } };
  if (request.body !== undefined && typeof request.body !== "string") {
    request.body = JSON.stringify(request.body);
    request.headers["Content-Type"] = "application/json";
  }
  const response = await fetch(path, request);
  if (response.status === 204) {
    return null;
  }
  let payload = null;
  try {
    payload = await response.json();
  } catch {
    payload = null;
  }
  if (!response.ok) {
    const message =
      payload && payload.error && payload.error.message
        ? payload.error.message
        : `Request failed with status ${response.status}.`;
    throw new Error(message);
  }
  return payload;
}
