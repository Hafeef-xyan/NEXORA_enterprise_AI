/**
 * A Server-Sent Events reader for fetch responses.
 *
 * The chat stream is a POST with a bearer token, which the browser's
 * EventSource cannot send, so the response body is parsed here,
 * following the SSE format (html.spec.whatwg.org, "server-sent events"):
 * lines end in CRLF, LF or CR; "field: value" lines build an event; a
 * blank line dispatches it; lines starting with ":" are comments (the
 * server's keep-alive pings). An event cut off by the end of the stream
 * is dropped, as the spec says.
 */

export interface SseMessage {
  /** The event type; "message" when the server named none. */
  event: string;
  /** Data lines joined with "\n". */
  data: string;
}

export async function* readSse(body: ReadableStream<Uint8Array>): AsyncGenerator<SseMessage> {
  const reader = body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let eventType = "";
  let data: string[] = [];

  function* takeLines(final: boolean): Generator<string> {
    let start = 0;
    for (let index = 0; index < buffer.length; index++) {
      const char = buffer[index];
      if (char !== "\n" && char !== "\r") continue;
      // A CR at the very end may be the first half of a CRLF split
      // across two chunks: wait for the next chunk to know.
      if (char === "\r" && index === buffer.length - 1 && !final) break;
      yield buffer.slice(start, index);
      if (char === "\r" && buffer[index + 1] === "\n") index++;
      start = index + 1;
    }
    buffer = buffer.slice(start);
  }

  function* handle(line: string): Generator<SseMessage> {
    if (line === "") {
      if (data.length > 0) yield { event: eventType || "message", data: data.join("\n") };
      eventType = "";
      data = [];
      return;
    }
    if (line.startsWith(":")) return;
    const colon = line.indexOf(":");
    const field = colon === -1 ? line : line.slice(0, colon);
    let value = colon === -1 ? "" : line.slice(colon + 1);
    if (value.startsWith(" ")) value = value.slice(1);
    if (field === "event") eventType = value;
    else if (field === "data") data.push(value);
    // "id" and "retry" only matter for EventSource reconnection.
  }

  let finished = false;
  try {
    for (;;) {
      const { done, value } = await reader.read();
      buffer += done ? decoder.decode() : decoder.decode(value, { stream: true });
      for (const line of takeLines(done)) yield* handle(line);
      if (done) {
        finished = true;
        return;
      }
    }
  } finally {
    // The caller stopped early or reading failed: close the connection
    // rather than leave the server streaming to nobody.
    if (finished) reader.releaseLock();
    else await reader.cancel().catch(() => {});
  }
}
