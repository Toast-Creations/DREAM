# dream-steering 0.1.2 (review fixes), 2026-12-03

Based on 0.1.1 (`../dream-steering-0.1.1-critic-reprompt-20261203`, unchanged). All 0.1.1 decisions
stand. No GPU run and no judge call has been made with any version.

## Fixed

| # | Problem in 0.1.1 | Fix |
|---|---|---|
| 1 | **Mistral could not run.** `AutoTokenizer` fails on Mistral-7B-Instruct-v0.3 in this venv (needs sentencepiece/protobuf; the same problem DREAM 1.4.0 solved). | Mistral loads `tokenizer.json` with `PreTrainedTokenizerFast`, as 1.4.0–1.4.2 did. `extract_bank` passes only `input_ids`/`attention_mask` (that tokenizer adds `token_type_ids`, the 1.4.1 failure). |
| 2 | **The "greedy" critic inherited `repetition_penalty=1.1`** from Qwen2.5-1.5B's generation_config.json. That penalizes repeating the prompt's own field names in its JSON. | Decoding is fully explicit (`generation_config()`), passed with `use_model_defaults=False`. Without that flag 4.57 merges checkpoint defaults back in. Both configs are logged in the manifest. |
| 3 | **Overlapping draft seeds.** Draft i of base seed s used s+i, so seed 12's draft 1 equalled seed 11's draft 2 (identical Baseline text). Every task also reused the same seeds. | `draft_seeds(base, task, i)` hashes all three; still shared by all arms of a block. Arm order is shuffled with `Random(f"{seed}:{idx}")`. |
| 4 | **Truncation invisible.** The README smoke command used 96 tokens for an up-to-80-word task. | Each draft records `generation` = prompt tokens, new tokens, `hit_token_cap`, seconds; plus `critic_seconds`. README smoke uses 160. |
| 5 | **A stop lost the failing arm's drafts** and made a restart rerun everything. | The controller attaches `partial_trace` to the error; `failures.jsonl` stores it with the block's completed arms. Blocks commit atomically (drafts → pairs → `blocks.jsonl`). `--resume` (same args, tasks and source hashes, else refused) drops uncommitted rows and continues. |
| 6 | One base seed per model load. | `--seeds 11 12 13` (or `--seed 11`). |
| 7 | **Evaluation could not resume** (`mkdir(exist_ok=False)`) after a 5-hour limit, judged serially, and defaulted to the bundled copy. | Defaults to the frozen original, pinned by SPEC.json sha256 9a4e7aed…; never writes bytecode there; resumes from `judgments.jsonl` and the judge's own raw cache; 4 workers like the pilot. |
| 8 | No analysis. | `analyze.py`: per contrast × dimension W/T/L with both orders as one observation, splits, hard flips, missing, position counts, task-level exact sign test (seeds summed within task). Descriptive only. |
| 9 | Replay could freeze an uncommitted block and gave no warning for a constant schedule. | Requires a committed block; records `state_changes` and the source drafts hash; warns when the schedule never changes. |
| 10 | `$HOME` paths in the README and `Path.home()` point to the container's home, not the user's. | README and the evaluator use absolute host paths (made configurable in the public release). |
| 11 | Gains drifted (0.30000000000000004) in logs and replay. | `gain()` rounds to 6 places. |
| 12 | Architecture check only after loading 8B weights. | Checked from config.json first. |

Manifest additions: package version, bitsandbytes version, external VRAM at start, critic attempts,
start time, both generation configs. A resume appends a `resumed_at` line (the first line stays the manifest).

## Verification (CPU, dream-research venv, transformers 4.57.6)

- Unit tests 16/16 (8 from 0.1.1, 8 new).
- End-to-end CPU harness (scratch, not part of the package): tiny random Qwen3/Qwen2/Mistral models with the
  real tokenizers, CUDA calls stubbed, critic replies scripted, judge mocked (no external calls). It checked:
  a forced critic stop after 2 of 4 blocks (partial trace kept); a resume with changed `--tokens` refused with
  the run untouched; a real resume to 4 blocks, 16 draft rows and 24 unique pairs; a replay freeze; evaluation
  plus re-evaluation (0 new calls); the analysis table; and a Mistral run.
- The real frozen judge loads and passes `verify_freeze()`; its folder was unchanged afterwards.

Not verified: everything on the GPU (NF4, VRAM, real critic JSON rate, vector norms, latency) and live judge calls.
Note: the 0.1.1 README title still reads "0.1.0" (header edit missed); 0.1.1 is superseded and left as recorded.
