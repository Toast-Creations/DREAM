# dream-steering 0.1.8 (concept check: yes/no questions, validated), 2026-12-04

Based on 0.1.7 (unchanged). The run code is unchanged; only `concepts.py`, its tests, and the README
differ. Prompted by the validation of the 0.1.6-0.1.7 classifier
(Runs/dream-steering-classifier-check-20261204/RESULT.md): it was right in 27 of 40 calls. It labelled
half of the biomimicry answers inversion, and almost never chose "none". Built on the user's
instruction "build 0.1.8 and validate it".

1. **Three yes/no questions per draft** (`QUESTIONS`) replace the four-way choice. Each question first
   asks for evidence (`EVIDENCE`), then for {"evidence", "answer": "yes"/"no"}. A draft can be yes for
   several concepts or for none. labels.jsonl stores `labels` = {concept: true/false/null}. A hit is a
   yes for the concept the draft was steered toward, paired against Baseline as before.
2. **Tuned on the development gold set** (gold.json, 20 answers), with the scoring rule fixed before
   the first call (check_yesno.py):
   - Round 1, answer only: inversion said yes for all 5 biomimicry answers.
   - Round 2, evidence first: biomimicry 5/5 with 0/15 false yes. Inversion said yes for 13/15
     others, naming a process rather than a reversal. Repurposing said yes for 4/5 conventional uses.
   - Round 3, evidence form "Normally A; here the opposite: B"; common reuses excluded: inversion 11/15
     false yes, repurposing 4/5.
   Tuning stopped there, as announced, and round 3 was frozen (SHA256SUMS written before the held-out run).
3. **Held-out validation**: heldout.json, 20 new answers. They were written after the freeze and hashed
   before any call (c35b3ba2…), and run once on the frozen code (template 017589d88d45…).
   - **Biomimicry: passed.** 5/5 yes, 0/15 false yes (20/20).
   - **Inversion: failed.** 5/5 yes, but also 10/15 false yes: all 5 biomimicry answers, plus repurposing
     and conventional answers. The model calls any new use "the opposite" of the normal one.
   - **Repurposing: failed.** 5/5 yes, but 4/5 conventional uses also yes.
   `VALIDATION` records this, and every summary.md and summary.json prints it next to the tables. They
   warn if the template differs from the validated one.
4. After the held-out run, only the summary text and the validation record were added to concepts.py.
   The classification prompts are unchanged; template_sha256 still starts 017589d88d45.

Scope: 20 + 20 answers, all written by Claude (Opus 5.5), the same author for both sets. The rates are
rough, and the classifier is Qwen3-8B NF4. The usable result is narrow: the biomimicry question can
support a biomimicry steering screen. Inversion and repurposing cannot be checked with this classifier.

Verification: 41/41 unit tests; the CPU end-to-end harness passes, including the concepts CLI and its
validation notes.
