# dream-steering 0.1.7 (unchanged novelty is neutral; Baseline logs no control), 2026-12-04

Based on 0.1.6 (unchanged). Prompted by the 0.1.6 GPU smoke run
(Runs/dream-steering-smoke-20261204/qwen3-s11-v016, SMOKE-RESULT.md). There, the Qwen3-8B critic scored
the reference draft and 14 of 15 drafts novelty 3, practicality 4, coherence 4. Novelty never changed,
so every closed-loop step was sped up x1.5 and rotated the concept: a fixed rule, not feedback.
Built on the user's instruction "do 1 and 3".

1. **Unchanged novelty is neutral.** In `critic_signal`, explore = -(novelty change) / 2, clipped to
   [0, 1]. Unchanged or higher novelty gives 0 (the plain step); a drop of 1 gives +0.5, and a drop
   of 2 or more gives +1. The restrain term is unchanged. The concept rotates only when novelty
   **fell** and quality is at least 2 (0.1.6 rotated whenever novelty did not rise). Under a critic
   that never changes its scores, DREAM-Full now follows the plain ramp, the same as DREAM-Ramp.
2. **Baseline logs no `control` row.** Arms without gains skip the signal at every draft. In 0.1.6,
   Baseline received the reference and logged a x1.5 step it could not take. Its constraint
   reminder (practicality < 2) is unchanged.

Verification: 41/41 unit tests (signal, rotation, reminder and export tests updated to the new rule;
Baseline checked for absent control rows). The CPU end-to-end harness passes as for 0.1.6.
Controller constants (START, STEP, CAPS) are unchanged, so 0.1.6 replay files still load; but the
schedules a 0.1.6 development run produced follow the old rule, so freeze replays from 0.1.7 runs.
