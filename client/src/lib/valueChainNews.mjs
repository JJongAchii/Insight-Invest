// @ts-check
// 가치사슬 '단계별 보도'(/insight 섹터·테마 탭, 설계 2026-12-11 가치사슬 §5)의 순수 함수. 기사를 고르는 일은 서버
// (module/value_chain_news.py)가 끝냈고, 여기서는 보고서의 단계 순서로 늘어놓고 모은 기간을 말한다.

import { stampText } from "./stockFeed.mjs";
import { UNSTAGED_NAME } from "./valueChain.mjs";

/**
 * 보도가 있는 단계만, 노선도 순서로(단계 미정은 끝).
 * @template T
 * @param {{ key: string, stages: ReadonlyArray<{ key: string, name: string }>, unstaged: { key: string } | null }} chain
 * @param {{ chains: Record<string, Record<string, { count: number, items: T[] }>> } | undefined} part
 * @returns {{ key: string, name: string, count: number, items: T[] }[]}
 */
export function newsStages(chain, part) {
  const found = part?.chains[chain.key] ?? {};
  const blocks = [...chain.stages, ...(chain.unstaged ? [{ key: chain.unstaged.key, name: UNSTAGED_NAME }] : [])];
  return blocks.flatMap(({ key, name }) => (found[key] ? [{ key, name, ...found[key] }] : []));
}

/**
 * "양극재 · 장비 종목이 보도에 나왔습니다" — 넷 이상이면 수만 말한다.
 * @param {{ name: string, stages: ReadonlyArray<unknown> }} chain
 * @param {ReadonlyArray<{ name: string }>} rows
 */
export function newsTitle(chain, rows) {
  if (!rows.length) return `이 기간 ${chain.name} 체인 종목이 나온 보도가 없습니다`;
  if (rows.length > 3) return `${chain.name} 체인 ${rows.length}곳의 종목이 보도에 나왔습니다`;
  return `${rows.map((row) => row.name).join(" · ")} 종목이 보도에 나왔습니다`;
}

/**
 * 기간을 다 모으지 못했을 때의 말. 빈 날을 '보도 없음'으로 읽지 않게 한다. 다 모았으면 null.
 * @param {"full" | "partial" | "none"} covered @param {string | null} since
 */
export function newsCoverage(covered, since) {
  if (covered === "full") return null;
  if (covered === "none") return `이 기간의 뉴스는 모으지 않았습니다. ${stampText(since)}부터 모으기 시작했습니다.`;
  return `${stampText(since)}부터 모은 뉴스입니다. 이 기간에서 그 전에 나온 글은 빠졌을 수 있습니다.`;
}
