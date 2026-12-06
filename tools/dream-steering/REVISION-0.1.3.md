# dream-steering 0.1.3 (critic influence), 2026-12-04

Based on 0.1.2 (`../dream-steering-0.1.2-review-fixes-20261203`, unchanged). David's decisions on the
0.1.2 proposals: 1 agreed, 2 yes, 4 "it shouldn't drive but instead have influence", 5 okay; 3 and 6 asked
for explanation (nothing built for them). No GPU run and no judge call has been made with any version.

## Changes

1. **Final-draft critique failure no longer stops the run.** The final draft's score controls nothing. A
   `CritiqueError` there is recorded as `critic_failed` (critique `None`) and the run continues. On any
   earlier draft it still stops after 3 attempts. Any other error, such as a CUDA error, still stops.
2. **Calibration: six phrasings per concept and six neutral, chat-templated.** The first phrasing of each is
   the 0.1.0 sentence. Each is rendered as a chat user turn, the way tasks are, and averaged over its own
   text tokens only. Template tokens and position 0 are excluded. That position-0 rule from 0.1.1 is
   kept, though the content never starts there. This resolves the deviation recorded in 0.1.1. The
   re-tokenized span must equal the template's own tokens, or the run stops. This was checked on the
   real Qwen3 and Mistral tokenizers: all 24 texts exact, template-only tokens `<|im_start|>user …
   </think>` and `<s>[INST][/INST]`.
   **Freezing:** every run saves `bank.pt` with its generator, projection, layers and calibration
   sha256. `--bank` reuses a frozen bank and refuses on any mismatch. `--resume` reuses the run's own
   bank. The manifest logs `bank_sha256`, `bank_source` and diagnostics (per-layer phrasing
   consistency and concept-pair cosines).
3. **The critic influences, it does not drive.** A fixed ramp raises each enabled gain every draft
   (alpha +0.1, epsilon +0.01; caps 0.5 / 0.04). The critic multiplies that step by 1 + 2·w·signal.
   - signal = (3 − novelty)/3 − 2·max(0, 2 − min(practicality, coherence))/2, clipped to [−1, 1].
   - w = `--critic-weight`, default 0.5: the critic can hold a gain or double its step, but never
     reverse it. w = 0 is a plain ramp.
   - Only critic-free degenerate output (blank, U+FFFD, highly repetitive) forces a back-off: gain −1
     step, floor off, reminder on.
   - A critic practicality < 2 turns the reminder on. It stays on (0.1.1 decision).
   - The concept follows the critic's suggestion when novelty < 3 and coherence ≥ 2.
   - Each step logs `control` = {signal, step_scale}.

   Changed from 0.1.0–0.1.2, where critic thresholds set the gains and cleared the floor. The weight,
   signal formula and thresholds are design choices made here; adjust them before freezing.
4. Replay format version 2: it records the development bank's sha256, and a replay run needs
   `--bank` with that same bank. `critic_weight` joined the settings that must match.

## Verification (CPU, dream-research venv)

- Unit tests 26/26. The 16 earlier tests are kept, with expectations updated for the new controller.
  10 new tests cover the signal values, w=0 giving a plain ramp, the critic holding but not reversing,
  degenerate back-off, final-draft tolerance (and earlier and non-critic errors still stopping), the
  calibration set, content spans, bank save/load/mismatch and diagnostics. A test also checks that
  template tokens and position 0 never move the vectors.
- End-to-end CPU harness (scratch; tiny random models, real tokenizers, mocked judge, no external calls):
  - crash, refused resume and real resume
  - replay freeze
  - a replay run refused without `--bank` and refused with a different bank
  - a replay run with the frozen bank: 5 arms, 10 pairs, replayed states equal the frozen ones
  - evaluation, re-evaluation and analysis
  - Mistral run

Not verified: the GPU, real critic behaviour, real vector quality (see `bank_diagnostics`), and judge calls.
