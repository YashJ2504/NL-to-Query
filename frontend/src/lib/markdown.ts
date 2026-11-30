// A deliberately tiny markdown subset parser for streamed answers:
// paragraphs, line breaks, "-"/"*" bullet lists, "1." ordered lists, "#" headings,
// **bold**, *italic* / _italic_, and `inline code`. Pure: returns an AST that a
// React component renders (no HTML strings, so no injection risk).

export type Inline =
  | { t: "text"; v: string }
  | { t: "bold"; c: Inline[] }
  | { t: "italic"; c: Inline[] }
  | { t: "code"; v: string }
  | { t: "br" };

export type Block =
  | { t: "p"; c: Inline[] }
  | { t: "h"; level: number; c: Inline[] }
  | { t: "ul"; items: Inline[][] }
  | { t: "ol"; start: number; items: Inline[][] };

export function parseInline(src: string): Inline[] {
  const out: Inline[] = [];
  let text = "";
  const flush = () => {
    if (text) out.push({ t: "text", v: text });
    text = "";
  };
  let i = 0;
  while (i < src.length) {
    const rest = src.slice(i);
    if (rest[0] === "`") {
      const end = src.indexOf("`", i + 1);
      if (end > i + 1) {
        flush();
        out.push({ t: "code", v: src.slice(i + 1, end) });
        i = end + 1;
        continue;
      }
    }
    if (rest.startsWith("**") || rest.startsWith("__")) {
      const marker = rest.slice(0, 2);
      const end = src.indexOf(marker, i + 2);
      if (end > i + 2) {
        flush();
        out.push({ t: "bold", c: parseInline(src.slice(i + 2, end)) });
        i = end + 2;
        continue;
      }
    }
    if ((rest[0] === "*" || rest[0] === "_") && rest[1] && rest[1] !== " ") {
      const marker = rest[0];
      const end = src.indexOf(marker, i + 1);
      // Avoid treating snake_case identifiers as italics.
      const prev = i > 0 ? src[i - 1] : " ";
      const okStart = marker === "*" || !/\w/.test(prev);
      if (end > i + 1 && okStart && src[end - 1] !== " ") {
        flush();
        out.push({ t: "italic", c: parseInline(src.slice(i + 1, end)) });
        i = end + 1;
        continue;
      }
    }
    text += src[i];
    i++;
  }
  flush();
  return out;
}

function inlineWithBreaks(lines: string[]): Inline[] {
  const out: Inline[] = [];
  lines.forEach((line, idx) => {
    if (idx > 0) out.push({ t: "br" });
    out.push(...parseInline(line));
  });
  return out;
}

const UL = /^\s*[-*+]\s+(.*)$/;
const OL = /^\s*(\d+)[.)]\s+(.*)$/;
const H = /^(#{1,6})\s+(.*)$/;

export function parseMarkdown(src: string): Block[] {
  const lines = src.replace(/\r\n?/g, "\n").split("\n");
  const blocks: Block[] = [];
  let para: string[] = [];

  const flushPara = () => {
    if (para.length) blocks.push({ t: "p", c: inlineWithBreaks(para) });
    para = [];
  };

  for (const line of lines) {
    if (line.trim() === "") {
      flushPara();
      continue;
    }
    const h = H.exec(line);
    if (h) {
      flushPara();
      blocks.push({ t: "h", level: h[1].length, c: parseInline(h[2]) });
      continue;
    }
    const ul = UL.exec(line);
    if (ul) {
      flushPara();
      const last = blocks[blocks.length - 1];
      if (last && last.t === "ul") last.items.push(parseInline(ul[1]));
      else blocks.push({ t: "ul", items: [parseInline(ul[1])] });
      continue;
    }
    const ol = OL.exec(line);
    if (ol) {
      flushPara();
      const last = blocks[blocks.length - 1];
      if (last && last.t === "ol") last.items.push(parseInline(ol[2]));
      else blocks.push({ t: "ol", start: Number(ol[1]) || 1, items: [parseInline(ol[2])] });
      continue;
    }
    para.push(line);
  }
  flushPara();
  return blocks;
}
