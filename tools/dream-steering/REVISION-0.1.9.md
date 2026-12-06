# dream-steering 0.1.9 (answer-contrast vectors, functional biomimicry question), 2026-12-04

Based on 0.1.8. The run code is unchanged. Built for the acceptance tests in Runs/dream-steering-criteria-20261204 (SPEC.md v1.0), on David's instruction "continue with your recommendations. Run the smoke, run the full test".

1. **prototype.py**
   - New functions: `answer_inputs`, `extract_answer_bank` and `answer_contrast_sha256`.
   - Each concept direction is the mean, over items, of the down_proj output on a positive answer minus the same on a negative answer. Both answers are read after the same plain task prompt.
   - Scaling: alpha 1 equals the norm of the mean negative-answer output.
   - Only down_proj is supported. `extract_bank` is unchanged.
2. **concepts.py**
   - New `FUNCTIONAL` question and `Classifier.ask_functional`, with three steps:
     - Step 0 is the validated 0.1.8 biomimicry question.
     - Step 1 reads the answer and extracts the organism, the claim and the role ("depends" or "decorative").
     - Step 2 judges whether the claim is correct, without the answer in view.
   - `QUESTIONS` and their template are unchanged; the hash still starts with 017589d88d45.
   - The question was tuned for 3 rounds on dev/functional_gold.json (16/30, then 23/30, then 30/30), frozen (FROZEN-functional.txt), then run once on the held-out set: **16/20, FAILED**.
     - It said yes to 4/7 real biomimicry, 1/7 name-drops and 0/6 answers with no organism.
     - `FUNCTIONAL_VALIDATION` in the code still says "not yet validated". The code was left frozen; this file is the validation record.
3. Tests: 44/44 pass on the CPU.

This file was added after the runs. SHA256SUMS (sha 20b645b6…) covers the code as it was run.
