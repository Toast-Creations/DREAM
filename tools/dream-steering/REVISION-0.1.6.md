# dream-steering 0.1.6 (critic, relative signal, gain ranges, concept-hit check), 2026-12-04

Based on 0.1.5 (unchanged). Prompted by the development screen Runs/dream-steering-screen-20261204
(SCREEN-RESULT.md: 4 development tasks, 2 seeds, 248 drafts, critic check on the 24 pairwise-v1
qualification candidates; development observations, not effects). Built on the user's instruction
"build all four".

1. **Critic = the generator by default.** `--critic generator` (default) scores with the generator's
   own weights; `--critic PATH` still loads a separate critic. In the screen the Qwen2.5-1.5B critic
   scored the better qualification answer higher on practicality in 4 of 9 pairs (1 reversed) and gave
   novelty 3-4 to 23 of 24 candidates; Qwen3-8B unsteered: 9 of 9 on practicality. `steering()` now
   marks its model while active; `LiveCritic.score` refuses on a steered model, and nested steering is
   refused. No separate critic is loaded (lower memory). Caveat: generator and critic share weights,
   so the critic may share the generator's blind spots; both critics in the screen scored a fluent but
   physically confused alpha 1.0 draft coherence 4.
2. **Relative critic signal.** `critic_signal(score, previous)`: no novelty gain over the previous
   draft -> +0.5, a loss -> +1, a gain of 1 or more -> 0; a quality drop (quality = min of
   practicality, coherence) or quality below 2 restrains, 0.5 per point, doubled. Draft 1 is compared
   with a **reference draft** per block: one unsteered draft with draft 1's seed, critic-scored, logged
   in `blocks.jsonl` (`reference`), never exported or judged (one extra generation and critique per
   block). Steered arms refuse to run without it. `control` rows add `novelty_change` and
   `quality_change`.
   *Consequential change, flagged:* the critic schema drops `next_concept_id` (539 of 544 suggestions
   in the screen were "inversion", the first option listed). The concept now advances to the next one
   in CONCEPTS order when novelty did not rise and quality is at least 2 (ramp arm: never).
3. **Gain ranges.** `START` alpha 0.1 / epsilon 0.05, `STEP` 0.1 / 0.1, `CAPS` 0.3 / 0.3 (plain ramp:
   alpha 0.1, 0.2, 0.3; epsilon 0.05, 0.15, 0.25). Was alpha 0.1 step 0.1 cap 0.5; epsilon 0.01 step
   0.01 cap 0.04. `SteeringState` accepts epsilon up to `EPSILON_LIMIT` 0.5. Replay files are version 4
   and record and check these constants; pre-0.1.6 development runs cannot be frozen.
4. **Blind concept-hit check**, new `dream_steering.concepts` (`dream-concepts`): a local classifier
   (default: the run's generator, unsteered) labels each final draft and each reference draft as
   inversion, biomimicry, repurposing or none, seeing only task and draft; letters shuffled per item;
   definitions separate from the calibration phrasings; 3 attempts, failures recorded as unlabelled.
   Summary: label distribution per arm, and per steered arm the paired-by-block hit counts against
   Baseline with an exact sign test on discordant blocks. Resumable; refuses a concepts/ folder made
   with another classifier or template.

Also: model loading moved to `prototype.load_local` (shared by run.py and concepts.py; behaviour
unchanged). README updated (smoke command now uses 3 drafts and no --critic).

Verification: 41/41 unit tests (CPU). CPU end-to-end harness with tiny random models and the real
tokenizers: crash, refused resume, resume; generator as critic (no critic load, `critic` recorded as
`generator`); reference drafts in blocks.jsonl; replay freeze (v4) and replay run; concepts CLI incl.
resume; evaluate twice with a mocked judge; Mistral gate_proj run with a separate critic path. Not yet
run on the GPU.

Known, not changed: transformers 4.57.6 prints an "incorrect regex pattern" warning for local
tokenizers whose config.json says model_type mistral (the real Mistral-7B-v0.3 checkpoint would
trigger it; the Qwen checkpoints do not). It only warns; tokenization is unchanged unless
fix_mistral_regex is passed. Check before any Mistral run.
