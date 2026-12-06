# Changelog

<!-- DERIVED at relay integrate from existing relay state (report.summary + worked ids) by
     relay/scripts/changelog-append.sh (id:b8fa). Newest release first; never hand-edit or
     reorder past buckets. RELEASE-bucketed by version (## vX.Y.Z -- DATE); the reviewer's bump
     at integrate (id:e647) supplies the version. Auto-onboarded on this repo's first release
     (id:7d20). Started from now; history is NOT backfilled. -->

## 2026-12-06

- review: id:8276ed verified green (spec byte-identical to the handoff's RED version, no over-reach), but its clause-1 test was RED on main because the SAME integrate's release commit 92e746a bumped pyproject to 0.12.0 alone -- re-stamped with the item's own script (suite 114 passed / 1 skipped, ruff clean), id:3f3827's discharged gate dropped and the recurrence boxed as id:f186eb [id:8276ed, id:3f3827] (id:8276ed,3f3827)

## v0.12.0 -- 2026-12-06

- INV10: scripts/sync-plugin-version.sh added; plugin.yaml and both PLUGIN_VERSION constants synced to pyproject; suite green (id:8276ed)

## v0.11.2 -- 2026-12-05

- handoff C1-C4: README un-stalled (said "pre-alpha, convert() not implemented" at v0.11.1), version-lockstep drift found and queued as id:8276ed [ROUTINE] with a 14-test RED spec (12 red, satisfiability probed) plus owner twin id:3f3827, and the inbound routed:45e964 settled by splitting it into decision-gated ac99a3 and parked 0c748b (id:8276ed,3f3827,ac99a3,0c748b)

## v0.11.1 -- 2026-12-04

- review: id:8c52c3 verified green with the red REPLAYED independently (window-ref _tree + the new spec failed on exactly the asserted st_mtime_ns clause); gaming-scan clean, no acceptance rewrite; pytest 100 passed/1 skipped + ruff clean, SKIPPED-TIER fd backend and bdd (no runner, newly boxed id:1ea2c9 with the @manual checklist); ROADMAP queue now EMPTY, routine_open=0; fixed ROADMAP.md's stale "main checkout's venv" rule and its v6 contract marker (now v29); relay-doctor 0 new / 193 persisting; bump_level=patch (internal-only close, v0.11.0 already in-window) (id:8c52c3)

## v0.11.0 -- 2026-12-04

- id:8c52c3: _tree fixture no longer rewrites existing files, removing the one-second mtime race in the id:1441 rerun-no-op tests (id:8c52c3)

## v0.10.1 -- 2026-12-03

- review: id:1441 (INV9) + id:0a98 (INV8) verified green with both reds REPLAYED (23 failed at d1a2c9d, 3 failed at e5e1631^) and the one modified assertion resurrection-checked (narrowed an over-broad fixture-label match, not a weakened spec); gaming-scan clean, verified_green=[1441,0a98], reopened=[]; 2d over-reach flagged on id:1441 (finddump accepts `partition:` without `serial:`, wider than the ratified "within the serial's disk") and boxed id:26a2ef rather than reopened; tiers: pytest 99 passed/1 skipped + ruff clean, SKIPPED-TIER fd-backend test (no fd on host) and bdd (no runner); filed [ROUTINE] id:8c52c3 diagnosing the executor's uninvestigated flake (fixture mtime races a one-second boundary); CLAUDE.md pointer v28->v29 + PLUGIN-venv wording fixed; routine_open=1 (id:1441,0a98,8c52c3)

## v0.10.0 -- 2026-12-03

- id:0a98 finddump: a failing or missing lsblk raises RuntimeError naming lsblk; suite 99 passed/1 skipped, ruff clean (id:0a98)

## v0.9.0 -- 2026-12-03

- HARD id:1441 (INV9) green: drive identity = (serial, partition) checked key in convert.py, finddump `partition:` selector + PARTN sibling enumerator, fs_uuid reformat detection with full re-list, and the cross-plugin link in either convert order; 25 new tests, 96 passed / 3 pre-existing red (id:0a98's own RED spec, untouched), ruff clean (id:1441)

## v0.8.1 -- 2026-11-10

- review: widened window to d33d1e6..HEAD (discharges id:e16e), verified d0a5/a124/3423/52cf/4654 genuine, suite 67 passed + ruff clean, bdd tier skipped (no runner), fixed stale ARCHITECTURE known-gap + README prune docs, drained TODO (e16e, 5225) (id:e16e,5225,d0a5,a124,3423,52cf,4654)

## v0.8.0 -- 2026-11-10

- INV6 d0a5: convert() prunes rendered records and sidecars removed from the manifest (id:d0a5)
