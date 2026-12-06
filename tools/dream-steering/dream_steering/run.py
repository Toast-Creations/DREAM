"""Run local NF4 ablations and export pairwise-v1 judge_pair inputs."""
import argparse
import hashlib
import itertools
import json
import os
import random
import time
from pathlib import Path

ARMS = ("Baseline", "DREAM-MLP", "DREAM-Floor", "DREAM-Full", "DREAM-Ramp")   # 0.1.4: + Ramp


def contrast_list(arms, mode="core"):
    """0.1.4. all: every pair of arms. core: DREAM-Full against every other arm, plus each
    single component against Baseline (6 pairs for 5 arms, 7 with Replay, instead of 10 or 15)."""
    if mode == "all":
        return list(itertools.combinations(arms, 2))
    if mode != "core":
        raise ValueError(mode)
    core = [("DREAM-Full", a) for a in arms if a != "DREAM-Full"]
    return core + [(a, "Baseline") for a in ("DREAM-MLP", "DREAM-Floor") if a in arms and "Baseline" in arms]
# Arguments that may differ when resuming an interrupted run.
RESUME_FREE = ("resume",)


def pairs(task, block, traces, arms=ARMS, contrasts=None):
    if set(traces) != set(arms):
        raise ValueError("Incomplete ablation block")
    for a, b in (contrasts if contrasts is not None else itertools.combinations(arms, 2)):
        pair_id = f"{block}.{a}-vs-{b}"
        if random.Random(pair_id).getrandbits(1):
            a, b = b, a
        yield dict(pair_id=pair_id, task=task, c1=a, c2=b,
                   text1=traces[a][-1]["draft"], text2=traces[b][-1]["draft"])


def block_id(task_index, seed):
    return f"task{task_index:04d}.s{seed}"


def read_jsonl(path):
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()] if path.is_file() else []


def compact(out):
    """0.1.2: keep only rows of committed blocks. A block is committed by its line in
    blocks.jsonl, which is written after its drafts and pairs. Returns committed block ids."""
    done = {r["block"] for r in read_jsonl(out / "blocks.jsonl")}
    for name in ("drafts.jsonl", "pairs.jsonl"):
        path = out / name
        rows = read_jsonl(path)
        keep = [r for r in rows if (r["block"] if "block" in r else r["pair_id"].rpartition(".")[0]) in done]
        if len(keep) != len(rows):
            tmp = path.with_suffix(".tmp")
            tmp.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in keep))
            tmp.replace(path)
    return done


def source_hashes():
    return {f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in sorted(Path(__file__).parent.glob("*.py"))}


def main(argv=None):
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    import torch
    import transformers
    from transformers import AutoConfig
    from . import __version__
    from .prototype import (PREFLIGHT, bank_scaling, START, STEP, CAPS, CRITIC_ATTEMPTS, CRITIC_WEIGHT,
                            ClosedLoopController, LiveCritic, PROJECTIONS, calibration_sha256, draft_seeds,
                            extract_bank, generation_config, load_bank, load_local, middle, save_bank,
                            steering, complete)

    p = argparse.ArgumentParser(description=__doc__)
    for opt in ("generator", "tasks", "out"):
        p.add_argument("--" + opt, required=True, type=Path)
    # 0.1.6: default is the generator itself, scoring unsteered. In the development screen the
    # Qwen2.5-1.5B critic scored the better qualification answer higher on practicality in 4 of 9
    # pairs, Qwen3-8B in 9 of 9. A checkpoint path still selects a separate critic model.
    p.add_argument("--critic", default="generator",
                   help="'generator' (default: the generator scores its own drafts, unsteered) or a checkpoint path")
    p.add_argument("--projection", choices=PROJECTIONS, default="down_proj")
    p.add_argument("--head-fraction", type=float, default=.25)
    p.add_argument("--iterations", type=int, choices=(2, 3), default=3)
    p.add_argument("--seeds", type=int, nargs="+", help="Base seeds; each gives one block per task")
    p.add_argument("--seed", type=int, help="Single base seed (same as --seeds N)")
    p.add_argument("--temperature", type=float, default=1.3)
    p.add_argument("--tokens", type=int, default=160)
    p.add_argument("--replay", type=Path, help="Frozen development schedules (dream-freeze-replay); adds the DREAM-Replay arm")
    p.add_argument("--critic-weight", type=float, default=CRITIC_WEIGHT,
                   help="How strongly the critic scales the fixed gain step (0 = none, 0.5 default, 1 max)")
    p.add_argument("--bank", type=Path, help="Frozen concept bank (bank.pt from a development run)")
    p.add_argument("--contrasts", choices=("core", "all"), default="core",
                   help="Pairs exported for judging: core (Full vs each arm + MLP/Floor vs Baseline) or all")
    p.add_argument("--resume", action="store_true", help="Continue an interrupted run in --out")
    args = p.parse_args(argv)
    if (args.seed is None) == (args.seeds is None):
        p.error("Give exactly one of --seed or --seeds")
    args.seeds = [args.seed] if args.seeds is None else args.seeds
    del args.seed
    if len(set(args.seeds)) != len(args.seeds):
        p.error("Duplicate seeds")
    args.generator = args.generator.resolve()
    if args.critic != "generator":
        args.critic = Path(args.critic).resolve()
    if not (0 < args.temperature <= 2 and 1 <= args.tokens <= 384 and .25 <= args.head_fraction <= .5):
        p.error("Invalid temperature, generation cap or head fraction")
    if not 0 <= args.critic_weight <= 1:
        p.error("--critic-weight must be in [0, 1]")
    if args.bank:
        args.bank = args.bank.resolve()
        if not args.bank.is_file():
            p.error(f"Missing bank {args.bank}")
    if args.replay and not args.bank:
        p.error("--replay needs --bank: the frozen bank of the development run")
    args.tasks = args.tasks.resolve()
    tasks = json.loads(args.tasks.read_text())
    if not isinstance(tasks, list) or not tasks or not all(isinstance(t, str) and t.strip() for t in tasks):
        p.error("tasks must be a nonempty JSON array of task strings")
    if len(set(tasks)) != len(tasks):
        p.error("Duplicate tasks")
    from .replay import load_schedule, pick
    schedules, replay_sha = load_schedule(args.replay, tasks, args) if args.replay else (None, None)
    planned = (*ARMS, "DREAM-Replay") if schedules else ARMS
    contrasts = contrast_list(planned, args.contrasts)
    if transformers.__version__ != "4.57.6":
        p.error("This eager mask adapter is pinned to transformers==4.57.6")
    for path in (args.generator, *([] if args.critic == "generator" else [args.critic])):
        if not path.is_dir():
            p.error(f"Missing local checkpoint {path}")
    # 0.1.2: check the architecture before spending minutes loading weights.
    if AutoConfig.from_pretrained(args.generator, local_files_only=True).model_type not in ("mistral", "qwen3"):
        p.error("Expected Mistral or Qwen3 generator")
    if not torch.cuda.is_available():
        p.error("CUDA device 0 unavailable")

    recorded_args = {k: str(v) for k, v in vars(args).items() if k not in RESUME_FREE}
    task_sha = hashlib.sha256(args.tasks.read_bytes()).hexdigest()
    done = set()
    if args.resume:
        if not (args.out / "manifest.jsonl").is_file():
            p.error("--resume needs an existing run directory")
        first = read_jsonl(args.out / "manifest.jsonl")[0]
        if first["args"] != recorded_args or first["task_sha256"] != task_sha:
            p.error("--resume settings or tasks differ from the original run")
        if first["source_sha256"] != source_hashes():
            p.error("--resume source code differs from the original run")
        done = compact(args.out)
    else:
        args.out.mkdir(parents=True, exist_ok=False)
        (args.out / "tasks.json").write_bytes(args.tasks.read_bytes())
        if schedules:
            (args.out / "replay.json").write_bytes(args.replay.read_bytes())

    cap = 19_100_000_000  # decimal GB; conservative on a 24 GiB card
    free, total = torch.cuda.mem_get_info(0)
    external = total - free
    allowance = cap - external - 800_000_000
    if allowance < 10_000_000_000:
        p.error("Insufficient free operating budget after reserving 0.8 GB headroom")
    torch.cuda.set_per_process_memory_fraction(allowance / total, 0)

    def log(file, data):
        with (args.out / file).open("a") as f:
            print(json.dumps(data, ensure_ascii=False), file=f, flush=True)

    def memory(stage):
        torch.cuda.synchronize()
        free, total = torch.cuda.mem_get_info()
        peak = torch.cuda.max_memory_reserved()
        used = total - free
        log("vram.jsonl", dict(stage=stage, device_used_bytes=used, peak_allocated_bytes=
                               torch.cuda.max_memory_allocated(), peak_reserved_bytes=peak))
        if max(used, external + peak) > cap:
            raise MemoryError(f"Operating budget exceeded at {stage}")
        torch.cuda.reset_peak_memory_stats()

    if args.resume:
        log("manifest.jsonl", dict(resumed_at=time.strftime("%Y-%m-%dT%H:%M:%S%z"), committed_blocks=len(done)))
    else:
        import bitsandbytes
        log("manifest.jsonl", dict(arms=planned, contrasts=contrasts, replay_sha256=replay_sha,
                                   args=recorded_args, package_version=__version__,
                                   task_sha256=task_sha, torch=torch.__version__,
                                   transformers=transformers.__version__, bitsandbytes=bitsandbytes.__version__,
                                   device=torch.cuda.get_device_name(), budget_bytes=cap,
                                   external_bytes_at_start=external, critic_attempts=CRITIC_ATTEMPTS,
                                   started_at=time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                                   source_sha256=source_hashes()))

    # 0.1.5: bfloat16, the checkpoints' native dtype. In FP16 the Qwen2.5-1.5B critic overflowed
    # to NaN and emitted only "!" (smoke run 2026-12-04, Runs/dream-steering-smoke-20261204).
    DTYPE = torch.bfloat16
    if not torch.cuda.is_bf16_supported():
        p.error("bfloat16 is not supported on this GPU")

    generator, tok = load_local(args.generator, True, DTYPE)
    memory("generator_loaded")
    if args.critic == "generator":
        critic = LiveCritic(generator, tok)      # refuses to score while steering is active
    else:
        critic = LiveCritic(*load_local(args.critic, False, DTYPE))
        memory("critic_loaded")
    # 0.1.5: preflight. A critic that cannot score a fixed, harmless example stops the run
    # before any generation.
    preflight = critic.score(PREFLIGHT["task"], PREFLIGHT["candidate"])
    if not args.resume:
        log("manifest.jsonl", {"dtype": str(DTYPE), "critic_preflight": dict(
            score=preflight, attempts=critic.last_attempts)})
    device = generator.get_input_embeddings().weight.device
    bank_meta = dict(generator=str(args.generator), projection=args.projection, scaling=bank_scaling(args.projection),
                     calibration_sha256=calibration_sha256(), layers=list(middle(generator)))
    diagnostics = {}
    if args.resume:
        bank = load_bank(args.out / "bank.pt", bank_meta, device)     # same vectors as before the stop
    elif args.bank:
        bank = load_bank(args.bank, bank_meta, device)
    else:
        bank = extract_bank(generator, tok, args.projection, diagnostics)
    if not args.resume:
        if args.bank:
            (args.out / "bank.pt").write_bytes(args.bank.read_bytes())
        else:
            save_bank(bank, args.out / "bank.pt", bank_meta)
    memory("bank_ready")
    if not args.resume:
        log("manifest.jsonl", {
            "bank_source": str(args.bank) if args.bank else "computed",
            "bank_sha256": hashlib.sha256((args.out / "bank.pt").read_bytes()).hexdigest(),
            "calibration_sha256": calibration_sha256(), "bank_diagnostics": diagnostics or None,
            "controller": dict(start=START, step=STEP, caps=CAPS, critic_weight=args.critic_weight,
                              signal="relative-to-previous (0.1.6)"),
            "layers": list(middle(generator)), "concept_vectors": len(bank),
            # alpha=1 scale per layer (neutral mean norm, position 0 excluded since 0.1.1)
            "vector_norms": {f"{c}.{i}": round(v.norm().item(), 4) for (c, i), v in bank.items()},
            # 0.1.2: the exact decoding settings, nothing inherited from the checkpoints
            "generator_generation_config": generation_config(generator, tok, args.tokens,
                                                             args.temperature).to_diff_dict(),
            "critic_generation_config": generation_config(critic.model, critic.tokenizer, 96).to_diff_dict()})
    controller = ClosedLoopController(critic, args.iterations, args.critic_weight)

    def generate(prompt, state, seed):
        torch.manual_seed(seed)
        with steering(generator, state, bank, args.projection, args.head_fraction):
            return complete(generator, tok, prompt, args.tokens, args.temperature, info=True)

    for seed in args.seeds:
        for idx, task in enumerate(tasks):
            block = block_id(idx, seed)
            if block in done:
                continue
            seeds = draft_seeds(seed, idx, args.iterations)
            traces = {}
            arms = list(planned)
            random.Random(f"{seed}:{idx}").shuffle(arms)
            yoked = pick(seed, idx, len(schedules)) if schedules else None
            # 0.1.6: one unsteered, critic-scored reference draft per block (draft 1's seed); draft 1 of
            # every steered arm is compared with it. Never exported or judged.
            try:
                reference = controller.reference(task, generate, seeds[0])
            except Exception as err:
                log("failures.jsonl", dict(block=block, arm="reference", error=repr(err),
                                           partial_trace=getattr(err, "partial_trace", None)))
                raise
            for arm in arms:
                try:
                    traces[arm] = controller.run(task, arm, generate, seeds,
                                                 schedules[yoked] if arm == "DREAM-Replay" else None,
                                                 reference=reference["critique"])
                except Exception as err:
                    log("failures.jsonl", dict(block=block, arm=arm, error=repr(err),
                                               partial_trace=getattr(err, "partial_trace", None),
                                               completed_arms=traces, reference=reference))
                    raise
                memory(f"{block}.{arm}")
            # Commit the block: drafts, then pairs, then the marker that makes them count.
            for arm in planned:
                log("drafts.jsonl", dict(block=block, task=task, arm=arm, trace=traces[arm]))
            for pair in pairs(task, block, traces, planned, contrasts):
                log("pairs.jsonl", pair)
            log("blocks.jsonl", dict(block=block, arm_order=arms, draft_seeds=seeds, replay_schedule=yoked,
                                     reference=reference))


if __name__ == "__main__":
    main()
