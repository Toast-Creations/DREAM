"""Freeze ALL committed DREAM-Full schedules of a development run for yoked open-loop replay.

0.1.4: no block is chosen by hand. Every committed development block contributes its DREAM-Full
state sequence, and each evaluation block is yoked to one of them by a fixed hash of (base seed,
task index). The replay arm therefore reproduces the spread of trajectories the closed loop
actually produced, not one schedule someone picked.
"""
import argparse
import hashlib
import json
from pathlib import Path

VERSION = 4            # 0.1.6: records and checks the controller constants (START, STEP, CAPS)
MIN_SCHEDULES = 4
MATCH = ("generator", "critic", "projection", "head_fraction", "temperature", "tokens", "iterations", "critic_weight")


def fingerprint(task):
    return hashlib.sha256(" ".join(task.casefold().split()).encode()).hexdigest()


def controller_constants():
    """0.1.6: the gain schedule a replay was produced under; replaying it under other constants
    would mix ranges (0.1.5 epsilon capped at 0.04, 0.1.6 at 0.3)."""
    from .prototype import CAPS, START, STEP
    return json.loads(json.dumps(dict(start=START, step=STEP, caps=CAPS)))


def pick(seed, task_index, n):
    """Deterministic yoking of an evaluation block to one of n development schedules."""
    return int.from_bytes(hashlib.sha256(f"replay:{seed}:{task_index}".encode()).digest()[:8], "big") % n


def load_schedule(path, tasks, args):
    """Returns (schedules, record_sha256); each schedule is a tuple of SteeringState."""
    from .prototype import SteeringState
    raw = path.read_bytes()
    record = json.loads(raw)
    if record.get("version") != VERSION:
        raise ValueError(f"Replay file version {record.get('version')} is not {VERSION}; refreeze it")
    if record["settings"] != {k: str(getattr(args, k)) for k in MATCH}:
        raise ValueError("Replay settings must match the development run")
    if set(record["dev_tasks"]) & {fingerprint(t) for t in tasks}:
        raise ValueError("Replay development and evaluation tasks overlap")
    if record["controller"] != controller_constants():
        raise ValueError("Replay was frozen under different controller constants")
    if record["bank_sha256"] != hashlib.sha256(args.bank.read_bytes()).hexdigest():
        raise ValueError("Replay must use the development run's frozen bank (--bank)")
    schedules = tuple(tuple(SteeringState(**s) for s in item["states"]) for item in record["schedules"])
    if not schedules or any(len(s) != args.iterations for s in schedules):
        raise ValueError("Replay schedule length differs from draft budget")
    return schedules, hashlib.sha256(raw).hexdigest()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("run", type=Path, help="completed development run")
    parser.add_argument("output", type=Path)
    parser.add_argument("--min-schedules", type=int, default=MIN_SCHEDULES,
                        help=f"refuse with fewer committed blocks (default {MIN_SCHEDULES}; lower only for smoke tests)")
    args = parser.parse_args(argv)
    lines = [json.loads(x) for x in (args.run / "manifest.jsonl").read_text().splitlines() if x.strip()]
    manifest = lines[0]
    recorded = next((x["controller"] for x in lines if "controller" in x), None)
    if recorded is None or {k: recorded.get(k) for k in ("start", "step", "caps")} != controller_constants():
        raise ValueError("Development run used other controller constants (or predates 0.1.6)")
    taskfile = args.run / "tasks.json"
    if hashlib.sha256(taskfile.read_bytes()).hexdigest() != manifest["task_sha256"]:
        raise ValueError("Development task checksum mismatch")
    if manifest.get("replay_sha256"):
        raise ValueError("A run that itself replayed cannot be a development source")
    order = [json.loads(line)["block"] for line in (args.run / "blocks.jsonl").read_text().splitlines()
             if line.strip()]
    drafts = (args.run / "drafts.jsonl").read_bytes()
    full = {}
    for line in drafts.decode().splitlines():
        row = json.loads(line) if line.strip() else None
        if row and row["arm"] == "DREAM-Full":
            if row["block"] in full:
                raise ValueError(f"Duplicate DREAM-Full rows for {row['block']}")
            full[row["block"]] = row
    if set(order) - set(full):
        raise ValueError("A committed block has no DREAM-Full trace")
    iterations = int(manifest["args"]["iterations"])
    schedules = []
    for block in order:          # every committed block, in commit order: nothing is selected
        states = [step["state"] for step in full[block]["trace"]]
        if len(states) != iterations:
            raise ValueError(f"Incomplete DREAM-Full trace in {block}")
        schedules.append(dict(block=block, states=states,
                              state_changes=sum(a != b for a, b in zip(states, states[1:]))))
    if len(schedules) < args.min_schedules:
        raise ValueError(f"{len(schedules)} development schedules; at least {args.min_schedules} required")
    changing = sum(s["state_changes"] > 0 for s in schedules)
    record = dict(version=VERSION, rule="all committed DREAM-Full blocks; yoked by sha256(seed, task index)",
                  settings={k: manifest["args"][k] for k in MATCH}, controller=controller_constants(),
                  schedules=schedules,
                  changing_schedules=changing, min_schedules=args.min_schedules,
                  dev_tasks=[fingerprint(t) for t in json.loads(taskfile.read_text())],
                  source_drafts_sha256=hashlib.sha256(drafts).hexdigest(),
                  bank_sha256=hashlib.sha256((args.run / "bank.pt").read_bytes()).hexdigest())
    with args.output.open("x") as f:
        json.dump(record, f, indent=2)
    print(f"{len(schedules)} schedules frozen ({changing} change state at least once)")
    if not changing:
        print("WARNING: no development schedule ever changes state; replay then tests little about feedback.")


if __name__ == "__main__":
    main()
