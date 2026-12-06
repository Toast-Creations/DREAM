"""Optional external evaluation. Uses the existing frozen and qualified pairwise-v1 instrument.

0.1.2: defaults to the frozen original harness and pins its SPEC.json by hash; resumes after an
interruption (for example a 5-hour usage limit) without repeating finished calls; judges pairs
concurrently with the instrument's own worker count; then writes the descriptive analysis.
"""
import argparse
import hashlib
import importlib.util
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from itertools import combinations
from pathlib import Path

# public release: the research version used an absolute path on the research desktop.
FROZEN_HARNESS = Path(os.path.expanduser(os.environ.get("DREAM_RUNS") or os.path.join(
    os.environ.get("DREAM_HOME") or "~/DREAM", "Runs"))) / "idea-survival-20261031/judging/pairwise-v1"
# SPEC.json of pairwise-v1 as frozen 2026-11-16; it lists the hashes of prompt, schema,
# fixtures and script, which verify_freeze() then checks.
SPEC_SHA256 = "9a4e7aedd12c087da1ebe9276e668bcf470ee639743c2c8647785a74c0dcb22e"


def expected_pairs(manifest, tasks):
    from .run import ARMS, block_id
    args = manifest["args"]
    seeds = json.loads(args["seeds"]) if "seeds" in args else [int(args["seed"])]
    contrasts = manifest.get("contrasts") or list(combinations(manifest.get("arms", ARMS[:4]), 2))
    return {f"{block_id(i, s)}.{a}-vs-{b}" for s in seeds for i, _ in enumerate(tasks) for a, b in contrasts}


def load_judge(harness):
    if hashlib.sha256((harness / "SPEC.json").read_bytes()).hexdigest() != SPEC_SHA256:
        raise RuntimeError(f"{harness}/SPEC.json is not the frozen pairwise-v1 spec")
    sys.dont_write_bytecode = True  # never write __pycache__ into the frozen instrument
    spec = importlib.util.spec_from_file_location("frozen_pairwise_v1", harness / "scripts/run_pairwise_v1.py")
    judge = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(judge)
    judge.verify_freeze()
    if json.loads((harness / "results/qual_report.json").read_text())["qualified"] is not True:
        raise RuntimeError("Judge qualification has not passed")
    return judge


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    default = FROZEN_HARNESS if FROZEN_HARNESS.is_dir() else Path(__file__).parent / "pairwise_v1"
    p.add_argument("--harness", type=Path, default=default, help=f"pairwise-v1 directory (default {default})")
    p.add_argument("run", type=Path, help="completed local ablation directory")
    args = p.parse_args(argv)
    judge = load_judge(args.harness)
    manifest = json.loads((args.run / "manifest.jsonl").read_text().splitlines()[0])
    tasks_file = args.run / "tasks.json"
    if hashlib.sha256(tasks_file.read_bytes()).hexdigest() != manifest["task_sha256"]:
        raise ValueError("Task manifest changed")
    pairs = [json.loads(line) for line in (args.run / "pairs.jsonl").read_text().splitlines() if line.strip()]
    if len(pairs) != len({q["pair_id"] for q in pairs}) or \
            {q["pair_id"] for q in pairs} != expected_pairs(manifest, json.loads(tasks_file.read_text())):
        raise ValueError("Incomplete or duplicate pair set; finish the run (--resume) first")
    folder = args.run / "evaluation"
    raw = folder / "raw"
    raw.mkdir(parents=True, exist_ok=True)
    ckpt = folder / "judgments.jsonl"
    done = {json.loads(line)["pair_id"] for line in ckpt.read_text().splitlines()
            if line.strip() and json.loads(line).get("complete")} if ckpt.is_file() else set()
    todo = [q for q in pairs if q["pair_id"] not in done]
    print(f"{len(pairs)} pairs: {len(done)} already judged, {len(todo)} to judge (up to {2 * len(todo)} calls)")
    with ThreadPoolExecutor(judge.WORKERS) as pool:
        for result in pool.map(lambda q: judge.judge_pair(q, raw, ckpt), todo):
            note = "" if result["complete"] else " INCOMPLETE"
            if result.get("consistency", {}).get("useful_originality", {}).get("hard_flip"):
                note += " HARD-FLIP(UO)"
            print(f"  {result['pair_id']}{note}", flush=True)
    from .analyze import analyze
    summary = analyze(args.run)
    print(f"{summary['pairs']} pairs, {summary['incomplete']} incomplete, "
          f"{summary['hard_flips']['useful_originality']} hard order flips on Useful Originality. "
          f"See {folder / 'analysis.md'}")
    if summary["incomplete"]:
        raise SystemExit("Some pairs are incomplete; rerun the same command to resume")


if __name__ == "__main__":
    main()
