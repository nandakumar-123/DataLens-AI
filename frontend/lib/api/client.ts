export function resolveApiBaseUrl(): string {
  if (process.env.NEXT_PUBLIC_API_URL) {
    return process.env.NEXT_PUBLIC_API_URL.replace(/\/+$/, '');
  }
  if (typeof window !== 'undefined' && window.location?.hostname) {
    const host = window.location.hostname === 'localhost' ? '127.0.0.1' : window.location.hostname;
    return `http://${host}:8000/api`;
  }
  return 'http://127.0.0.1:8000/api';
}

export class APIError extends Error {
  public data?: unknown;

  constructor(public status: number, message: unknown) {
    const resolvedMsg =
      typeof message === 'string'
        ? message
        : typeof message === 'object' &&
          message !== null &&
          'message' in message &&
          typeof (message as { message?: unknown }).message === 'string'
        ? String((message as { message?: unknown }).message)
        : 'API Error';
    super(resolvedMsg);
    this.name = 'APIError';
    if (typeof message !== 'string') {
      this.data = message;
    }
  }
}

export async function fetchApi<T>(
  endpoint: string,
  options: RequestInit & { timeoutMs?: number } = {}
): Promise<T> {
  const { timeoutMs = 120000, ...fetchOptions } = options;
  const apiBase = resolveApiBaseUrl();
  const url = `${apiBase}${endpoint}`;

  const headers: Record<string, string> = {
    ...(fetchOptions.headers as Record<string, string>),
  };

  if (fetchOptions.body && typeof fetchOptions.body === 'string' && !headers['Content-Type']) {
    headers['Content-Type'] = 'application/json';
  }

  const attemptFetch = async (): Promise<Response> => {
    const controller = new AbortController();
    const hasTimeout = timeoutMs > 0 && Number.isFinite(timeoutMs);
    const timer = hasTimeout ? setTimeout(() => controller.abort(), timeoutMs) : null;
    try {
      return await fetch(url, {
        ...fetchOptions,
        headers,
        signal: fetchOptions.signal || (hasTimeout ? controller.signal : undefined),
      });
    } finally {
      if (timer) clearTimeout(timer);
    }
  };

  const isLocalBackend = /^https?:\/\/(localhost|127\.0\.0\.1)(:|\/|$)/i.test(apiBase);

  let response: Response;
  try {
    response = await attemptFetch();
  } catch (err: unknown) {
    if (err instanceof Error && err.name === 'AbortError') {
      throw new APIError(
        408,
        isLocalBackend
          ? 'Request timed out. Please check backend health on port 8000 and retry.'
          : `Request timed out reaching ${apiBase}. The hosted backend may be waking up—please retry.`
      );
    }
    // Single brief retry for transient socket/reload interruption on validation/read calls
    const method = (fetchOptions.method || 'GET').toUpperCase();
    const canRetry = method === 'GET' || endpoint === '/datasets/validate';
    if (canRetry) {
      await new Promise((r) => setTimeout(r, 400));
      try {
        response = await attemptFetch();
      } catch {
        throw new APIError(
          503,
          isLocalBackend
            ? `Unable to reach DataLens API server (${apiBase}). Verify backend port 8000 is running and CORS allows this origin.`
            : `Unable to reach DataLens API server (${apiBase}). The hosted server may be waking up or CORS may be blocking this origin—please retry.`
        );
      }
    } else {
      throw new APIError(
        503,
        isLocalBackend
          ? `Unable to reach DataLens API server (${apiBase}). Verify backend port 8000 is running and retry.`
          : `Unable to reach DataLens API server (${apiBase}). The hosted server may be waking up or unreachable—please retry.`
      );
    }
  }

  if (!response.ok) {
    let errorMessage = 'An error occurred while fetching the data.';
    try {
      const errorData = await response.json();
      errorMessage = errorData.detail || errorMessage;
    } catch {
      // Ignore JSON parse error if response is not JSON
    }
    throw new APIError(response.status, errorMessage);
  }

  return response.json();
}
