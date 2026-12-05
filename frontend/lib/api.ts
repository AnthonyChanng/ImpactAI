import type { Envelope } from "@/types/api";

export async function fetchEnvelope<T>(url: string, init: RequestInit = {}): Promise<Envelope<T>> {
  const timeout = new AbortController();
  const timer = setTimeout(() => timeout.abort(), 15000);
  const signal = init.signal ? AbortSignal.any([init.signal, timeout.signal]) : timeout.signal;
  try {
    const response = await fetch(url, {...init, signal});
    const body = await response.json().catch(() => null);
    if (!response.ok) {
      const message = body?.error?.message;
      throw new Error(typeof message === "string" ? message : "Unable to load data. Please retry.");
    }
    if (!body || typeof body !== "object" || body.data == null || !body.meta || typeof body.meta !== "object" || Array.isArray(body.meta)) {
      throw new Error("Unexpected data response. Please retry.");
    }
    return body as Envelope<T>;
  } catch (error) {
    if (timeout.signal.aborted) throw new Error("Request timed out. Please retry.");
    if (error instanceof TypeError) throw new Error("Unable to reach the server. Please retry.");
    throw error;
  } finally {
    clearTimeout(timer);
  }
}
