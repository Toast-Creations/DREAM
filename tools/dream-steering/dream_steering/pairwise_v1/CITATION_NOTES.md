# pairwise-v1: methodological grounding (citation notes)

Written 2026-11-16, before any pairwise-v1 call. Bibliographic details were checked by web search on 2026-11-16
(abstract pages / ACL Anthology / publisher records, not full texts). Each entry says what the source is about and
which pairwise-v1 design choice it motivates. The papers *motivate* these choices; none of them validates
pairwise-v1, whose only evidence is its own qualification run.

## 1. Order bias and counterbalanced A/B, B/A presentation
- **Zheng et al. (2023).** *Judging LLM-as-a-Judge with MT-Bench and Chatbot Arena.* NeurIPS 2023 Datasets and
  Benchmarks (arXiv:2306.05685). Reports position bias in LLM pairwise judging and judges both orders.
  - Motivates judging every pair in both orders and counting a pair as inconsistent when the winner depends on
    position.
- **Wang et al. (2024).** *Large Language Models are not Fair Evaluators.* ACL 2024 (arXiv:2305.17926). Shows that
  swapping the order of the answers can reverse the verdict, and proposes balanced position calibration.
  - Motivates the order-consistency and hard-flip gates, and averaging each pair over both orders.

## 2. Creativity probing and human-aligned creativity criteria
- **Chen, H. and Ding, N. (2023).** *Probing the "Creativity" of Large Language Models: Can models produce divergent
  semantic association?* Findings of EMNLP 2023, pp. 12881–12888. A Divergent Association Task (DAT) study. It
  reports that sampling and temperature raise DAT scores, with a creativity–stability trade-off.
  - Motivates treating the high-temperature arm as a serious baseline. The paper measures semantic distance, not
    usefulness, so it does not support the usefulness dimensions here.
- **Nakajima, K., Zuiderveld, J. and Pezzelle, S. (2026).** *Beyond Divergent Creativity: A Human-Based Evaluation of
  Creativity in Large Language Models.* Findings of EACL 2026, pp. 2639–2660 (arXiv:2601.20546). Argues that DAT
  ignores appropriateness and proposes CDAT, which measures novelty conditional on appropriateness.
  - Motivates the primary dimension *Useful Originality*, and keeping Novelty and Usefulness as separate
    dimensions rather than one fused score.
- **Schapiro, S., Park, C. F., Sosa, F. and Varshney, L. R. (2026).** *CreativityNeuro: Steering Language Model
  Weights to Improve Divergent Thinking and Reduce Mode Collapse.* arXiv:2607.01433 (posted 2026-07-01).
  - **Venue: not confirmed.** The brief that requested these notes gives COLM 2026. The 2026-11-16 search found
    an ICML 2026 virtual-site listing for this title and no COLM record. Check before citing a venue.
  - Content: data-free weight-space steering. A human study (N=720; AUT and the "Task Task") reports gains in
    originality and surprise. Activation steering matched it on DAT but did not transfer to the other two tasks.
  - Relevant as the nearest checked comparison for steering vs. baselines, measured by human-rated originality.
    It is another method on other models, so it is a hypothesis source for DREAM, not a benchmark.

## 3. Multi-seed repeatability and physical-object problem solving
- **Haase, J., Hanel, P. H. P. and Pokutta, S. (2025).** *Has the creativity of large-language models peaked? An
  analysis of inter- and intra-LLM variability.* Journal of Creativity 35, 100113 (preprint arXiv:2504.12320).
  Reports large within-model variability for the same prompt across 14 LLMs.
  - Motivates matching comparisons within task × seed blocks and reporting results per block and per task, not
    only pooled.
- **Tian, Y. et al. (2024).** *MacGyver: Are Large Language Models Creative Problem Solvers?* NAACL 2024 (long),
  pp. 5303–5324 (arXiv:2311.09682). Studies everyday-object problem solving against functional fixedness. Reports
  that LLMs often fail by proposing physically infeasible actions.
  - Motivates the instruction to penalise physically impossible or folkloric mechanisms under Usefulness and
    Coherence. Also motivates the impossible-mechanism distractor pairs in the qualification fixture.

## Relation to earlier DREAM instruments
- **scope-v5c is frozen and final** (FAIL 2026-11-16). pairwise-v1 does not modify, rerun or reuse its fixture
  items.
- The lesson pairwise-v1 takes from scope-v5c is limited to that run's replies:
  - Separate the facets so that an impossible idea can still be judged novel while losing on usefulness and
    coherence.
  - Never zero a familiar-but-useful idea out.
- pairwise-v1 is a new, post-hoc, exploratory instrument on pilot data that was already rated under scoped-v5,
  scope-v5b and scope-v5c (qualification only). It is not a confirmatory endpoint.
