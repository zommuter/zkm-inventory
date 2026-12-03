# Roadmap <!-- relay-executor contract v6 -->
Executor-facing task spec. Each item is sized for ONE Sonnet session. Items are
the single source of truth; TODO.md carries only a summary line. The integrator ticks
checkboxes from your `worked_ids`; only the reviewer adds, removes, or re-scopes items.

Shared rules for every item below:
- Load `/relay executor` first; follow it exactly. Do NOT weaken/skip/delete a test to make it pass.
- Run the FULL suite after your item goes green: no regressions. In a relay worktree under
  `~/.cache/relay/worktrees/` `uv run` cannot resolve the `../../` zkm path dep; use the main
  checkout's venv from the worktree root (`<main>/.venv/bin/python -m pytest`), see CLAUDE.md.
- `ruff check convert.py finddump.py tests/` clean.
- Fixtures must be published-generic: placeholder names only, no real serials, UUIDs, user
  names, paths or personal data (this repo is PUBLIC).
- **Executors never bump the version.** The reviewer bumps at integrate (zkm relay rule).
- Append a one-paragraph self-report to `RELAY_LOG.md` and commit it.

## Items

- [ ] [ROUTINE] **INV9-FLAKE — the id:1441 rerun-is-a-no-op assertions must not race the wall clock** <!-- id:8c52c3 -->
  - **Context**: the 2026-12-03 executor unit for id:0a98 reported one failure of
    `tests/test_drive_identity.py::test_link_resolves_in_either_order_and_reruns_are_no_ops`
    on its first full run, green in isolation and on the retry, "not investigated"
    (RELAY_LOG 2026-12-03). Diagnosed in the 2026-12-03 review: the test helper `_sweep`
    calls `_tree(...)`, whose `write_text` REWRITES `<subdir>/<token>.mkv` even when the
    content is unchanged, so the second sweep reads a fresh `st_mtime`. `_shard_line`
    renders that mtime truncated to whole seconds, so the shard bytes differ — and the
    `assert _sweep(...) == []` clause goes RED — exactly when the two writes straddle a
    one-second boundary. The production code is correct (a genuinely newer mtime SHOULD
    change the shard); the fixture helper is the nondeterminism.
  - **Acceptance**: `_tree` leaves an existing file byte-identical AND mtime-identical when
    re-created with the same token, so re-listing the same tree always yields byte-identical
    shards and the three rerun-is-a-no-op assertions
    (`test_link_resolves_in_either_order_and_reruns_are_no_ops`,
    `test_same_fs_uuid_resweep_stays_a_git_no_op`,
    `test_reformat_marker_survives_later_unchanged_sweeps`) hold whatever second they run in.
    Adding a NEW token to an existing tree (`_tree(mp, "after-token")`, used by the reformat
    tests) must keep working. Fix it in the TEST fixture: do NOT loosen the shard format, drop
    the mtime column, or weaken a no-op assertion.
  - **Done-check**: author the RED spec first — a test asserting `st_mtime_ns` of an existing
    fixture file is UNCHANGED after `_tree` is called again with the same token (it FAILS on
    today's unconditional `write_text`, so demonstrate that red before fixing). Then the full
    suite green (`<zkm core>/plugins/zkm-inventory/.venv/bin/python -m pytest`, expect 100+
    passed / 1 skipped — the 1 skip is `fd/fdfind not installed`) and
    `ruff check convert.py finddump.py tests/` clean.

## Deferred / dormant (not dispatchable yet)

- **git-annex redundancy enrichment for the drives lane** — read-only `git annex whereis`/`info`
  to add copy-count/location for the annex-managed subset, graceful-degrade if annex missing or
  drive offline. **Dormant: gated on ≥2 annex-managed drives existing** (0 today). Whole-disk
  annex-onboarding is the it-infra 3-2-1-backup meeting's decision (core routed:cfc1), not this
  repo's. Build only once the gate is met.
