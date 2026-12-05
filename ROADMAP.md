# Roadmap <!-- relay-executor contract v29 -->
Executor-facing task spec. Each item is sized for ONE Sonnet session. Items are
the single source of truth; TODO.md carries only a summary line. The integrator ticks
checkboxes from your `worked_ids`; only the reviewer adds, removes, or re-scopes items.

Shared rules for every item below:
- Load `/relay executor` first; follow it exactly. Do NOT weaken/skip/delete a test to make it pass.
- Run the FULL suite after your item goes green: no regressions. In a relay worktree under
  `~/.cache/relay/worktrees/` `uv run` cannot resolve the `../../` zkm path dep; run it from the
  worktree root with THIS PLUGIN's main-checkout venv,
  `<zkm core>/plugins/zkm-inventory/.venv/bin/python -m pytest` -- NOT the zkm CORE checkout's
  `<zkm core>/.venv`, which lacks this plugin's dev deps and fails collection with 3 errors
  (measured 2026-12-03). See CLAUDE.md.
- `ruff check convert.py finddump.py tests/` clean.
- Fixtures must be published-generic: placeholder names only, no real serials, UUIDs, user
  names, paths or personal data (this repo is PUBLIC).
- **Executors never bump the version.** The reviewer bumps at integrate (zkm relay rule).
- Append a one-paragraph self-report to `RELAY_LOG.md` and commit it.

## Items

- [ ] [ROUTINE] **INV10 one version number: the four copies proved and self-syncing** <!-- id:8276ed -->

  **Premise (verified 2026-12-05, do not re-litigate):** `pyproject.toml` is `0.11.1` while
  `plugin.yaml`'s two documents and `convert.PLUGIN_VERSION` / `finddump.PLUGIN_VERSION` are
  all still `0.7.0`. `plugin.yaml` was last touched by the v0.7.0 release commit (f84293a);
  relay's integrate-time `version-bump.sh` edits `pyproject.toml` only. No test asserts the
  invariant CLAUDE.md states. So every find-dump shard and every rendered inventory document
  swept since 2026-11-10 carries `processor_version: 0.7.0`, four minor releases stale, and
  `zkm`'s plugin registry reports 0.7.0 too. See ARCHITECTURE.md "One version number, five
  places (lockstep)" for why one number and what was rejected.

  **Acceptance** (clause -> the check that goes RED on it):
  1. The four copies equal `pyproject.toml`'s `version` in the tree.
     -> `test_plugin_yaml_documents_match_pyproject_version`,
     `test_module_plugin_version_constants_match_pyproject_version` (both RED today:
     `0.7.0 != 0.11.1`).
  2. `scripts/sync-plugin-version.sh` exists, is executable, reads the version from
     `pyproject.toml` and rewrites exactly those four copies, never `pyproject.toml` itself,
     resolving its targets from its OWN location and not from the caller's working directory
     (a `release_hook` is run by the integrator, from wherever it happens to be).
     -> `test_sync_script_rewrites_all_four_copies_from_pyproject`,
     `test_sync_script_never_writes_pyproject` (RED today: the script does not exist).
  3. It prints every repo-relative path it changed, one per line, and nothing else on stdout
     (the `release_hook` contract, routed:bd37; set-equality, not a substring match).
     -> `test_sync_script_prints_exactly_the_paths_it_changed`.
  4. Run against an already-synced tree it changes nothing, prints nothing and exits 0
     (so a bump that needs no re-stamp is not a spurious diff).
     -> `test_sync_script_is_a_clean_no_op_when_already_in_lockstep`.
  5. A version it cannot read (`pyproject.toml` without a `version`) is a LOUD non-zero
     failure naming the file, never a silent skip and never a write of an empty version.
     -> `test_sync_script_fails_loudly_when_pyproject_has_no_version`.
  6. The repository's own four copies are synced in the same commit, so the suite from
     clause 1 is green on the committed tree.
     -> the full suite.

  **The spec is already written** (`tests/test_version_lockstep.py`, this handoff's C3) and
  all six checks are RED. Do not edit it to fit your script; make it pass. The script is the
  ONLY writer of the four copies: do not hand-edit `plugin.yaml` or the constants as a
  shortcut, clause 2 and 3 are what prove the writer exists.

  **Out of scope:** do NOT bump the version (executors never bump), and do not register the
  script as the relay `release_hook` -- that is `id:3f3827`, which only the owner can do.

  **Done-check** (from the worktree root):
  `<zkm core>/plugins/zkm-inventory/.venv/bin/python -m pytest tests/test_version_lockstep.py -q`
  green, then the full `... -m pytest` suite green and
  `<zkm core>/plugins/zkm-inventory/.venv/bin/ruff check convert.py finddump.py tests/` clean.

  **Files:** `scripts/sync-plugin-version.sh` (new), `plugin.yaml`, `convert.py`
  (`PLUGIN_VERSION`), `finddump.py` (`PLUGIN_VERSION`), `tests/test_version_lockstep.py`
  (read-only for you).

- [ ] [INPUT - access] @manual **INV10b register the sync script as this repo's relay `release_hook`** <!-- gated-on:8276ed --> <!-- id:3f3827 -->

  So a future bump cannot drift again.

  Without this, `id:8276ed` syncs the four copies ONCE and the next
  `version-bump.sh` run re-opens the same gap. The registration is in
  `~/.config/relay/relay.toml` (`[repos.zkm-inventory] release_hook =
  "scripts/sync-plugin-version.sh"`), which is OUTSIDE this repository and is owner
  configuration: no executor and no relay child may write it. Write it with
  `~/.claude/skills/relay/scripts/relay-state-write.sh` (the enum-validating writer), never by
  hand.

  **Owner action:** record the key, then at the next release confirm `git show` of the
  bump commit touches `pyproject.toml`, `plugin.yaml` and both `PLUGIN_VERSION` constants
  in that one commit.

  **Done-check:** `grep -n -A20 '^\[repos.zkm-inventory\]' ~/.config/relay/relay.toml`
  shows the `release_hook` line, and the first release after it lands has all five version
  sites equal in the bump commit itself.

## Deferred / dormant (not dispatchable yet)

- **git-annex redundancy enrichment for the drives lane** — read-only `git annex whereis`/`info`
  to add copy-count/location for the annex-managed subset, graceful-degrade if annex missing or
  drive offline. **Dormant: gated on ≥2 annex-managed drives existing** (0 today). Whole-disk
  annex-onboarding is the it-infra 3-2-1-backup meeting's decision (core routed:cfc1), not this
  repo's. Build only once the gate is met.
