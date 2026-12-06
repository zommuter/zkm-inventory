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

- [ ] [INPUT - access] @manual **INV10b register the sync script as this repo's relay `release_hook`** <!-- id:3f3827 -->

  So a future bump cannot drift again. **The gate on `id:8276ed` is discharged (it landed
  2026-12-06), and the predicted recurrence already happened inside that same integrate:**
  the release commit 92e746a bumped `pyproject.toml` to 0.12.0 alone and left the four copies
  at 0.11.2, so `main` carried `tests/test_version_lockstep.py` clause 1 RED (2 failed / 112
  passed) until the 2026-12-06 review re-ran the script by hand. This registration is now the
  only thing between each release and a red suite for the next session.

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
