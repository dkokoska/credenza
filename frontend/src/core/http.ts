const DEFAULT_TIMEOUT_MS = 90_000;

export async function request<T>(
  url: string,
  options?: RequestInit & { timeoutMs?: number }
): Promise<T> {
  const { timeoutMs, ...fetchOptions } = options || {};
  const controller = fetchOptions.signal ? null : new AbortController();
  const timer = controller
    ? setTimeout(() => controller.abort(), timeoutMs ?? DEFAULT_TIMEOUT_MS)
    : null;

  const isFormData = fetchOptions.body instanceof FormData;
  const mergedHeaders = isFormData
    ? fetchOptions.headers
    : { "Content-Type": "application/json", ...(fetchOptions.headers || {}) };

  try {
    const res = await fetch(url, {
      ...fetchOptions,
      headers: mergedHeaders,
      signal: fetchOptions.signal ?? controller?.signal,
    });
    if (!res.ok) {
      let detail = `HTTP ${res.status}`;
      try {
        const data = await res.json();
        if (Array.isArray(data.detail)) {
          detail = data.detail
            .map((d: { msg?: string }) => d?.msg || JSON.stringify(d))
            .join("; ");
        } else if (typeof data.detail === "string" && data.detail) {
          detail = data.detail;
        }
      } catch {
        // ignore
      }
      throw new Error(detail);
    }
    return res.json();
  } catch (err) {
    if (controller && err instanceof DOMException && err.name === "AbortError") {
      throw new Error("Request timed out");
    }
    throw err;
  } finally {
    if (timer !== null) clearTimeout(timer);
  }
}
