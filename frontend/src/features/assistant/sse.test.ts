import { readSse, type SseMessage } from "./sse";

function streamOf(chunks: string[]): ReadableStream<Uint8Array> {
  const encoder = new TextEncoder();
  return new ReadableStream({
    start(controller) {
      for (const chunk of chunks) controller.enqueue(encoder.encode(chunk));
      controller.close();
    },
  });
}

async function collect(chunks: string[]): Promise<SseMessage[]> {
  const messages: SseMessage[] = [];
  for await (const message of readSse(streamOf(chunks))) messages.push(message);
  return messages;
}

describe("readSse", () => {
  it("reads events as sse-starlette sends them (CRLF, pings)", async () => {
    const messages = await collect([
      'event: conversation\r\ndata: {"conversation_id":"c1"}\r\n\r\n',
      ": ping - 2026-12-13 10:00:00\r\n\r\n",
      'event: token\r\ndata: {"text":"Hi"}\r\n\r\n',
    ]);

    expect(messages).toEqual([
      { event: "conversation", data: '{"conversation_id":"c1"}' },
      { event: "token", data: '{"text":"Hi"}' },
    ]);
  });

  it("joins events split anywhere across chunks, CRLF included", async () => {
    const text = 'event: answer\r\ndata: {"answer":"Kochi ₹ 42.6 L"}\r\n\r\n';
    // Every split point, including between the CR and LF of a line end
    // and inside the multi-byte rupee sign.
    const bytes = new TextEncoder().encode(text);
    for (let split = 1; split < bytes.length; split++) {
      const stream = new ReadableStream<Uint8Array>({
        start(controller) {
          controller.enqueue(bytes.slice(0, split));
          controller.enqueue(bytes.slice(split));
          controller.close();
        },
      });
      const messages: SseMessage[] = [];
      for await (const message of readSse(stream)) messages.push(message);
      expect(messages).toEqual([{ event: "answer", data: '{"answer":"Kochi ₹ 42.6 L"}' }]);
    }
  });

  it("accepts LF and CR line ends, multi-line data and the default event type", async () => {
    const messages = await collect(["data: one\ndata: two\n\n", "event: x\rdata:three\r\r"]);

    expect(messages).toEqual([
      { event: "message", data: "one\ntwo" },
      { event: "x", data: "three" },
    ]);
  });

  it("drops an event the stream cut off", async () => {
    const messages = await collect([
      'event: token\ndata: {"text":"a"}\n\n',
      "event: answer\ndata: {",
    ]);

    expect(messages).toEqual([{ event: "token", data: '{"text":"a"}' }]);
  });
});
