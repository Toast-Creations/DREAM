"""Descriptive summary of pairwise-v1 judgments for one run (0.1.2).

Both presentation orders of a pair form ONE observation:
  agree   both orders name the same arm (or both TIE)    -> that arm wins (or tie)
  split   one order names an arm, the other says TIE     -> counted as a tie, reported as split
  flip    the orders name opposite arms (hard flip)       -> no winner, reported as flip
Blocks of one task under different seeds are not independent replications, so the task-level
table sums each task's net wins over seeds before the sign test. This summary is exploratory;
a preregistered analysis, if any, governs confirmatory claims.
"""
import argparse
import json
from collections import Counter, defaultdict
from math import comb
from pathlib import Path

DIMS = ("useful_originality", "novelty", "usefulness", "coherence")
PRIMARY = (("DREAM-Full", "Baseline"), ("DREAM-Full", "DREAM-Ramp"), ("DREAM-Full", "DREAM-Replay"))


def sign_test(pos, neg):
    """Exact two-sided binomial test at p=0.5 on nonzero signs."""
    n, k = pos + neg, min(pos, neg)
    if not n:
        return None
    return min(1.0, 2 * sum(comb(n, i) for i in range(k + 1)) / 2 ** n)


def combine(record, dim):
    f = record["orders"]["forward"]["canonical"][dim]
    r = record["orders"]["reverse"]["canonical"][dim]
    if f == r:
        return f, "agree"
    if "TIE" in (f, r):
        return "TIE", "split"
    return None, "flip"


def analyze(run):
    run = Path(run)
    from .run import ARMS
    manifest = json.loads((run / "manifest.jsonl").read_text().splitlines()[0])
    arms = list(manifest.get("arms", ARMS))
    pairs = {json.loads(x)["pair_id"]: json.loads(x) for x in (run / "pairs.jsonl").read_text().splitlines() if x}
    judged = {}
    path = run / "evaluation/judgments.jsonl"
    for line in path.read_text().splitlines() if path.is_file() else []:
        rec = json.loads(line)
        if rec.get("complete"):
            judged[rec["pair_id"]] = rec          # last complete record wins
    contrasts = defaultdict(lambda: {d: Counter() for d in DIMS})
    task_net = defaultdict(lambda: defaultdict(int))  # (contrast, task) -> net wins on UO
    positions, flips = Counter(), Counter()
    for pid, pair in pairs.items():
        block, _, names = pid.rpartition(".")
        first, second = names.split("-vs-")
        key = (first, second) if arms.index(first) < arms.index(second) else (second, first)
        for k in PRIMARY:   # orient primary contrasts as listed
            if set(k) == set(key):
                key = k
        rec = judged.get(pid)
        if rec is None:
            contrasts[key][DIMS[0]]["missing"] += 1
            continue
        task_net[key][block.partition(".")[0]] += 0   # register the task for this contrast
        for order in ("forward", "reverse"):
            positions[rec["orders"][order]["raw"]["useful_originality"]] += 1
        for d in DIMS:
            winner, kind = combine(rec, d)
            c = contrasts[key][d]
            c[kind] += 1
            if kind == "flip":
                flips[d] += 1
            elif winner == "TIE":
                c["tie"] += 1
            else:
                c["win" if winner == key[0] else "loss"] += 1
                if d == "useful_originality":
                    task = block.partition(".")[0]
                    task_net[key][task] += 1 if winner == key[0] else -1
    rows = []
    for key in sorted(contrasts, key=lambda k: (k not in PRIMARY, k)):
        for d in DIMS:
            c = contrasts[key][d]
            row = dict(contrast=f"{key[0]} vs {key[1]}", primary=key in PRIMARY, dimension=d,
                       win=c["win"], tie=c["tie"], loss=c["loss"], split=c["split"], flip=c["flip"],
                       missing=contrasts[key][DIMS[0]]["missing"])
            if d == "useful_originality":
                nets = [v for v in task_net[key].values()]
                pos, neg = sum(v > 0 for v in nets), sum(v < 0 for v in nets)
                row.update(tasks_favouring=pos, tasks_against=neg, tasks_even=len(nets) - pos - neg,
                           task_sign_p=sign_test(pos, neg))
            rows.append(row)
    summary = dict(pairs=len(pairs), judged=len(judged), incomplete=len(pairs) - len(judged),
                   hard_flips={d: flips[d] for d in DIMS},
                   position_verdicts_uo=dict(positions), contrasts=rows)
    out = run / "evaluation"
    out.mkdir(exist_ok=True)
    (out / "analysis.json").write_text(json.dumps(summary, indent=2))
    lines = ["# Pairwise-v1 summary (descriptive)", "",
             f"Pairs {summary['pairs']}, judged in both orders {summary['judged']}, "
             f"incomplete {summary['incomplete']}.",
             f"Useful Originality: hard flips {flips['useful_originality']} of {len(judged)}; "
             f"per-call verdicts by position {dict(positions)}.", "",
             "W/T/L are for the first-named arm. split = one order TIE (counted in T); "
             "flip = opposite verdicts (no winner).", "",
             "| contrast | dimension | W | T | L | split | flip | missing | tasks +/−/= | task sign p |",
             "|---|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        tasks = (f"{r['tasks_favouring']}/{r['tasks_against']}/{r['tasks_even']}"
                 if "tasks_favouring" in r else "")
        p = "" if r.get("task_sign_p") is None else f"{r['task_sign_p']:.3g}"
        name = f"**{r['contrast']}**" if r["primary"] else r["contrast"]
        lines.append(f"| {name} | {r['dimension']} | {r['win']} | {r['tie']} | {r['loss']} | {r['split']} | "
                     f"{r['flip']} | {r['missing']} | {tasks} | {p} |")
    lines += ["", "Task sign tests are exact and two-sided, with no multiplicity correction; treat them as "
              "descriptive. Smoke and development tasks must not be used for confirmation."]
    (out / "analysis.md").write_text("\n".join(lines) + "\n")
    return summary


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("run", type=Path)
    s = analyze(p.parse_args(argv).run)
    print(json.dumps({k: s[k] for k in ("pairs", "judged", "incomplete", "hard_flips")}))


if __name__ == "__main__":
    main()
