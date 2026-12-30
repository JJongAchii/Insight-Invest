import test from "node:test";
import assert from "node:assert/strict";
import { countChips, filingsShown, newsHeading, newsSpan, stampText } from "../src/lib/stockFeed.mjs";

const news = (extra = {}) => ({ state: "ready", since: "2026-12-01T09:00:00+09:00", checked_at: "2026-12-30T10:05:00+09:00", days: 30, items: [], ...extra });

test("a stamp reads in Korean time whatever the reader's zone", () => {
  assert.equal(stampText("2026-12-30T01:05:00+00:00"), "12월 30일 10:05");
  assert.equal(stampText("2026-12-30T00:03:00+09:00"), "12월 30일 00:03");
  assert.equal(stampText(null), "—");
});

test("the span says since when until a full month has been kept", () => {
  assert.equal(newsSpan(news()), "12월 1일부터");
  assert.equal(newsSpan(news({ since: "2026-11-30T09:00:00+09:00" })), "최근 30일");
  assert.equal(newsSpan(news({ since: "2026-12-30T10:00:00+09:00" })), "12월 30일부터");
});

test("the heading counts news and notes apart and says so when there is none", () => {
  const items = [{ kind: "news" }, { kind: "note" }, { kind: "news" }];
  assert.equal(newsHeading(news({ items })), "12월 1일부터 제목에 나온 뉴스 2건, 장중 노트 1건");
  assert.equal(newsHeading(news({ items: items.slice(0, 1) })), "12월 1일부터 제목에 나온 뉴스 1건");
  assert.equal(newsHeading(news({ items: items.slice(1, 2) })), "12월 1일부터 장중 노트 1건, 제목에 나온 뉴스는 없음");
  assert.equal(newsHeading(news({ since: "2026-11-01T00:00:00+09:00" })), "최근 30일 이 종목이 제목에 나온 뉴스가 없습니다");
});

const filing = (id, ownership) => ({ id, ownership });

test("ownership filings are left out until asked for, unless there is nothing else", () => {
  const mixed = [filing("a", true), filing("b", false), filing("c", true)];
  assert.deepEqual(filingsShown(mixed, false).map((f) => f.id), ["b"]);
  assert.deepEqual(filingsShown(mixed, true).map((f) => f.id), ["a", "b", "c"]);
  assert.deepEqual(filingsShown([filing("a", true)], false).map((f) => f.id), ["a"]);
});

test("type counts read largest first, ties by name", () => {
  assert.deepEqual(countChips({ 거래소공시: 3, 지분공시: 1204, 정기공시: 3 }), [
    { label: "지분공시 1,204건" }, { label: "거래소공시 3건" }, { label: "정기공시 3건" }]);
  assert.deepEqual(countChips({}), []);
});
