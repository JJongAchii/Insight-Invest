import test from "node:test";
import assert from "node:assert/strict";
import { fmtKrw, fmtKrwSize, fmtUsdKo, krwAxis, krwUnitFor, krwUnitsFor } from "../src/lib/money.mjs";

const M = "−";

test("axis ticks read in one unit per axis", () => {
  assert.equal(krwAxis(5e12)(2.5e12), "+2.5조");
  assert.equal(krwAxis(80e12)(75e12), "+75조");
  assert.equal(krwAxis(3e11)(-3.5e11), `${M}3,500억`);
  assert.equal(krwAxis(0)(0), "0");
});

test("dollar amounts read in Korean units", () => {
  assert.equal(fmtUsdKo(1.21e12), "1.21조 달러");
  assert.equal(fmtUsdKo(3.508e10), "350.8억 달러");
  assert.equal(fmtUsdKo(4.56e7), "4,560만 달러");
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
