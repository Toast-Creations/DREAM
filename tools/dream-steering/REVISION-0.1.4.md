# dream-steering 0.1.4 (push matching, ramp arm, robust replay), 2026-12-04

Based on 0.1.3 (unchanged). David: "3. seems like it can be improved", "6. make this robust", add the
plain-ramp arm: yes, GPU smoke run: yes.

1. **Push-matched projections.** gate_proj and up_proj vectors are rescaled by bisection, so that at
   alpha 0.2 they change the layer's MLP output, averaged over the neutral calibration tokens, by
   exactly as much as a down_proj vector (alpha × neutral-mean down_proj norm). It is checked within
   2%, otherwise the run stops. Diagnostics give the achieved ratio at alpha 0.1/0.2/0.3/0.5.
   down_proj is unchanged and exact at every alpha. The bank's metadata records `scaling`.
   Limitation: the match is measured at that layer's MLP output, not downstream, and holds exactly
   only at alpha 0.2.
2. **Robust replay (format 3).** No hand-picked block. Every committed DREAM-Full schedule of the
   development run is frozen. It refuses fewer than 4 schedules (`--min-schedules`), duplicates,
   incomplete traces, and a development run that itself replayed. Each evaluation block is yoked by
   sha256(seed, task index), and the choice is recorded in `blocks.jsonl`. The earlier checks
   (settings, task overlap, frozen bank) stay.
3. **DREAM-Ramp arm** (always run): Full's schedule, with the critic called for equal compute but
   ignored (fixed step, fixed concept, no critic-triggered reminder). The degenerate-output back-off
   is critic-free and is kept.
4. **`--contrasts core|all`**, default core: Full vs every arm, plus MLP and Floor vs Baseline. That
   is 6 pairs per block (7 with Replay), against 10 or 15 for all pairs. Evaluation and analysis
   read the list from the manifest. Primary contrasts: Full vs Baseline, Ramp and Replay.

Verification: 30/30 unit tests. The CPU end-to-end harness passed with tiny models, real tokenizers
and a mocked judge: 5 arms with core contrasts, crash/resume, 4-schedule replay freeze, refusals, a
yoked replay run, evaluation and analysis. A Mistral gate_proj run hit push ratios of 0.9998–1.0001
at alpha 0.2 and 0.9989–1.0058 at alpha 0.5.
