// Page notes, the reader's first chunk and the overview's conclusion headings (institutions spec 2026-12-10 §3, §4).
import test from "node:test";
import assert from "node:assert/strict";
import {
  changesTitle, chunkStart, documentDate, isWebFormat, overviewSentences, pageHref, pageLabel, pageRefs, readerPage,
} from "../src/lib/institutionsNotes.mjs";

test("page notes: at most three distinct pages, in order, labelled by format", () => {
  const evidence = [{ page: 7, text: "x" }, { page: 4, text: "y" }, { page: 7, text: "z" }, { page: 12 }, { page: 2 }];
  assert.deepEqual(pageRefs(evidence), [2, 4, 7]);
  assert.deepEqual(pageRefs([{ page: 0 }, { page: null }, { page: 1.5 }, {}]), []);
  assert.deepEqual(pageRefs(undefined), []);
  assert.equal(pageLabel("pdf", 4), "p.4");
  assert.equal(pageLabel("html", 4), "부분 4");
  assert.equal(pageLabel("podcast", 2), "부분 2");
  assert.ok(isWebFormat("html") && !isWebFormat("pdf") && !isWebFormat(null));
});

test("a page note opens the reader at its page, or the original when the reader cannot", () => {
  const doc = { docId: "abc", reader: true, url: "https://example.com/report.pdf", format: "pdf" };
  assert.equal(pageHref(4, doc), "/institutions/docs/abc/read?page=4");
  assert.equal(pageHref(4, { ...doc, reader: false }), "https://example.com/report.pdf#page=4");
  assert.equal(pageHref(4, { ...doc, reader: false, url: "https://example.com/report.pdf#view=fit" }), "https://example.com/report.pdf#page=4");
  assert.equal(pageHref(3, { ...doc, reader: false, url: "https://example.com/article", format: "html" }), "https://example.com/article");
  assert.equal(pageHref(3, { ...doc, reader: false, url: null }), null);
});

test("the reader opens the chunk that holds the requested page", () => {
  assert.equal(readerPage("14"), 14);
  for (const value of ["0", "-3", "abc", "1.5", "", undefined, null, "9999999"]) assert.equal(readerPage(value), null, String(value));
  assert.equal(readerPage(["3", "8"]), 3);
  assert.equal(chunkStart(14, 10), 11);
  assert.equal(chunkStart(10, 10), 1);
  assert.equal(chunkStart(11, 10), 11);
  assert.equal(chunkStart(null, 10), 1);
});

test("a document is dated like the briefing: the earlier of first seen and published", () => {
  assert.equal(documentDate({ first_seen_at: "2026-11-30T07:30:00+00:00", issue_date: "2026-11-27" }), "2026-11-27");
  assert.equal(documentDate({ first_seen_at: "2026-11-30T07:30:00+00:00", published_at: "2026-12-02T00:00:00+00:00" }), "2026-11-30T07:30:00+00:00");
  assert.equal(documentDate({ first_seen_at: "2026-11-30T07:30:00+00:00" }), "2026-11-30T07:30:00+00:00");
});

const topic = (name, counts, agreement, stances = ["확대", "중립", "축소"]) => ({ name, stances, counts, agreement });

test("the overview names the two widest agreements of four or more firms and the widest split, numbers only", () => {
  const topics = [
    topic("미국 주식", [7, 2, 0], "consensus"),
    topic("크레딧", [5, 0, 0], "consensus"),
    topic("금", [3, 0, 0], "consensus"),
    topic("AI 투자 사이클", [10, 1, 0], "consensus"),
    topic("미국 장기금리(10년)", [3, 3, 2], "disagreement", ["상승", "횡보", "하락"]),
    topic("미국 경기", [2, 2, 0], "disagreement", ["견조", "둔화", "침체 위험"]),
    topic("달러", [1, 1, 1], null),
  ];
  assert.deepEqual(overviewSentences(topics), [
    "AI 투자 사이클은 11곳 중 10곳이 '확대'입니다.",
    "미국 주식은 9곳 중 7곳이 '확대'입니다.",
    "미국 장기금리(10년)는 상승 3·횡보 3·하락 2로 엇갈립니다.",
  ]);
  assert.deepEqual(overviewSentences([topic("크레딧", [5, 0, 0], "consensus")]), ["크레딧은 5곳 모두 '확대'입니다."]);
  assert.deepEqual(overviewSentences([topic("미국 경기", [4, 3, 0], "disagreement", ["견조", "둔화", "침체 위험"])]), [
    "미국 경기는 견조 4·둔화 3으로 엇갈립니다.",
  ]);
  assert.deepEqual(overviewSentences([topic("금", [3, 0, 0], "consensus"), topic("달러", [1, 1, 1], null)]), []);
});

test("the changes title counts stances and forecasts, leaving out what is zero", () => {
  assert.equal(changesTitle(3, 2), "이번 주 바뀐 것 · 입장 3건 · 전망 2건");
  assert.equal(changesTitle(0, 2), "이번 주 바뀐 것 · 전망 2건");
  assert.equal(changesTitle(4, 0), "이번 주 바뀐 것 · 입장 4건");
  assert.equal(changesTitle(0, 0), "이번 주 바뀐 것");
});
