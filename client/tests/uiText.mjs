// Static scan of the client's screen text (design layer 2, spec 2026-12-11 §1, §3, §6): type set below the 12px floor
// and English UI words. A heuristic — it reads the source, not the rendered page — used for the before/after counts
// and as a ratchet in uiText.test.mjs. The smoke suites check the rendered page (smokeKit.mjs).
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join, relative } from "node:path";
import ts from "typescript";

export const FLOOR_PX = 12;
// globals.css sets html to `text-sm` (0.875rem of the browser's 16px), so 1rem is 14px on every screen: Tailwind's
// `text-xs` (0.75rem) renders at 10.5px and `text-sm` at 12.25px.
export const ROOT_PX = 14;
// Tailwind's named sizes that fall below the floor at that root.
const NAMED_SMALL = /(?<![\w-])text-xs(?![\w-])/g;

/** Source files under `root` (client/src), tests and generated files excluded. */
export function sourceFiles(root) {
  const out = [];
  const walk = (dir) => {
    for (const name of readdirSync(dir)) {
      const path = join(dir, name);
      if (statSync(path).isDirectory()) walk(path);
      else if (/\.(tsx?|mjs|css)$/.test(name) && !/\.d\.ts$/.test(name)) out.push(path);
    }
  };
  walk(root);
  return out.sort();
}

const pxOf = (value, unit) => (unit === "px" ? value : value * ROOT_PX);

/**
 * Type set below the floor: Tailwind's `text-xs` and arbitrary sizes (`text-[10px]`), fontSize props and styles
 * (Recharts ticks, SVG text) and CSS `font-size`, rem and em counted at the 14px root. Returns `{file, line, kind, text}`
 * rows, one per use.
 */
export function smallTypeSites(root) {
  const rows = [];
  for (const path of sourceFiles(root)) {
    const file = relative(root, path);
    readFileSync(path, "utf8").split("\n").forEach((text, index) => {
      const add = (kind) => rows.push({ file, line: index + 1, kind, text: text.trim() });
      for (const match of text.matchAll(/text-\[(\d*\.?\d+)(px|rem|em)\]/g)) {
        if (pxOf(Number(match[1]), match[2]) < FLOOR_PX) add("class");
      }
      const named = text.match(NAMED_SMALL)?.length ?? 0;
      for (let i = 0; i < named; i += 1) add("class");
      if (path.endsWith(".css")) {
        for (const match of text.matchAll(/font-size:\s*(\d*\.?\d+)(px|rem|em)\b/g)) {
          if (pxOf(Number(match[1]), match[2]) < FLOOR_PX) add("css");
        }
      } else {
        for (const match of text.matchAll(/fontSize\s*[:=]\s*\{?\s*["']?(\d*\.?\d+)(px|rem|em)?["']?/g)) {
          if (pxOf(Number(match[1]), match[2] ?? "px") < FLOOR_PX) add("prop");
        }
      }
    });
  }
  return rows;
}

// Proper nouns, symbols and abbreviations that stay as they are (spec §3.3), with the products, units and codes the
// screens name. Anything else in Latin letters is a candidate. A line of names that stays as written (a list of
// sources, say) carries a `ui-text: names` comment on it or on the line above, and the scan passes it.
const KEEP = new Set(
  `KOSPI KOSDAQ KRX DART S&P NASDAQ Nasdaq VIX ETF ETFs PER PBR ROE EPS BPS DPS CPI CLI GDP FOMC FRED NBER ECOS OECD SEC
  GAAP CIK US KR KRW USD JPY WTI MA MDD VaR CVaR IPO TradingView AI API PDF ID SPY IEF HYG AUM NAV bp bps HY HHI RCM
  UNRATE PAYEMS FEDFUNDS USRECD CFD KST CSV JSON Insight Invest Safari iPhone Wi Fi Bitcoin Finnhub Massive OpenAlex
  NVDA Nvidia AAPL YY MM`
    .split(/\s+/)
    .filter(Boolean),
);

/** Latin words in `text` that are not kept names, symbols or units. */
export function englishWords(text) {
  const cleaned = text
    .replace(/https?:\/\/\S+/g, " ")
    .replace(/[A-Za-z0-9.+-]+@[A-Za-z0-9.-]+/g, " ")
    .replace(/&[a-z]+;/g, " ")
    // Placeholders filled in at run time ({error}) and formula notation (max(h, 20)).
    .replace(/\{[A-Za-z_]+\}/g, " ")
    .replace(/\b(?:max|min|log|exp|abs)\(/g, " ")
    .replace(/S&P|\b10-[KQ]\b/g, " ");
  const words = cleaned.match(/[A-Za-z][A-Za-z']*/g) ?? [];
  return words.filter((word) => word.length >= 2 && !KEEP.has(word) && !KEEP.has(word.toUpperCase()));
}

// JSX attributes and object keys whose string values reach the screen (or a screen reader).
const VISIBLE_ATTRS = new Set([
  "title", "label", "placeholder", "aria-label", "alt", "description", "hint", "eyebrow", "subtitle", "emptyLabel",
  "insufficientLabel", "changeLabel", "statusLabel", "reading", "source", "caption", "heading", "legend", "tooltip",
  "summary", "message", "kicker", "badge", "headline", "cta", "unit", "note", "empty", "emptyText", "lead", "meta",
]);
const VISIBLE_KEYS = new Set([
  ...VISIBLE_ATTRS, "name", "header", "headerName", "text", "short", "long", "what", "how", "caution", "detail",
  "axisLabel", "tag", "status", "action", "verdict", "reason", "body",
]);
const LABEL_MAP = /(LABEL|TITLE|TEXT|NAME|HEADER|COPY|WORD|MEANING|DESC|CAPTION|HINT|MESSAGE|PHRASE)/i;
// A lowercase token (or an anchor) is a key, a slice name or a link target, not a word on screen.
const CODE = /^(#?[a-z][a-z0-9_-]*)$/;
const PASS_BINARY = new Set([
  ts.SyntaxKind.AmpersandAmpersandToken, ts.SyntaxKind.BarBarToken, ts.SyntaxKind.QuestionQuestionToken,
  ts.SyntaxKind.PlusToken,
]);

/** Whether a literal's value flows to where it sits (a JSX child, an attribute value), not into a comparison or a key. */
function flowsUp(node, stop) {
  let child = node;
  let parent = node.parent;
  while (parent && parent !== stop) {
    switch (parent.kind) {
      case ts.SyntaxKind.ParenthesizedExpression:
      case ts.SyntaxKind.ArrayLiteralExpression:
      case ts.SyntaxKind.TemplateSpan:
      case ts.SyntaxKind.TemplateExpression:
      case ts.SyntaxKind.AsExpression:
      case ts.SyntaxKind.SatisfiesExpression:
      case ts.SyntaxKind.ArrowFunction:
      case ts.SyntaxKind.Block:
      case ts.SyntaxKind.ReturnStatement:
        break;
      case ts.SyntaxKind.ConditionalExpression:
        if (parent.condition === child) return false;
        break;
      case ts.SyntaxKind.BinaryExpression:
        if (!PASS_BINARY.has(parent.operatorToken.kind)) return false;
        break;
      case ts.SyntaxKind.PropertyAccessExpression:
        // `[...].map(...)`, `.join(" · ")`; not `.includes(...)` or `.indexOf(...)` checks.
        if (parent.expression !== child || !["map", "flatMap", "join", "concat", "filter", "slice"].includes(parent.name.text)) {
          return false;
        }
        break;
      case ts.SyntaxKind.CallExpression:
        // `["A", "B"].map(...)` and the function given to map; not arguments of other calls (keys, class names).
        if (parent.expression !== child) {
          const callee = parent.expression;
          if (!(ts.isPropertyAccessExpression(callee) && ["map", "flatMap"].includes(callee.name.text))) return false;
        }
        break;
      default:
        return false;
    }
    child = parent;
    parent = parent.parent;
  }
  return parent === stop;
}

function literalText(node) {
  if (ts.isStringLiteral(node) || ts.isNoSubstitutionTemplateLiteral(node)) return node.text;
  if (ts.isTemplateExpression(node)) return [node.head.text, ...node.templateSpans.map((span) => span.literal.text)].join(" ");
  return null;
}

/** English UI candidates: `{file, line, text, words}` per source line (one row per line). */
export function englishSites(root) {
  const rows = new Map();
  for (const path of sourceFiles(root)) {
    if (path.endsWith(".css")) continue;
    const file = relative(root, path);
    const source = readFileSync(path, "utf8");
    const kind = path.endsWith(".tsx") ? ts.ScriptKind.TSX : path.endsWith(".ts") ? ts.ScriptKind.TS : ts.ScriptKind.JS;
    const sf = ts.createSourceFile(path, source, ts.ScriptTarget.Latest, true, kind);
    const lines = source.split("\n");
    const add = (node, text) => {
      const words = englishWords(text);
      if (words.length === 0) return;
      const line = sf.getLineAndCharacterOfPosition(node.getStart(sf)).line + 1;
      if (/ui-text: names/.test(`${lines[line - 2] ?? ""}\n${lines[line - 1]}`)) return;
      const key = `${file}:${line}`;
      if (!rows.has(key)) rows.set(key, { file, line, text: text.trim().replace(/\s+/g, " "), words });
    };
    const visit = (node) => {
      if (ts.isJsxText(node)) {
        // Not the CSS or script inside <style> and <script>.
        const owner = node.parent && ts.isJsxElement(node.parent) ? node.parent.openingElement.tagName.getText(sf) : "";
        if (owner !== "style" && owner !== "script") add(node, node.text);
      } else {
        const text = literalText(node);
        if (text !== null) {
          // A JSX child: {"..."}, {cond ? "A" : "B"}.
          const expression = ts.findAncestor(node, (n) => ts.isJsxExpression(n) || ts.isJsxAttribute(n) || ts.isStatement(n));
          // A lowercase token passed through an array is a key (["inbox", "검토함"]), not a word on screen.
          const key = CODE.test(text) && ts.isArrayLiteralExpression(node.parent);
          const holder = expression && ts.isJsxExpression(expression) && ts.isJsxElement(expression.parent)
            ? expression.parent.openingElement.tagName.getText(sf) : "";
          const code = key || holder === "style" || holder === "script";
          if (expression && ts.isJsxExpression(expression) && !ts.isJsxAttribute(expression.parent) && !code && flowsUp(node, expression)) {
            add(node, text);
          }
          // A visible attribute: title="...", label={cond ? "A" : "B"}.
          const attribute = ts.findAncestor(node, (n) => ts.isJsxAttribute(n) || ts.isStatement(n));
          if (attribute && ts.isJsxAttribute(attribute)) {
            const name = attribute.name.getText(sf);
            const owner = attribute.parent.parent;
            const tag = ts.isJsxOpeningLikeElement(owner) ? owner.tagName.getText(sf) : "";
            const visible = VISIBLE_ATTRS.has(name) || (name === "name" && /^[A-Z]/.test(tag));
            const init = attribute.initializer;
            if (visible && init && (init === node || (ts.isJsxExpression(init) && flowsUp(node, init)))) add(node, text);
          }
          // An object property whose key reaches the screen, or any value of a label map (const LABELS = {...}).
          const property = node.parent;
          if (property && ts.isPropertyAssignment(property) && property.initializer === node) {
            const key = property.name.getText(sf).replace(/["']/g, "");
            const holder = property.parent?.parent;
            const mapName = holder && ts.isVariableDeclaration(holder) ? holder.name.getText(sf) : "";
            const label = ["label", "title", "header", "headerName", "text"].includes(key);
            if ((VISIBLE_KEYS.has(key) || LABEL_MAP.test(mapName)) && (label || !CODE.test(text))) add(node, text);
          }
        }
      }
      ts.forEachChild(node, visit);
    };
    visit(sf);
  }
  return [...rows.values()];
}
