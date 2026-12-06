# Changelog

## 2.1.0 (5 December 2026)

- **Study E (EVTTC-v1), frozen before any model output.** This is the confirmation design for the KEEP_EVTT extraction prompt: KEEP_EVTT plus the identity guard, against KEEP_CLAR plus the guard. It uses study A's panel design and eight pre-declared criteria. Code: private version 1.30.0, ported here (`src/tempo/evsuite.py` key E, `scripts/su_analyze.py` plan E, per-key phase0 freshness checks in `scripts/su_phase0.py` and `scripts/su_prepare.py`, plus tests). Studies A–D are unchanged. The frozen protocol and its hashes are in [docs/protocols/EVTTC-v1/](docs/protocols/EVTTC-v1/). The run has not happened yet; its results will come in a later release.
- **`tools/dream-steering/`:** the closed-loop concept-steering package (0.1.9, 3–4 December 2026), published as the record of a closed branch. Its acceptance test failed at Stage B. See [docs/lines/creativity.md](docs/lines/creativity.md). Local paths were made configurable (`DREAM_RUNS`/`DREAM_HOME`), and the README was adapted. Its `SHA256SUMS` was dropped because those edits change the hashed files. Nothing else changed.

## 2.0.2 (15 November 2026)

Zenodo DOI [10.5281/zenodo.24264554](https://doi.org/10.5281/zenodo.24264554).

- **Python 3.10 support.** Several runners write timestamps with a colon-less UTC offset (`-0500`), which Python 3.10's `datetime.fromisoformat` rejects. That made 49 driver and certification tests fail on 3.10. New `src/dream_core/isotime.py` parses those timestamps the same way on 3.10 and 3.11+ (on 3.11+ it *is* `datetime.fromisoformat`), and it is now used in `scripts/cc_analyze.py` and `scripts/su_certify.py`. New tests: `tests/test_isotime.py`. CI now covers 3.10–3.13.
- Documented the `procps` requirement, and the need for `--init` when running the tests in a container.

## 2.0.1 (15 November 2026)

- Archived on Zenodo: DOI [10.5281/zenodo.24261210](https://doi.org/10.5281/zenodo.24261210) (all versions: [10.5281/zenodo.24261209](https://doi.org/10.5281/zenodo.24261209)). Added `.zenodo.json`. No code, data or results changed.

## 2.0.0 (15 November 2026): first public release

- One public package that folds together all private research versions 1.0–1.29 (27 October to 14 November 2026). The code in `src/` and `scripts/` is the 1.29.0 source. The only changes are that local absolute paths were moved into `src/dream_core/localpaths.py` (environment variables), and tests that need archived versions or saved run folders now skip when those are absent.
- Added: public README, the research-line pages, the study index, the getting-started and safety pages, the DREAM3 proposals, manuscript v0.7, per-study reports and errata in `results/`, and CPU CI.
- Copyright holder: Toast Creations LLC. License unchanged (Apache-2.0).

See [docs/provenance.md](docs/provenance.md) for every file that differs from 1.29.0.

The detailed history of each private version is in the study reports listed in [docs/studies.md](docs/studies.md). The per-version changelog that was used during development is kept in [docs/protocols/CHANGELOG-1.x.md](docs/protocols/CHANGELOG-1.x.md).
