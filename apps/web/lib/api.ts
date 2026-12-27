export class ApiError extends Error {
  constructor(message: string, readonly status: number, readonly retryAfter: number | null = null) { super(message); }
}

function message(body: unknown, status: number): string {
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) return detail.map((d) => `${d.field ? `${d.field}: ` : ""}${d.message}`).join("; ");
  return status === 429 ? "Too many requests. Wait a moment." : `The server answered ${status}.`;
}

export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`/api/v1${path}`, init);
  } catch (e) {
    if ((e as Error).name === "AbortError") throw e;
    throw new ApiError("The Atlas server cannot be reached.", 0);
  }
  if (!res.ok) throw new ApiError(message(await res.json().catch(() => null), res.status), res.status, Number(res.headers.get("retry-after")) || null);
  return res.json() as Promise<T>;
}
export const obsPath = (id: string) => encodeURIComponent(id);
