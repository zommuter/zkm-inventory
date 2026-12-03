# Human review queue <!-- budget: 15 min -->
Judgment calls encoded in red tests — confirm or correct the interpretation.
Max ~10 open boxes; the reviewer prunes resolved ones each review turn.

## Handoff 2026-11-10

- [ ] **188 persisting relay-doctor findings present (not re-boxed); revisit when convenient** -- updated 2026-12-03; ids: id:ddb9, id:2d17, id:d142, id:52cf, id:4654, id:3423, id:003c, id:e16e, id:5225, id:ba95, id:6065, id:9298, id:1eca, id:2e1f, id:ff9f, id:6d47, id:ee573c, id:7739d6, id:d67f, id:726d, id:1c35, id:4194f5, id:a7652e, id:62bb, id:eadb, id:0a0b, id:d14465, id:3f7e, id:5761, id:4ae4f3, id:cba1, id:3519bd, id:de8d, id:1581b5, id:4f21, id:14c1, id:7d37, id:aebf, id:c0f357, id:226e, +4 more; 97 without an id; see them in full: `~/.claude/skills/relay/scripts/relay-doctor.sh "$(pwd)"` (review.md 4b, owner-ratified 2026-10-08, decision 33) <!-- relay-doctor-persisting -->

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
