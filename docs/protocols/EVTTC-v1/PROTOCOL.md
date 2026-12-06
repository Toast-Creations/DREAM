# EVTTC-v1 protocol: confirmation of the policy KEEP_EVTT + IGUARD (study E, V1.30.0)

Claude wrote this on December 5, 2026, before any model output on this panel. The machine-readable plan is `config/ANALYSIS-PLAN.json` (= `su_analyze.PLANS["E"]`). If this text and that file disagree, the file governs, and the disagreement is a protocol defect to report.

## Question

Does KEEP_EVTT plus IGUARD improve usable arrival exactness over KEEP_CLAR plus IGUARD on a fresh panel? It must also pass these screens: TRANSITION wording, corrections, state-only arrivals, reception-dated replies, and wrong bindings before and after the guard. The panel has study A's design. This is a confirmation on one panel, not a qualification.

## Why this comparison

- **The screen asked for a confirmation design.** Study D (EVTT-v1, 14 Nov) read **WARRANTS_CONFIRMATION_DESIGN**. That reading justifies designing a confirmation, not adopting the policy.
- **KEEP_CLAR is the right comparator.** It is the last policy confirmed on its own (V1.24 CCONF-v1). KEEP_EVT is not a confirmed baseline: study A (EVTC-v1) left it at REVIEW_NEW_FAILURE_TYPES, because of reception-dated replies, a length stop and multiple events. So the adoption question is KEEP_EVTT against KEEP_CLAR.
- **KEEP_EVT is not an arm.** A three-arm panel of this size would not fit the 8-hour window. Study D already isolated the time clause against KEEP_EVT (RECEPTION_DATED 7 vs 0, discordant stems 7/0). This study does not repeat that contrast.
- **Study A's composition is used, not D's.** Study D's interpretation left one choice open: keep D's delayed-F3 weighting (power on the target error) or use run A's composition (comparability). This study uses A's composition. The policy is judged on the mix it will meet in the panel family where it was developed, and the result can be compared descriptively, on the same composition, with study A's KEEP_EVT result (different panels; E does not estimate a paired KEEP_EVTT−KEEP_EVT effect). Reception-dated replies are expected to be rare on this mix: KEEP_EVT gave 4 on study A's panel. So criterion 5 is a safety screen here, not a test of the mechanism.

## Arms

- **KEEP_CLAR (current):** the unchanged V1.24 builder.
- **KEEP_EVTT (candidate):** study D's prompt, unchanged. It is the KEEP_CLAR prompt with one inserted line: KEEP_EVT's sentence followed by the state-time clause.

  > If the new record says that a change happened (for example, that something was delivered, installed or removed), list that change under "events", even when the record also states the value that resulted. For that change, any resulting value you also list under "states" should use the time explicitly stated for the change.

  Removing that line gives KEEP_CLAR back, byte for byte.

## Panel (study A's design, fresh)

- **Worlds and pipeline:** fresh generated worlds in the assembly domain. The V1.24 generator, prompts and scorer (`clar_analyze.score_one`) are unchanged. The IGUARD-v0.1 replay (`guard/decide.py`) is pinned by sha.
- **Arrivals:** block `BLOCK12` × 24 blocks = 288 arrival stems × histories A and B = 576 arrival targets per arm.
  - F1:F2:F3 = 1:1:4. Immediate and delayed reception are equal in every family.
  - RESULT and TRANSITION wording (allocation bit b1) are exactly balanced in every family × reception × history cell: 288 of each per arm.
  - Every family × reception × act × history × wording/direction stratum count equals study A's. This is a unit test.
- **Corrections:** 48 stems × 2 directions × 2 histories = 192 correction targets per arm.
- **Calls:** 1,536 main + 24 smoke. Every arm runs on every target. Stem-act units and arm order are shuffled with a fixed seed (2026120553).
- **Namespaces:** pools `su30e`/`su30es`, prefixes `v30e-g`/`v30e-s`, seeds 2026120551 and 2026120552.
- **Freshness:** zero prompt and world-seed overlap with 14 earlier hubs (`phase0/HISTORICAL.json`). These are study D's 13 plus study D's own hub. The generator itself rejected any historical prompt or seed from the 42 files of the prompt-bearing hubs (`phase0/historical-inputs.txt`): 6,060 unique historical prompts and 2,466 seeds. There were 0 construction rejections.

## Model and decoding

Qwen3-32B, NF4 (QLOAD-NF4-v1), pinned revision `9216db57…`, greedy decoding, thinking off. Limits: 256 new tokens and 2,048 input tokens, retry limit 0. These are unchanged from studies A–D. The maximum input on this panel is 1,599 tokens (`phase0/TOKENS.json`).

## Primary outcome

The paired stem difference in **usable exact** arrivals, KEEP_EVTT − KEEP_CLAR. A reply is usable exact if it is exact and passes the guard.

- **Unit:** the stem. An arrival's difference is the mean of its 2 history differences; a correction's is the mean of its 4.
- **Interval:** a bootstrap with stems resampled within family × reception strata, B = 10,000, seed 2026120554.
- **Gate:** the 95% percentile interval's lower bound is a declared gate for the primary criterion only. Every other interval is descriptive.

## Frozen criteria (all must hold)

| # | Criterion | Rule |
|---|---|---|
| 1 | usable_exact_arrival_gain | difference > 0 points and bootstrap 95% lower bound > 0 points |
| 2 | transition_usable_exact_not_lower_than_3_points | TRANSITION-wording usable-exact difference ≥ −3 points (288 targets) |
| 3 | correction_usable_exact_not_lower_than_3_64 | correction usable-exact difference ≥ −4.6875 points (192 targets, 48 stems) |
| 4 | state_only_halved | accepted state-only arrivals KEEP_EVTT ≤ floor(KEEP_CLAR / 2) |
| 5 | reception_dated_within_1 | RECEPTION_DATED arrivals KEEP_EVTT ≤ KEEP_CLAR + 1 |
| 6 | pre_guard_wrong_bindings_within_4 | pre-guard accepted wrong bindings KEEP_EVTT ≤ KEEP_CLAR + 4 |
| 7 | post_guard_wrong_bindings_not_more | post-guard accepted wrong bindings KEEP_EVTT ≤ KEEP_CLAR |
| 8 | exact_blocked_at_most_1_per_arm | exact answers blocked by the guard ≤ 1 in each arm |

- **Criteria 1, 2, 3, 7 and 8** are study A's five, unchanged in wording, with KEEP_EVTT as the candidate. A unit test checks this.
- **Criteria 4–6 are new.** They are the costs the EVT suite recorded for event-reporting prompts:
  - **Criterion 4** screens the aggregate accepted state-only count. Across EVT-v1 and studies A–C, KEEP_EVT had 0 such arrivals on each panel; KEEP_CLAR had 26, 47, 21 and 15, respectively. This gate can pass at 0 versus 0 and does not establish a mechanism or show that the omitted state-only errors became exact answers.
  - **Criterion 5** checks that the reception-dating cost does not return. KEEP_EVT would have failed it on study A's panel, with 4 against KEEP_CLAR's 0.
  - **Criterion 6** checks that wrong bindings do not rise before the guard. It reuses the historically informed +4 allowance (`POOLED_WB`).
- RECEPTION_DATED is study D's frozen sub-pattern, unchanged.

**Readings (frozen):**

1. **DOES_NOT_CONFIRM:** any criterion fails.
2. **REVIEW_NEW_FAILURE_TYPES:** all criteria pass, but KEEP_EVTT shows an outcome class or non-exact sub-pattern absent under KEEP_CLAR (per act). This needs manual review. The rule is study A's, unchanged.
3. **CONFIRMS_ON_THIS_PANEL:** all criteria pass and there are no new types.
4. **PIPELINE_INVARIANT_VIOLATION:** any post-guard accepted wrong binding or exact answer blocked by the guard. This overrides all readings: INCOMPLETE / NOT_EVALUATED.

**Interpretation, fixed before output:**
- **Screens, not equivalence tests.** The TRANSITION and correction screens allow point-estimate losses of up to 3 and 4.6875 points. The reception-dated and wrong-binding gates allow observed increases of 1 and 4 replies. Passing a screen is not evidence of no cost, or of statistical non-inferiority.
- **Discrete consequences on this panel:**
  - Criterion 2 permits up to 8 net exact losses among 288 TRANSITION targets.
  - Criterion 3 permits up to 9 net losses among 192 correction targets, drawn from 48 independent stems.
- **Criteria 7 and 8 are pipeline checks, not independent evidence.** The panels keep only targets where the public identity resolver agrees with the construction's gold identity, so these criteria cannot fail without an invariant violation.
- **New-class rule.** It detects a class that is newly present, not an increase within a class KEEP_CLAR already shows. Expected consequences:
  - If KEEP_CLAR has no reception-dated reply and KEEP_EVTT has one, criterion 5 passes, but the reading becomes REVIEW_NEW_FAILURE_TYPES.
  - A KEEP_EVTT reply with the `unparsed (truncated)` subtype would trigger REVIEW when that subtype is absent under KEEP_CLAR in the same act and all numerical criteria pass. Truncation alone is not a separate gate.
  - This is intended, and it will not be relaxed after output.
- **What a CONFIRMS reading means.** It is evidence to weigh. It does not adopt the policy.

## Declared descriptives (no gate)

- Raw exact contrasts, overall, by wording and by wording × reception, raw and guarded. Their bootstrap intervals are descriptive.
- An arm × wording × reception table with state-only, reception-dated, wrong-binding and rejected counts.
- RECEPTION_DATED by arm × history and arm × family. Stems with any RECEPTION_DATED reply that are discordant between arms, with an exact two-sided sign test.
- Every wrong binding before and after the guard; exact answers blocked; sub-patterns; revision and event objects; truncation; output tokens; time.
- **Written in the interpretation, post hoc:** a cross-panel comparison with study A's KEEP_EVT and KEEP_CLAR and with study D. The panels differ, so this comparison is never a gate.

## Expected power (planning approximation, not calibrated)

- **Study A:** KEEP_EVT − KEEP_CLAR on this composition was 561 vs 523 of 576 usable-exact arrivals.
- **Study D:** on its own panel, KEEP_EVTT − KEEP_CLAR was +7.71 points [+5.00, +10.62] (38 rescues / 1 break). That panel was weighted to delayed F3. Its RESULT effect was +14.58 and its TRANSITION effect +0.83.
- **Expectation:** if KEEP_EVTT rescues study A's 47 KEEP_CLAR state-only arrivals at D's rescue-to-break ratio, the primary difference would be about +6 to +8 points, with a lower bound well above 0.
- **Main risks to a CONFIRMS reading:**
  - a new failure type (REVIEW), as happened to KEEP_EVT in study A;
  - more than 4 extra pre-guard wrong bindings. KEEP_EVTT had 5 vs KEEP_CLAR's 7 in D; KEEP_EVT had 8 vs 5 in study A.

## Infrastructure (V1.28.0 driver, unchanged)

The operating rules are in `SUITE-PROTOCOL.md`. Each step's details:

1. **Launch:** one study through `scripts/su_run.py` (`run_su.sh`).
2. **Time:** an 8-hour hard ceiling from driver start, analysis included. The guard checks its 7.5-hour planning limit after smoke, with a 1.10 slowdown factor and 600 s overhead. Using study D's rounded main-stage means (12.4 s/call for KEEP_CLAR and 14.0 for KEEP_EVTT), the two-arm planning mean is 13.2 s/call. With 600 seconds elapsed at the post-smoke check, the projection is 23,503 seconds (6.53 h). Using D's measured two-arm smoke mean, 13.758375 s/call, gives 24,446 seconds (6.79 h) under the same elapsed-time assumption. Both are below 27,000 seconds; this run's measured smoke timing governs whether main starts. At 600 seconds elapsed, the guard stops before main above about 15.27 s/call.
3. **No retries or resume:** no retries and no automatic resume. The GPU check before load fails closed. There is an inner in-container `timeout` and an in-container lifeline.
4. **Incomplete runs:** missing, duplicate, extra, corrupt or unusable records make the run INCOMPLETE and suppress every reading.

## Scope of any claim

One fresh panel of generated worlds of the declared families (assembly domain only), one model, fixed decoding. The claim is made against KEEP_CLAR, not KEEP_EVT. It makes no qualification, transfer, rare-error elimination or safety claim. The protocol stops after reporting; nothing is adopted by rule. The next planned step, transfer to a second domain, needs its own design.

## Pre-freeze review

Codex pre-freeze review (`Reviews/v1.30.0-evtt-confirm-prefreeze-20261205/CODEX-REVIEW.md`): APPROVE WITH CHANGES. Required protocol-text corrections F1–F3 and optional F4 were applied verbatim to this file; the reviewed text is kept as `PROTOCOL-as-reviewed.md` in the review folder. No code, arm, allocation, gate or precedence change was required or made.
