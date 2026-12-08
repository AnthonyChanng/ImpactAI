import type { Envelope } from "@/types/api";

// How long a request may take before the page gives up. A hosted API that has gone to sleep
// can need about a minute to start (docs/deploy.md), so this is longer than that.
const TIMEOUT_MS = 90_000;
// After this long without an answer, the shell says the API may be starting (WakingNotice).
const SLOW_AFTER_MS = 4_000;

let slow = 0;
const listeners = new Set<() => void>();
function countSlow(change: number) {
  slow += change;
  listeners.forEach(listener => listener());
}
export function subscribeToSlowRequests(listener: () => void) {
  listeners.add(listener);
  return () => { listeners.delete(listener); };
}
export const hasSlowRequest = () => slow > 0;

export async function fetchEnvelope<T>(url: string, init: RequestInit = {}): Promise<Envelope<T>> {
  const timeout = new AbortController();
  const timer = setTimeout(() => timeout.abort(), TIMEOUT_MS);
  let counted = false;
  const slowTimer = setTimeout(() => { counted = true; countSlow(1); }, SLOW_AFTER_MS);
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
    clearTimeout(slowTimer);
    if (counted) countSlow(-1);
  }
}
