# dream-steering 0.1.1 (critic reprompt), 2026-12-03

Based on dream-steering 0.1.0 as received on 2026-12-03 and kept unchanged at
`../dream-steering-0.1.0-received-20261203` (wheel sha256 2dc49143…, sdist a0bb22e1…, both
matched their SHA256SUMS). The bundled `pairwise_v1/` is byte-identical to the frozen
`Runs/idea-survival-20261031/judging/pairwise-v1` (all 7 files compared). It is not modified here.

## Changes (David's decisions, 2026-12-03)

1. **Live critic reprompt.** A reply wrapped in a Markdown code fence is accepted. Any other malformed
   reply is reprompted as a chat turn that shows the critic its rejected reply and the reason.
   After `CRITIC_ATTEMPTS = 3` failures the run stops, as in 0.1.0. David's view is that stopping and
   reprompting may be a useful feature. Each draft's attempts are kept in `drafts.jsonl` as
   `critic_attempts` (raw reply and rejection reason). The critic decodes greedily, so the reprompt
   is what changes the reply.
2. **Alpha scale adjustment.** In `extract_bank`, the activation means for both the concept direction
   and the alpha=1 scale (neutral-mean norm) now leave out token position 0. Very large first-token
   activations would otherwise set the step size, and differently for Qwen3 and Mistral (Mistral's
   position 0 is `<s>`; Qwen3 has no BOS, so its position 0 is the first word). Calibration texts
   need at least 2 tokens. The manifest now logs `vector_norms` per concept and layer.
   Alpha values from 0.1.0 do **not** carry over to this revision.
3. **Recorded deviation: no chat template at calibration.** Concept vectors are extracted from
   plain calibration text without the chat template, but every generation uses it. This is
   unchanged: it is recorded, not fixed.
4. **Constraint reminder stays on.** Once a failure sets `reanchor`, it stays True for the rest of the
   block. In 0.1.0 a later low-novelty update reset it to False.
5. **Open-loop replay arm.** Already in the received 0.1.0 (`replay.py`, `dream-freeze-replay`,
   `--replay`, arm `DREAM-Replay`). Reviewed; its logic is unchanged. Note: it replays one
   preselected DREAM-Full development block. A schedule that never moves has little power
   (README).

## Verification (CPU, distrobox dream-research, transformers 4.57.6)

`python -m unittest -v dream_steering.test_prototype`: 8/8 pass. The 4 original tests and 4 new ones
cover fence-only parsing, reprompt then success, stopping after 3 failures, the reminder staying on,
and position 0 being left out of the bank. The position-0 test was confirmed to fail on the 0.1.0
averaging.

**Not yet verified:** anything on the GPU. That covers NF4 loading, real critic JSON reliability and
how many reprompts it needs, VRAM against the 19.1 GB cap, the new vector norms, latency, and any
live judge call.
