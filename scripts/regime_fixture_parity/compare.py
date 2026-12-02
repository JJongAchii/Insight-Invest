# Manual developer check (not wired into CI): the client's JS fixtures against the real backend view functions.
# Usage, from the repo root:
#   node scripts/regime_fixture_parity/export.mjs            # writes fixtures.json and daily.json next to this file
#   APP_DATA=$(mktemp -d) PYTHONPATH=server server/.venv-test/bin/python scripts/regime_fixture_parity/compare.py
# Expected last lines: "problems: []" and "problems (with catalog specs): []". The two JSON files are generated and git-ignored.
import json
import math
import pandas as pd
from module.regimes import api_view, synthesis, registry
from module.regimes.models.market import LT_SPEC, lt_filter_path, _lt_timeline, _lt_indicators
from module.regimes.models.insight import PHASE_SPEC
from module.regimes.evaluate import runner, reproduce
from module.regimes.evaluate.stats import state_stats

import os
HERE = os.path.dirname(os.path.abspath(__file__))
fx = json.load(open(os.path.join(HERE, "fixtures.json")))
daily = json.load(open(os.path.join(HERE, "daily.json")))
problems = []


def same(a, b, tol=1e-9):
    if isinstance(a, float) or isinstance(b, float):
        return a is not None and b is not None and math.isclose(a, b, rel_tol=tol, abs_tol=tol)
    if isinstance(a, dict) and isinstance(b, dict):
        return list(a) == list(b) and all(same(a[k], b[k], tol) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(same(x, y, tol) for x, y in zip(a, b))
    return a == b


def diffs(a, b, path="", out=None, tol=1e-9):
    out = [] if out is None else out
    if isinstance(a, dict) and isinstance(b, dict):
        if list(a) != list(b):
            out.append((path + " keys", list(a), list(b)))
        for k in a:
            if k in b:
                diffs(a[k], b[k], f"{path}.{k}", out, tol)
    elif isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            out.append((path + " len", len(a), len(b)))
        for i, (x, y) in enumerate(zip(a, b)):
            diffs(x, y, f"{path}[{i}]", out, tol)
    elif isinstance(a, float) or isinstance(b, float):
        if a is None or b is None or not math.isclose(a, b, rel_tol=tol, abs_tol=tol):
            out.append((path, a, b))
    elif a != b:
        out.append((path, a, b))
    return out


def check(name, py, js, tol=1e-9):
    found = diffs(py, js, tol=tol)
    if found:
        problems.append(name)
        numeric = [abs(a - b) for _, a, b in found if isinstance(a, (int, float)) and isinstance(b, (int, float))]
        print("MISMATCH", name, len(found), "diffs; first:", found[:3], "; max numeric gap:", max(numeric) if numeric else None)


record = {"built_at": "2026-11-28T21:30:00+09:00", "status": "ok", "model_version": "1"}
# ---- lt_filter: series windows, E1, current row, detail (as Task 8's compare.py) -------------------------------------
for region, code in (("kr", "KR"), ("us", "US")):
    f = fx["lt"][region]
    pts = daily[region]
    days = pd.DatetimeIndex([d for d, _ in pts])
    close = pd.Series([v for _, v in pts], index=days)
    path = lt_filter_path(close, 20, 15)
    available = pd.DatetimeIndex(days + pd.Timedelta(hours=18)) if code == "KR" else pd.DatetimeIndex(days + pd.Timedelta(hours=31))
    timeline = _lt_timeline(path, available, ("realtime", "revised"))
    indicators = _lt_indicators(path, 20, 15)
    prices = pd.DataFrame({"date": days, "close": close.to_numpy()})
    maps = {"market": {"shading": f["all_rt"]["official"]}}
    for key, mode, start in (("all_rt", "realtime", None), ("all_rv", "revised", None), ("win", "revised", "2016-12-02"), ("win5", "realtime", "2021-12-02")):
        view = json.loads(json.dumps(api_view.series_view(LT_SPEC, code, record, timeline, indicators, prices, maps, mode=mode,
                                                          start=None if start is None else pd.Timestamp(start), end=None)))
        check(f"lt {region}/{key} series", view, f[key], tol=2e-4)  # indicator % from 4-decimal closes: last digit
    rt = timeline[timeline["mode"] == "realtime"].sort_values("decision_date").reset_index(drop=True)
    e1 = json.loads(json.dumps(state_stats(rt, "daily", states=["bull", "bear"])))
    check(f"lt {region} e1", e1, f["evaluation"]["e1"])
    row = json.loads(json.dumps(synthesis._board_row(LT_SPEC, rt.assign(decision_date=pd.to_datetime(rt["decision_date"])), "ok", None, "1", False)))
    # the synthesis writes the measured badge from the evaluation; the fixture's board row carries the badge it wrote
    row["badge"] = f["detail_measured"]["current"]["badge"]
    check(f"lt {region} current (measured)", row, f["detail_measured"]["current"])
    run = {"units": {f"lt_filter/{code}": {"status": "ok", "message": None, "model_version": "1",
                                            "inputs_as_of": {"kospi_daily" if code == "KR" else "spx_daily": "2026-11-27"}}}}
    for key, measured in (("detail", False), ("detail_measured", True)):
        detail = json.loads(json.dumps(api_view.model_detail(LT_SPEC, code, run, {"rows": [row]}, {"model_version": "1", "e1": e1}, measured=measured)))
        check(f"lt {region} {key}", detail, f[key])
    # board: the router gates every model whose audit has not passed — in the fixture story lt_filter (modes but measured)
    ids = frozenset(registry.model_ids())
    check(f"board {region} gated", json.loads(json.dumps(api_view.board_view(f["board_measured"], ids - {"lt_filter"}))), f["board"])
    check(f"board {region} measured", json.loads(json.dumps(api_view.board_view(f["board_measured"], ids))), f["board_measured"])
    board_rows = {r["model_id"]: r for r in f["board_measured"]["rows"]}
    check(f"board {region} lt row = detail current", board_rows["lt_filter"], f["detail_measured"]["current"])

# ---- insight_phase: series windows, current row, evaluation, detail ---------------------------------------------------
fp = fx["phase"]
ind = fp["all_rt"]["indicators"]
refs = [d[:7] for d, _ in ind[0]["points"]]
lanes = fp["all_rt"]["lanes"]["realtime"]


def state_at(ref):
    day = f"{(pd.Period(ref, 'M') + 1).strftime('%Y-%m')}-20"
    return [l for l in lanes if l["start"] <= day][-1]["state"]


timeline = pd.DataFrame({
    "decision_date": [pd.Timestamp(f"{(pd.Period(r, 'M') + 1).strftime('%Y-%m')}-20") for r in refs],
    "ref_period": refs, "mode": "realtime", "state": [state_at(r) for r in refs], "score": float("nan"),
    "flags": "", "vintage_quality": "lag_rule"})
indicators = pd.concat([pd.DataFrame({"date": pd.to_datetime([d for d, _ in item["points"]]), "mode": "realtime",
                                      "indicator": item["id"], "value": [v for _, v in item["points"]]}) for item in ind], ignore_index=True)
prices = pd.DataFrame({"date": pd.to_datetime([d for d, _ in daily["us"]]), "close": [v for _, v in daily["us"]]})
maps = {"growth_inflation": {"shading": fp["all_rt"]["official"]}}
for key, mode, start in (("all_rt", "realtime", None), ("all_rv", "revised", None), ("win", "realtime", "2016-12-02"), ("win5", "realtime", "2021-12-02")):
    view = json.loads(json.dumps(api_view.series_view(PHASE_SPEC, "US", record, timeline, indicators, prices, maps,
                                                      mode=mode, start=None if start is None else pd.Timestamp(start), end=None)))
    check(f"phase {key} series", view, fp[key])
row = json.loads(json.dumps(synthesis._board_row(PHASE_SPEC, timeline, "ok", None, "1", False)))
check("phase current", row, fp["detail"]["current"])
# evaluation.json as runner._evaluate_unit writes it (gate closed: is_measured False), then evaluation_view
realtime = runner._realtime(timeline, "insight_phase/US")
basis = realtime[realtime["vintage_quality"].isin(runner.BADGE_QUALITIES)].reset_index(drop=True)
lagged = realtime[realtime["vintage_quality"] == runner.LAG_RULE].reset_index(drop=True)
target = PHASE_SPEC.fidelity_targets[0]
n = len(realtime)
evaluation = {
    "protocol": runner.PROTOCOL, "protocol_version": runner.PROTOCOL_VERSION, "model_id": "insight_phase", "region": "US",
    "model_version": PHASE_SPEC.version, "variant": PHASE_SPEC.variants[0] if PHASE_SPEC.variants else None,
    "computed_at": fp["evaluation"]["computed_at"],
    "guard": dict(runner.UNMEASURED), "sample": runner._sample(realtime), "counts": fp["evaluation"]["counts"],
    **runner._lane(PHASE_SPEC, "US", basis, False, None),
    "lag_rule": runner._lane(PHASE_SPEC, "US", lagged, False, None) if len(lagged) else None,
    "e6": [reproduce._result(target, "pass", {"months": n, "mismatches": 0, "first_mismatch": None},
                             {"months": n, "mismatches": 0}, reproduce._PHASE_NOTE)],
}
view = json.loads(json.dumps(api_view.evaluation_view(PHASE_SPEC, evaluation, measured=False)))
check("phase evaluation", view, fp["evaluation"])
run = {"units": {"insight_phase/US": {"status": "ok", "message": None, "model_version": "1",
                                       "inputs_as_of": {"cli_usa_monthly": "2026-10-01", "cpi_us_monthly": "2026-10-01"}}}}
detail = json.loads(json.dumps(api_view.model_detail(PHASE_SPEC, "US", run, {"rows": [row]}, evaluation)))
check("phase detail", detail, fp["detail"])
check("phase kr unknown_region", json.loads(json.dumps(api_view.region_unavailable(PHASE_SPEC, "KR"))), fp["kr"])
us_board = {r["model_id"]: r for r in fx["lt"]["us"]["board"]["rows"]}
check("board us phase row = detail current", us_board["insight_phase"], fp["detail"]["current"])

# ---- catalog: per-region unit status is run.json's (stale: lt_filter rebuild_pending, the board row failed) ----------
def run_json(stale):
    units = {}
    for model in registry.all_models():
        for region in model.spec.regions:
            status = "ok"
            if model.spec.id == "jpm_hmm" and region == "KR":
                status = "input_missing"
            if stale and model.spec.id == "lt_filter":
                status = "rebuild_pending"
            units[f"{model.spec.id}/{region}"] = {"status": status}
    return {"units": units}


for key, stale in (("normal", False), ("stale", True)):
    boards = {"KR": fx["lt"]["kr"]["board_stale" if stale else "board"], "US": fx["lt"]["us"]["board_stale" if stale else "board"]}
    view = api_view.catalog_view([m.spec for m in registry.all_models()], run_json(stale), boards,
                                 {"not_implemented": [], "secondary_only": []})
    py = [(m["spec"]["id"], m["regions"]) for m in json.loads(json.dumps(view))["implemented"]]
    js = [(m["spec"]["id"], m["regions"]) for m in fx["catalog"][key]["implemented"]]
    check(f"catalog {key} regions", py, js)

# ---- us_input_missing: every US unit input_missing and never computed (no timeline, no evaluation) --------------------
# The board, the map and the unit bodies are built from scratch by the backend functions; KR stays as in normal.
fm = fx["missing"]
specs = [m.spec for m in registry.all_models()]
messages = {"lt_filter": "spx_daily: ^GSPC 시세 없음", "insight_phase": "cli_usa_monthly: OECD CLI USA 값 없음"}
run_missing = {"engine_version": "1", "units": {
    f"{spec.id}/US": {"status": "input_missing", "message": messages.get(spec.id, f"{spec.id}: 관측이 없다"),
                      "model_version": spec.version, "inputs_as_of": {}}
    for spec in specs if "US" in spec.regions}}
board = synthesis.build_board("US", specs, run_missing, {}, {}, built_at=fm["board"]["built_at"])
check("missing board", json.loads(json.dumps(api_view.board_view(board, frozenset(registry.model_ids())))), fm["board"])
no_states = pd.DataFrame(columns=synthesis.STATES_DAILY_COLUMNS)
for question, entry in fm["maps"].items():
    maps = synthesis.build_map("US", no_states, specs, entry["shading"])
    check(f"missing map {question}", json.loads(json.dumps(api_view.map_view(maps[question]))), entry)
catalog_run = run_json(False)
catalog_run["units"].update({key: {"status": "input_missing"} for key in run_missing["units"]})
view = api_view.catalog_view(specs, catalog_run, {"KR": fx["lt"]["kr"]["board"], "US": fm["board"]},
                             {"not_implemented": [], "secondary_only": []})
check("missing catalog regions", [(m["spec"]["id"], m["regions"]) for m in json.loads(json.dumps(view))["implemented"]],
      [(m["spec"]["id"], m["regions"]) for m in fm["catalog"]["implemented"]])
for spec in (LT_SPEC, PHASE_SPEC):
    unit = fm[spec.id]
    check(f"missing {spec.id} detail", json.loads(json.dumps(api_view.model_detail(spec, "US", run_missing, board, None))),
          unit["detail"])
    for part, artifact_ko in (("series", "시계열"), ("evaluation", "평가")):
        check(f"missing {spec.id} {part}", api_view.unit_block(spec, "US", run_missing, has_artifact=False,
                                                               artifact_ko=artifact_ko), unit[part])
print("problems:", problems)

# ---- catalog specs of the two models with a detail fixture are spec.to_json(), the detail's body -------------------
view = json.loads(json.dumps(api_view.catalog_view([m.spec for m in registry.all_models()], run_json(False),
                                                   {"KR": fx["lt"]["kr"]["board"], "US": fx["lt"]["us"]["board"]},
                                                   {"not_implemented": [], "secondary_only": []})))
py_specs = {m["spec"]["id"]: m["spec"] for m in view["implemented"]}
js_specs = {m["spec"]["id"]: m["spec"] for m in fx["catalog"]["normal"]["implemented"]}
for model_id in ("lt_filter", "insight_phase"):
    check(f"catalog spec {model_id}", py_specs[model_id], js_specs[model_id])
check("catalog order", [m["spec"]["id"] for m in view["implemented"]], [m["spec"]["id"] for m in fx["catalog"]["normal"]["implemented"]])
print("problems (with catalog specs):", problems)
