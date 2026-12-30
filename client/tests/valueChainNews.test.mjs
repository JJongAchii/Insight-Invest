import test from "node:test";
import assert from "node:assert/strict";
import { newsCoverage, newsStages, newsTitle } from "../src/lib/valueChainNews.mjs";

const CHAIN = {
  key: "battery", name: "2차전지", unstaged: { key: "unstaged" },
  stages: [{ key: "B1", name: "원료" }, { key: "B2", name: "양극재" }, { key: "B4", name: "장비" }, { key: "B6", name: "셀" }],
};
const found = (count) => ({ count, items: [{ title: "기사" }] });

test("stages with articles come in the map's order, 단계 미정 last", () => {
  const part = { chains: { battery: { unstaged: found(1), B6: found(3), B2: found(2) }, defense: { D1: found(1) } } };
  assert.deepEqual(newsStages(CHAIN, part).map((row) => [row.name, row.count]), [["양극재", 2], ["셀", 3], ["단계 미정", 1]]);
  assert.deepEqual(newsStages(CHAIN, { chains: {} }), []);
  assert.deepEqual(newsStages(CHAIN, undefined), []);
  assert.deepEqual(newsStages({ ...CHAIN, unstaged: null }, { chains: { battery: { B1: found(1) } } }).map((row) => row.key), ["B1"]);
});

test("the title names up to three stages, then only counts them", () => {
  const rows = CHAIN.stages.map(({ name }) => ({ name }));
  assert.equal(newsTitle(CHAIN, rows.slice(1, 3)), "양극재 · 장비 종목이 보도에 나왔습니다");
  assert.equal(newsTitle(CHAIN, rows), "2차전지 체인 4곳의 종목이 보도에 나왔습니다");
  assert.equal(newsTitle(CHAIN, []), "이 기간 2차전지 체인 종목이 나온 보도가 없습니다");
});

test("a window not fully collected says since when", () => {
  const since = "2026-12-30T13:29:29+09:00";
  assert.equal(newsCoverage("full", since), null);
  assert.equal(newsCoverage("partial", since), "12월 30일 13:29부터 모은 뉴스입니다. 이 기간에서 그 전에 나온 글은 빠졌을 수 있습니다.");
  assert.equal(newsCoverage("none", since), "이 기간의 뉴스는 모으지 않았습니다. 12월 30일 13:29부터 모으기 시작했습니다.");
});
