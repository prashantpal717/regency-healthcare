/**
 * Tiny Server-Sent Events client used by every AI streaming feature.
 *
 * The standard browser `EventSource` API only supports GET, but every AI
 * endpoint in this project takes a JSON body (transcript, patient_id,
 * etc.) and returns `text/event-stream`. So we POST + manually parse the
 * `data: {...}\n\n` framing.
 *
 * Wire format
 * -----------
 * The server writes one event per line in the form:
 *   ```
 *   data: {"type":"token","content":"hello"}\n\n
 *   data: {"type":"done"}\n\n
 *   ```
 * Each parsed JSON object is delivered to `onEvent`. Lines that aren't
 * valid JSON are silently dropped — better to lose a single bad chunk
 * than tear down the whole stream.
 *
 * Cancellation
 * ------------
 * Pass an `AbortSignal` (typically `useEffect` cleanup or React Query
 * mutation cancel). Aborting fires a normal `AbortError` from `fetch`
 * which the caller can ignore in its `.catch`.
 *
 * Auth
 * ----
 * Reads the bearer token from the Zustand store on every call so users
 * picking up a session after a refresh don't see stale tokens.
 */

import { useAppStore } from "@/lib/store";

/**
 * POST to a Server-Sent Events endpoint and call `onEvent` for each
 * `data: {...}` line that arrives. The promise resolves when the stream
 * closes cleanly (server sent its final chunk and closed the connection).
 *
 * @typeParam T  Discriminated-union event type for the route
 *               (e.g. `{ type: "token"; content: string } | { type: "done" }`).
 *
 * @param url      Endpoint to POST to (relative or absolute).
 * @param body     JSON-serialisable request payload.
 * @param onEvent  Called once per parsed event in receive order. Throwing
 *                 from here propagates out and aborts iteration.
 * @param signal   Optional AbortSignal — call `controller.abort()` to
 *                 cancel mid-stream.
 *
 * @throws Error  When the HTTP status is non-2xx.
 *
 * @example
 * ```ts
 * const controller = new AbortController();
 * await streamSSE<AIBriefEvent>(
 *   "/api/doctor/ai/patient-brief",
 *   { patient_id },
 *   (ev) => { if (ev.type === "token") setText(t => t + ev.content); },
 *   controller.signal,
 * );
 * ```
 */
export async function streamSSE<T>(
  url: string,
  body: unknown,
  onEvent: (event: T) => void,
  signal?: AbortSignal,
  method: "POST" | "GET" = "POST",
): Promise<void> {
  const token = useAppStore.getState().token;

  const isGet = method === "GET";
  const res = await fetch(url, {
    method,
    headers: {
      ...(isGet ? {} : { "Content-Type": "application/json" }),
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: isGet ? undefined : JSON.stringify(body),
    signal,
  });

  if (!res.ok) throw new Error(`SSE HTTP ${res.status}`);

  // Manual decoder loop — `res.body` is a ReadableStream<Uint8Array> in
  // every modern browser. We accumulate text in `buffer`, split on `\n`,
  // and process complete lines while leaving any tail for the next chunk.
  const reader = res.body!.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;

    buffer += decoder.decode(value, { stream: true });

    const lines = buffer.split("\n");
    // The last entry may be a partial line — keep it for the next chunk.
    buffer = lines.pop() ?? "";

    for (const line of lines) {
      if (!line.startsWith("data: ")) continue;
      try {
        onEvent(JSON.parse(line.slice(6)) as T);
      } catch {
        // Malformed JSON line — skip it rather than tear down the stream.
      }
    }
  }
}
