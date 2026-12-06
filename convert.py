"""zkm-inventory — convert a hand-authored asset-inventory manifest to markdown.

Reads a single YAML manifest describing external drives and hardware devices
(RPis / IoT / etc.) and renders one searchable ``inventory/<lane>/<id>.md`` per
record, with typed ``entities[]`` so ``zkm search`` can locate an asset.

Two v1 lanes (both manifest-driven, no git-annex required):
  - **drives**   -> ``inventory/drives/<id>.md``   (scope:inventory.drive)
  - **devices**  -> ``inventory/devices/<id>.md``  (scope:inventory.device)

A drive record's readable ``id`` is its file name and idempotence key, but its
IDENTITY is the pair (``serial``, ``partition``) -- the parent disk's hardware
serial plus the partition number (INV9 id:1441). That pair is what two records
may not share, and what joins a drive to its ``inventory-finddump`` content
index: a matching find-dump summary already in the store adds a "Content index"
row here, and the summary gains the reverse pointer. ``fs_uuid`` is stored only
so finddump can notice a reformat; it is never an identity.

A third **find-dump drive-content index** lane (lane-c, fast-follow, git-annex
independent) is scoped in ROADMAP.md id:46b6 and NOT implemented here.

The git-annex redundancy-enrichment seam for the drives lane is DORMANT (0
annex-managed drives today) — see ARCHITECTURE.md. sync != backup: the manifest
owns ``last_sync`` freshness; git-annex (later) owns copy-count redundancy.

See docs/plugin-spec.md in the zkm core repo for the full plugin contract, and
``../../docs/meeting-notes/2026-07-11-2132-inventory-data-scope.md`` for scope.

Amender-preserving idempotence (ROADMAP id:86b5): the md *body* here is
single-writer (this plugin owns it entirely), but the frontmatter is
multi-writer per the amendment contract — an amender (e.g. zkm-ner) may write
back extra ``entities[]``/``tags`` between two ``zkm convert inventory`` runs.
``_write_record`` therefore reads any existing doc, PRESERVES frontmatter this
plugin doesn't own (entities outside its own ``scope:inventory.*`` namespace;
tags outside its own small status vocabulary), merges in its own freshly
rendered fields, and compares/writes the MERGED result — never a record-only
render byte-compared against a file an amender may have touched.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import frontmatter

from zkm.atomic import write_atomic

PLUGIN_NAME = "inventory"
PLUGIN_VERSION = "0.12.0"

ProgressCallback = Callable[[int, int | None, str], None]

# The devices lane's own small status vocabulary (ROADMAP INV2 id:5697). Any
# existing tag that is NOT one of these is treated as amender/foreign-owned
# and preserved verbatim; any that IS one of these is this plugin's own and
# is fully recomputed from the current record on every run.
_STATUS_TAG_VALUES = frozenset({"in-use", "idle", "dust-collecting", "retired"})

# Physical condition of a device (id:52cf, owner ruling 2026-11-10). Unlike
# ``status`` (what the device is used for), this is whether it works at all.
_CONDITION_VALUES = frozenset({"working", "faulty", "untested"})

# Every key the manifest may carry (id:52cf). Anything else is a LOUD error,
# never a silent drop: a typo such as ``conditon:`` would otherwise lose data
# without a trace (owner ruling 2026-11-10).
_MANIFEST_KEYS = frozenset({"drives", "devices", "complete_as_of"})
_RECORD_KEYS = {
    "drive": frozenset({
        "id", "label", "capacity_gb", "fs", "location", "purpose", "data_classes",
        "last_sync", "offsite", "date", "added",
        # Hardware identity (INV9 id:1441): the CHECKED key is the pair
        # (serial, partition); ``fs_uuid`` only detects reformats.
        "serial", "partition", "fs_uuid",
    }),
    "device": frozenset({
        "id", "kind", "model", "location", "status", "purpose", "date", "added",
        "condition", "power", "connectivity", "last_used", "blockers",
    }),
}


def convert(store_path: Path, config: dict, *, progress: ProgressCallback | None = None) -> list[Path]:
    """Render the inventory manifest into ``inventory/{drives,devices}/<id>.md``.

    Returns the list of newly created/updated .md paths. Re-running against an
    unchanged manifest is a git no-op (records are keyed by their stable ``id``).
    """
    manifest_path = Path(config["manifest"])
    if not manifest_path.is_absolute():
        manifest_path = store_path / manifest_path
    if not manifest_path.exists():
        raise FileNotFoundError(f"inventory manifest not found: {manifest_path}")

    import yaml  # deferred: keep module import light

    manifest = yaml.safe_load(manifest_path.read_text(encoding="utf-8")) or {}
    _reject_unknown_keys(manifest, _MANIFEST_KEYS, "inventory manifest: top level")
    complete_as_of = _complete_as_of(manifest)

    drives = manifest.get("drives") or []
    devices = manifest.get("devices") or []

    drives_dir = store_path / "inventory" / "drives"
    devices_dir = store_path / "inventory" / "devices"
    drives_dir.mkdir(parents=True, exist_ok=True)
    devices_dir.mkdir(parents=True, exist_ok=True)

    created: list[Path] = []
    total = len(drives) + len(devices)
    item_num = 0

    content_index = _find_dump_index(store_path)

    seen_drive_ids: set[str] = set()
    seen_identities: dict[tuple[str, int], str] = {}
    for record in drives:
        item_num += 1
        rid = _validate_id(record, "drive", seen_drive_ids, seen_identities)
        identity = _drive_identity(record, rid)
        path = _write_record(
            drives_dir, "drive", rid, record,
            content_index=content_index.get(identity) if identity else None,
        )
        if path is not None:
            created.append(path)
        if progress:
            progress(item_num, total, rid)

    seen_device_ids: set[str] = set()
    for record in devices:
        item_num += 1
        rid = _validate_id(record, "device", seen_device_ids)
        path = _write_record(devices_dir, "device", rid, record)
        if path is not None:
            created.append(path)
        if progress:
            progress(item_num, total, rid)

    roster_path = store_path / "inventory" / "devices.md"
    if devices or complete_as_of is not None:
        roster = _write_device_roster(roster_path, devices, complete_as_of)
        if roster is not None:
            created.append(roster)
    elif _is_ours(roster_path):
        created.extend(_remove_with_sidecars(roster_path))

    created.extend(_prune_removed(drives_dir, seen_drive_ids))
    created.extend(_prune_removed(devices_dir, seen_device_ids))

    return created


def _find_dump_index(store_path: Path) -> dict[tuple[str, int], str]:
    """Map ``(disk_serial, partition)`` -> store-relative path of its find-dump summary.

    The cross-plugin link (INV9 id:1441) is resolved from files ALREADY in the store, by
    the shared hardware identity, so the two plugins' converts are order-independent: each
    writes the pointer it can see, and whichever runs second finds the other's output. A
    summary with only half an identity is unusable as a key and is skipped. Only
    ``inventory-finddump``'s own summaries are read -- never written, and never pruned
    (the find-dump lane belongs to the other plugin).
    """
    index: dict[tuple[str, int], str] = {}
    find_dump = store_path / "inventory" / "find-dump"
    if not find_dump.is_dir():
        return index
    for md in sorted(find_dump.glob("*.md")):
        try:
            meta = frontmatter.load(md).metadata
        except Exception:  # unparseable: not a usable pointer target
            continue
        serial = meta.get("disk_serial")
        partition = meta.get("partition")
        if not serial or not isinstance(partition, int) or isinstance(partition, bool):
            continue
        index.setdefault((str(serial), partition), f"inventory/find-dump/{md.name}")
    return index


def _is_ours(path: Path) -> bool:
    """True if *path* is a markdown file this plugin rendered (``source: inventory``)."""
    if not path.is_file():
        return False
    try:
        return frontmatter.load(path).metadata.get("source") == PLUGIN_NAME
    except Exception:  # unparseable file: not ours, never touch it
        return False


def _remove_with_sidecars(md: Path) -> list[Path]:
    """Delete *md* and its ``<md>.*`` sidecars; return every deleted path."""
    removed = [md]
    removed.extend(sorted(md.parent.glob(f"{md.name}.*")))
    for path in removed:
        path.unlink()
    return removed


def _prune_removed(directory: Path, keep_ids: set[str]) -> list[Path]:
    """Delete rendered records in *directory* whose id is no longer in the manifest."""
    removed: list[Path] = []
    for md in sorted(directory.glob("*.md")):
        if md.stem not in keep_ids and _is_ours(md):
            removed.extend(_remove_with_sidecars(md))
    return removed


# ── manifest validation ─────────────────────────────────────────────────────

def _reject_unknown_keys(mapping: dict, allowed: frozenset, where: str) -> None:
    """Raise ValueError naming every key of *mapping* not in *allowed*."""
    unknown = sorted(str(k) for k in mapping if k not in allowed)
    if unknown:
        raise ValueError(
            f"{where}: unknown key(s) {', '.join(unknown)}; "
            f"allowed: {', '.join(sorted(allowed))}"
        )


def _complete_as_of(manifest: dict) -> str | None:
    """Return the owner's ``complete_as_of`` attestation as an ISO date, or None.

    Only the owner sets it: it states that every device owned on that date is
    listed. It is never inferred (no mtime, no "today"); absent means the list
    is NOT attested complete, and the roster says so.
    """
    raw = manifest.get("complete_as_of")
    if raw is None:
        return None
    import datetime as _dt

    if isinstance(raw, _dt.date):
        return raw.isoformat()
    try:
        return _dt.date.fromisoformat(str(raw)).isoformat()
    except ValueError:
        raise ValueError(
            f"inventory manifest: complete_as_of {raw!r} is not an ISO date (YYYY-MM-DD)"
        ) from None


def _drive_identity(record: dict, rid: str) -> tuple[str, int] | None:
    """Return the drive's checked identity pair ``(serial, partition)``, or None.

    Owner ruling 2026-11-10 (INV9 id:1441): the drive key is the parent disk's hardware
    serial (``ID_SERIAL_SHORT``) plus the PARTITION NUMBER (`lsblk PARTN`); the readable
    manifest ``id`` stays the file name. Both halves travel together: half a pair cannot be
    checked against anything, so serial-without-partition (and the reverse) is a LOUD error
    rather than a silently unchecked record. A drive whose serial cannot be read may omit
    BOTH, and is then flagged "hardware identity unknown" and excluded from the duplicate
    check.
    """
    serial = record.get("serial")
    partition = record.get("partition")
    has_serial = serial is not None and str(serial).strip() != ""
    has_partition = partition is not None

    if has_serial and not has_partition:
        raise ValueError(
            f"inventory manifest: drive {rid!r} has 'serial' but no 'partition'; the checked "
            "drive key is the pair (serial, partition) -- give both, or neither"
        )
    if has_partition and not has_serial:
        raise ValueError(
            f"inventory manifest: drive {rid!r} has 'partition' but no 'serial'; the checked "
            "drive key is the pair (serial, partition) -- give both, or neither"
        )
    if not has_serial:
        return None

    # bool is an int subclass: `partition: true` is a typo, not partition 1.
    if isinstance(partition, bool) or not isinstance(partition, int) or partition < 1:
        raise ValueError(
            f"inventory manifest: drive {rid!r} partition must be an integer >= 1 "
            f"(lsblk PARTN), got {partition!r}"
        )
    return (str(serial).strip(), partition)


def _validate_drive(record: dict, rid: str, seen_identities: dict[tuple[str, int], str]) -> None:
    """Reject a second drive record claiming the same (serial, partition) pair."""
    identity = _drive_identity(record, rid)
    if identity is None:
        return
    previous = seen_identities.get(identity)
    if previous is not None:
        raise ValueError(
            f"inventory manifest: drives {previous!r} and {rid!r} both claim serial "
            f"{identity[0]!r} partition {identity[1]}; one partition is one drive record"
        )
    seen_identities[identity] = rid


def _validate_device(record: dict, rid: str) -> None:
    condition = record.get("condition")
    if condition is not None and condition not in _CONDITION_VALUES:
        raise ValueError(
            f"inventory manifest: device {rid!r} condition {condition!r} is not one of "
            f"{', '.join(sorted(_CONDITION_VALUES))}"
        )


# ── id validation ───────────────────────────────────────────────────────────

def _validate_id(
    record: dict,
    kind: str,
    seen_ids: set[str],
    seen_identities: dict[tuple[str, int], str] | None = None,
) -> str:
    """Validate and return ``record["id"]``; raise ValueError on any problem.

    Requires a non-empty id, rejects anything that could escape the lane
    directory (path separators, ``..``), and rejects duplicates within the
    same lane.
    """
    rid = record.get("id")
    if rid is None or not str(rid).strip():
        raise ValueError(
            f"inventory manifest: {kind} record missing required 'id' field: {record!r}"
        )
    rid = str(rid).strip()
    if "/" in rid or "\\" in rid or ".." in rid:
        raise ValueError(
            f"inventory manifest: {kind} id {rid!r} is not a safe slug "
            "(must not contain '/', '\\', or '..')"
        )
    if rid in seen_ids:
        raise ValueError(f"inventory manifest: duplicate {kind} id {rid!r}")
    seen_ids.add(rid)
    _reject_unknown_keys(record, _RECORD_KEYS[kind], f"inventory manifest: {kind} {rid!r}")
    if kind == "device":
        _validate_device(record, rid)
    elif seen_identities is not None:
        _validate_drive(record, rid, seen_identities)
    return rid


# ── shared record -> md helper ──────────────────────────────────────────────

def _write_record(
    out_dir: Path, kind: str, rid: str, record: dict, *, content_index: str | None = None
) -> Path | None:
    """Render *record* to ``<out_dir>/<id>.md``; return the path iff it changed.

    Preserves any amender-owned frontmatter (entities outside this plugin's
    own scope, tags outside its own status vocabulary) already present on
    disk, merging it with the freshly rendered own fields before comparing.
    """
    own_scope = f"inventory.{kind}"
    entities = _build_entities(kind, rid, record)
    identity = _drive_identity(record, rid) if kind == "drive" else None
    body = _render_body(kind, record, identity=identity, content_index=content_index)

    meta: dict = {
        "source": PLUGIN_NAME,
        "processor": PLUGIN_NAME,
        "processor_version": PLUGIN_VERSION,
        "entities": entities,
    }
    if kind == "drive":
        # Machine-readable hardware identity, so the find-dump plugin can resolve the
        # reverse link from this file alone (INV9 id:1441) without parsing the table.
        if identity is not None:
            meta["serial"], meta["partition"] = identity
        fs_uuid = record.get("fs_uuid")
        if fs_uuid:
            meta["fs_uuid"] = str(fs_uuid)
    record_date = _record_date(record)
    if record_date is not None:
        meta["date"] = record_date

    own_tags: list[str] = []
    if kind == "device":
        status = record.get("status")
        if status:
            own_tags = [status]
    if own_tags:
        meta["tags"] = own_tags

    out_path = out_dir / f"{rid}.md"

    if out_path.exists():
        existing = frontmatter.load(out_path)
        foreign_entities = [
            e for e in (existing.metadata.get("entities") or [])
            if e.get("scope") != own_scope
        ]
        if foreign_entities:
            meta["entities"] = [*entities, *foreign_entities]

        foreign_tags = [
            t for t in (existing.metadata.get("tags") or [])
            if t not in _STATUS_TAG_VALUES
        ]
        merged_tags = sorted({*own_tags, *foreign_tags})
        if merged_tags:
            meta["tags"] = merged_tags
        elif "tags" in meta:
            del meta["tags"]

    content = frontmatter.dumps(frontmatter.Post(body, **meta))

    if out_path.exists() and out_path.read_text(encoding="utf-8") == content:
        return None  # unchanged: idempotent no-op

    write_atomic(out_path, content)
    return out_path


def _record_date(record: dict) -> str | None:
    """Return a per-record date if the manifest supplies one, else None.

    Git is the temporal index (per-record git history); a manifest-mtime
    stamped onto every record was ROADMAP id:86b5 bug #2 and destroys that
    per-record signal. Only an explicit per-record ``date``/``added`` field
    is used, and only for that one record.
    """
    raw = record.get("date") or record.get("added")
    if raw is None:
        return None
    if hasattr(raw, "isoformat"):
        return raw.isoformat()
    return str(raw)


def _build_entities(kind: str, rid: str, record: dict) -> list[dict]:
    entities: list[dict] = []
    if kind == "drive":
        entity: dict = {"scope": "inventory.drive", "type": "drive", "value": rid}
        label = record.get("label")
        if label:
            entity["canonical"] = label
        entities.append(entity)
        location = record.get("location")
        if location:
            entities.append({"scope": "inventory.drive", "type": "place", "value": location})
    else:  # device
        entity = {"scope": "inventory.device", "type": "device", "value": rid}
        model = record.get("model")
        if model:
            entity["canonical"] = model
        entities.append(entity)
        location = record.get("location")
        if location:
            entities.append({"scope": "inventory.device", "type": "place", "value": location})
    return entities


def _esc_cell(value: object) -> str:
    """Escape a value for safe embedding in a single markdown table cell."""
    if isinstance(value, (list, tuple)):
        value = ", ".join(str(v) for v in value)
    text = "" if value is None else str(value)
    return text.replace("|", "\\|").replace("\r\n", " ").replace("\n", " ")


def _render_body(
    kind: str,
    record: dict,
    *,
    identity: tuple[str, int] | None = None,
    content_index: str | None = None,
) -> str:
    """Render the md body. For a drive, *identity* is its validated (serial, partition)
    pair (None = unreadable serial) and *content_index* the store-relative find-dump
    summary to link, if one is already there."""
    rid = record["id"]
    if kind == "drive":
        label = record.get("label", rid)
        data_classes = record.get("data_classes") or []
        lines = [
            f"# {_esc_cell(label)}",
            "",
            "| Field | Value |",
            "|---|---|",
            f"| Capacity | {_esc_cell(record.get('capacity_gb', ''))} GB |",
            f"| Purpose | {_esc_cell(record.get('purpose', ''))} |",
            f"| Data classes | {_esc_cell(', '.join(str(c) for c in data_classes))} |",
            f"| Location | {_esc_cell(record.get('location', ''))} |",
            f"| Last sync | {_esc_cell(record.get('last_sync', ''))} |",
            f"| Offsite | {_esc_cell(record.get('offsite', ''))} |",
        ]
        if identity is None:
            # Searchable, and honest: nothing checked this record against hardware.
            lines.append("| Hardware identity | unknown |")
        else:
            lines.append(f"| Serial | {_esc_cell(identity[0])} |")
            lines.append(f"| Partition | {identity[1]} |")
        lines.append(f"| Filesystem UUID | {_esc_cell(record.get('fs_uuid', ''))} |")
        if content_index:
            lines.append(f"| Content index | {_esc_cell(content_index)} |")
        lines.append("")
        return "\n".join(lines)

    # device
    model = record.get("model", rid)
    lines = [
        f"# {_esc_cell(model)}",
        "",
        "| Field | Value |",
        "|---|---|",
        f"| Kind | {_esc_cell(record.get('kind', ''))} |",
        f"| Location | {_esc_cell(record.get('location', ''))} |",
        f"| Status | {_esc_cell(record.get('status', ''))} |",
        f"| Purpose | {_esc_cell(record.get('purpose', ''))} |",
        f"| Condition | {_esc_cell(record.get('condition', ''))} |",
        f"| Power | {_esc_cell(record.get('power', ''))} |",
        f"| Connectivity | {_esc_cell(record.get('connectivity', ''))} |",
        f"| Last used | {_esc_cell(record.get('last_used', ''))} |",
        f"| Blockers | {_esc_cell(record.get('blockers', ''))} |",
        "",
    ]
    return "\n".join(lines)


# ── device roster (id:52cf) ─────────────────────────────────────────────────

def _write_device_roster(
    out_path: Path, devices: list[dict], complete_as_of: str | None
) -> Path | None:
    """Render the one-list ``inventory/devices.md`` roster; return it iff changed.

    One table row per device plus the owner's completeness attestation, so a
    reader can tell "not listed" from "not owned" only when the owner has
    attested the list. The roster lives beside ``devices/``, not inside it, so
    no record id can collide with it. Its body is single-writer; amender-owned
    frontmatter is preserved like on the per-record docs.
    """
    if complete_as_of is None:
        attest = ("**Completeness: NOT attested.** A device missing from this list may "
                  "still be owned.")
    else:
        attest = (f"**Complete as of {complete_as_of}** (owner attestation): every device "
                  "owned on that date is listed.")
    lines = [
        "# Device roster",
        "",
        attest,
        "",
        "| Id | Model | Kind | Status | Condition | Location | Blockers |",
        "|---|---|---|---|---|---|---|",
    ]
    for record in devices:
        lines.append(
            "| " + " | ".join(_esc_cell(record.get(k, "")) for k in
                             ("id", "model", "kind", "status", "condition", "location",
                              "blockers")) + " |"
        )
    lines.append("")
    body = "\n".join(lines)

    meta: dict = {
        "source": PLUGIN_NAME,
        "processor": PLUGIN_NAME,
        "processor_version": PLUGIN_VERSION,
    }
    if complete_as_of is not None:
        meta["complete_as_of"] = complete_as_of
    if out_path.exists():
        existing = frontmatter.load(out_path)
        for key in ("entities", "tags"):
            if existing.metadata.get(key):
                meta[key] = existing.metadata[key]

    content = frontmatter.dumps(frontmatter.Post(body, **meta))
    if out_path.exists() and out_path.read_text(encoding="utf-8") == content:
        return None
    write_atomic(out_path, content)
    return out_path
