# dream-steering 0.1.5 (bfloat16, critic preflight), 2026-12-04

Based on 0.1.4 (unchanged). Prompted by the first GPU smoke run of 0.1.4
(Runs/dream-steering-smoke-20261204/qwen3-s11, kept as the record). In it, the generator worked: the
Baseline draft was coherent, 52 of 160 tokens, about 20 tok/s. The bank's phrasing consistency was
0.70–0.81, concept cosines 0.48–0.70, and device memory peaked at 9.8 GB. The FP16 Qwen2.5-1.5B
critic returned only "!" on all 3 attempts (the NaN/overflow symptom), and the run stopped as designed.

1. Both models load in **bfloat16**, the dtype all three checkpoints declare. The NF4 compute dtype is
   bfloat16 too. The run refuses if the GPU lacks bf16. This replaces FP16 from 0.1.0. The manifest
   records the dtype.
2. **Critic preflight:** after loading, the critic must score one fixed, harmless example
   (`PREFLIGHT`, not a task and never judged), or the run stops before any generation. The score and
   attempts are logged.
3. `degenerate()` also flags one character filling more than half of a 20+ character text ("!!!!"),
   which the word-trigram check could not see.

Verification: 32/32 unit tests; CPU end-to-end harness passes.
