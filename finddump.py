"""zkm-inventory — inventory-finddump: sweep drive content-roots into shards.

Second plugin shipped from this repo (multi-doc ``plugin.yaml``, the zkm-stt
``stt``/``stt-wa`` pattern) — ROADMAP INV3b. **Thin `fd`-adapter, not a
cataloger** (RATIFIED 2026-07-11, ``docs/inv3-lane-c-design.md`` §Prior art):
zkm already owns the catalog+search+temporal layer via its BM25 index + git
store; this module reuses only the half zkm lacks — scan+ignore — by shelling
out to `fd` (optional dep, graceful-degrade to pure-Python ``pathspec`` +
``os.walk`` when absent). No bespoke walker/ignore engine/search engine is
written here, only glue + the shard renderer.

Config: ``drives: [{id: <drive-id>, roots: [<mounted path>, ...]}, ...]`` for
explicit mount paths (INV3b), OR ``drives: [{id, mount: {uuid?, label?},
content_roots: [<relpath>...]}, ...]`` for automatic online-drive detection
(INV3c) — the currently-mounted filesystems are enumerated (read-only
UUID/label, no marker-file write-back) and matched against ``mount:`` to find
the drive's live mountpoint; ``content_roots`` (optional — omit to sweep the
whole mountpoint) are then resolved relative to it. A drive with explicit
``roots:`` always uses them directly, bypassing mount resolution entirely. A
configured root/drive that is not currently online (path absent on disk, or no
mounted filesystem matches its ``mount:`` block) is skipped gracefully —
never raised, prior shards left untouched (last-known).

Drive identity (INV9 id:1441): a mount-detected drive's identity is the pair
(disk ``serial``, ``partition`` number from ``lsblk PARTN``), recorded in the
per-drive summary together with the filesystem UUID. ``mount:`` accepts
``partition:`` as a selector beside ``label``/``uuid``, within the serial's
disk. A CHANGED ``fs_uuid`` under the same pair means the filesystem was
recreated: the summary records ``reformat_detected`` and the sweep is a full
re-list, dropping shards the fresh listing does not account for. The same pair
joins a summary to the ``inventory`` plugin's drive record, resolved from the
store's own files in either convert order.

Idempotence (design §Q4): entries are sorted, shards are packed
deterministically (grouped by top-level directory under the root, split only
when a group exceeds the size/line cap), and mtimes are rendered at a fixed
ISO-seconds resolution so sub-second jitter never produces a spurious diff. A
re-sweep of an unchanged tree writes nothing and reports no created paths; the
per-drive summary's ``last_swept`` is bumped only when something actually
changed (never on a true no-op re-sweep).
"""

from __future__ import annotations

import os
import shlex
import shutil
import subprocess
from datetime import datetime
from pathlib import Path

import frontmatter
import pathspec

from zkm.atomic import write_atomic

PLUGIN_NAME = "inventory-finddump"
PLUGIN_VERSION = "0.12.0"


def _validate_id(record: dict, kind: str, seen_ids: set[str]) -> str:
    """Validate and return ``record["id"]``; raise ValueError on any problem.

    Self-contained copy of the INV1/INV2 helper (ROADMAP id:86b5) — a plugin
    module loaded by file path via ``spec_from_file_location`` cannot ``import
    convert`` (its sibling is not on ``sys.path`` under real CLI dispatch), so
    this must not depend on ``convert.py``.
    """
    rid = record.get("id")
    if rid is None or not str(rid).strip():
        raise ValueError(f"inventory-finddump: {kind} record missing required 'id': {record!r}")
    rid = str(rid).strip()
    if "/" in rid or "\\" in rid or ".." in rid:
        raise ValueError(
            f"inventory-finddump: {kind} id {rid!r} is not a safe slug (no '/', '\\', '..')"
        )
    if rid in seen_ids:
        raise ValueError(f"inventory-finddump: duplicate {kind} id {rid!r}")
    seen_ids.add(rid)
    return rid

# Shard packing budget (design §Q1/§Q4): bounded md size, natural git-diff
# granularity. A group (top-level directory) exceeding either limit is split
# into consecutive sub-shards.
_SHARD_MAX_ENTRIES = 2000
_SHARD_MAX_BYTES = 256 * 1024

# Pure-Python fallback ignore-set (gitignore semantics via `pathspec`), used
# only when `fd`/`fdfind` is not on PATH. ``.*`` covers hidden files/dirs
# (including ``.git``) at any depth, matching `fd`'s default hidden-skip.
_DEFAULT_IGNORE_PATTERNS = [
    ".*",
    "node_modules/",
    ".cache/",
    "__pycache__/",
    ".venv/",
    "site-packages/",
]


def convert(store_path: Path, config: dict, *, progress=None) -> list[Path]:
    """Sweep each configured drive's online roots into find-dump md shards.

    Returns only the paths that were newly created or changed (git-no-op
    contract) — an unchanged re-sweep returns ``[]``.
    """
    drives = config.get("drives") or []
    created: list[Path] = []
    total = len(drives)
    seen_ids: set[str] = set()
    mounts: list[tuple[str | None, str | None, Path]] | None = None
    serials: dict[Path, str] = {}
    partitions: dict[Path, int] = {}

    for idx, drive in enumerate(drives):
        drive_id = _validate_id(drive, "drive", seen_ids)
        if progress:
            progress(idx, total, drive_id)

        disk_serial: str | None = None
        partition: int | None = None
        fs_uuid: str | None = None
        roots = _resolve_drive_roots(drive)
        if roots is None:
            # `mount:`-configured drive with no currently-matching mounted
            # filesystem (drive offline) — never raise, never touch its
            # existing shards (design §Q3/§Q4: absent drive = last-known).
            # Resolve the online set lazily and only once per convert() call.
            if mounts is None:
                mounts = _enumerate_mounts()
                serials = _enumerate_serials()
                partitions = _enumerate_partitions()
            mountpoint = _resolve_mount(drive, mounts, serials, partitions)
            if mountpoint is None:
                continue
            disk_serial = serials.get(mountpoint)
            partition = partitions.get(mountpoint)
            fs_uuid = next((u for u, _label, mp in mounts if mp == mountpoint and u), None)
            content_roots = drive.get("content_roots")
            if content_roots:
                roots = [mountpoint / cr for cr in content_roots]
            else:
                roots = [mountpoint]

        online_roots = [r for r in roots if r.exists()]
        if not online_roots:
            # Drive not currently mounted — never raise, never touch its
            # existing shards (design §Q3/§Q4: absent drive = last-known).
            continue

        # A changed fs_uuid under the same hardware identity means the filesystem was
        # recreated: the previous listing describes content that no longer exists, so the
        # sweep below is a FULL re-list with no shard reuse (INV9 id:1441).
        reformat_detected, reformatted = _reformat_state(store_path, drive_id, fs_uuid)

        entries: list[tuple[str, int, int]] = []
        seen_rel: set[str] = set()
        for root in online_roots:
            for rel, size, mtime in _list_files(root):
                if rel in seen_rel:
                    continue
                seen_rel.add(rel)
                entries.append((rel, size, mtime))
        entries.sort(key=lambda e: e[0])

        shard_changed, shard_names = _render_drive_shards(
            store_path, drive_id, entries, full_relist=reformatted
        )
        created.extend(shard_changed)

        summary_path = _write_summary(
            store_path,
            drive_id,
            entries,
            shard_names,
            shards_changed=bool(shard_changed),
            disk_serial=disk_serial,
            partition=partition,
            fs_uuid=fs_uuid,
            reformat_detected=reformat_detected,
        )
        if summary_path is not None:
            created.append(summary_path)

    return created


# ── INV3c: mount orchestration + online-set resolution ──────────────────────


def _resolve_drive_roots(drive: dict) -> list[Path] | None:
    """Explicit `roots:` (INV3b style) as an override/fallback.

    Returns the configured roots verbatim when present, else ``None`` to
    signal the caller should fall back to `mount:`-based auto-resolution
    (INV3c) instead.
    """
    roots_cfg = drive.get("roots")
    if roots_cfg:
        return [Path(r) for r in roots_cfg]
    return None


def _enumerate_mounts() -> list[tuple[str | None, str | None, Path]]:
    """Read-only enumeration of currently-mounted filesystems.

    Returns a list of ``(uuid, label, mountpoint)`` triples for every
    block device `lsblk` reports as currently mounted (rows with an empty
    ``MOUNTPOINT`` — i.e. not mounted — are omitted). Implemented via
    ``lsblk -o UUID,LABEL,MOUNTPOINT -P -n``, a read-only query that never
    requires root and never writes to any drive (honors the plugin's
    no-write-back-to-drives boundary, design §Q3).

    An unplugged drive degrades quietly (no matching row), but enumeration that
    cannot run at all (missing `lsblk`, non-zero exit) raises `RuntimeError`
    (see `_lsblk_rows`, id:0a98). This function is deliberately injectable (tests monkeypatch it wholesale
    with fixture triples) so the suite never shells out to real `lsblk` or
    touches real mounts.
    """
    results: list[tuple[str | None, str | None, Path]] = []
    for kv in _lsblk_rows("UUID,LABEL,MOUNTPOINT"):
        mountpoint = kv.get("MOUNTPOINT") or ""
        if not mountpoint:
            continue
        results.append((kv.get("UUID") or None, kv.get("LABEL") or None, Path(mountpoint)))
    return results


def _enumerate_serials() -> dict[Path, str]:
    """Read-only map of mountpoint -> hardware serial of the DISK it lives on (INV5).

    `lsblk` reports ``SERIAL`` on the disk row only; a partition (or a
    dm-crypt/LVM layer on top of one) carries an empty serial and names its
    parent in ``PKNAME``. So each mounted row walks up its ``PKNAME`` chain to
    the first ancestor with a serial. A whole-disk filesystem uses its own.
    Mounts with no serial anywhere up the chain are omitted. Same loud
    failure as `_enumerate_mounts`: an lsblk failure raises `RuntimeError`.
    """
    rows = _lsblk_rows("NAME,PKNAME,SERIAL,MOUNTPOINT")
    parent = {r.get("NAME", ""): r.get("PKNAME", "") for r in rows}
    own_serial = {r.get("NAME", ""): r.get("SERIAL", "") for r in rows}

    def disk_serial(name: str) -> str:
        seen: set[str] = set()
        while name and name not in seen:
            seen.add(name)
            if own_serial.get(name):
                return own_serial[name]
            name = parent.get(name, "")
        return ""

    result: dict[Path, str] = {}
    for row in rows:
        mountpoint = row.get("MOUNTPOINT") or ""
        serial = disk_serial(row.get("NAME", "")) if mountpoint else ""
        if serial:
            result[Path(mountpoint)] = serial
    return result


def _enumerate_partitions() -> dict[Path, int]:
    """Read-only map of mountpoint -> PARTITION NUMBER (INV9 id:1441, `lsblk PARTN`).

    Sibling of `_enumerate_serials` rather than an extension of it: the serial map's
    ``dict[Path, str]`` shape is the INV5 contract its callers and tests rely on. Together
    the two give the owner-ruled drive key, the pair (disk serial, partition number).

    A whole-disk filesystem has no partition number and is omitted, as is any mount whose
    ``PARTN`` is absent or not an integer. Same loud failure as the other enumerators:
    an lsblk failure raises `RuntimeError`.
    """
    result: dict[Path, int] = {}
    for row in _lsblk_rows("PARTN,MOUNTPOINT"):
        mountpoint = row.get("MOUNTPOINT") or ""
        partn = (row.get("PARTN") or "").strip()
        if not mountpoint or not partn.isdigit():
            continue
        result[Path(mountpoint)] = int(partn)
    return result


def _lsblk_rows(columns: str) -> list[dict[str, str]]:
    """Run ``lsblk -o <columns> -P -n`` read-only; return one key=value dict per row.

    Raises `RuntimeError` naming `lsblk` and the cause when enumeration cannot run (no
    `lsblk` on PATH, an OS error launching it, or a non-zero exit): a broken tool must never
    read as "every drive offline" (id:0a98). Only an individual unparsable line is skipped.
    """
    lsblk_bin = shutil.which("lsblk")
    if not lsblk_bin:
        raise RuntimeError("lsblk not found on PATH: cannot enumerate mounted drives")
    try:
        proc = subprocess.run(
            [lsblk_bin, "-o", columns, "-P", "-n"],
            capture_output=True,
            text=True,
            check=True,
        )
    except subprocess.CalledProcessError as exc:
        detail = (exc.stderr or "").strip() or f"exit status {exc.returncode}"
        raise RuntimeError(f"lsblk failed ({detail}): cannot enumerate mounted drives") from exc
    except OSError as exc:
        raise RuntimeError(f"lsblk could not be run ({exc}): cannot enumerate mounted drives") from exc

    rows: list[dict[str, str]] = []
    for line in proc.stdout.splitlines():
        if not line.strip():
            continue
        try:
            fields = shlex.split(line)
        except ValueError:
            continue
        kv: dict[str, str] = {}
        for field in fields:
            key, sep, value = field.partition("=")
            if sep:
                kv[key] = value
        rows.append(kv)
    return rows


def _resolve_mount(
    drive: dict,
    mounts: list[tuple[str | None, str | None, Path]],
    serials: dict[Path, str] | None = None,
    partitions: dict[Path, int] | None = None,
) -> Path | None:
    """Match *drive*'s `mount:` block against the enumerated online set.

    Without ``serial``: matches by ``uuid`` (exact) OR ``label``
    (case-insensitive), either identifier suffices.

    With ``serial`` (INV5, owner ruling 2026-11-10): only partitions on the
    disk with that hardware serial are candidates. ``partition:`` (INV9
    id:1441, `lsblk PARTN`) narrows the same candidate set further, and is the
    selector the owner ruled CANONICAL: a label gets reused across disks and a
    UUID changes on a reformat, but (serial, partition) survives both.
    ``uuid``/``label`` then pick one of whatever remains. With no
    ``uuid``/``label``, a single remaining candidate is used and two or more
    raise ``ValueError``.

    Returns the matching mountpoint, or ``None`` when nothing currently mounted
    matches (drive offline), which the caller treats as "skip gracefully".
    """
    mount_cfg = drive.get("mount") or {}
    want_uuid = mount_cfg.get("uuid")
    want_label = mount_cfg.get("label")
    want_serial = mount_cfg.get("serial")
    want_partition = mount_cfg.get("partition")

    candidates = mounts
    if want_serial:
        serials = serials or {}
        candidates = [m for m in candidates if serials.get(m[2]) == str(want_serial)]
    if want_partition is not None:
        partitions = partitions or {}
        candidates = [m for m in candidates if partitions.get(m[2]) == int(want_partition)]
    if not want_serial and want_partition is None and not want_uuid and not want_label:
        return None

    if not want_uuid and not want_label:
        if len(candidates) > 1:
            raise ValueError(
                f"inventory-finddump: drive {drive.get('id')!r} identity "
                f"(serial={want_serial!r}, partition={want_partition!r}) matches "
                f"{len(candidates)} mounted partitions; add `partition:`, `label:` or "
                "`uuid:` to its `mount:` block to pick one"
            )
        return candidates[0][2] if candidates else None

    for uuid, label, mountpoint in candidates:
        if want_uuid and uuid and uuid == want_uuid:
            return mountpoint
        if want_label and label and label.lower() == str(want_label).lower():
            return mountpoint
    return None


# ── scanner: fd backend / pathspec fallback ─────────────────────────────────


def _resolve_backend() -> str:
    if shutil.which("fd") or shutil.which("fdfind"):
        return "fd"
    return "pathspec"


def _list_files(root: Path, backend: str | None = None) -> list[tuple[str, int, int]]:
    """Return ``(relpath, size, mtime_epoch)`` for every real file under *root*.

    Prefers shelling out to `fd` (already `.gitignore`/hidden/`.git`-aware);
    falls back to a pure-Python `pathspec`-driven `os.walk` when `fd`/`fdfind`
    is not on PATH. Both backends apply the same skip semantics.
    """
    resolved = backend or _resolve_backend()
    if resolved == "fd":
        fd_bin = shutil.which("fd") or shutil.which("fdfind")
        if fd_bin:
            return sorted(_list_files_fd(root, fd_bin))
    return sorted(_list_files_pathspec(root))


def _is_annex_pointer_symlink(path: Path) -> bool:
    """True iff *path* is a git-annex pointer symlink (design §Q6, INV3d).

    git-annex represents annexed file content as a symlink whose target
    resolves through an ``annex/objects`` path segment (bare repos use
    ``annex/objects``, working trees ``.git/annex/objects``) into the annex
    object store. Detected via the RAW ``os.readlink`` target string — never
    via ``Path.resolve()``/``.exists()`` — so a **broken** annex pointer (the
    annex object store not present on this drive/host) is still recognized
    and excluded; only lane-a (the future `git annex whereis` seam) is
    responsible for annexed content, never lane-c (find-dump). Works for
    both relative and absolute targets. Returns ``False`` (never raises) for
    a non-symlink, an unreadable symlink, or a plain non-annex symlink
    (including a broken one) — those are left to the caller's normal
    stat-based inclusion/exclusion.
    """
    try:
        target = os.readlink(path)
    except OSError:
        return False
    target_posix = target.replace(os.sep, "/")
    return "annex/objects" in target_posix


def _build_entry(root: Path, rel: str) -> tuple[str, int, int] | None:
    """Build a ``(relpath, size, mtime_epoch)`` entry for *rel* under *root*.

    Shared by both scan backends (fd + pathspec) so the git-annex-pointer
    exclusion (INV3d) is applied IDENTICALLY regardless of which backend
    surfaced the path — `fd --type f` may or may not surface a symlink
    depending on flags, so this post-filter is the single source of truth,
    not a backend-specific detail. Returns ``None`` when the entry should be
    dropped: it is an annex pointer symlink (excluded on detection alone,
    never merely because a broken target fails to stat), or the path is
    otherwise unreadable (broken non-annex symlink, permission error, race
    with a deleted file).
    """
    full = root / rel
    if _is_annex_pointer_symlink(full):
        return None
    try:
        st = full.stat()
    except OSError:
        return None
    return (rel, st.st_size, int(st.st_mtime))


def _list_files_fd(root: Path, fd_bin: str) -> list[tuple[str, int, int]]:
    proc = subprocess.run(
        [fd_bin, "--type", "f", "--type", "l", "--strip-cwd-prefix"],
        cwd=root,
        capture_output=True,
        text=True,
        check=True,
    )
    results: list[tuple[str, int, int]] = []
    for line in proc.stdout.splitlines():
        rel = line.strip()
        if not rel:
            continue
        rel = rel.replace(os.sep, "/")
        entry = _build_entry(root, rel)
        if entry is not None:
            results.append(entry)
    return results


def _list_files_pathspec(root: Path) -> list[tuple[str, int, int]]:
    spec = pathspec.PathSpec.from_lines("gitignore", _DEFAULT_IGNORE_PATTERNS)
    results: list[tuple[str, int, int]] = []
    for dirpath, dirnames, filenames in os.walk(root):
        rel_dir = Path(dirpath).relative_to(root)
        keep = []
        for d in dirnames:
            rel = (rel_dir / d).as_posix() if str(rel_dir) != "." else d
            if spec.match_file(rel + "/"):
                continue
            keep.append(d)
        dirnames[:] = sorted(keep)

        for f in sorted(filenames):
            rel = (rel_dir / f).as_posix() if str(rel_dir) != "." else f
            if spec.match_file(rel):
                continue
            entry = _build_entry(root, rel)
            if entry is not None:
                results.append(entry)
    return results


# ── shard packing + rendering ────────────────────────────────────────────────


def _shard_line(relpath: str, size: int, mtime_epoch: int) -> str:
    mtime_iso = datetime.fromtimestamp(mtime_epoch).replace(microsecond=0).isoformat()
    return f"{relpath}\t{size}\t{mtime_iso}"


def _group_key(relpath: str) -> str:
    """Top-level directory a path lives under (design §Q1/§Q4 locality anchor).

    Root-level files (no subdirectory) share the "" group, sorted first.
    """
    parts = relpath.split("/", 1)
    return parts[0] if len(parts) > 1 else ""


def _pack_shards(entries: list[tuple[str, int, int]]) -> list[str]:
    """Deterministically pack entries into shard body strings.

    Grouped by top-level directory (sorted), each group's entries (sorted by
    path) are split into size/line-capped chunks in order. Because grouping +
    ordering depend only on which top-level directories exist (not on the
    exact file set within an unaffected group), inserting one file into an
    existing, under-cap group changes only that group's chunk(s) — it never
    shifts shard numbering for other groups.
    """
    groups: dict[str, list[tuple[str, int, int]]] = {}
    for entry in entries:
        groups.setdefault(_group_key(entry[0]), []).append(entry)

    shard_bodies: list[str] = []
    for key in sorted(groups.keys()):
        group_entries = sorted(groups[key], key=lambda e: e[0])
        chunk_lines: list[str] = []
        chunk_bytes = 0
        for entry in group_entries:
            line = _shard_line(*entry)
            line_bytes = len(line.encode("utf-8")) + 1
            if chunk_lines and (
                len(chunk_lines) >= _SHARD_MAX_ENTRIES
                or chunk_bytes + line_bytes > _SHARD_MAX_BYTES
            ):
                shard_bodies.append("\n".join(chunk_lines) + "\n")
                chunk_lines = []
                chunk_bytes = 0
            chunk_lines.append(line)
            chunk_bytes += line_bytes
        if chunk_lines:
            shard_bodies.append("\n".join(chunk_lines) + "\n")

    return shard_bodies


def _render_drive_shards(
    store_path: Path,
    drive_id: str,
    entries: list[tuple[str, int, int]],
    *,
    full_relist: bool = False,
) -> tuple[list[Path], list[str]]:
    """Write ``inventory/find-dump/<drive_id>/NNNN.md`` shards; return
    (changed paths, ordered shard filenames).

    ``full_relist`` (a reformat, INV9 id:1441) drops every shard the fresh listing does
    not account for, instead of leaving a tail of shards describing the OLD filesystem:
    after a reformat, a shard that merely happens to be byte-identical is a coincidence,
    not evidence, and a surplus shard is content that provably no longer exists.
    """
    shard_dir = store_path / "inventory" / "find-dump" / drive_id
    shard_dir.mkdir(parents=True, exist_ok=True)

    bodies = _pack_shards(entries)
    changed: list[Path] = []
    names: list[str] = []
    for i, body in enumerate(bodies):
        name = f"{i:04d}.md"
        names.append(name)
        path = shard_dir / name
        if path.exists() and path.read_text(encoding="utf-8") == body:
            continue
        write_atomic(path, body)
        changed.append(path)

    if full_relist:
        keep = set(names)
        for stale in sorted(shard_dir.glob("*.md")):
            if stale.name not in keep:
                stale.unlink()
                changed.append(stale)

    return changed, names


def _reformat_state(
    store_path: Path, drive_id: str, fs_uuid: str | None
) -> tuple[str | None, bool]:
    """Return ``(reformat_detected, is_new_reformat)`` for this sweep (INV9 id:1441).

    A reformat is a CHANGED filesystem UUID under the same drive record: the hardware is
    the same spindle and partition, but the filesystem on it was recreated, so every path
    the previous sweep listed is gone. The detection date is recorded once and then
    CARRIED FORWARD by later sweeps, so it stays visible history and an unchanged re-sweep
    remains a byte-identical no-op. With no previous summary (first sweep) or no readable
    UUID on either side, there is nothing to compare and nothing is claimed.
    """
    summary_path = store_path / "inventory" / "find-dump" / f"{drive_id}.md"
    if not summary_path.is_file():
        return (None, False)
    try:
        prior = frontmatter.load(summary_path).metadata
    except Exception:  # unparseable prior summary: no comparable baseline
        return (None, False)
    prior_marker = prior.get("reformat_detected")
    prior_marker = str(prior_marker) if prior_marker else None
    prior_uuid = prior.get("fs_uuid")
    if fs_uuid and prior_uuid and str(prior_uuid) != fs_uuid:
        return (datetime.now().date().isoformat(), True)
    return (prior_marker, False)


def _drive_record_link(
    store_path: Path, disk_serial: str | None, partition: int | None
) -> str | None:
    """Store-relative path of the drive RECORD md sharing this (serial, partition).

    The reverse half of the INV9 id:1441 link, resolved from the `inventory` plugin's
    files already in the store (its drive mds carry ``serial``/``partition`` in their
    frontmatter), so the two converts are order-independent and neither writes into the
    other's lane.
    """
    if not disk_serial or partition is None:
        return None
    drives_dir = store_path / "inventory" / "drives"
    if not drives_dir.is_dir():
        return None
    for md in sorted(drives_dir.glob("*.md")):
        try:
            meta = frontmatter.load(md).metadata
        except Exception:  # unparseable or hand-written: not a record we can key on
            continue
        same_serial = str(meta.get("serial") or "") == str(disk_serial)
        if same_serial and meta.get("partition") == partition:
            return f"inventory/drives/{md.name}"
    return None


def _write_summary(
    store_path: Path,
    drive_id: str,
    entries: list[tuple[str, int, int]],
    shard_names: list[str],
    *,
    shards_changed: bool,
    disk_serial: str | None = None,
    partition: int | None = None,
    fs_uuid: str | None = None,
    reformat_detected: str | None = None,
) -> Path | None:
    """Write the per-drive summary md; return its path iff it changed.

    ``last_swept`` is bumped ONLY when something actually changed (a shard
    changed, or the summary's own non-timestamp fields differ) — an unchanged
    re-sweep must leave the prior ``last_swept`` untouched (design §Q4).
    """
    summary_path = store_path / "inventory" / "find-dump" / f"{drive_id}.md"

    file_count = len(entries)
    total_bytes = sum(e[1] for e in entries)
    entity = {"scope": "inventory.drive", "type": "drive", "value": drive_id}

    body_lines = [f"# find-dump: {drive_id}", ""]
    if reformat_detected:
        body_lines += [
            f"Reformat detected {reformat_detected}: the filesystem UUID changed under the "
            "same (serial, partition), so this listing was taken fresh and no earlier shard "
            "was reused.",
            "",
        ]
    record_link = _drive_record_link(store_path, disk_serial, partition)
    if record_link:
        body_lines += ["## Drive record", "", f"- {record_link}", ""]
    body_lines += ["## Shards", ""]
    for name in shard_names:
        body_lines.append(f"- inventory/find-dump/{drive_id}/{name}")
    body_lines.append("")
    body = "\n".join(body_lines)

    candidate_meta = {
        "source": PLUGIN_NAME,
        "processor": PLUGIN_NAME,
        "processor_version": PLUGIN_VERSION,
        "entities": [entity],
        "file_count": file_count,
        "total_bytes": total_bytes,
    }
    if disk_serial:
        # Parent-disk hardware serial (INV5): partitions sharing it share a spindle,
        # i.e. one failure domain.
        candidate_meta["disk_serial"] = disk_serial
    if partition is not None:
        # The other half of the owner-ruled drive key (INV9): serial + partition number.
        candidate_meta["partition"] = partition
    if fs_uuid:
        # Reformat sentinel only, never an identity: a reformat changes it.
        candidate_meta["fs_uuid"] = fs_uuid
    if reformat_detected:
        candidate_meta["reformat_detected"] = reformat_detected

    new_ts = datetime.now().replace(microsecond=0).isoformat()

    # No-op detection that survives the frontmatter dumps->load round-trip AND is
    # immune to time advancing: render a TRIAL with the PRIOR last_swept and
    # byte-compare against the file on disk. If identical (and no shard changed),
    # nothing actually changed -> leave the file (and its old last_swept) untouched.
    if summary_path.exists() and not shards_changed:
        prior_ts = frontmatter.load(summary_path).metadata.get("last_swept", new_ts)
        trial = frontmatter.dumps(frontmatter.Post(body, **{**candidate_meta, "last_swept": prior_ts}))
        if summary_path.read_text(encoding="utf-8") == trial:
            return None

    content = frontmatter.dumps(frontmatter.Post(body, **{**candidate_meta, "last_swept": new_ts}))
    write_atomic(summary_path, content)
    return summary_path
