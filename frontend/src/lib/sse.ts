// Incremental Server-Sent Events parser (pure, no DOM / fetch dependencies).
//
// Feed it decoded text chunks in any size; it buffers partial lines and only
// emits an event once the blank line that terminates it has arrived.
// Follows the WHATWG SSE parsing rules that matter here:
//   - lines end with \n, \r\n or \r (a trailing \r is held until the next chunk)
//   - lines starting with ":" are comments (keep-alives) and are ignored
//   - "field: value" strips exactly one leading space from the value
//   - multiple data: lines are joined with "\n"
//   - an event with no data: lines is not dispatched
//   - the event name defaults to "message"

export interface RawSSEEvent {
  event: string;
  data: string;
  id?: string;
}

export interface SSEParser {
  /** Push a chunk of text; returns any events completed by it. */
  feed(chunk: string): RawSSEEvent[];
  /**
   * Call at end of stream. Processes a final unterminated line and, leniently,
   * dispatches a pending event even if the closing blank line never arrived.
   */
  flush(): RawSSEEvent[];
}

export function createSSEParser(): SSEParser {
  let buffer = "";
  let eventName = "";
  let dataLines: string[] = [];
  let lastId: string | undefined;

  function dispatch(out: RawSSEEvent[]) {
    if (dataLines.length > 0) {
      const ev: RawSSEEvent = { event: eventName || "message", data: dataLines.join("\n") };
      if (lastId !== undefined) ev.id = lastId;
      out.push(ev);
    }
    eventName = "";
    dataLines = [];
  }

  function processLine(line: string, out: RawSSEEvent[]) {
    if (line === "") {
      dispatch(out);
      return;
    }
    if (line.startsWith(":")) return; // comment / keep-alive
    const colon = line.indexOf(":");
    let field: string;
    let value: string;
    if (colon === -1) {
      field = line;
      value = "";
    } else {
      field = line.slice(0, colon);
      value = line.slice(colon + 1);
      if (value.startsWith(" ")) value = value.slice(1);
    }
    switch (field) {
      case "event":
        eventName = value;
        break;
      case "data":
        dataLines.push(value);
        break;
      case "id":
        if (!value.includes("\0")) lastId = value;
        break;
      default:
        // "retry" and unknown fields are ignored.
        break;
    }
  }

  function consume(final: boolean): RawSSEEvent[] {
    const out: RawSSEEvent[] = [];
    let start = 0;
    let i = 0;
    while (i < buffer.length) {
      const c = buffer[i];
      if (c === "\n" || c === "\r") {
        // A lone \r at the very end may be the first half of \r\n: wait for more.
        if (c === "\r" && i === buffer.length - 1 && !final) break;
        processLine(buffer.slice(start, i), out);
        if (c === "\r" && buffer[i + 1] === "\n") i++;
        start = i + 1;
      }
      i++;
    }
    buffer = buffer.slice(start);
    if (final) {
      if (buffer.length > 0) processLine(buffer, out);
      buffer = "";
      dispatch(out);
    }
    return out;
  }

  return {
    feed(chunk: string) {
      buffer += chunk;
      return consume(false);
    },
    flush() {
      return consume(true);
    },
  };
}
