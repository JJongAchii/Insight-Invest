// Design layer 2 (spec 2026-12-11 §1, §3, §6): the source sets no type below the 12px floor and puts no English UI
// words on screen. The scan is a heuristic over the source (uiText.mjs); the smoke suites check the rendered pages.
import assert from "node:assert/strict";
import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

import { englishSites, englishWords, smallTypeSites } from "./uiText.mjs";

const SRC = fileURLToPath(new URL("../src", import.meta.url));

test("no type in the client source sits below the 12px floor", () => {
  const rows = smallTypeSites(SRC).map((row) => `${row.file}:${row.line} ${row.text}`);
  assert.deepEqual(rows, []);
});

test("no English UI words reach the screen; translate them or, for a proper noun, add it to KEEP in uiText.mjs", () => {
  const rows = englishSites(SRC).map((row) => `${row.file}:${row.line} {${row.words.join(",")}} ${row.text}`);
  assert.deepEqual(rows, []);
});

test("kept names, symbols, placeholders and formulas are not English UI words", () => {
  assert.deepEqual(englishWords("KOSPI·S&P 500 ETF의 PER과 CPI, FRED·NBER 자료"), []);
  assert.deepEqual(englishWords("본문을 뽑다가 실패했습니다({error})."), []);
  assert.deepEqual(englishWords("덩어리 길이 max(h, 20)거래일"), []);
  assert.deepEqual(englishWords("Action Center · View All"), ["Action", "Center", "View", "All"]);
  assert.deepEqual(englishWords("Max Drawdown"), ["Max", "Drawdown"]);
});

test("the scan finds small type (text-xs too) and English in classes, chart props, CSS, JSX text and label maps; marked names pass", () => {
  const root = mkdtempSync(join(tmpdir(), "ui-text-"));
  try {
    writeFileSync(
      join(root, "Card.tsx"),
      [
        'const LABELS = { ret: "Return", vol: "변동성" };',
        "export default function Card() {",
        "  return (",
        '    <section title="Rolling Performance">',
        '      <p className="text-[10px] sm:text-xs">Last build</p>',
        "      <svg><text fontSize={9}>KOSPI</text></svg>",
        "      {/* ui-text: names */}",
        "      <p>Acme Research</p>",
        "      <p>{LABELS.ret} Acme Research</p>",
        "    </section>",
        "  );",
        "}",
      ].join("\n"),
    );
    // 1rem is 14px here: .875rem (12.25px) holds the floor, .83rem (11.6px) does not.
    writeFileSync(join(root, "card.module.css"), ".tick { font-size: 11px; }\n.body { font-size: 0.875rem; }\n.note { font-size: .83rem; }\n");
    assert.deepEqual(
      smallTypeSites(root).map((row) => `${row.file}:${row.line}:${row.kind}`),
      ["Card.tsx:5:class", "Card.tsx:5:class", "Card.tsx:6:prop", "card.module.css:1:css", "card.module.css:3:css"],
    );
    assert.deepEqual(
      englishSites(root).map((row) => `${row.line}:${row.words.join(",")}`).sort(),
      ["1:Return", "4:Rolling,Performance", "5:Last,build", "9:Acme,Research"],
    );
  } finally {
    rmSync(root, { recursive: true, force: true });
  }
});
