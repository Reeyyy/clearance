import { describe, expect, it } from "vitest";
import { parseFrame, readEvents } from "./sse";

function streamOf(...chunks: string[]): ReadableStream<Uint8Array> {
  const encoder = new TextEncoder();
  return new ReadableStream({
    start(controller) {
      for (const chunk of chunks) controller.enqueue(encoder.encode(chunk));
      controller.close();
    },
  });
}

describe("parseFrame", () => {
  it("reads the event name and JSON data", () => {
    expect(parseFrame('event: text\ndata: {"block": "0.1", "text": "Hi"}')).toEqual({
      type: "text",
      block: "0.1",
      text: "Hi",
    });
  });
});

describe("readEvents", () => {
  it("joins frames split across network chunks", async () => {
    const body = streamOf(
      'event: tool\ndata: {"na',
      'me": "search_policies"}\n\nevent: done\n',
      'data: {"cost_usd": 0.01}\n\n',
    );

    const events = [];
    for await (const event of readEvents(body)) events.push(event);

    expect(events).toEqual([
      { type: "tool", name: "search_policies" },
      { type: "done", cost_usd: 0.01 },
    ]);
  });
});
