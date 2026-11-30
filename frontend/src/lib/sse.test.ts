import { test } from "node:test";
import assert from "node:assert/strict";
import { createSSEParser } from "./sse";
import { parseEventStream } from "./api";
import type { StreamEvent } from "./types";

test("parses a complete event", () => {
  const p = createSSEParser();
  const out = p.feed('event: plan\ndata: {"route":"postgres"}\n\n');
  assert.deepEqual(out, [{ event: "plan", data: '{"route":"postgres"}' }]);
});

test("buffers partial chunks until the blank line", () => {
  const p = createSSEParser();
  assert.deepEqual(p.feed("event: answer_tok"), []);
  assert.deepEqual(p.feed('en\ndata: {"text":'), []);
  assert.deepEqual(p.feed('"Hi"}\n'), []);
  assert.deepEqual(p.feed("\n"), [{ event: "answer_token", data: '{"text":"Hi"}' }]);
});

test("handles CRLF split across chunks, comments, multi-line data and defaults", () => {
  const p = createSSEParser();
  const out = [
    ...p.feed(": keep-alive\r\n\r\nevent: a\r"),
    ...p.feed("\ndata: 1\r\ndata:2\r\n\r"),
    ...p.feed("\ndata: x\n\n"),
  ];
  assert.deepEqual(out, [
    { event: "a", data: "1\n2" },
    { event: "message", data: "x" },
  ]);
});

test("several events in one chunk; event name resets between events", () => {
  const p = createSSEParser();
  const out = p.feed("event: a\ndata: 1\n\ndata: 2\n\nevent: b\ndata: 3\n\n");
  assert.deepEqual(
    out.map((e) => [e.event, e.data]),
    [
      ["a", "1"],
      ["message", "2"],
      ["b", "3"],
    ],
  );
});

test("events without data are not dispatched; flush emits a trailing event", () => {
  const p = createSSEParser();
  assert.deepEqual(p.feed("event: nothing\n\n"), []);
  assert.deepEqual(p.feed('event: done\ndata: {"a":1}'), []);
  assert.deepEqual(p.flush(), [{ event: "done", data: '{"a":1}' }]);
});

test("parseEventStream decodes bytes split mid-character and yields typed events", async () => {
  const text =
    'event: answer_token\ndata: {"text":"café ✓"}\n\n' +
    "event: unknown_thing\ndata: {}\n\n" +
    'event: done\ndata: {"request_id":"r1","latency_ms":5,"usage":{"prompt_tokens":1,"completion_tokens":2,"total_tokens":3},"llm_calls":1}\n\n';
  const bytes = new TextEncoder().encode(text);
  // Deliver one byte at a time to exercise every split point.
  const body = new ReadableStream<Uint8Array>({
    start(controller) {
      for (const b of bytes) controller.enqueue(new Uint8Array([b]));
      controller.close();
    },
  });
  const events: StreamEvent[] = [];
  for await (const ev of parseEventStream(body)) events.push(ev);
  assert.equal(events.length, 2);
  assert.deepEqual(events[0], { event: "answer_token", data: { text: "café ✓" } });
  assert.equal(events[1].event, "done");
});
