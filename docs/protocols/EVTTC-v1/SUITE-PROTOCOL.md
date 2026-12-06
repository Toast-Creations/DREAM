# Operating rules for study E (EVTTC-v1), a single study on the EVT-suite driver

Study E runs alone, on the V1.28.0 supervisor carried unchanged into V1.30.0. It does not use the three-hub chain
(`su_chain.py` still requires keys A, B, C).

- **Launch:** one user unit running `run_su.sh` (`systemd-run --user`, KillMode=mixed, `TimeoutStopSec` >= 90 s,
  `RuntimeMaxSec` slightly above the 8 h study ceiling as a host-side backstop only), with
  `DREAM_SUITE_CHAIN_DEADLINE_EPOCH` unset so no chain budget is inherited.
- **Before launch:** the GPU is idle (the driver's fail-closed probe checks again), the hub is frozen
  (`config/FROZEN-PROTOCOL.json`), and nothing exists under `stages/`.
- **Stages:** smoke (24 calls) -> resource guard -> main (1,536 calls) -> analysis -> certificate. A failed or slow
  smoke stops the study before main. No retries; no automatic resume; any later attempt needs a new hub.
- **Terminal records (Codex pre-freeze F4):** on normal completion the driver writes one success certificate
  (`DRIVER-SUCCESS.json`) and attempts one local notice in the coordination file named by
  `config/COORDINATION.json`. Failure and cutoff paths may leave terminal records or the notice missing; missing
  valid success authority means INCOMPLETE/FAULT. A failed notice does not invalidate an otherwise valid certified
  result, and the notice's sent marker is not a delivery acknowledgment.
- **After the run:** Claude writes the interpretation; Codex verifies it on the CPU (hash snapshots before and after,
  writing only inside its own folder); corrections are applied with the reviewed copy kept.
