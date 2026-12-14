# Phase 2B progress

**Complete, 30 November 2026 IST.** Both historical releases have been published in the local project's Git-ignored `data/experimental` directory. Scope ends on 31 December 2025. The final report and manifests belong in `historical/`.

| Deliverable | Final checkpoint |
|---|---|
| observations_v2 | 170 of 362 station-years accepted. All 111 accepted v1 quarter partitions reused by hash. Includes eight pilot decisions and 51 additional early station-years. 192 quarantined. |
| bulletin_aqi_v1 | 3,653 calendar rows, 3,637 verified national AQIs, 16 national nulls. Regional AQI 328 is separate. |
| Evidence | Frozen policy, source and reference hashes, complete station decision inventory, national document index, annual coverage, QC counts and Mandir Marg comparison in `manifests/`. |
| Reproducibility | A fresh offline replay reproduced all 511 files listed in the release manifests and both manifest hashes. Six Phase 2A tests, seven historical release tests and three original-PDF tests passed. |

Resume from the immutable manifests. A local `python historical/release.py` checks existing observation hashes. `python historical/labels.py` rebuilds the daily calendar in staging and compares it to the existing release. `python historical/replay.py` performs the full offline reproduction. The final report explains input locations, document software and recovery order.

The source cache retains orphan .part and .rejected files from the interrupted annual transfers. The published asset hashes identify the complete inputs. No reconstruction step selects those fragments. December 2026, production model training and subsequent phases are outside this release.
