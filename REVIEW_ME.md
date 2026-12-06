# Human review queue <!-- budget: 15 min -->
Judgment calls encoded in red tests — confirm or correct the interpretation.
Max ~10 open boxes; the reviewer prunes resolved ones each review turn.

## Handoff 2026-12-05

- [ ] **Syncing the version copies will re-stamp every rendered document and every find-dump
  shard once, with no content change.** `id:8276ed` moves `plugin.yaml` and both
  `PLUGIN_VERSION` constants from 0.7.0 to `pyproject.toml`'s 0.11.1. Both converters write
  `processor_version: <PLUGIN_VERSION>` into every file they produce, so the next
  `zkm convert inventory` and the next finddump sweep will rewrite the frontmatter of every
  drive md, every device md, the roster and every shard in your private store: one large,
  purely-provenance diff. The interpretation chosen is that this is correct and worth it once
  (the stamp is meant to say which code wrote the file, and it has been lying since
  2026-11-10). Alternatives, if the churn is unwelcome: stamp only `major.minor`, so a patch
  release stops touching the store; or drop the stamp from shards and keep it on summaries
  only. Encoded in `tests/test_version_lockstep.py` (clause-1 tests). <!-- id:8276ed -->

- [ ] **The inbound routed:45e964 was SPLIT and neither half was promoted -- confirm the
  reading.** One TODO line carried two unrelated asks. A4 (Phoronix benchmark results land in
  zkm) keeps `id:ac99a3` and is now `[INPUT - decision]` with one question: does zkm-inventory
  parse the kit's Phoronix result files directly as a third plugin, or does `inventory` grow a
  lane reading a run manifest the kit emits? It was NOT specced, because it-infra `id:77c121`
  (the kit) is still open and is what defines the artifact, so any schema chosen here would
  pin an interface against a producer that does not exist yet. A3 (read the picked register's
  export for the device roster) became `id:0c748b`, parked `@owner-gated`: its gate is
  it-infra `id:a7652e`, which is itself gated on two unfinished trials, so there is no
  zkm-side work and no question to ask. If you would rather this repo DEFINE the benchmark
  schema first and have the kit conform, say so and it becomes a `[HARD]` item instead.
  <!-- id:ac99a3 -->

## Handoff 2026-11-10

- [ ] **66 persisting relay-doctor findings present (not re-boxed); revisit when convenient** -- updated 2026-12-06; ids: id:ddb9, id:2d17, id:d142, id:52cf, id:4654, id:3423, id:003c, id:e16e, id:5225, id:0a98, id:053871, id:93d453, id:9ff5, id:129a, id:ffdd44, id:ba95, id:d4b2, id:4484, id:6e8093, id:cfe7e1, id:1c4d, id:678e, id:eaf1, id:0c5925, id:0a0b, id:2c88, id:04d6; 47 without an id; see them in full: `~/.claude/skills/relay/scripts/relay-doctor.sh "$(pwd)"` (review.md 4b, owner-ratified 2026-10-08, decision 33) <!-- relay-doctor-persisting -->

## HARD INV9 id:1441 (2026-12-03)

- [ ] **"Full re-list" on a reformat = surplus shards DELETED, not every shard rewritten.**
  The acceptance says a reformat makes the sweep "a full re-list (no shard reuse shortcut)",
  but today there is no shortcut to disable: every sweep already re-walks the tree and only
  skips the WRITE of a byte-identical shard. So the observable behaviour chosen is: on a
  reformat, shards the fresh listing does not account for are deleted (previously they were
  left behind forever, describing a filesystem that no longer exists), while a shard whose
  bytes genuinely match is still not rewritten. Alternative: also force-rewrite identical
  shards, which touches no content but would make a reformat report every shard as changed.
  Encoded in: `test_reformat_full_relist_drops_shards_of_the_old_filesystem`.

- [ ] **`reformat_detected` is carried forward by every later sweep, indefinitely.** Once
  recorded, the date stays in the summary's frontmatter and body until the NEXT reformat
  replaces it. Reason: it is the only record that a content re-check happened, and keeping it
  is what lets an unchanged re-sweep stay a byte-identical no-op (dropping it would rewrite
  the summary on the sweep after a reformat). Alternative: clear it on the first clean sweep,
  making it a transient "re-check needed" flag rather than history. Encoded in:
  `test_reformat_marker_survives_later_unchanged_sweeps`.

- [ ] **Drive mds now carry `serial`/`partition`/`fs_uuid` in their FRONTMATTER, not only in
  the body table.** finddump needs the pair to resolve the reverse link, and it cannot import
  `convert.py` under real CLI dispatch, so it reads the drive mds' frontmatter. That makes the
  hardware identity a machine-readable field in every rendered drive doc in the store (the
  store is private, but this is a wider surface than a table cell). Alternatives: parse the
  body table (fragile), or a third shared index file (a new writer and merge surface for a
  fact both sides already hold). Encoded in:
  `test_drive_record_accepts_serial_partition_and_fs_uuid`,
  `test_finddump_summary_links_back_to_the_drive_record`.

- [ ] **finddump accepts `partition:` WITHOUT `serial:` in a `mount:` block.** The acceptance
  words it as a selector "within the serial's disk", and the manifest side does require both
  halves of the pair. The mount side is laxer on purpose: a partition number alone is a usable
  narrowing of the online set (and an ambiguous match still raises, naming the drive), so a
  config that pins only the number is not rejected. Alternative: require `serial:` whenever
  `partition:` is given, mirroring the manifest's strictness. Encoded in:
  `test_partition_selector_picks_the_partition_on_a_shared_disk` (the serial-plus-partition
  case); the serial-less case is currently unspecced.

## Review 2026-12-03 (reviewer, window relay-ckpt-20261110-2043..HEAD)

- [ ] **id:1441 OVER-REACH (review.md 2d): finddump accepts `partition:` with NO `serial:`, wider than the ratified wording.** The ratified acceptance clause 2 authorizes `partition:` as a selector *"within the serial's disk"*; the shipped `_resolve_mount` accepts a bare partition number as a standalone narrowing of the whole online set. The suite is fully green (99 passed / 1 skipped) because nothing specs the serial-less case — the executor said so itself in the fourth INV9 box above ("the serial-less case is currently unspecced"). This is the honest-superset class, not cheating: no test can catch it, so it needs YOUR call. Two ways to discharge: (a) ratify the laxer form, and a follow-up ROUTINE item specs it (ambiguous match raises, naming the drive); or (b) require `serial:` whenever `partition:` is given, mirroring the manifest side's strictness. The reviewer did NOT reopen id:1441 — its other three clauses are genuinely delivered and independently tested — but it did not pass this clause either. <!-- id:26a2ef -->

- [ ] **NEW relay-doctor finding this window: one `shape-new` TODO-grammar notice on id:0a98's TODO twin.** `todo-conformance.sh` reports `shape-new (41 chars of prose, not baselined)` for `- [x] [ROUTINE] INV8 finddump: a failing lsblk is loud, never every-drive-offline <!-- id:0a98 -->`. 0 `missing-id` and 0 `orphan`, so `--fix` has nothing to do and the line is well-formed; the notice exists only because this repo's grammar ratchet is INERT (`id:ddb9`, no baseline recorded), which also produces most of the 188 persisting findings. Resolving it means recording a baseline for the ratchet, which is the owner's call, not a reviewer guess. <!-- id:f2eb41 -->

## Review 2026-12-04 (reviewer, window relay-ckpt-20261203-2233..HEAD)

- [ ] **The `features/` BDD tier has NO runner, so it has never run -- is it executable spec or documentation?** `features/inventory.feature` declares 6 scenarios; `pyproject.toml` pulls in no `behave`/`pytest-bdd`/`radish`, and the plugin venv has no BDD binary, so every review so far has recorded `SKIPPED-TIER: bdd (no runner)`. A tier that structurally cannot run is `unverified`, not green (review.md 3b), and this one covers the convert and rerun-no-op behaviour the pytest suite also covers, so nothing is currently known to be LOST -- but the gap is permanent and silent. Two ways to discharge: (a) wire a runner (a new dev dependency plus step implementations, filed as a `[ROUTINE]` item), or (b) declare `features/` documentation-only in CLAUDE.md, so future reviews stop reporting a phantom tier. Your call: adding a dependency to a published plugin is not a reviewer decision. Related: the one `@manual` scenario has never been walked either. <!-- id:1ea2c9 -->
  - `@manual` checklist for a human, from `features/inventory.feature:30`
    ("CLI surface -- convert dispatches to the inventory plugin"): run `zkm convert inventory`
    at the shell against a real store; confirm the store gains `inventory/drives/` and
    `inventory/devices/` documents, and that the auto-commit is scoped to the `inventory/`
    dir only.

## Review 2026-12-06 (reviewer, window relay-ckpt-20261204-0028..HEAD)

- [ ] **Every release leaves this repo's suite RED until `id:3f3827` is registered -- one
  owner-only line in `~/.config/relay/relay.toml`.** `id:8276ed` landed correctly and its own
  commit (d0372d7) had all five version sites at 0.11.2, but the release commit of the SAME
  integrate (92e746a) bumped `pyproject.toml` to 0.12.0 alone, so `main` arrived at this review
  with `tests/test_version_lockstep.py` clause 1 failing (`0.11.2 != 0.12.0`, 2 failed / 112
  passed). This review re-stamped the copies with the item's own deliverable
  (`scripts/sync-plugin-version.sh`, commit 7fdfe59) and the suite is 114 passed / 1 skipped
  again -- but the integrate of THIS review will bump the version again, so expect the same two
  failures to reappear immediately. No relay child may write `relay.toml`, and
  `relay-state-write.sh` has no `release_hook` setter (checked), so the fix is genuinely yours:
  `[repos.zkm-inventory] release_hook = "scripts/sync-plugin-version.sh"`. Interim remedy for
  anyone who meets the red: run `scripts/sync-plugin-version.sh` and commit what it prints.
  <!-- id:f186eb -->

- [ ] **NEW relay-doctor finding this window: `id:ac99a3`'s TODO line is a 329-char title
  (`grammar-item-title-long`, approximate max 200).** The line packs the inbound's A4 scope, the
  open interface QUESTION ("third plugin reading Phoronix result files directly, or a lane in
  `inventory` reading a run manifest the kit emits?") and its sequencing behind it-infra
  `id:77c121` into one checkbox. Shortening it means deciding which of those three the title
  keeps and where the rest lives, which is the decision the item exists to ask -- so it is not a
  reviewer fix. Discharge either by answering `id:ac99a3` (its box under Handoff 2026-12-05),
  after which the
  line collapses to the chosen shape, or by saying the long form is fine here and the ratchet
  baseline should absorb it (the same INERT-ratchet question as `id:ddb9` / `id:f2eb41`). The
  three other new `shape-new` notices this window are that same inert-ratchet class and are NOT
  re-boxed. <!-- id:84c345 -->
