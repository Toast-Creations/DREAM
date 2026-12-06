# DREAM Steering 0.1.9

Changes since the received 0.1.0 are in ../REVISION.md (0.1.1) and ../REVISION-0.1.2.md through ../REVISION-0.1.9.md.

**Status (public release 2.1.0):** this branch is closed. Its acceptance test (SPEC v1.0, 4 December 2026) failed at Stage B, so no judge calls were made; see `docs/lines/creativity.md`. The code is published as the record of what was tested.

The experimental unit is one task × generation seed × model. All four arms sample at T=1.3 by default, with the same nucleus cutoff, draft seeds, critic, maximum length, constraint reminder policy and two or three drafts. The submitted answer is always the final draft. Each draft starts from the task again with a fresh KV cache. The intervention changes between drafts and applies to prefill and every decoded token. Baseline is a compute-matched unsteered control. Historical one-shot high-temperature outputs are a separate comparison.

## Install the package

No install is needed: run from this directory with the DREAM research Python environment
(see `docs/getting-started.md`). The bundled `pairwise_v1/` copy is byte-identical to the frozen
instrument; `dream_steering.evaluate` uses the frozen original by default, located at
`$DREAM_RUNS/idea-survival-20261031/judging/pairwise-v1` (`DREAM_RUNS` defaults to `~/DREAM/Runs`; the run data
are in the Zenodo archive linked from the main README).

## Attended local smoke run

Use the DREAM research Python environment inside the existing GPU-enabled container. Expected local stack: Transformers 4.57.6, PyTorch with CUDA, bitsandbytes 0.48.2, Accelerate, and the historical judge's jsonschema dependency. Run from the directory containing dream_steering. Supply local snapshot directories. Generation operates offline.

```bash
cd tools/dream-steering
PY=python3            # the DREAM research environment
M=~/DREAM-models      # local model snapshots
CUDA_VISIBLE_DEVICES= $PY -m unittest -v dream_steering.test_prototype
$PY -m dream_steering.run \
  --generator $M/Qwen3-8B/b968826d9c46dd6066d109eabc6255188de91218 \
  --tasks dream_steering/smoke.json --out runs/dream-smoke-11 \
  --iterations 3 --tokens 160 --seeds 11
```

The critic defaults to the generator itself (`--critic generator`, 0.1.6), scoring each draft unsteered:
the critic refuses to score while steering is active on its model. `--critic PATH` loads a separate
critic checkpoint instead (bf16). Use three drafts: with two, the critic controls one step only.

Use `--tokens 160` or more: the smoke task asks for up to 80 words, and a 96-token cap is likely to
cut answers off. Each draft records `generation.hit_token_cap`; check it before expanding.

For Mistral use `$M/Mistral-7B-Instruct-v0.3/c170c708c41dac9275d15a8fff4eca08d52bab71`; its tokenizer
is loaded from `tokenizer.json` directly. `--seeds 11 12 13` runs several base seeds in one model
load. Each draft seed is derived from (base seed, task index, draft index), shared by all arms of a
block. A block is committed (drafts, pairs, then a line in `blocks.jsonl`) only when all its arms
finish. After a stop, `--resume` with identical arguments and sources continues from the first
uncommitted block; `failures.jsonl` keeps the partial trace and critic attempts of the stopped arm.
Run each model or projection into a fresh directory. First inspect the raw drafts, critique
attempts and VRAM log before expanding. The environment must expose CUDA device 0. The generator
uses NF4/double quantization in bfloat16 (0.1.5); a separate critic loads in bfloat16. Batch size is one and the total chat-template
context per call is capped at 1,536 tokens. Long prompts fail explicitly.

## Evaluation

Each complete block produces six blinded answer comparisons in the historical judge_pair input format. When ready to send the task and answers to the external judge (Claude CLI on the subscription; it shares the 5-hour usage window), run:

```bash
$PY -m dream_steering.evaluate runs/dream-smoke-11
```

The frozen harness is pinned by the SHA-256 of its SPEC.json. Pairs are judged with the instrument's own worker count (4). Rerunning the same command after an interruption resumes and repeats no finished call. It then writes `evaluation/analysis.md` and `analysis.json` (also available as `python -m dream_steering.analyze RUN`): per-contrast W/T/L for each dimension, with both orders combined into one observation, splits, hard flips, missing pairs, position counts and a task-level sign test.

This verifies the frozen instrument and prior qualification, then invokes its original forward/reverse rendering, verdict validation, mapping, and order-flip checks. Six pairs require twelve valid judge calls per block before retries. Model names, interventions, traces and live scores stay outside judge prompts. Use Useful Originality as primary, with Novelty, Usefulness and Coherence secondary. Report ties, hard flips and missing judgments explicitly. Never treat swapped orders as independent observations. Block by task and seed; repeated seeds from one task are not independent task replications.

## Interventions and interpretation

- Zero-based middle layers are 12–22 for 32 layers and 13–24 for 36 layers. Each concept vector is a model-, layer- and projection-specific contrast: the mean over six concept phrasings minus the mean over six neutral phrasings (`CONCEPTS`, `NEUTRAL`), each phrasing rendered as a chat user turn and averaged over its own text tokens only. alpha=1 is the norm of the layer's neutral mean. Every run saves its vectors as `bank.pt` and logs phrasing consistency and between-concept cosines in the manifest. Freeze the bank of a development run and pass it with `--bank` to every confirmation run; a bank is refused if generator, projection, layers or calibration text differ. For gate_proj and up_proj (0.1.4) each vector is rescaled so that at alpha 0.2 it changes the layer's MLP output by the same mean amount, over the neutral calibration tokens, as a down_proj vector does (alpha x neutral-mean norm). The manifest's `bank_diagnostics.push_ratio` reports the achieved ratio at alpha 0.1, 0.2, 0.3 and 0.5 (1.0 = matched); off the reference alpha the match is only as good as those ratios show. The push is measured at the MLP output of the same layer, not downstream.
- down_proj shifts the MLP contribution immediately before the residual addition. gate_proj changes the input to SiLU. up_proj shifts the multiplicative value branch before the gated product. These last two interventions have different nonlinear effects. Select one using --projection (default down_proj) and keep all other settings fixed.
- The attention floor redistributes epsilon of attention mass over legal keys including the current key. It respects the eager backend's additive causal, padding and sliding-window mask, including during cached decoding. All-blocked rows contribute zero. The fraction of evenly spaced query heads defaults to 25%. The implementation is scoped to built-in masks on the pinned Transformers version. Flash/SDPA, custom attention biases, concurrent requests on one generator and training-mode attention are outside this implementation.
- A floor reduces an attention sink's relative dominance; it does not selectively recover rare, meaningful concepts. Per-key added mass shrinks with context length and may round away in bfloat16 at small epsilon. Inspect held-out behavior across prompt lengths before attributing a novelty gain to sink suppression.
- Controller (0.1.3, ranges and signal 0.1.6): the critic influences, it does not drive. Each enabled gain starts at alpha 0.1 / epsilon 0.05 and rises by a fixed step per draft (alpha 0.1, epsilon 0.1; caps 0.3 and 0.3), so the plain ramp is alpha 0.1, 0.2, 0.3 and epsilon 0.05, 0.15, 0.25. The ranges come from the development screen (Runs/dream-steering-screen-20261204). The critic scales the step by 1 + 2·w·signal, where w is `--critic-weight` (default 0.5). The signal is relative: each draft's score is compared with the previous draft's, and draft 1 with the block's **reference draft**, one unsteered draft with draft 1's seed, scored once per block, recorded in `blocks.jsonl` and never exported or judged. Unchanged or higher novelty gives the plain step (0.1.7: unchanged was +0.5 in 0.1.6); a novelty loss pushes harder (+0.5 per point, at most +1); a quality drop (quality = min of practicality and coherence) or quality below 2 restrains, each point counting -1 after doubling. At w=0.5 the critic can hold a gain or double its step, never reverse it; w=0 is a plain ramp. Only critic-free degenerate output (blank, undecodable, highly repetitive or one repeated character) forces a back-off: alpha down one step, floor off, reminder on. Critic practicality < 2 turns the constraint reminder on, and it stays on. When novelty fell and quality is at least 2 (0.1.7; 0.1.6: did not rise), the MLP concept moves to the next one (inversion → biomimicry → repurposing → inversion); the critic no longer suggests a concept, because in the screen 539 of 544 suggestions were the first option listed. Candidate text is untrusted critic input. A malformed critic reply is reprompted with the rejected reply and the reason; a Markdown code fence is accepted. After 3 failed attempts the run stops, except on the final draft, whose score controls nothing: there the failure is recorded as `critic_failed` and the run continues. Every attempt is kept as `critic_attempts`, and each steered step as `control` (signal, step scale). These scores and flags are diagnostic proxies, not quality labels.
- The memory limit is 19.1 decimal GB of device usage, with 0.8 GB reserved as headroom when configuring the PyTorch allocator. Logs include total device usage at checkpoints and allocator peaks per stage. Non-PyTorch allocations and concurrent GPU processes can escape the allocator cap between samples. Verify actual device peak with independent telemetry during the attended smoke run.
- Preregister Full vs Baseline on Useful Originality. Use the component comparisons for attribution.

## Concept-hit check (0.1.6)

Divergence from Baseline does not show that steering moves an answer toward its concept: in the
screen, two unsteered drafts with different seeds were already as different as strongly steered
drafts were from Baseline. After a run, before or instead of judging:

```bash
$PY -m dream_steering.concepts runs/dream-smoke-11      # local model only, no judge calls
```

The run's generator (NF4, unsteered; `--classifier PATH` for another model) reads the task and one final
draft at a time, never the arm or settings, and answers three separate yes/no questions (0.1.8), one
per concept, each after first writing its evidence. `concepts/summary.md` gives, per arm (and for the
reference drafts), how many drafts were answered yes for each concept, and, paired by block, how often a
steered arm's final draft is a yes for the concept it was steered toward compared with Baseline's draft
of the same block, with an exact sign test on discordant blocks.

**Validation (Runs/dream-steering-classifier-check-20261204):** on 20 held-out answers with known labels,
only the **biomimicry** question passed (5/5 yes, 0/15 false yes). The inversion question said yes to
10 of 15 non-inversion answers, and the repurposing question to 4 of 5 conventional uses; their answers
are not evidence, and every summary says so. The 0.1.6-0.1.7 four-way question was right in 27 of 40
calls. The validation used Qwen3-8B with this exact template; any other classifier or template is
unvalidated (the summary warns). The labels are one model's reading, and the classifier is the same
model as the generator and (by default) the critic.

## Open-loop controls

**DREAM-Ramp** (0.1.4, always run) is DREAM-Full's schedule with the critic called but ignored: gains rise
by the fixed step every draft, the concept stays fixed, and only critic-free degenerate output backs off.
DREAM-Full vs DREAM-Ramp is the direct test of the critic's influence and needs no development data.

**DREAM-Replay** (optional) replays the closed loop's actual trajectories. Freeze every committed
DREAM-Full schedule of a development run; nothing is chosen by hand:

```bash
$PY -m dream_steering.replay runs/dev-run replay.json      # refuses fewer than 4 committed blocks
```

Then add `--replay replay.json --bank runs/dev-run/bank.pt` to a run on disjoint tasks with the same
settings and `--critic-weight`. Replay files are version 4 (0.1.6): they record the controller's
start, step and caps, and are refused under other constants; development runs from before 0.1.6
cannot be frozen. Each evaluation block is yoked to one development schedule by
sha256(base seed, task index); `blocks.jsonl` records which. The package refuses overlapping task text
(normalized), a different bank, different settings, a development run that itself replayed, or
incomplete traces. Check paraphrases and task families separately.

**Pairs exported:** `--contrasts core` (default) = DREAM-Full against every other arm plus DREAM-MLP and
DREAM-Floor against Baseline: 6 pairs (12 judge calls) per block, 7 with Replay. `--contrasts all`
exports every pair (10, or 15 with Replay). Primary contrasts: Full vs Baseline, Full vs Ramp,
Full vs Replay.
