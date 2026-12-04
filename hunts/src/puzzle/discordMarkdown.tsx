import React from "react";

// A small renderer for the Markdown Discord uses in chat: **bold**, *italic*,
// __underline__, ~~strike~~, ||spoilers||, `code`, ```code blocks```,
// > quotes, links and <@id> mentions. It builds React elements (never HTML
// strings), so message text can't inject markup.

export interface MarkdownContext {
  // Discord user id -> display name.
  mentions: Record<string, string>;
}

type Render = (
  match: RegExpExecArray,
  ctx: MarkdownContext,
  key: string
) => React.ReactNode;

interface Rule {
  re: RegExp;
  render: Render;
}

function Spoiler({ children }: { children: React.ReactNode }) {
  const [shown, setShown] = React.useState(false);
  return (
    <span
      className={`cb-md-spoiler${shown ? " cb-md-spoiler-shown" : ""}`}
      onClick={() => setShown(true)}
      role="button"
      tabIndex={0}
    >
      {children}
    </span>
  );
}

const link = (href: string, text: React.ReactNode, key: string) => (
  <a key={key} href={href} target="_blank" rel="noopener noreferrer">
    {text}
  </a>
);

// Earlier rules win when two match at the same place.
const INLINE_RULES: Rule[] = [
  {
    re: /``([^`][\s\S]*?)``|`([^`\n]+)`/,
    render: (m, _ctx, key) => <code key={key}>{m[1] ?? m[2]}</code>,
  },
  {
    re: /\|\|([\s\S]+?)\|\|/,
    render: (m, ctx, key) => (
      <Spoiler key={key}>{inline(m[1], ctx, key)}</Spoiler>
    ),
  },
  {
    re: /\*\*\*([\s\S]+?)\*\*\*/,
    render: (m, ctx, key) => (
      <strong key={key}>
        <em>{inline(m[1], ctx, key)}</em>
      </strong>
    ),
  },
  {
    re: /\*\*([\s\S]+?)\*\*/,
    render: (m, ctx, key) => (
      <strong key={key}>{inline(m[1], ctx, key)}</strong>
    ),
  },
  {
    re: /__([\s\S]+?)__/,
    render: (m, ctx, key) => <u key={key}>{inline(m[1], ctx, key)}</u>,
  },
  {
    re: /\*([^\s*](?:[\s\S]*?[^\s*])?)\*/,
    render: (m, ctx, key) => <em key={key}>{inline(m[1], ctx, key)}</em>,
  },
  {
    // _italic_, but not snake_case_words.
    // (No lookbehind: the target is ES6, so the preceding character is
    // matched and put back.)
    re: /(^|[^A-Za-z0-9])_([^\s_](?:[\s\S]*?[^\s_])?)_(?![A-Za-z0-9])/,
    render: (m, ctx, key) => (
      <React.Fragment key={key}>
        {m[1]}
        <em>{inline(m[2], ctx, key)}</em>
      </React.Fragment>
    ),
  },
  {
    re: /~~([\s\S]+?)~~/,
    render: (m, ctx, key) => <s key={key}>{inline(m[1], ctx, key)}</s>,
  },
  {
    re: /<@!?(\d+)>/,
    render: (m, ctx, key) => (
      <span key={key} className="cb-md-mention">
        @{ctx.mentions[m[1]] ?? "unknown"}
      </span>
    ),
  },
  {
    re: /<@&(\d+)>/,
    render: (_m, _ctx, key) => (
      <span key={key} className="cb-md-mention">
        @role
      </span>
    ),
  },
  {
    re: /<#(\d+)>/,
    render: (_m, _ctx, key) => (
      <span key={key} className="cb-md-mention">
        #channel
      </span>
    ),
  },
  {
    re: /<(a?):(\w+):(\d+)>/,
    render: (m, _ctx, key) => (
      <img
        key={key}
        className="cb-md-emoji"
        alt={`:${m[2]}:`}
        title={`:${m[2]}:`}
        src={`https://cdn.discordapp.com/emojis/${m[3]}.${
          m[1] ? "gif" : "png"
        }?size=32`}
      />
    ),
  },
  {
    re: /\[([^\]\n]+)\]\(<?(https?:\/\/[^\s)>]+)>?\)/,
    render: (m, _ctx, key) => link(m[2], m[1], key),
  },
  {
    re: /<(https?:\/\/[^\s>]+)>|(https?:\/\/[^\s<]+[^\s<.,:;"')\]!?*_~|])/,
    render: (m, _ctx, key) => link(m[1] ?? m[2], m[1] ?? m[2], key),
  },
];

function inline(
  text: string,
  ctx: MarkdownContext,
  keyPrefix: string
): React.ReactNode[] {
  const out: React.ReactNode[] = [];
  let rest = text;
  let n = 0;
  while (rest) {
    let best: { match: RegExpExecArray; rule: Rule } | null = null;
    for (const rule of INLINE_RULES) {
      const match = rule.re.exec(rest);
      if (match && (!best || match.index < best.match.index)) {
        best = { match, rule };
      }
    }
    if (!best) {
      out.push(rest);
      break;
    }
    const { match, rule } = best;
    if (match.index > 0) {
      out.push(rest.slice(0, match.index));
    }
    out.push(rule.render(match, ctx, `${keyPrefix}.${n++}`));
    rest = rest.slice(match.index + match[0].length);
  }
  return out;
}

// Lines, with "> " quotes grouped into blockquotes.
function blocks(
  text: string,
  ctx: MarkdownContext,
  keyPrefix: string
): React.ReactNode[] {
  const out: React.ReactNode[] = [];
  const lines = text.split("\n");
  let i = 0;
  let n = 0;
  while (i < lines.length) {
    const key = `${keyPrefix}.${n++}`;
    if (lines[i].startsWith(">>> ")) {
      const quoted = [lines[i].slice(4), ...lines.slice(i + 1)].join("\n");
      out.push(
        <blockquote key={key} className="cb-md-quote">
          {inline(quoted, ctx, key)}
        </blockquote>
      );
      break;
    }
    if (lines[i].startsWith("> ") || lines[i] === ">") {
      const quoted: string[] = [];
      while (
        i < lines.length &&
        (lines[i].startsWith("> ") || lines[i] === ">")
      ) {
        quoted.push(lines[i].slice(2));
        i++;
      }
      out.push(
        <blockquote key={key} className="cb-md-quote">
          {withBreaks(quoted, ctx, key)}
        </blockquote>
      );
      continue;
    }
    const plain: string[] = [];
    while (
      i < lines.length &&
      !lines[i].startsWith("> ") &&
      lines[i] !== ">" &&
      !lines[i].startsWith(">>> ")
    ) {
      plain.push(lines[i]);
      i++;
    }
    out.push(
      <React.Fragment key={key}>{withBreaks(plain, ctx, key)}</React.Fragment>
    );
  }
  return out;
}

// Newlines are kept by the message body's `white-space: pre-wrap`.
function withBreaks(lines: string[], ctx: MarkdownContext, keyPrefix: string) {
  return inline(lines.join("\n"), ctx, keyPrefix);
}

export function renderDiscordMarkdown(
  text: string,
  ctx: MarkdownContext
): React.ReactNode[] {
  // Code blocks first: nothing inside them is formatted.
  const out: React.ReactNode[] = [];
  const fence = /```(?:([\w+-]+)\n)?([\s\S]*?)```/g;
  let last = 0;
  let n = 0;
  for (let m = fence.exec(text); m; m = fence.exec(text)) {
    if (m.index > last) {
      out.push(...blocks(text.slice(last, m.index), ctx, `t${n++}`));
    }
    out.push(
      <pre key={`c${n++}`} className="cb-md-codeblock">
        <code>{m[2].replace(/^\n/, "")}</code>
      </pre>
    );
    last = m.index + m[0].length;
  }
  if (last < text.length) {
    out.push(...blocks(text.slice(last), ctx, `t${n++}`));
  }
  return out;
}
