# zkm-inventory

A [zkm](https://github.com/zommuter/zkm) plugin that turns a hand-authored
**asset-inventory manifest** into searchable markdown: external drives and
hardware devices (Raspberry Pis, IoT gadgets, …) become documents you can find
with `zkm search`.

> Status: **shipping.** Both plugins are implemented and tested (`inventory`
> drives + devices + roster, `inventory-finddump` content index). See
> [CHANGELOG.md](CHANGELOG.md) for the release history and `ROADMAP.md` for
> what is still queued.

## Why

Descriptive, mutable asset data ("which drive holds the photo masters?", "which
RPi is gathering dust in a drawer?") doesn't belong in infra-as-code — it's
*knowledge*. zkm's git-as-temporal-index model fits it: you edit the manifest,
re-convert, commit; `git log` is the history of what was true when.

## Lanes

| Lane | Source | Output | git-annex |
|------|--------|--------|-----------|
| **drives** (shipped) | manifest `drives:` | `inventory/drives/<id>.md` | optional dormant enrichment seam |
| **devices** (shipped) | manifest `devices:` | `inventory/devices/<id>.md`, `inventory/devices.md` roster | never (a device is not annexed content) |
| **find-dump** (shipped, own plugin `inventory-finddump`) | mounted drive file listing | `inventory/find-dump/<id>.md` + shards | independent -- covers bulk non-annex content |

The **drives** lane can *later* enrich each drive with git-annex redundancy
(`git annex whereis`/`info`) for the annex-managed subset — dormant today (0
annex-managed drives). **sync ≠ backup:** the manifest owns `last_sync`
freshness; git-annex owns copy-count redundancy. Whole-disk annex-onboarding is
an it-infra 3-2-1-backup decision, not this plugin's.

## Manifest

```yaml
complete_as_of: 2026-11-10  # OWNER attestation: every device owned that day is listed.
                            # Never inferred; omit it and the roster says "NOT attested".
drives:
  - id: media-a1b2            # readable <label>-<serial4>; the CHECKED key is the pair below
    label: "Media Archive 4TB"
    serial: "<disk ID_SERIAL_SHORT>"  # both halves or neither -- half a pair is an error
    partition: 2                     # partition NUMBER (lsblk PARTN), integer >= 1
    fs_uuid: "<filesystem UUID>"     # reformat detection only, never the identity
    capacity_gb: 4000
    location: "drawer / offsite"
    purpose: "movies, series, photo masters"
    data_classes: [movies, series, photos]
    last_sync: 2026-07-09
    offsite: true
devices:
  - id: pi-livingroom
    kind: raspberry-pi
    model: "Raspberry Pi 4B 8GB"
    location: "living room"
    status: in-use          # in-use | idle | dust-collecting | retired
    purpose: "Kodi media player"
    condition: working      # working | faulty | untested
    power: "official USB-C PSU"
    connectivity: [ethernet, wifi]
    last_used: 2026-11-01
    blockers: []            # e.g. [no SD card, EOL OS]
```

Every key above is the complete allowed set (plus `fs` on drives and an
optional per-record `date`/`added`). **Any other key is a loud error naming
it**, so a typo such as `conditon:` fails the convert instead of silently
dropping data. Besides one md per record, the devices lane writes a single
`inventory/devices.md` roster: one row per device plus the `complete_as_of`
attestation, so "not listed" can be read as "not owned" only once the owner
has attested the list.

**Drive identity (INV9).** A drive's checked key is the pair (`serial`, `partition`), not
its `id`: the `id` stays the readable file name, while the pair is what two records may
not share and what joins a drive record to its find-dump content index. Give both halves
or neither; a drive whose serial cannot be read renders "Hardware identity | unknown" and
is excluded from the duplicate check. `fs_uuid` is a reformat sentinel, never an identity:
when a sweep sees it change under the same pair, the find-dump summary records
`reformat_detected` and re-lists the drive in full. Put real serials and UUIDs only in
your own store's manifest, never in this repo. See
[ARCHITECTURE.md](ARCHITECTURE.md#drive-identity-inv5-mount-matching-inv9-the-checked-key).

The manifest is authoritative in both directions: **drop a record (or rename its
`id`) and the next `zkm convert inventory` deletes the md it rendered**, together
with that md's sidecars, so a sold drive stops turning up in `zkm search`. Only
files this plugin wrote (frontmatter `source: inventory`) are ever removed, so a
hand-written note sitting in `inventory/devices/` is safe.

See [`docs/cataloguing-a-drive.md`](docs/cataloguing-a-drive.md) for a
practical walkthrough of using `inventory-finddump` (lane-c) to catalogue a
drive's content into searchable per-drive markdown.

## Install / develop

```bash
uv sync --extra dev          # zkm core is an editable path dep (../../)
uv run pytest                # hermetic suite (tmp_path stores, no network)
uv run ruff check convert.py finddump.py tests/
```

The repo must sit at `plugins/zkm-inventory/` inside a zkm core checkout so
`zkm = { path = "../../", editable = true }` resolves. A checkout somewhere else
(for example a relay worktree under `~/.cache/relay/worktrees/`) cannot resolve
that path dep, so `uv run` fails there; run the suite with this plugin's
main-checkout venv instead, from the other checkout's root:
`<zkm core>/plugins/zkm-inventory/.venv/bin/python -m pytest`.

## Config

Set the manifest path in `$ZKM_STORE/zkm-config.yaml`:

```yaml
inventory:                   # top-level key = plugin name (zkm StoreConfig.for_plugin)
  manifest: inventory.yaml   # relative to store root, or an absolute path
```

Then `zkm convert inventory && zkm index`.

## License

MIT © 2026 Tobias Kienzler (Zommuter / Tobias Kienzler Solutions)
