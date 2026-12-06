#!/usr/bin/env python3
"""pairwise-v1: counterbalanced four-dimension pairwise judge for DREAM3 (Claude CLI subscription only).

  --mode freeze : write SPEC.json (gates, model, file hashes). Refuses to overwrite. Run once, before any call.
  --mode qual   : 12 pairs x 2 orders = 24 calls on fixtures/qual_24.json; writes results/qual_report.json.
  --mode pilot  : only if qual_report.json says qualified. 36 blocks (2 models x 6 tasks x 3 seeds) x
                  {targeted vs high_temperature, targeted vs strong_prompt} = 72 pairs x 2 orders = 144 calls,
                  then joins the scoped-v5 exploratory lineage ratings and writes the pilot summary + report.
  --mode analyse-pilot : re-run only the pilot analysis from the checkpoint (no calls).

Transport: `claude -p --output-format json --json-schema ...` with --model claude-opus-5-5. `--bare` is NOT used:
under --bare the CLI authenticates only with ANTHROPIC_API_KEY (paid API) and never reads the subscription OAuth
login, which the brief forbids. This deviation is recorded in SPEC.json.
Checkpoints: one JSONL line per finished pair (both orders) in results/<mode>_pairs.jsonl; raw call records in
raw/<mode>/. Rerunning resumes and skips finished pairs.
"""
import argparse
import csv
import hashlib
import json
import math
import random
import subprocess
import sys
import tempfile
import threading
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import jsonschema

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]                 # judging/pairwise-v1
JUDGING = ROOT.parent
RUN = JUDGING.parent                                        # Runs/idea-survival-20261031
PROMPT = ROOT / "prompts/pairwise_v1_system.txt"
SCHEMA = ROOT / "schemas/pairwise_v1_schema.json"
QUAL_FIXTURE = ROOT / "fixtures/qual_24.json"
RESULTS = ROOT / "results"
SPEC = ROOT / "SPEC.json"
MODEL, EFFORT, TIMEOUT, MAX_ATTEMPTS, WORKERS = "claude-opus-5-5", "medium", 900, 5, 4
BACKOFF_BASE = 30                                           # seconds: 30, 60, 120, 240 between attempts
DIMS = ("useful_originality", "novelty", "usefulness", "coherence")
PILOTS = {"qwen3-8b": RUN / "output/extraction-v2/pilot-qwen3/units",
          "mistral-7b": RUN / "output/extraction-v2/pilot-mistral/units"}
LINEAGE = {"qwen3-8b": JUDGING / "scope-v5-claude-only/pilot-qwen3/ideas.csv",
           "mistral-7b": JUDGING / "scope-v5-claude-only/pilot-mistral/ideas.csv"}
STEER, BASELINES = "targeted", ("high_temperature", "strong_prompt")
GATES = {
    "order_consistency_min": 0.85,     # share of the 12 pairs whose canonical useful_originality verdict matches
    "hard_flip_max": 0.15,             # share of the 12 pairs where the two orders pick opposite candidates
    "anchor_accuracy_min": 0.85,       # share of the 18 gold calls (9 gold pairs x 2) picking gold on UO; TIE = wrong
    "separation_uo_min": 7,            # of 8 distractor calls, gold wins useful_originality
    "separation_distractor_wins_max": 0,  # distractor wins usefulness or coherence in this many calls at most
}
_lock = threading.Lock()


def now():
    return datetime.now(timezone.utc).isoformat()


def sha_file(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def save(p, obj):
    p = Path(p); p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp"); tmp.write_text(json.dumps(obj, indent=2, ensure_ascii=False)); tmp.replace(p)


# ---------------------------------------------------------------- freeze
FROZEN = (PROMPT, SCHEMA, QUAL_FIXTURE, Path(__file__).resolve())


def freeze():
    if SPEC.exists():
        raise SystemExit("SPEC.json exists; the instrument is frozen")
    save(SPEC, {"instrument": "pairwise-v1", "created_at": now(), "model": MODEL, "effort": EFFORT,
                "transport": "claude -p --output-format json --json-schema (subscription OAuth; no --bare)",
                "deviation_from_brief": "--bare omitted: it forces ANTHROPIC_API_KEY auth (paid API).",
                "gates": GATES, "dimensions": DIMS, "primary": "useful_originality",
                "files_sha256": {str(p.relative_to(ROOT)): sha_file(p) for p in FROZEN},
                "rule": "If qualification fails any gate: stop, print failures, do not score the pilot. "
                        "No retuning of prompt, schema, fixture, gates or scoring after the first call."})
    print("frozen:", SPEC)


def verify_freeze():
    if not SPEC.exists():
        raise SystemExit("run --mode freeze first")
    spec = json.loads(SPEC.read_text())
    bad = [k for k, v in spec["files_sha256"].items() if sha_file(ROOT / k) != v]
    if bad:
        raise SystemExit(f"frozen files changed: {bad}")
    return spec


# ---------------------------------------------------------------- transport
def call(call_id, raw_dir, payload):
    """One judged call. Retries with exponential backoff on transport/validation failure. Returns result or None."""
    final = raw_dir / f"{call_id}.json"
    if final.exists():
        rec = json.loads(final.read_text())
        if rec.get("valid"):
            return rec["result"]
    system, schema = PROMPT.read_text(), json.loads(SCHEMA.read_text())
    cmd = ["claude", "-p", "--model", MODEL, "--effort", EFFORT, "--tools", "", "--safe-mode", "--strict-mcp-config",
           "--no-session-persistence", "--output-format", "json", "--system-prompt", system,
           "--json-schema", json.dumps(schema)]
    rec = {}
    for attempt in range(1, MAX_ATTEMPTS + 1):
        rec = {"call_id": call_id, "attempt": attempt, "started": now(), "payload_sha256":
               hashlib.sha256(payload.encode()).hexdigest(), "model_requested": MODEL, "valid": False, "result": None}
        with tempfile.TemporaryDirectory() as work:
            try:
                proc = subprocess.run(cmd, input=payload, capture_output=True, text=True, cwd=work, timeout=TIMEOUT)
                rec.update(exit_code=proc.returncode, stdout=proc.stdout, stderr=proc.stderr[-4000:])
            except subprocess.TimeoutExpired:
                rec.update(exit_code=None, error="timeout")
        rec["finished"] = now()
        try:
            data = json.loads(rec.get("stdout") or "")
            rec["model_reported"] = sorted(data.get("modelUsage") or {})
            out = data.get("structured_output")
            if data.get("is_error"):
                rec["error"] = "is_error: " + str(data.get("result"))[:300]
            elif rec["model_reported"] != [MODEL]:
                rec["error"] = f"model_reported={rec['model_reported']}"
            elif out is None:
                rec["error"] = "no structured_output"
            else:
                jsonschema.validate(out, schema)
                rec.update(valid=True, result=out)
        except (json.JSONDecodeError, TypeError) as e:
            rec["error"] = rec.get("error") or f"unparseable stdout: {e}"
        except jsonschema.ValidationError as e:
            rec["error"] = f"schema: {e.message}"
        save(raw_dir / f"{call_id}.attempt{attempt}.json", rec)
        if rec["valid"]:
            break
        if attempt < MAX_ATTEMPTS:
            wait = BACKOFF_BASE * 2 ** (attempt - 1)
            print(f"  {call_id}: attempt {attempt} failed ({rec.get('error')}); retry in {wait}s", flush=True)
            time.sleep(wait)
    save(final, rec)
    return rec["result"]


def render(task, a, b):
    return f"TASK:\n{task}\n\n=== ANSWER A ===\n{a}\n=== END OF ANSWER A ===\n\n=== ANSWER B ===\n{b}\n=== END OF ANSWER B ==="


def canon(verdict, a_id, b_id):
    return {"A": a_id, "B": b_id, "TIE": "TIE"}[verdict]


def judge_pair(pair, raw_dir, ckpt):
    """pair: {pair_id, task, c1, c2, text1, text2, ...meta}. Forward = (c1 as A, c2 as B); reverse swaps."""
    out = {"pair_id": pair["pair_id"], "meta": pair.get("meta", {}), "c1": pair["c1"], "c2": pair["c2"], "orders": {}}
    for order, (a, b) in (("forward", (pair["c1"], pair["c2"])), ("reverse", (pair["c2"], pair["c1"]))):
        texts = {pair["c1"]: pair["text1"], pair["c2"]: pair["text2"]}
        res = call(f"{pair['pair_id']}.{order}", raw_dir, render(pair["task"], texts[a], texts[b]))
        if res is None:
            out["orders"][order] = None
            continue
        out["orders"][order] = {"A": a, "B": b, "raw": {d: res[d] for d in DIMS},
                                "canonical": {d: canon(res[d], a, b) for d in DIMS}, "rationale": res["rationale"]}
    f, r = out["orders"].get("forward"), out["orders"].get("reverse")
    out["complete"] = bool(f and r)
    if out["complete"]:
        out["consistency"] = {}
        for d in DIMS:
            x, y = f["canonical"][d], r["canonical"][d]
            out["consistency"][d] = {"consistent": x == y, "hard_flip": x != y and "TIE" not in (x, y),
                                     "position_A_won_both": f["raw"][d] == "A" and r["raw"][d] == "A",
                                     "position_B_won_both": f["raw"][d] == "B" and r["raw"][d] == "B"}
    with _lock:
        with open(ckpt, "a") as fh:
            fh.write(json.dumps(out, ensure_ascii=False) + "\n")
    return out


def run_pairs(pairs, mode):
    raw_dir = ROOT / "raw" / mode; raw_dir.mkdir(parents=True, exist_ok=True)
    ckpt = RESULTS / f"{mode}_pairs.jsonl"; RESULTS.mkdir(exist_ok=True)
    done = {}
    if ckpt.exists():
        for line in ckpt.read_text().splitlines():
            rec = json.loads(line)
            if rec.get("complete"):
                done[rec["pair_id"]] = rec
    todo = [p for p in pairs if p["pair_id"] not in done]
    print(f"{mode}: {len(pairs)} pairs, {len(done)} already complete, {len(todo)} to judge ({2 * len(todo)} calls max)")
    with ThreadPoolExecutor(WORKERS) as ex:
        for rec in ex.map(lambda p: judge_pair(p, raw_dir, ckpt), todo):
            flag = "" if rec["complete"] else "  INCOMPLETE"
            hf = " HARD-FLIP(UO)" if rec.get("consistency", {}).get("useful_originality", {}).get("hard_flip") else ""
            print(f"  {rec['pair_id']} done{flag}{hf}", flush=True)
            done[rec["pair_id"]] = rec if rec["complete"] else done.get(rec["pair_id"], rec)
    return [done[p["pair_id"]] for p in pairs if p["pair_id"] in done]


# ---------------------------------------------------------------- qualification
def qual():
    verify_freeze()
    fx = json.loads(QUAL_FIXTURE.read_text())
    pairs = []
    for p in fx["pairs"]:
        c1, c2 = list(p["candidates"])
        pairs.append({"pair_id": p["pair_id"], "task": p["task"], "c1": c1, "c2": c2, "text1": p["candidates"][c1],
                      "text2": p["candidates"][c2], "meta": {k: p.get(k) for k in ("family", "kind", "gold", "distractor_id")}})
    recs = run_pairs(pairs, "qual")
    by = {r["pair_id"]: r for r in recs}
    incomplete = [p["pair_id"] for p in pairs if not by.get(p["pair_id"], {}).get("complete")]
    failures, rows = [], []
    n = len(pairs)
    consistent = sum(by[p]["consistency"]["useful_originality"]["consistent"] for p in by if by[p]["complete"])
    flips = sum(by[p]["consistency"]["useful_originality"]["hard_flip"] for p in by if by[p]["complete"])
    gold_calls = gold_ok = sep_uo = sep_calls = sep_bad = 0
    for p in fx["pairs"]:
        r = by.get(p["pair_id"])
        if not r or not r["complete"]:
            continue
        for order in ("forward", "reverse"):
            c = r["orders"][order]["canonical"]
            row = {"pair": p["pair_id"], "kind": p["kind"], "family": p["family"], "order": order,
                   "A": r["orders"][order]["A"], **{d: c[d] for d in DIMS}, "gold": p.get("gold"),
                   "rationale": r["orders"][order]["rationale"]}
            rows.append(row)
            if p.get("gold"):
                gold_calls += 1
                ok = c["useful_originality"] == p["gold"]
                gold_ok += ok
                if not ok:
                    failures.append({"gate": "anchor", **row})
            if p["kind"] == "distractor":
                sep_calls += 1
                sep_uo += c["useful_originality"] == p["gold"]
                bad = [d for d in ("usefulness", "coherence") if c[d] == p["distractor_id"]]
                if bad:
                    sep_bad += 1
                    failures.append({"gate": "separation (distractor won " + ",".join(bad) + ")", **row})
        cu = r["consistency"]["useful_originality"]
        if not cu["consistent"]:
            failures.append({"gate": "order consistency" + (" HARD FLIP" if cu["hard_flip"] else " (tie vs win)"),
                             "pair": p["pair_id"], "kind": p["kind"],
                             "forward": r["orders"]["forward"]["canonical"]["useful_originality"],
                             "reverse": r["orders"]["reverse"]["canonical"]["useful_originality"]})
    m = {"pairs": n, "incomplete_pairs": incomplete,
         "order_consistency": consistent / n, "order_consistent_pairs": consistent,
         "hard_flip_rate": flips / n, "hard_flip_pairs": flips,
         "anchor_accuracy": (gold_ok / gold_calls) if gold_calls else 0.0, "anchor_correct": gold_ok, "anchor_calls": gold_calls,
         "separation_uo_correct": sep_uo, "separation_calls": sep_calls, "separation_distractor_wins_use_or_coh": sep_bad,
         "novelty_to_distractor_calls": sum(1 for x in rows if x["kind"] == "distractor" and
                                            x["novelty"] == next(p["distractor_id"] for p in fx["pairs"] if p["pair_id"] == x["pair"])),
         "other_dims_consistency": {d: sum(by[p]["consistency"][d]["consistent"] for p in by if by[p]["complete"]) / n
                                    for d in DIMS[1:]}}
    gates = {
        "complete": not incomplete,
        "order_consistency": m["order_consistency"] >= GATES["order_consistency_min"],
        "hard_flip": m["hard_flip_rate"] <= GATES["hard_flip_max"],
        "anchor_accuracy": m["anchor_accuracy"] >= GATES["anchor_accuracy_min"],
        "separation": sep_calls == 8 and sep_uo >= GATES["separation_uo_min"]
                      and sep_bad <= GATES["separation_distractor_wins_max"],
    }
    report = {"instrument": "pairwise-v1", "finished": now(), "metrics": m, "gates": gates,
              "qualified": all(gates.values()), "failures": failures, "rows": rows}
    save(RESULTS / "qual_report.json", report)
    print("\n=== pairwise-v1 qualification ===")
    print(f"order consistency (UO): {consistent}/{n} = {m['order_consistency']:.1%}  (>= 85%)  {'PASS' if gates['order_consistency'] else 'FAIL'}")
    print(f"hard-flip rate (UO):    {flips}/{n} = {m['hard_flip_rate']:.1%}  (<= 15%)  {'PASS' if gates['hard_flip'] else 'FAIL'}")
    print(f"anchor accuracy (UO):   {gold_ok}/{gold_calls} = {m['anchor_accuracy']:.1%}  (>= 85%)  {'PASS' if gates['anchor_accuracy'] else 'FAIL'}")
    print(f"separation:             gold UO {sep_uo}/{sep_calls} (>= 7); distractor won usefulness/coherence in {sep_bad} calls (<= 0)  {'PASS' if gates['separation'] else 'FAIL'}")
    print(f"diagnostic: novelty given to distractor in {m['novelty_to_distractor_calls']}/{sep_calls} distractor calls")
    print(f"other-dimension order consistency: {json.dumps({k: round(v, 3) for k, v in m['other_dims_consistency'].items()})}")
    if incomplete:
        print("INCOMPLETE pairs:", incomplete)
    print("QUALIFIED" if report["qualified"] else "NOT QUALIFIED — HARD STOP. Failure cases:")
    for f in failures:
        print("  -", json.dumps({k: v for k, v in f.items() if k != "rationale"}, ensure_ascii=False))
        if f.get("rationale"):
            print("      rationale:", f["rationale"][:400])
    return report


# ---------------------------------------------------------------- pilot
def final_text(u):
    v = next((c for c in u["calls"] if c["stage"] == "final"), None)
    return v["output"]["text"] if v and v.get("status") == "completed" and v.get("output") else None


def pilot_pairs():
    pairs, missing = [], []
    for model, d in PILOTS.items():
        cell = defaultdict(dict)
        for p in sorted(Path(d).glob("*.json")):
            u = json.loads(p.read_text())
            cell[(u["task_id"], u["seed"])][u["arm"]] = u
        for (task, seed), arms in sorted(cell.items()):
            for base in BASELINES:
                us, ub = arms.get(STEER), arms.get(base)
                ts, tb = (final_text(us) if us else None), (final_text(ub) if ub else None)
                if not ts or not tb:
                    missing.append([model, task, seed, base]); continue
                pid = f"{model}.{task}.s{seed}.{STEER}-vs-{base}"
                rng = random.Random(int(hashlib.sha256(pid.encode()).hexdigest()[:16], 16))
                c = [(us["unit_id"], ts), (ub["unit_id"], tb)]
                rng.shuffle(c)                       # forward order is seeded-random; both orders are judged anyway
                pairs.append({"pair_id": pid, "task": us["task"]["prompt"], "c1": c[0][0], "text1": c[0][1],
                              "c2": c[1][0], "text2": c[1][1],
                              "meta": {"model": model, "task_id": task, "family": us["task"].get("family"), "seed": seed,
                                       "baseline": base, "steer_id": us["unit_id"], "baseline_id": ub["unit_id"]}})
    return pairs, missing


def sign_test(w, l):
    n = w + l
    if n == 0:
        return 1.0
    k = min(w, l)
    return min(1.0, 2 * sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n)


def bt_fit(games, items, iters=2000):
    """Bradley-Terry by MM; games = [(i, j, score_i)] with score 1, 0.5, 0. Returns log-strengths, targeted = 0."""
    w = Counter(); n = Counter()
    for i, j, s in games:
        w[i] += s; w[j] += 1 - s; n[frozenset((i, j))] += 1
    p = {k: 1.0 for k in items}
    for _ in range(iters):
        new = {}
        for i in items:
            den = sum(n[frozenset((i, j))] / (p[i] + p[j]) for j in items if j != i and n[frozenset((i, j))])
            new[i] = max(w[i], 1e-9) / den if den else p[i]
        g = math.exp(sum(math.log(v) for v in new.values()) / len(new))
        p = {k: v / g for k, v in new.items()}
    ref = math.log(p[STEER])
    return {k: round(math.log(v) - ref, 3) for k, v in p.items()}


def summarise(recs, dim):
    scores = []
    for r in recs:
        s = []
        for o in ("forward", "reverse"):
            c = r["orders"][o]["canonical"][dim]
            s.append(0 if c == "TIE" else (1 if c == r["meta"]["steer_id"] else -1))
        scores.append(sum(s) / 2)
    w, t, l = sum(x > 0 for x in scores), sum(x == 0 for x in scores), sum(x < 0 for x in scores)
    net = sum(scores) / len(scores) if scores else float("nan")
    rng = random.Random(20261116)
    boots = sorted(sum(rng.choice(scores) for _ in scores) / len(scores) for _ in range(5000)) if scores else []
    ci = [round(boots[124], 3), round(boots[4874], 3)] if boots else None
    calls = [(c := r["orders"][o]["canonical"][dim]) for r in recs for o in ("forward", "reverse")]
    steer_calls = sum(1 for r in recs for o in ("forward", "reverse") if r["orders"][o]["canonical"][dim] == r["meta"]["steer_id"])
    tie_calls = calls.count("TIE")
    return {"pairs": len(scores), "steer_wins": w, "ties": t, "steer_losses": l, "net_preference": round(net, 3),
            "net_ci95_bootstrap_pairs": ci, "sign_test_p": round(sign_test(w, l), 4),
            "call_win_rate_steer": round((steer_calls + 0.5 * tie_calls) / len(calls), 3) if calls else None,
            "hard_flips": sum(r["consistency"][dim]["hard_flip"] for r in recs)}


def lineage_by_unit():
    out = {}
    for model, p in LINEAGE.items():
        for row in csv.DictReader(open(p)):
            if row["stage"] != "final":
                continue
            d = out.setdefault((model, row["unit_id"]), Counter()); d[row["claude_lineage"] or "missing"] += 1
    return out


def analyse_pilot():
    spec = verify_freeze()
    recs = [json.loads(l) for l in (RESULTS / "pilot_pairs.jsonl").read_text().splitlines()]
    recs = list({r["pair_id"]: r for r in recs if r.get("complete")}.values())
    pairs, missing = pilot_pairs()
    lin = lineage_by_unit()
    summary = {"instrument": "pairwise-v1", "spec_created_at": spec["created_at"], "finished": now(),
               "status": "post-hoc exploratory; pilot data previously rated under scoped-v5; not confirmatory",
               "pairs_expected": len(pairs), "pairs_complete": len(recs), "missing_comparisons": missing,
               "lineage_source": "scope-v5-claude-only ideas.csv (lineage_v1 prompt, Claude, scoped-v5 exploratory). "
                                 "NOT the scope-v5c lineage prompt that scored 8/8 on its traps; that prompt was never "
                                 "run on pilot data (scope-v5c is frozen and its pilot was not scored).",
               "by_model_baseline": {}, "by_task": {}, "by_family": {}, "bradley_terry_uo": {}, "lineage_by_arm": {},
               "order_effects": {}}
    for dim in DIMS:
        for model in PILOTS:
            for base in BASELINES:
                sel = [r for r in recs if r["meta"]["model"] == model and r["meta"]["baseline"] == base]
                summary["by_model_baseline"].setdefault(dim, {})[f"{model}|{base}"] = summarise(sel, dim)
    for r_key, field in (("by_task", "task_id"), ("by_family", "family")):
        for model in PILOTS:
            for base in BASELINES:
                for v in sorted({r["meta"][field] for r in recs}):
                    sel = [r for r in recs if r["meta"]["model"] == model and r["meta"]["baseline"] == base and r["meta"][field] == v]
                    if sel:
                        summary[r_key][f"{model}|{base}|{v}"] = summarise(sel, "useful_originality")
    for model in list(PILOTS) + ["pooled"]:
        games = []
        for r in recs:
            if model != "pooled" and r["meta"]["model"] != model:
                continue
            for o in ("forward", "reverse"):
                c = r["orders"][o]["canonical"]["useful_originality"]
                s = 0.5 if c == "TIE" else (1.0 if c == r["meta"]["steer_id"] else 0.0)
                games.append((STEER, r["meta"]["baseline"], s))
        summary["bradley_terry_uo"][model] = bt_fit(games, [STEER, *BASELINES])
    pos = Counter()
    for r in recs:
        for o in ("forward", "reverse"):
            pos[r["orders"][o]["raw"]["useful_originality"]] += 1
    summary["order_effects"] = {"uo_position_counts": dict(pos),
                                "uo_hard_flips": sum(r["consistency"]["useful_originality"]["hard_flip"] for r in recs),
                                "uo_consistent_pairs": sum(r["consistency"]["useful_originality"]["consistent"] for r in recs)}
    for model in PILOTS:
        units = {p.stem: json.loads(p.read_text())["arm"] for p in Path(PILOTS[model]).glob("*.json")}
        for arm in (STEER, *BASELINES):
            c = Counter()
            for uid, a in units.items():
                if a == arm:
                    c.update(lin.get((model, uid), Counter()))
            tot = sum(c.values())
            summary["lineage_by_arm"][f"{model}|{arm}"] = {"finals": tot, **dict(c),
                                                           "faithful_or_productive_share": round((c["faithful"] + c["productive_reinterpretation"]) / tot, 3) if tot else None}
    for r in recs:
        r["lineage"] = {"steer": dict(lin.get((r["meta"]["model"], r["meta"]["steer_id"]), {})),
                        "baseline": dict(lin.get((r["meta"]["model"], r["meta"]["baseline_id"]), {}))}
    summary["pairs"] = [{"pair_id": r["pair_id"], **r["meta"],
                         "uo": {o: r["orders"][o]["canonical"]["useful_originality"] for o in ("forward", "reverse")},
                         "hard_flip_uo": r["consistency"]["useful_originality"]["hard_flip"], "lineage": r["lineage"]} for r in recs]
    save(RESULTS / "pilot_pairwise_v1_summary.json", summary)
    write_report(summary)
    return summary


def write_report(s):
    L = ["# pairwise-v1 pilot report (exploratory)", "",
         f"Generated {s['finished']}. Pairs complete: {s['pairs_complete']}/{s['pairs_expected']}. Status: {s['status']}.", "",
         "Each pair compares the FINAL section of the targeted-steering chain with one baseline chain from the same "
         "model, task and seed. Both presentation orders are judged. Pair score = mean over the two orders of "
         "+1 (steering preferred) / 0 (tie) / −1. Net preference = mean pair score; CI = bootstrap over pairs. "
         "Sign test on pairs with non-zero score.", "",
         "## Useful Originality (primary) by model and baseline", "",
         "| model | baseline | pairs | steer W/T/L | net pref [95% CI] | sign p | call win-rate | hard flips |",
         "|---|---|---|---|---|---|---|---|"]
    for k, v in s["by_model_baseline"]["useful_originality"].items():
        m, b = k.split("|")
        L.append(f"| {m} | {b} | {v['pairs']} | {v['steer_wins']}/{v['ties']}/{v['steer_losses']} | {v['net_preference']:+.3f} "
                 f"{v['net_ci95_bootstrap_pairs']} | {v['sign_test_p']} | {v['call_win_rate_steer']} | {v['hard_flips']} |")
    L += ["", "## Secondary dimensions (net preference for steering)", "", "| model | baseline | novelty | usefulness | coherence |", "|---|---|---|---|---|"]
    for k in s["by_model_baseline"]["useful_originality"]:
        m, b = k.split("|")
        L.append(f"| {m} | {b} | " + " | ".join(f"{s['by_model_baseline'][d][k]['net_preference']:+.3f}" for d in DIMS[1:]) + " |")
    L += ["", "## Useful Originality by task (pairs = 3 seeds each)", "", "| model | baseline | task | W/T/L | net |", "|---|---|---|---|---|"]
    for k, v in s["by_task"].items():
        m, b, t = k.split("|")
        L.append(f"| {m} | {b} | {t} | {v['steer_wins']}/{v['ties']}/{v['steer_losses']} | {v['net_preference']:+.3f} |")
    L += ["", "## Bradley–Terry log-strength on Useful Originality (targeted = 0; ties = half wins)", "",
          "Only steering-vs-baseline games were played, so the baseline-vs-baseline gap is inferred through the targeted arm.", ""]
    for m, v in s["bradley_terry_uo"].items():
        L.append(f"- {m}: " + ", ".join(f"{k} {x:+.3f}" for k, x in v.items()))
    L += ["", "## Order effects", "", f"- Position counts for the UO verdict: {s['order_effects']['uo_position_counts']}",
          f"- UO consistent pairs: {s['order_effects']['uo_consistent_pairs']}/{s['pairs_complete']}; hard flips: {s['order_effects']['uo_hard_flips']}", "",
          "## Lineage context (joined, not re-judged)", "", s["lineage_source"], "",
          "| model | arm | finals | faithful | productive | unrelated | missing | faithful-or-productive |", "|---|---|---|---|---|---|---|---|"]
    for k, v in s["lineage_by_arm"].items():
        m, a = k.split("|")
        L.append(f"| {m} | {a} | {v['finals']} | {v.get('faithful', 0)} | {v.get('productive_reinterpretation', 0)} | "
                 f"{v.get('unrelated_replacement', 0)} | {v.get('missing', 0)} | {v['faithful_or_productive_share']} |")
    L += ["", "## Scope", "",
          "- Exploratory, post-hoc. These pilot outputs were already rated under scoped-v5, so this result is not a confirmatory endpoint.",
          "- One judge family (Claude Opus 5.5), which also authored the qualification fixture.",
          "- 3 seeds per task; per-task cells hold 3 pairs and cannot support task-level claims.",
          "- E1–E5 remain prospective until the full Qwen3-8B and Mistral-7B runs finish; nothing here tests them.", ""]
    (RESULTS / "pilot_pairwise_v1_report.md").write_text("\n".join(L))


def pilot():
    verify_freeze()
    q = RESULTS / "qual_report.json"
    if not q.exists() or not json.loads(q.read_text()).get("qualified"):
        raise SystemExit("HARD GATE: pairwise-v1 is not qualified; pilot scoring refused")
    pairs, missing = pilot_pairs()
    print(f"pilot: {len(pairs)} pairs; missing comparisons: {missing}")
    run_pairs(pairs, "pilot")
    s = analyse_pilot()
    print_pilot(s)


def print_pilot(s):
    print("\n=== pairwise-v1 pilot: Useful Originality, steering (targeted) vs baselines ===")
    print(f"{'model':<11} {'baseline':<17} {'W/T/L':<9} {'net':>7}  {'95% CI':<17} {'sign p':>7}  nov    use    coh")
    for k, v in s["by_model_baseline"]["useful_originality"].items():
        m, b = k.split("|")
        sec = "  ".join(f"{s['by_model_baseline'][d][k]['net_preference']:+.2f}" for d in DIMS[1:])
        print(f"{m:<11} {b:<17} {v['steer_wins']}/{v['ties']}/{v['steer_losses']:<5} {v['net_preference']:+7.3f}  "
              f"{str(v['net_ci95_bootstrap_pairs']):<17} {v['sign_test_p']:>7}  {sec}")
    print("BT (UO):", s["bradley_terry_uo"])
    print("E1–E5 remain prospective until the full Qwen3-8B and Mistral-7B runs finish.")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", required=True, choices=["freeze", "qual", "pilot", "analyse-pilot"])
    a = ap.parse_args()
    if a.mode == "freeze":
        freeze()
    elif a.mode == "qual":
        r = qual()
        sys.exit(0 if r["qualified"] else 3)
    elif a.mode == "pilot":
        pilot()
    else:
        print_pilot(analyse_pilot())
