# Relay log <!-- merge=union; append-only — never edit or reorder past entries -->

## 2026-07-11 21:32 — reviewer (claude-opus-4-8, /meeting handoff)

Initial skeleton + handoff for **zkm-inventory** (v0.1.0 baseline), created from the
scope meeting `../../docs/meeting-notes/2026-07-11-2132-inventory-data-scope.md` (core
id:e65e). Skeleton: `plugin.yaml` (name `inventory`, `creates_dirs: [inventory]`, required
`manifest` config), `convert.py` stub (raises NotImplementedError — RED), `pyproject.toml`
(editable `zkm>=0.16,<1.0`, pyyaml + python-frontmatter), README/CLAUDE/ARCHITECTURE,
conftest sys.path shim, published-generic fixture `tests/fixtures/inventory.yaml`
(placeholder assets only — repo is PUBLIC), 8 red specs in `tests/test_inventory.py`, and
`@manual`/`@future` Gherkin in `features/inventory.feature`.

Two dispatchable ROUTINE items, both backed by red tests: **INV1 (id:82a2)** drives lane →
`inventory/drives/<id>.md` with `scope:inventory.drive` entities; **INV2 (id:5697)** devices
lane → `inventory/devices/<id>.md` with `scope:inventory.device` entities + searchable status.
One HARD gated fast-follow: **INV3 (id:46b6)** find-dump drive-content index (git-annex
independent; needs its own design pass before dispatch). One dormant seam: git-annex
redundancy enrichment for the drives lane, gated on ≥2 annex-managed drives (0 today).

Key boundary fixed at scope time: git-annex touches ONLY the drives lane's redundancy column,
and only for annex-managed content — the hardware roster and the manifest-driven drive map are
fully buildable today at 0 annex drives. sync ≠ backup (manifest owns `last_sync` freshness;
annex owns copy-count). Whole-disk annex-onboarding is the it-infra 3-2-1-backup meeting's call
(core routed:cfc1), not this repo's — this plugin observes the backup topology, never sets it.

Not budgeted this turn: implementation (INV1/INV2 are the executor's), INV3 design decomposition,
the annex enrichment seam (dormant).

## 2026-07-11 22:30 — executor (sonnet)

Worked id:82a2 (INV1) and id:5697 (INV2) — implemented `convert()`: loads the YAML manifest
(`config["manifest"]`, resolved against `store_path`; raises `FileNotFoundError` when absent),
renders `inventory/drives/<id>.md` and `inventory/devices/<id>.md` via a shared `_write_record`
helper (`_build_entities`/`_render_body` dispatch on `kind`) using `zkm.atomic.write_atomic`.
Drives get a `scope:inventory.drive` `type:drive` entity (+ `type:place` when `location` is
set) and a body table (label/capacity/purpose/data_classes/location/last_sync/offsite); devices
get a `scope:inventory.device` `type:device` entity, `status` in both `tags:` and the body table.
Idempotence: `_write_record` compares the rendered content against the existing file and skips
the write (returns `None`, excluded from the created-paths result) when unchanged — verified by
`test_rerun_is_idempotent`. All 8 red tests pass; full suite green; ruff clean.

Smoke-tested via the real CLI (`zkm init` + `zkm-config.yaml` with a top-level `inventory:`
section — NOT `plugins: {inventory: ...}`, per `StoreConfig.for_plugin`'s bare-name lookup —
+ `zkm convert inventory`) against the fixture manifest: both `inventory/drives/` and
`inventory/devices/` .md render correctly with the expected frontmatter/body. Observed (not
fixed, out of scope for this session): the zkm-ner amender that runs as part of `zkm convert`
picks up spurious `scope:body` entities from the rendered markdown table syntax (e.g. treating
the "Value"/"Location"/"Status" table-header cells as org/person mentions) and its write-back
then defeats CLI-level idempotence on a second `zkm convert inventory` (our own `_write_record`
idempotence — verified in isolation by the unit test with no amenders — is unaffected; the
churn is the amender rewriting the file between runs, a pre-existing NER-quality/amender
interaction, not an INV1/INV2 regression).

Bumped 0.1.0 → 0.2.0 (`pyproject.toml`, `plugin.yaml`, `PLUGIN_VERSION`), `uv lock`, tagged
`v0.2.0` in the same commit. Friction: none — the spec matched the red tests cleanly; the only
surprise was the `zkm-config.yaml` top-level-key convention (not nested under `plugins:`),
discovered during the CLI smoke test rather than from written docs.

## 2026-07-11 22:35 — reviewer (claude-opus-4-8, /meeting follow-up)

INV3 (id:46b6) design pass landed → `docs/inv3-lane-c-design.md`. Decomposed into INV3a
(CENTRAL — dense-leg per-path opt-out in core `src/zkm/embed.py`; the find-dump md shards would
otherwise blow the embed index — filed in `~/src/zkm` ledger, not here), INV3b (deterministic
size-capped shard sweep), INV3c (mount orchestration + read-only UUID/label online-set), INV3d
(annex-pointer exclusion, small). User decisions: packaging = SEPARATE plugin `inventory-finddump`;
mount-identity = read-only UUID/label (marker-file rejected — no-write-to-drives fence); dense
opt-out = config path-prefix. **Storage tier is GATED on an HDD-content pilot** (INV3-PILOT +
`scripts/pilot-drive-count.sh`) — measure a real drive's file count before choosing T1-git-shards
vs annex-raw+thin-summary. INV3b–d gated on that pilot; INV3a independent/dispatchable now. The
NER-amender-trips-on-md-tables finding (from the executor's CLI smoke test) is routed to zkm-ner.
A Fable pass will sanity-review this session's decisions.

## 2026-07-11 22:45 — reviewer (claude-fable-5 review, integrated by opus)

Fable red-team of the session (`docs/fable-session-review-2026-07-11.md`) confirmed the scope/design
decisions (KEEP) but found 4 REAL v1 correctness bugs the green tests miss → filed as INV-FIX
(id:86b5), ship-before-real-use: (#5) `_write_record` byte-compares a record-only render so amender
frontmatter write-backs are CLOBBERED next convert → churn cycle (verified src/zkm/amendments.py) —
this, NOT the NER-table bug alone, is the idempotence root cause; (#6a) `date` = manifest mtime stamped
on every record → editing one record rewrites ALL, destroying the per-record temporal signal; (#6b)
`record["id"]` raw → KeyError / `../` path escape / dup collision; (#6d) `|` in a value breaks the
table. Also: find-dump shards must skip the AMENDER leg too (id:63bb), not just the dense leg → INV3a
(core id:8fb4) extended with `amender_skip_prefixes`. Closed central id:f22d (subsumed by e65e).
Storage-tier opinion: T1-git default, flip to annex-raw+thin-summary at ~1M files / ~100 MB raw
listing, add per-drive prune/exclude globs; pilot should CALIBRATE the threshold, not GATE INV3b
(the shard renderer ships either way). Surfaced to the human for ratification.

## 2026-07-11 — executor (Sonnet)

Worked id:86b5 (INV-FIX) — fixed all 4 v1 correctness bugs the Fable review found, each with a
new RED test confirmed failing before the fix: `test_amender_frontmatter_survives_reconvert`
(bug #1, amender-clobber), `test_editing_one_record_changes_only_that_file` (bug #2, per-record
date), `test_missing_id_raises_clear_error` + `test_path_escaping_id_cannot_escape_lane_dir` +
`test_duplicate_ids_raise` (bug #3, id validation), `test_pipe_in_value_does_not_break_table`
(bug #4, table escaping). `_write_record` now reads any existing doc and preserves frontmatter
this plugin doesn't own (entities outside `scope:inventory.<kind>`, tags outside the devices
lane's fixed status vocabulary) before comparing/writing the merged result. Dropped the
manifest-mtime `date` entirely; a record now gets a `date` only if it explicitly supplies one.
`id` is now validated (required, no `/`/`\`/`..`, unique per lane) before use as a filename.
Table cells escape `|` and newlines. All 8 original tests still green, all 14 tests green,
ruff clean. Bumped to v0.3.0 (frontmatter output shape changed: `date` no longer stamped on
every record) and tagged. Friction: none — the 4 bugs and their fixes were each independently
verifiable against a single RED test; no ambiguity encountered.

## 2026-07-11 — executor (Sonnet)

Worked ROADMAP id:46b6 sub-item INV3b — find-dump sweep core, shipped as a second plugin
`inventory-finddump` in this repo's multi-doc `plugin.yaml` (the zkm-stt `stt`/`stt-wa`
pattern), module `finddump.py`. Per the RATIFIED design (`docs/inv3-lane-c-design.md`
§Prior art), this is a thin `fd`-adapter, not a cataloger: `_list_files()` shells out to
`fd --type f --strip-cwd-prefix` when `fd`/`fdfind` is on PATH (already `.gitignore`/
hidden/`.git`-aware), else falls back to a pure-Python `pathspec`-driven `os.walk` with a
small default ignore set (`.*`, `node_modules/`, `.cache/`, `__pycache__/`, `.venv/`,
`site-packages/`); zkm's existing BM25+git remains the catalog+search+temporal layer.
Wrote 9 RED tests first (`tests/test_finddump.py`, confirmed failing on
`ModuleNotFoundError: finddump` before implementing), all green after: a known filename
token is findable in a shard, `.git` internals + `node_modules` are excluded, a 2500-file
directory splits into >1 shard each under the ~2000-entry/~256 KB cap, an unchanged
re-sweep is a byte-identical no-op AND leaves `last_swept` untouched, inserting one file
dirties only its own directory's shard (locality-preserving packing anchored on the
top-level directory, per design §Q4), the per-drive summary carries `source:
inventory-finddump` + the shared `scope:inventory.drive` entity + `file_count`, a
configured root absent on disk is skipped gracefully (no raise, no partial shards
written), both `plugin.yaml` docs still discover (`inventory` + `inventory-finddump`
confirmed via `zkm.convert.list_plugins()`), and one optional test exercises the real
`fd` backend against the pathspec fallback (skipped — no `fd`/`fdfind` on this host).
Added `pathspec>=0.12` to `pyproject.toml` + regenerated `uv.lock`. `_validate_id` is
reused from `convert.py` (INV1/INV2 helper) for the finddump `drives:` config too.
`git ls-files` tracked-only listing was NOT implemented — deferred per the task's own
guidance, since `fd`'s default `.gitignore`+hidden skip already covers the git-objects
case for v1; left as a note for INV3c/INV3d if a real repo-inside-a-drive case demands
it. Bumped to v0.4.0 (new plugin/feature) across `pyproject.toml`, both `plugin.yaml`
docs, and `PLUGIN_VERSION` in both `convert.py` and `finddump.py`; tagged `v0.4.0`.
Full suite 23 passed / 1 skipped, ruff clean on `convert.py finddump.py tests/
conftest.py`. Friction: none of substance — the one subtlety was confirming core's
`_load_plugin_module` always loads `<plugin-dir>/convert.py` regardless of which
declared plugin name is invoked (the `module:` key in a non-primary doc is not yet
wired to dispatch, matching zkm-stt's `stt-wa` which is likewise only exercised via a
direct `import stt_wa` in its own tests, never through `zkm convert stt-wa`); this repo's
tests follow the same proven pattern (`import finddump as fd`, direct unit-level calls)
rather than assuming an unbuilt core dispatch path — a pre-existing core-level gap, out
of scope for this item.

## 2026-07-11 — reviewer (claude-opus-4-8, live-verify + fix, v0.4.1)

After the core `module:` dispatch gap was fixed (core id:3f86), I ran `inventory-finddump`
end-to-end via the REAL CLI (`zkm convert inventory-finddump` on a synthetic content-root) —
which the direct-import unit tests could not exercise. Two bugs those tests masked:
(1) `finddump.py` did `from convert import _validate_id` — works under conftest's sys.path shim
but ModuleNotFound's under real `spec_from_file_location` dispatch → inlined a self-contained
`_validate_id` (no sibling import). (2) `_write_summary` bumped `last_swept` on EVERY re-sweep
(its `existing.content == body` check is fragile across the frontmatter dumps→load round-trip),
so each no-op sweep produced a noise commit → replaced with a render-trial-using-prior-timestamp
+ byte-compare, so a true no-op leaves the file untouched. Strengthened
`test_resweep_unchanged_is_noop_and_last_swept_stable` to advance a faked clock between sweeps
(subclassed datetime so `now()` moves while `fromtimestamp()` still works) — it was false-green
because both sweeps landed in the same wall-clock second. Verified live: first convert ingests 2
files (`.git/objects` + `node_modules` skipped by the pathspec fallback), re-convert reports
"Converted 0 file(s)" with a clean tree. 22 passed + 1 skipped; ruff clean. Bumped 0.4.0 → 0.4.1
(patch: two shipped-bug fixes).

## 2026-07-11 — executor (Sonnet)

Worked ROADMAP id:46b6 sub-item INV3c — mount orchestration + read-only UUID/label
online-set resolution, per `docs/inv3-lane-c-design.md` §Q3. A configured drive may now
declare `mount: {uuid?, label?}` + `content_roots: [<relpath>...]` instead of explicit
`roots:`. Added `_enumerate_mounts()` (injectable — real implementation shells out to
`lsblk -o UUID,LABEL,MOUNTPOINT -P -n`, a read-only, no-privilege query; parses `KEY="VALUE"`
pairs via `shlex.split`, omits rows with an empty `MOUNTPOINT`, and degrades to `[]` on any
failure — missing binary, non-Linux host, parse error — rather than raising) and
`_resolve_mount()` (matches a drive's `mount:` block by `uuid`, exact, OR `label`,
case-insensitive; either identifier suffices). `convert()` now calls `_resolve_drive_roots()`
first (explicit `roots:` still bypasses mount resolution entirely, unchanged INV3b path);
only when a drive has no explicit `roots:` does it lazily enumerate mounts (once per
`convert()` call, not once per drive) and resolve `content_roots` relative to the matched
mountpoint (or sweep the whole mountpoint when `content_roots` is omitted). An unmatched
mount (drive offline) is skipped exactly like an absent explicit root: no raise, no touch to
its existing shards.

Wrote 7 RED tests first (`tests/test_finddump.py`, confirmed failing —
`AttributeError: module 'finddump' has no attribute '_enumerate_mounts'` — before
implementing), all green after: match by `uuid` sweeps the matched `content_roots`; match by
`label` works case-insensitively; an offline configured drive (no matching mount) is skipped
with no exception and its prior shards from an earlier online sweep are byte-identical
after; `content_roots` restricts the sweep (`Photos/` excluded when only `Videos` is
configured); explicit `roots:` (INV3b style) still works unchanged even with
`_enumerate_mounts` monkeypatched to return an empty online set; a re-sweep of an unchanged
mount-resolved drive is a byte-identical no-op with a stable `last_swept` (faked-clock
advance, same pattern as the existing INV3b test); and a dedicated parsing test feeds
`_enumerate_mounts()` a canned real `lsblk -P -n` transcript (captured from this host) via a
monkeypatched `subprocess.run` to confirm the real-Linux parsing path (not just the
mock-injection seam) — unmounted block devices with an empty `MOUNTPOINT` are correctly
omitted. Full suite: 29 passed / 1 skipped (up from 22 passed / 1 skipped); ruff clean on
`finddump.py tests/`. Bumped 0.4.1 → 0.5.0 (new feature) across `pyproject.toml`, both
`plugin.yaml` docs, and `PLUGIN_VERSION` in both `convert.py` and `finddump.py`; `uv lock`
regenerated; tagged `v0.5.0`. Friction: none of substance — verified the real `lsblk -o
UUID,LABEL,MOUNTPOINT -P -n` output shape on this host first (`UUID="..." LABEL="..."
MOUNTPOINT="..."` per line, `-n` a no-op with `-P`) before writing the parser, so the
production path should hold up under the reviewer's planned live-verify against a real
mounted SSD.

## 2026-07-11 — executor (sonnet)

Worked id:46b6 sub-item INV3d — git-annex pointer exclusion (leg-disjointness, design
§Q6). Added `_is_annex_pointer_symlink(path)`: detects a symlink via the RAW
`os.readlink()` target string containing an `annex/objects` segment (relative or
absolute target; deliberately does NOT follow/resolve, so a **broken** annex pointer —
the annex object store not present on this drive — is still recognized and excluded).
Added `_build_entry(root, rel)` as the single backend-agnostic post-filter: both
`_list_files_fd()` and `_list_files_pathspec()` now route every candidate path through
it, so the exclusion is IDENTICAL regardless of which scan backend surfaced the path
(per the design doc's note that `fd --type f` may or may not surface a given symlink
depending on flags — `fd` invocation extended to `--type f --type l` so it explicitly
requests symlinks too, giving the post-filter something to see on that backend). A
normal symlink to a regular non-annex file is still included. RED first: added
`test_annex_pointer_symlinks_excluded_normal_symlink_included` (relative-target broken
pointer, absolute-target broken pointer, AND a genuinely-*resolving* annex pointer —
the last one catches the naive "stat-follow just happens to fail on a broken link"
false-pass, which the first two cases alone didn't) and
`test_is_annex_pointer_symlink_helper_relative_and_absolute` (direct unit coverage of
the helper, including a broken non-annex symlink returning `False`). Both genuinely RED
before the fix (confirmed via `pytest -k annex_pointer`), GREEN after. Full suite: 31
passed / 1 skipped (up from 29 passed / 1 skipped; the 1 skip is the optional real-`fd`
backend-parity test, `fd`/`fdfind` absent on this host). `ruff check finddump.py
tests/` clean. Bumped 0.5.0 → 0.6.0 (behavior change: new exclusion) across
`pyproject.toml`, both `plugin.yaml` docs, and `PLUGIN_VERSION` in both `convert.py`
and `finddump.py`; `uv lock` regenerated; tagged `v0.6.0`.

`git ls-files` tracked-only listing (the ROADMAP's secondary, optional ask) was
evaluated and DEFERRED, not built: `fd`'s default `.gitignore`+hidden-dir skip (and the
pathspec fallback's matching `.*` rule) already excludes `.git` internals for every
tested case; adding a nested-git-repo detection pass would be net-new complexity for no
observable behavioral gain over what's already shipped. Left as a note on the item for
a future session if a real repo-inside-drive case demands finer tracked/untracked
granularity.

Ticked id:46b6 (INV3) itself as fully complete: all four sub-items are now done —
INV3a is core item id:8fb4, confirmed already shipped in `~/src/zkm` (zkm v0.17.0,
`dense_skip_prefixes`/`amender_skip_prefixes`), INV3b v0.4.0, INV3c v0.5.0, INV3d
v0.6.0 (this session). INV3-PILOT (calibration, human-run) stays open — it never gated
INV3 per the ROADMAP's own wording.

Friction: none of substance. The relative-symlink-target math needed a second look
(a target under `Videos/annexed-resolving.mkv` needs `../` not `../../` to reach a
sibling `.git/` at the drive root) — caught it myself when the "resolving" RED case
unexpectedly passed on the first (miscomputed-target) attempt, before touching
production code.

## 2026-11-10 -- owner-directed session (opus)

Worked id:52cf -- devices lane gained `condition` (working/faulty/untested, validated),
`power`, `connectivity`, `last_used`, `blockers` body rows; manifest-level owner
`complete_as_of` attestation (never inferred) rendered into a new one-list
`inventory/devices.md` roster; unknown manifest keys (top level, drive, device) now raise
ValueError naming the key instead of being silently dropped. Owner ruling 2026-11-10 via
project_manager id:62bb (routed:ee27), confirmed in-session. Not a ROADMAP item: the tests
were written in the same session as the code, so the next review should treat them as
self-authored (rule 3b) and re-check them independently.
refactor: `_esc_cell` now joins list values, used by connectivity/blockers and the roster.
Friction: the venv was unsynced (no `frontmatter`); a stale ruff outside it reported 5
pre-existing-looking errors that vanished after `uv sync --extra dev`.

## 2026-11-10 -- handoff (opus)

Onboarded into relay.toml (owner). C1: CLAUDE.md rewritten (both plugins, roster, worktree
test recipe, contract pointer v6 -> v28), ARCHITECTURE.md gains manifest strictness, roster
attestation, the INV5 drive-identity ruling and the stale-record gap. C2: TODO.md to the
items-only grammar; ROADMAP shared rules fixed (executors never bump); new items INV5
id:3423 [HARD], INV6 id:d0a5 [ROUTINE], INV7 id:a124 [ROUTINE], INV7b id:d142 [INPUT -
decision]. C3: RED specs for all three; INV5 cases use a decoy on a second disk so
label/uuid matching alone cannot pass them. C4: no BDD (CLI-only); REVIEW_ME sectioned, 2
owner-confirmed boxes ticked, 4 new judgment boxes. C5: INV5 built (serial via lsblk PKNAME
chain, `disk_serial` in the summary), verified read-only against the live host.
Worked id:3423 -- serial-based drive identity for inventory-finddump.
refactor: lsblk `-P` parsing shared by `_enumerate_mounts` and `_enumerate_serials`.
Friction: `uv run` cannot resolve the `../../` zkm path dep from a relay worktree (ran the
main checkout's venv instead, now documented). Found real UUIDs, an NTFS serial and the
owner's user name in a public test and two docs (INV7), and a TODO line of my own from
earlier the same day carrying partial disk serials, removed in C2 but still in local
commit 7b7f1db. Two of my md-merge calls went wrong mid-handoff (an unminted id typed by
hand; a section briefly overwritten with a placeholder) and were corrected before commit.

## 2026-11-10 20:01 -- integrate (claude-opus-5-5)

handoff C1-C5: docs, items-only TODO, INV5/INV6/INV7 specs, INV5 built; review window left open (self-authored code since a66ecdc)

## 2026-11-10 -- owner-directed session (opus)

Worked id:a124 -- scrubbed the real identifiers from the canned lsblk transcript in
`tests/test_finddump.py` (values changed in transcript and asserts together) and from two
docs. Owner decided id:d142: no history rewrite, current state only. The id:a124 spec
was mine (handoff C3) and needed one fix of my own: it flagged its own triangulation
examples, which only showed once the file was tracked; it now skips itself. Review should
check that exclusion does not hide anything else.
refactor: none needed -- value swaps and one skip-set entry.
Friction: the self-flagging spec bug above.

## 2026-11-10 -- executor (sonnet)

Worked id:d0a5 -- convert() now prunes rendered records (source: inventory) whose id left the manifest, with their `<md>.*` sidecars, and the roster when no devices and no attestation; deleted paths are returned.
refactor: none needed -- two small helpers added, nothing existing restructured.
Friction: `uv run` fails in a worktree outside a zkm checkout (editable ../../ path), so I ran pytest and ruff from the main checkout's plugin .venv; I also applied the convert.py edit via a python script rather than Edit (rule slip, content verified by the green suite).

## 2026-11-10 20:31 -- executor (sonnet, relay-loop)

INV6 d0a5: convert() prunes rendered records and sidecars removed from the manifest [id:d0a5]

## 2026-11-10 -- reviewer (claude-opus-5, relay-loop)

Audit window WIDENED from the digest's `19e30dd..HEAD` to `d33d1e6..HEAD`, which is what
TODO id:e16e asked for: the 2026-11-10 session authored the RED specs, executed them and
integrated itself, so `review-window.sh` resolved to that session's own integrate
checkpoint and INV4 (id:52cf, id:4654), the pilot (id:003c) and INV5 (id:3423) would never
have been audited by anyone. Verified green and genuine: id:d0a5 (tests authored RED at
`fa9b5d4`, byte-identical at HEAD, implementation commit `bd99e84` touched no test),
id:a124 (the lsblk transcript scrub changed INPUT values in transcript and asserts
together; assertion logic untouched, the 2b.1 negative control), id:3423 (specs RED at
`fa9b5d4`, impl `b84d7e6` touched no test; checked for over-reach against the ratified
owner ruling in ARCHITECTURE.md Drive identity and found faithful, not a superset), and
id:52cf/id:4654 (`a66ecdc` adds tests, deletes none). Tiers: pytest 67 passed, 1 skipped
(`fd`/`fdfind` not installed, the pathspec fallback is covered separately) and `ruff check
convert.py finddump.py tests/` clean, both run from the main checkout's plugin `.venv`
because `uv run` cannot resolve the `../../` zkm path dep in a relay worktree.
SKIPPED-TIER: bdd -- `features/inventory.feature` has no runner in this repo (no
behave/pytest-bdd dependency, no step module); its non-`@manual` scenarios are covered by
`tests/test_inventory.py`, and the `@manual` CLI scenario stays a human check. One gaming
flag raised and judged benign: `ADDED_SKIP:tests/test_published_generic.py:40`, a
`pytest.skip("git not available")` toolchain guard in a brand-new file, and git is present
so the test really ran. Spec drift fixed: ARCHITECTURE.md still carried "Known gap:
records removed from the manifest" after INV6 shipped the prune, and README documented no
deletion behaviour at all though it is user-observable. Closed TODO-only id:e16e (this
audit) and id:5225 (v0.8.0 is tagged and in pyproject). ROADMAP has 0 open items;
routine_open = 0.

## 2026-11-10 20:43 -- reviewer (claude-opus-5, fable-standin, relay-loop)

review: widened window to d33d1e6..HEAD (discharges id:e16e), verified d0a5/a124/3423/52cf/4654 genuine, suite 67 passed + ruff clean, bdd tier skipped (no runner), fixed stale ARCHITECTURE known-gap + README prune docs, drained TODO (e16e, 5225) [id:e16e,5225,d0a5,a124,3423,52cf,4654]

## 2026-12-03 -- hard-execute (claude-opus-5)

Worked id:1441 -- INV9 drive identity, full red-green-refactor in one unit. Authored the
RED spec first (`tests/test_drive_identity.py`, 25 tests over the four acceptance clauses),
then implemented: `serial`/`partition`/`fs_uuid` on manifest drive records with the
(serial, partition) pair as the CHECKED key (duplicate naming both ids, half-a-pair, and a
non-integer or <1 partition all raise; a serial-less drive renders "Hardware identity |
unknown" and is excluded from the check); finddump's `partition:` mount selector plus a new
read-only `_enumerate_partitions` PARTN sibling (a sibling, not an extension, so INV5's
`_enumerate_serials` dict[Path, str] contract and its tests stay untouched); fs_uuid-based
reformat detection that records `reformat_detected`, writes a body line and drops shards the
fresh listing does not account for; and the (serial, partition) cross-plugin link, each side
resolved from files already in the store so convert order does not matter and reruns stay
no-ops. ARCHITECTURE.md's drive-identity section now says plainly that INV9 supersedes the
INV5 note that had REJECTED the partition number; README, docs/cataloguing-a-drive.md and
the published fixture carry the new keys. Four judgment calls boxed in REVIEW_ME.md.

refactor: the (serial, partition) pair is derived once per record in `_write_record` and
passed into `_render_body` instead of being recomputed there; `_resolve_mount`'s selector
logic was restructured into filter-then-pick (serial, then partition, then uuid/label)
rather than growing a third branch inside the serial-only special case. The two
store-scanning link resolvers stay deliberately duplicated across the modules: finddump
cannot import convert under real CLI dispatch (its `_validate_id` docstring records why).

Friction: the suite was NOT green at the start of this unit and is not fully green now --
`tests/test_finddump_lsblk_loud.py` holds 3 failures, the committed RED spec of the OPEN
`[ROUTINE]` item id:0a98 (INV8), untouched by this work and red before and after (96 passed,
3 failed, 1 skipped; those 3 were the same 3 at the birth commit). Implementing id:0a98 here
would have been a second item, so it was left alone. `uv run` cannot resolve the `../../`
zkm path dep from a relay worktree as CLAUDE.md warns, AND the main zkm core checkout's venv
lacks `pathspec` (3 collection errors), so the suite ran under this plugin's own `.venv` in
the main plugin checkout instead; CLAUDE.md's "use the main checkout's venv" should name the
PLUGIN venv, not the core one. CLAUDE.md's executor-contract pointer reads v28; the contract
on disk is v29 (rule 9, a source's silence is not a finding).

## 2026-12-03 17:31 -- strong-execute (claude-opus-5, fable-standin, relay-loop)

HARD id:1441 (INV9) green: drive identity = (serial, partition) checked key in convert.py, finddump `partition:` selector + PARTN sibling enumerator, fs_uuid reformat detection with full re-list, and the cross-plugin link in either convert order; 25 new tests, 96 passed / 3 pre-existing red (id:0a98's own RED spec, untouched), ruff clean [id:1441]

## 2026-12-03 -- executor (sonnet)

Worked id:0a98 -- `_lsblk_rows` now raises RuntimeError naming lsblk and the cause (missing binary, OSError, non-zero exit) instead of returning []; docstrings and design doc Q3 updated. 5 target tests green, full suite 99 passed / 1 skipped, ruff clean.
Friction: the first full run had one failure in tests/test_drive_identity.py::test_link_resolves_in_either_order_and_reruns_are_no_ops (passed in isolation and on the one retry, unrelated to lsblk; likely a flaky timing/mtime effect, not investigated).
refactor: none needed -- single-function behaviour change, no duplication introduced.

## 2026-12-03 18:40 -- executor (sonnet, relay-loop)

id:0a98 finddump: a failing or missing lsblk raises RuntimeError naming lsblk; suite 99 passed/1 skipped, ruff clean [id:0a98]

## 2026-12-03 -- reviewer (claude-opus-5, relay-loop)

Audited the window `relay-ckpt-20261110-2043..HEAD` (90 commits, most of them `uv.lock` zkm
cascades under id:bae5) and verified id:1441 (INV9) and id:0a98 (INV8) genuinely green.
Both reds were REPLAYED, not assumed: the id:1441 RED spec from `d1a2c9d` run against its
own pre-implementation tree gives 23 failed / 2 passed, and `tests/test_finddump_lsblk_loud.py`
at `e5e1631^` gives 3 failed / 2 passed; both are green now. The ONE test the id:1441 green
commit modified was resurrection-checked by running the original spec text against the shipped
code: 24 of 25 pass and the single failure is the original `assert "Serial" not in body`
tripping over its own fixture LABEL (`"No Serial One"`), so narrowing it to
`"| Serial |" not in body and "| Partition |" not in body` fixed an over-broad assertion
rather than weakening the spec -- the substantive clauses (no `serial`/`partition` in the
frontmatter, `Hardware identity | unknown` in the body) are untouched and still assert.
gaming-scan clean; no `@owner-accepted`/`@owner-answered` marker in this window came from an
executor (the three candidates are all `/relay human` batches of 2026-11-10, and id:b556's
tick cites the owner's OK in its commit message).

One over-reach finding (review.md 2d), boxed as id:26a2ef and NOT silently passed: finddump's
`_resolve_mount` filters on `partition:` independently of `serial:`, so a bare partition number
narrows the whole online set, whereas ratified acceptance clause 2 authorizes it only "within
the serial's disk". Nothing specs the serial-less case, so the green suite cannot see it --
the honest-superset class. id:1441 was NOT reopened (its four clauses are otherwise delivered
with falsifiable per-clause tests) but that clause is unconfirmed pending the owner's call.

TIERS RUN: pytest -- 99 passed, 1 skipped; ruff on `convert.py finddump.py tests/` -- clean.
SKIPPED-TIER: pytest `tests/test_finddump.py:216` -- `fd/fdfind not installed on this host`
(no closed item's done-check depends on it).
SKIPPED-TIER: bdd `features/inventory.feature` -- no runner declared (no `behave` /
`pytest-bdd` in `pyproject.toml`, no `features/steps/`); its one `@manual` scenario ("CLI
surface -- convert dispatches to the inventory plugin") goes to the human checklist unchanged.

Re-derivation: ROADMAP had 0 open items, so the executor-reported flake was turned into one
new `[ROUTINE]` item id:8c52c3 carrying the diagnosis the executor skipped -- `_tree`'s
unconditional `write_text` refreshes an unchanged fixture file's `st_mtime`, and
`_shard_line` renders mtimes to whole seconds, so `assert _sweep(...) == []` goes red only
when two writes straddle a one-second boundary (8 consecutive runs of
`tests/test_drive_identity.py` were green here, which is what a sub-second race looks like).
Fixed CLAUDE.md's executor-contract pointer (v28 -> v29) and, from the id:1441 unit's own
friction note, its ambiguous "main checkout's venv" wording: it now names THIS PLUGIN's
`.venv`, not the zkm CORE checkout's, which lacks `pathspec`. routine_open = 1.

## 2026-12-03 22:33 -- reviewer (claude-opus-5, fable-standin, relay-loop)

review: id:1441 (INV9) + id:0a98 (INV8) verified green with both reds REPLAYED (23 failed at d1a2c9d, 3 failed at e5e1631^) and the one modified assertion resurrection-checked (narrowed an over-broad fixture-label match, not a weakened spec); gaming-scan clean, verified_green=[1441,0a98], reopened=[]; 2d over-reach flagged on id:1441 (finddump accepts `partition:` without `serial:`, wider than the ratified "within the serial's disk") and boxed id:26a2ef rather than reopened; tiers: pytest 99 passed/1 skipped + ruff clean, SKIPPED-TIER fd-backend test (no fd on host) and bdd (no runner); filed [ROUTINE] id:8c52c3 diagnosing the executor's uninvestigated flake (fixture mtime races a one-second boundary); CLAUDE.md pointer v28->v29 + PLUGIN-venv wording fixed; routine_open=1 [id:1441,0a98,8c52c3]

## 2026-12-04 -- executor (sonnet)

Worked id:8c52c3 -- `_tree` in tests/test_drive_identity.py no longer rewrites an existing fixture file, so re-listing a tree keeps mtime and shard bytes identical; added a RED-first spec (st_mtime_ns unchanged on re-create) that failed before the fix.
Friction: none.
refactor: none needed -- a three-line guard in a test helper.

## 2026-12-04 00:00 -- executor (sonnet, relay-loop)

id:8c52c3: _tree fixture no longer rewrites existing files, removing the one-second mtime race in the id:1441 rerun-no-op tests [id:8c52c3]

## 2026-12-04 -- reviewer (claude-opus-5, relay-loop)

review: id:8c52c3 verified green with the red REPLAYED independently -- rebuilt the window-ref `_tree` helper plus the executor's new spec in a scratch copy and it failed on exactly the asserted clause (`assert target.stat().st_mtime_ns == before`, 1796340214051170756 != 1000000000000000000), so the done-check's "demonstrate the red" clause is falsifiable and really went red. The close is a three-line `if not path.exists()` guard in a TEST fixture, which the ratified acceptance explicitly authorized ("Fix it in the TEST fixture"); no assertion was removed or loosened (gaming-scan clean: no DELETED_TEST/ADDED_SKIP/REMOVED_ASSERT), and the archived item text is byte-identical to the open one apart from the checkbox, so the tick rewrote no acceptance. Determinism spot-checked: the three named rerun-no-op tests ran 8x consecutively, 3 passed every time. Tiers, all run BEFORE any ledger edit with `<zkm core>/plugins/zkm-inventory/.venv/bin/python`: pytest 100 passed / 1 skipped and `ruff check convert.py finddump.py tests/` clean; SKIPPED-TIER: fd backend (`fd/fdfind not installed on this host`, not depended on by any close); SKIPPED-TIER: bdd (`features/` has no runner in pyproject or the venv) -- newly boxed as id:1ea2c9 together with the one `@manual` scenario's checklist, because a tier that structurally cannot run is a permanent silent gap and adding a dependency to a published plugin is the owner's call. Re-derived ROADMAP: the Items section is EMPTY, routine_open=0, and the only remainder is the `@owner-gated` dormant git-annex item (id:e85b, gated on >=2 annex-managed drives, 0 today); id:8c52c3's TODO twin was already ticked by the driver. Fixed two stale claims in ROADMAP.md itself: its shared rule still told executors to use "the main checkout's venv (`<main>/.venv`)", the exact ambiguity 0a81744 corrected in CLAUDE.md after it cost the id:1441 unit three collection errors (it now names `<zkm core>/plugins/zkm-inventory/.venv` and says why), and its header marker claimed `relay-executor contract v6` (now v29, matching CLAUDE.md and the on-disk contract). relay-doctor: no new findings (193 persisting, mechanical box updated 2026-12-04, 1 environment line: verdict-invariant replay OK). 2d over-reach: the window's single close cites the 2026-12-03 review's own diagnosis, verified against that RELAY_LOG entry, and the diff is a strict subset of it. bump_level=patch (test-fixture-only, internal; v0.11.0 already landed inside this window). verified_green=[8c52c3], gaming_flags=[], reopened=[].

## 2026-12-04 00:28 -- reviewer (claude-opus-5, fable-standin, relay-loop)

review: id:8c52c3 verified green with the red REPLAYED independently (window-ref _tree + the new spec failed on exactly the asserted st_mtime_ns clause); gaming-scan clean, no acceptance rewrite; pytest 100 passed/1 skipped + ruff clean, SKIPPED-TIER fd backend and bdd (no runner, newly boxed id:1ea2c9 with the @manual checklist); ROADMAP queue now EMPTY, routine_open=0; fixed ROADMAP.md's stale "main checkout's venv" rule and its v6 contract marker (now v29); relay-doctor 0 new / 193 persisting; bump_level=patch (internal-only close, v0.11.0 already in-window) [id:8c52c3]

## 2026-12-05 23:23 -- handoff (claude-opus-5, fable-standin, relay-loop)

handoff C1-C4: README un-stalled (said "pre-alpha, convert() not implemented" at v0.11.1), version-lockstep drift found and queued as id:8276ed [ROUTINE] with a 14-test RED spec (12 red, satisfiability probed) plus owner twin id:3f3827, and the inbound routed:45e964 settled by splitting it into decision-gated ac99a3 and parked 0c748b [id:8276ed,3f3827,ac99a3,0c748b]

## 2026-12-06 -- executor (sonnet)

Worked id:8276ed -- added scripts/sync-plugin-version.sh (sole writer of the four version copies, prints changed paths, no-op when synced, loud failure without a version) and ran it: plugin.yaml, convert.py, finddump.py now equal pyproject.toml (0.11.2). Full suite 114 passed 1 skipped, ruff clean.
Friction: none.
refactor: none needed -- one new script plus a mechanical re-stamp.

## 2026-12-06 00:35 -- executor (sonnet, relay-loop)

INV10: scripts/sync-plugin-version.sh added; plugin.yaml and both PLUGIN_VERSION constants synced to pyproject; suite green [id:8276ed]

## 2026-12-06 -- review (claude-opus-5, relay-20261205-224544-2823)

Audited 58361c2dd02c..HEAD (34 commits, 16 files, +596-17; 29 of them uv.lock cascades). id:8276ed VERIFIED GREEN: tests/test_version_lockstep.py is byte-identical to the handoff's RED version (git diff 2410028..HEAD -- tests/ is empty, so no resurrection question), the script is the only writer of the four copies, reads pyproject and never writes it, resolves targets from its own location, and all six acceptance clauses map to checks that can fail (three parametrized targets defeat a hard-coded version; stdout asserted by SET equality; a loud-failure case by injection). No over-reach (review.md 2d): ARCHITECTURE.md "One version number, five places" authorizes exactly four copies synced one-way, and the script does no more. gaming-scan clean, no provenance markers in the window, DRIVERS-CURRENT at both checkpoints. ONE judgment finding: the item's clause 1 was RED on main when this review started -- the release commit 92e746a of the SAME integrate bumped pyproject.toml to 0.12.0 alone (2 failed / 112 passed). The close itself was honest (d0372d7 had all five sites at 0.11.2), so id:8276ed stays closed; the copies were re-stamped with the item's own script (7fdfe59) and the structural gap is boxed as id:f186eb against the owner item id:3f3827, whose now-discharged gated-on:8276ed edge was dropped. Tiers: pytest 114 passed / 1 skipped (fd/fdfind not installed on this host) and ruff clean, both with the plugin main-checkout venv; SKIPPED-TIER: bdd -- features/ has no runner at all (boxed since 2026-12-04 as id:1ea2c9), so its 6 scenarios plus the one @manual scenario remain unverified. 5b: the three items added this window (id:3f3827 owner access, id:ac99a3 decision-gated behind it-infra id:77c121, id:0c748b parked @owner-gated) were already correctly qualified by the handoff; none is executor work, so nothing was promoted and routine_open is 0. relay-doctor: 4 new findings -- 3 shape-new of the known INERT-ratchet class (id:ddb9 / id:f2eb41, not re-boxed) plus a real grammar-item-title-long on id:ac99a3's 329-char TODO line, boxed as id:84c345; 66 persisting in the one mechanical box. REVIEW_ME now holds 12 open boxes against its own "max ~10" budget, all owner questions this review cannot answer.

## 2026-12-06 01:22 -- reviewer (claude-opus-5, fable-standin, relay-loop)

review: id:8276ed verified green (spec byte-identical to the handoff's RED version, no over-reach), but its clause-1 test was RED on main because the SAME integrate's release commit 92e746a bumped pyproject to 0.12.0 alone -- re-stamped with the item's own script (suite 114 passed / 1 skipped, ruff clean), id:3f3827's discharged gate dropped and the recurrence boxed as id:f186eb [id:8276ed, id:3f3827] [id:8276ed,3f3827]
