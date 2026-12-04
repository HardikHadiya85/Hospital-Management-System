/**
 * CSRF-aware Fetch wrapper for Hospital Management System JSON endpoints.
 */
export async function apiRequest(url, options = {}) {
    const csrfMeta = document.querySelector('meta[name="csrf-token"]');
    const csrfToken = csrfMeta ? csrfMeta.getAttribute("content") : "";

    const headers = new Headers(options.headers || {});
    if (!headers.has("Content-Type") && options.body && !(options.body instanceof FormData)) {
        headers.set("Content-Type", "application/json");
    }
    if (csrfToken && ["POST", "PUT", "PATCH", "DELETE"].includes((options.method || "GET").toUpperCase())) {
        headers.set("X-CSRFToken", csrfToken);
    }

    const response = await fetch(url, { ...options, headers });
    const payload = await response.json().catch(() => ({ ok: false, error: "Invalid server response." }));
    if (!response.ok || payload.ok === false) {
        throw new Error(payload.error || `Request failed (${response.status})`);
    }
    return payload;
}
