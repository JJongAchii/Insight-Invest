import test from "node:test";
import assert from "node:assert/strict";
import {
  DEFAULT_SORT, cellNote, heatStrength, perText, scatterLayout, scatterTicks, sortEarnings,
} from "../src/lib/sectorEarnings.mjs";

const cell = (price, eps, extra = {}) => ({
  state: "ok", base_date: "2025-12-26", price_chg: price, eps_chg: eps,
  per_chg: (1 + price) / (1 + eps) - 1, per_then: 10, quad: "up_up", ...extra,
});
const row = (code, name, y1, extra = {}) => ({
  code, name, display_name: `코스피 ${name}`, market: "KOSPI", role: "industry", launch: "1990-01-03", per: 8, pctile: 40,
  horizons: { y1 }, ...extra,
});
const NO_PER = { state: "no_per", base_date: "2025-12-26", price_chg: -0.1, eps_chg: null, per_chg: null, per_then: null, quad: null };

test("비교선(시장·제조)은 늘 맨 위이고, 값이 없는 업종은 어느 방향으로 정렬해도 끝이다", () => {
  const rows = [
    row("1005", "화학", cell(0.1, 0.5)), row("1006", "종이", NO_PER), row("1008", "금속", cell(0.3, -0.2)),
    row("1027", "제조", cell(9, 9), { role: "aggregate" }), row("1001", "코스피", cell(-0.9, 9), { role: "market" }),
  ];
  const names = (sort) => sortEarnings(rows, "y1", sort).map((r) => r.name);
  assert.deepEqual(names({ key: "eps_chg", dir: "desc" }), ["코스피", "제조", "화학", "금속", "종이"]);
  assert.deepEqual(names({ key: "eps_chg", dir: "asc" }), ["코스피", "제조", "금속", "화학", "종이"]);
  assert.deepEqual(names(DEFAULT_SORT), ["코스피", "제조", "금속", "화학", "종이"]);
  assert.equal(rows[0].name, "화학"); // 받은 배열은 그대로 둔다
});

test("나누지 못한 까닭을 적자라고 단정하지 않는다", () => {
  assert.equal(cellNote(row("1", "화학", cell(0.1, 0.1)), "y1"), null);
  assert.equal(cellNote(row("1", "종이", NO_PER), "y1"), "거래소가 PER을 내지 않음");
  assert.equal(cellNote(row("1", "화학", { ...cell(0, 0), state: "tiny", eps_chg: null }), "y1"), "이익이 아주 적어 나누지 않음");
  assert.equal(cellNote(row("1", "IT 서비스", { ...NO_PER, state: "new", price_chg: null }, { launch: "2024-12-09" }), "y1"), "2024년 12월 발표");
});

test("PER은 두 값을 함께 적고, 없는 쪽은 줄표로 적는다", () => {
  assert.equal(perText(row("1", "화학", cell(0.1, 0.1, { per_then: 22.84 }), { per: 5.87 }), "y1"), "22.8 → 5.9");
  assert.equal(perText(row("1", "종이", NO_PER, { per: null }), "y1"), "—");
  assert.equal(perText(row("1", "종이", NO_PER, { per: 8 }), "y1"), "— → 8.0");
  assert.equal(perText(row("1", "화학", cell(0, 0, { per_then: 1087.57 })), "y1"), "1,087.6 → 8.0");
});

test("농도는 두 배·절반에서 가득 차고, 오르내림의 크기를 같게 다룬다", () => {
  assert.equal(heatStrength(0), 0);
  assert.equal(heatStrength(1), 1);
  assert.equal(heatStrength(-0.5), 1);
  assert.equal(heatStrength(4), 1);
  assert.ok(Math.abs(heatStrength(0.25) - heatStrength(-0.2)) < 1e-12);
  assert.equal(heatStrength(null), 0);
});

test("눈금은 범위 안의 익숙한 변화율이고, 0을 늘 품으며 겹치지 않는다", () => {
  const ticks = scatterTicks(Math.log(0.45), Math.log(6), 500, 46);
  assert.ok(ticks.includes(0));
  const at = (v) => ((Math.log(1 + v) - Math.log(0.45)) / (Math.log(6) - Math.log(0.45))) * 500;
  ticks.slice(1).forEach((tick, i) => assert.ok(at(tick) - at(ticks[i]) >= 46));
  assert.ok(ticks.every((v) => 1 + v >= 0.45 && 1 + v <= 6));
});

test("점은 로그 눈금에 놓이고 대각선은 PER이 그대로인 자리다", () => {
  const rows = [row("1", "가", cell(0.5, 0.5)), row("2", "나", cell(-0.3, 1)), row("3", "다", cell(0.2, -0.4)), row("4", "라", NO_PER)];
  const plot = scatterLayout(rows, "y1", 640, 420);
  assert.equal(plot.points.length, 3);
  const [same, fell, rose] = plot.points;
  const onLine = (p) => plot.diagonal.y1 + ((p.x - plot.diagonal.x1) / (plot.diagonal.x2 - plot.diagonal.x1)) * (plot.diagonal.y2 - plot.diagonal.y1);
  assert.ok(Math.abs(same.y - onLine(same)) < 0.5); // PER 변화 0
  assert.ok(fell.y > onLine(fell)); // PER이 내린 업종은 선 아래(화면 좌표는 아래로 커진다)
  assert.ok(rose.y < onLine(rose));
});

test("이름은 겹치지 않고 그림 밖으로 나가지 않으며, 엇갈린 업종의 이름을 먼저 놓는다", () => {
  const crowd = Array.from({ length: 24 }, (_, i) => row(`${1000 + i}`, `업종이름${i}`, cell(0.1 + i * 0.002, 0.1 + i * 0.002)));
  crowd.push(row("2000", "엇갈림", cell(-0.02, 0.12, { quad: "up_down" })));
  for (const [width, height] of [[640, 420], [326, 340]]) {
    const plot = scatterLayout(crowd, "y1", width, height);
    const boxes = plot.points.flatMap((p) => (p.label ? [p.label] : []));
    assert.ok(boxes.length >= 1 && boxes.length < crowd.length);
    assert.ok(plot.points.find((p) => p.code === "2000").label);
    boxes.forEach((a, i) => {
      assert.ok(a.left >= plot.area.left && a.right <= plot.area.right && a.top >= plot.area.top && a.bottom <= plot.area.bottom);
      boxes.slice(i + 1).forEach((b) => assert.ok(a.right <= b.left || b.right <= a.left || a.bottom <= b.top || b.bottom <= a.top));
    });
  }
});

test("나눌 수 있는 업종이 없으면 그림을 만들지 않는다", () => {
  assert.equal(scatterLayout([row("1", "가", NO_PER)], "y1", 640, 420), null);
});
