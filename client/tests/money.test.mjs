import test from "node:test";
import assert from "node:assert/strict";
import { fmtKrw, fmtKrwChange, fmtKrwSize, fmtUsdKo, krwAxis, krwUnitFor, krwUnitsFor } from "../src/lib/money.mjs";

const M = "−";

test("a change shown on its own keeps small amounts instead of reading 0", () => {
  const cases = [
    [0.3e8, "+3,000만"],
    [-0.4e8, `${M}4,000만`],
    [12.34e8, "+12.3억"],
    [-2.3e6, `${M}230만`],
    [2.3e6, "+230만"],
    [153_000, "+153,000원"],
    [994_000, "+994,000원"],
    [999_996, "+100만"],
    [0.94e8, "+9,400만"],
    [0.96e8, "+1.0억"],
    [99.94e8, "+99.9억"],
    [99.96e8, "+100억"],
    [-8_120e8, `${M}8,120억`],
    [9_999.4e8, "+9,999억"],
    [9_999.6e8, "+1.0조"],
    [1.234e12, "+1.2조"],
    [-2.7e12, `${M}2.7조`],
  ];
  for (const [value, text] of cases) assert.equal(fmtKrwChange(value), text, String(value));
});

test("a change reads 0원 only when it rounds to zero won, and missing values read as a dash", () => {
  assert.equal(fmtKrwChange(0), "0원");
  assert.equal(fmtKrwChange(0.4), "0원");
  assert.equal(fmtKrwChange(-0.4), "0원");
  assert.equal(fmtKrwChange(null), "—");
  assert.equal(fmtKrwChange(undefined), "—");
  assert.equal(fmtKrwChange(Number.NaN), "—");
});

test("axis labels keep the digits of recharts ticks, one unit per axis", () => {
  // Ticks recharts picks for a one-year cumulative flow of −1.3조 to 0 (design layer 2 review).
  const jo = krwAxis(1.3e12);
  assert.deepEqual([-1.4e12, -1.05e12, -0.7e12, -0.35e12, 0].map(jo), [`${M}1.4조`, `${M}1.05조`, `${M}0.7조`, `${M}0.35조`, "0"]);
  assert.equal(krwAxis(5e12)(2.5e12), "+2.5조");
  assert.equal(krwAxis(80e12)(75e12), "+75조");
  assert.equal(krwAxis(3e11)(-3.5e11), `${M}3,500억`);
  assert.equal(krwAxis(2e8)(0.5e8), "+0.5억");
  assert.equal(krwAxis(2e8)(1.5e8), "+1.5억");
  assert.equal(krwAxis(5e7)(2e7), "+2,000만");
  assert.equal(krwAxis(0)(0), "0");
  assert.equal(krwAxis(Number.NaN)(1e4), "+1만");
  assert.equal(krwAxis(1e9)(Number.NaN), "—");
});

test("dollar amounts keep about three significant digits", () => {
  const cases = [
    [1.21e12, "1.21조 달러"],
    [3.508e10, "350.8억 달러"],
    [4.61e8, "4.61억 달러"],
    [4.56e8, "4.56억 달러"],
    [4.56e7, "4,560만 달러"],
    [45_600, "45,600달러"],
    [-4.61e8, `${M}4.61억 달러`],
    [9.9996e9, "100.0억 달러"],
    [9.994e9, "99.94억 달러"],
    [99.96e6, "1.00억 달러"],
    [99.4e6, "9,940만 달러"],
    [999_996, "100만 달러"],
    [994_000, "994,000달러"],
    [999.99e9, "9,999.9억 달러"],
    [999.996e9, "1.00조 달러"],
    [999.94e9, "9,999.4억 달러"],
  ];
  for (const [value, text] of cases) assert.equal(fmtUsdKo(value), text, String(value));
  // An actual and an estimate 1% apart read apart (the earnings and action-result rows put them side by side).
  assert.notEqual(fmtUsdKo(461.0e6), fmtUsdKo(456.0e6));
  assert.equal(fmtUsdKo(0.4), "0달러");
  assert.equal(fmtUsdKo(-0.4), "0달러");
  assert.equal(fmtUsdKo(null), "—");
});

test("column amounts keep one unit per column", () => {
  assert.equal(fmtKrw(-2.7e12), `${M}2.7조`);
  assert.equal(fmtKrw(1.2e11), "+1,200억");
  assert.equal(fmtKrw(3e7), "0억");
  assert.equal(fmtKrw(1.2e12, "억"), "+12,000억");
  assert.equal(fmtKrw(-4e11, "조"), `${M}0.4조`);
  assert.equal(fmtKrwSize(1.1003e15), "1,100.3조");
  assert.equal(fmtKrwSize(1.489e11), "1,489억");
  assert.equal(fmtKrwSize(3e7), "0억");
  assert.equal(krwUnitFor([2e12, 1.5e11]), "조");
  assert.equal(krwUnitFor([2e12, 9e10]), "억");
  assert.equal(krwUnitFor([null, 3e7, 1.2e12]), "조");
  assert.equal(krwUnitFor([9.8e11, 1.2e12]), "조");
  assert.equal(krwUnitFor([]), "억");
  assert.deepEqual(krwUnitsFor([{ w1: 1e9, aum: 2e12 }, { w1: -3e9, aum: 5e11 }], ["w1", "aum"]), { w1: "억", aum: "조" });
});
