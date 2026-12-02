// Manual developer check (see compare.py): exports the client's JS fixtures for the backend comparison.
import { writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { fixtureFor } from "../../client/tests/regimeLab.fixtures.mjs";

const HERE = dirname(fileURLToPath(import.meta.url));
const p = (q) => new URLSearchParams(q);
const lt = {};
const daily = {};
for (const region of ["kr", "us"]) {
  lt[region] = {
    all_rt: fixtureFor("regimes/models/lt_filter/series", p(`region=${region}&mode=realtime`)),
    all_rv: fixtureFor("regimes/models/lt_filter/series", p(`region=${region}&mode=revised`)),
    win: fixtureFor("regimes/models/lt_filter/series", p(`region=${region}&mode=revised&from=2016-12-02`)),
    win5: fixtureFor("regimes/models/lt_filter/series", p(`region=${region}&mode=realtime&from=2021-12-02`)),
    detail: fixtureFor("regimes/models/lt_filter", p(`region=${region}`)),
    detail_measured: fixtureFor("regimes/models/lt_filter", p(`region=${region}`), "measured"),
    evaluation: fixtureFor("regimes/models/lt_filter/evaluation", p(`region=${region}`), "measured"),
    board: fixtureFor("regimes/board", p(`region=${region}`)),
    board_measured: fixtureFor("regimes/board", p(`region=${region}`), "measured"),
    board_stale: fixtureFor("regimes/board", p(`region=${region}`), "stale"),
  };
  const points = [];
  for (let y = 1999; y <= 2026; y += 4) {
    const s = fixtureFor("regimes/models/lt_filter/series", p(`region=${region}&mode=realtime&from=${y}-01-01&to=${y + 3}-12-31`));
    if (s.downsampled !== "daily") throw new Error("expected daily");
    points.push(...s.price.points);
  }
  daily[region] = points;
}
const phase = {
  detail: fixtureFor("regimes/models/insight_phase", p("region=us")),
  all_rt: fixtureFor("regimes/models/insight_phase/series", p("region=us&mode=realtime")),
  all_rv: fixtureFor("regimes/models/insight_phase/series", p("region=us&mode=revised")),
  win: fixtureFor("regimes/models/insight_phase/series", p("region=us&mode=realtime&from=2016-12-02")),
  win5: fixtureFor("regimes/models/insight_phase/series", p("region=us&mode=realtime&from=2021-12-02")),
  evaluation: fixtureFor("regimes/models/insight_phase/evaluation", p("region=us")),
  kr: fixtureFor("regimes/models/insight_phase", p("region=kr")),
};
const catalog = { normal: fixtureFor("regimes/catalog", p("")), stale: fixtureFor("regimes/catalog", p(""), "stale") };
// Mode us_input_missing: every US unit input_missing and never computed (KR as normal).
const MISSING = "us_input_missing";
const missing = {
  board: fixtureFor("regimes/board", p("region=us"), MISSING),
  maps: Object.fromEntries(["market", "stress", "growth_inflation"].map((question) =>
    [question, fixtureFor("regimes/map", p(`region=us&question=${question}`), MISSING)])),
  catalog: fixtureFor("regimes/catalog", p(""), MISSING),
  ...Object.fromEntries(["lt_filter", "insight_phase"].map((id) => [id, {
    detail: fixtureFor(`regimes/models/${id}`, p("region=us"), MISSING),
    series: fixtureFor(`regimes/models/${id}/series`, p("region=us&mode=realtime"), MISSING),
    evaluation: fixtureFor(`regimes/models/${id}/evaluation`, p("region=us"), MISSING),
  }])),
};
const other = { ticker: fixtureFor("insight/index", p("")), actions: fixtureFor("actions", p("")), phase: fixtureFor("regime/phase", p("")) };
writeFileSync(join(HERE, "fixtures.json"), JSON.stringify({ lt, phase, catalog, missing }));
writeFileSync(join(HERE, "daily.json"), JSON.stringify(daily));
console.log("other paths:", JSON.stringify(other.ticker), Object.keys(other.actions), Object.keys(other.phase));
console.log("phase eval keys:", Object.keys(phase.evaluation).join(","));
console.log("phase e1:", JSON.stringify(phase.evaluation.e1));
console.log("phase lag e1 n/start/end/tpy:", phase.evaluation.lag_rule.e1.n, phase.evaluation.lag_rule.e1.start, phase.evaluation.lag_rule.e1.end, phase.evaluation.lag_rule.e1.transitions_per_year);
console.log("board kr lt row:", JSON.stringify(lt.kr.board.rows.find((r) => r.model_id === "lt_filter")));
console.log("board us phase row:", JSON.stringify(fixtureFor("regimes/board", p("region=us")).rows.find((r) => r.model_id === "insight_phase").last_change));
console.log("catalog stale lt:", JSON.stringify(catalog.stale.implemented.find((m) => m.spec.id === "lt_filter").regions));
