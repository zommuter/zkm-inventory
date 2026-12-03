"""RED spec for INV9 (id:1441): drive identity = hardware serial + partition number.

roadmap:1441 -- owner rulings 2026-11-10 (relay human batch 3): the checked drive key is the
pair (disk ``serial`` = ID_SERIAL_SHORT, ``partition`` = partition NUMBER as reported by
``lsblk PARTN``). The readable ``<label>-<serial4>`` manifest ``id`` stays the file name. The
filesystem UUID (``fs_uuid``) is stored too, so a REFORMAT is detected and forces a content
re-check. A drive whose serial cannot be read may omit serial/partition: allowed, flagged
"hardware identity unknown", excluded from the duplicate check. Manifest drive records and
finddump sweeps are LINKED by the shared (serial, partition).

Hermetic: tmp_path stores, fixture trees, `_enumerate_mounts`/`_enumerate_serials`/
`_enumerate_partitions` monkeypatched (never the real `lsblk`). Placeholder serials and
placeholder-shaped UUIDs only -- this repo is PUBLIC.
"""

from __future__ import annotations

import datetime as dt
import os
from pathlib import Path

import frontmatter
import pytest
import yaml

import convert as inv
import finddump as fd

_FS_UUID_A = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
_FS_UUID_B = "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"


# ── helpers ─────────────────────────────────────────────────────────────────


@pytest.fixture(autouse=True)
def _force_pathspec_backend(monkeypatch: pytest.MonkeyPatch) -> None:
    """No `fd` binary, and no real `lsblk`: every enumerator is injected per test."""
    monkeypatch.setattr(fd.shutil, "which", lambda *_args, **_kwargs: None)


def _convert_manifest(store: Path, manifest: dict) -> list[Path]:
    manifest_path = store / "manifest.yaml"
    store.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(yaml.safe_dump(manifest), encoding="utf-8")
    return inv.convert(store, {"manifest": str(manifest_path)})


def _drive_body(store: Path, rid: str) -> str:
    return frontmatter.load(store / "inventory" / "drives" / f"{rid}.md").content


def _drive_meta(store: Path, rid: str) -> dict:
    return frontmatter.load(store / "inventory" / "drives" / f"{rid}.md").metadata


def _row(body: str, field: str) -> str:
    return next(line for line in body.splitlines() if line.startswith(f"| {field} |"))


def _tree(root: Path, *tokens: str, subdir: str = "Videos") -> Path:
    (root / subdir).mkdir(parents=True, exist_ok=True)
    for token in tokens:
        path = root / subdir / f"{token}.mkv"
        # Never rewrite an existing file: a fresh st_mtime changes the shard (rendered to whole
        # seconds) and made the rerun-is-a-no-op assertions race the wall clock (id:8c52c3).
        if not path.exists():
            path.write_text("fake video bytes")
    return root


def test_tree_recreating_an_existing_token_leaves_the_file_untouched(tmp_path: Path):
    # id:8c52c3: a rewrite bumps st_mtime, which the shard renders to whole seconds, so a
    # rerun-is-a-no-op assertion raced the wall clock.
    mp = _tree(tmp_path / "a1", "token")
    target = mp / "Videos" / "token.mkv"
    os.utime(target, ns=(1_000_000_000_000_000_000, 1_000_000_000_000_000_000))
    before = target.stat().st_mtime_ns
    _tree(mp, "token")
    assert target.stat().st_mtime_ns == before


def _online(monkeypatch, mounts, serials, partitions) -> None:
    monkeypatch.setattr(fd, "_enumerate_mounts", lambda: mounts)
    monkeypatch.setattr(fd, "_enumerate_serials", lambda: serials, raising=False)
    monkeypatch.setattr(fd, "_enumerate_partitions", lambda: partitions, raising=False)


def _fd_cfg(drive_id: str, *, content_roots=("Videos",), **mount) -> dict:
    return {"drives": [{"id": drive_id, "mount": mount, "content_roots": list(content_roots)}]}


def _summary(store: Path, drive_id: str):
    return frontmatter.load(store / "inventory" / "find-dump" / f"{drive_id}.md")


# ── acceptance 1: manifest drive records carry serial + partition + fs_uuid ──


def test_drive_record_accepts_serial_partition_and_fs_uuid(tmp_path: Path):
    _convert_manifest(tmp_path, {"drives": [{
        "id": "media-aaaa",
        "label": "Example Media Drive",
        "serial": "SERIAL-AAAA",
        "partition": 2,
        "fs_uuid": _FS_UUID_A,
    }]})
    meta = _drive_meta(tmp_path, "media-aaaa")
    assert meta.get("serial") == "SERIAL-AAAA"
    assert meta.get("partition") == 2
    assert meta.get("fs_uuid") == _FS_UUID_A

    body = _drive_body(tmp_path, "media-aaaa")
    assert "SERIAL-AAAA" in _row(body, "Serial")
    assert "2" in _row(body, "Partition")
    assert _FS_UUID_A in _row(body, "Filesystem UUID")


def test_duplicate_serial_partition_pair_raises_naming_both_ids(tmp_path: Path):
    manifest = {"drives": [
        {"id": "first-aaaa", "serial": "SERIAL-AAAA", "partition": 1},
        {"id": "second-aaaa", "serial": "SERIAL-AAAA", "partition": 1},
    ]}
    with pytest.raises(ValueError) as excinfo:
        _convert_manifest(tmp_path, manifest)
    message = str(excinfo.value)
    assert "first-aaaa" in message and "second-aaaa" in message


def test_same_serial_on_different_partitions_is_allowed(tmp_path: Path):
    _convert_manifest(tmp_path, {"drives": [
        {"id": "sys-aaaa", "serial": "SERIAL-AAAA", "partition": 1},
        {"id": "data-aaaa", "serial": "SERIAL-AAAA", "partition": 2},
    ]})
    drives = tmp_path / "inventory" / "drives"
    assert (drives / "sys-aaaa.md").exists()
    assert (drives / "data-aaaa.md").exists()


def test_serial_without_partition_raises(tmp_path: Path):
    with pytest.raises(ValueError, match="partition"):
        _convert_manifest(tmp_path, {"drives": [
            {"id": "half-aaaa", "serial": "SERIAL-AAAA"},
        ]})


def test_partition_without_serial_raises(tmp_path: Path):
    with pytest.raises(ValueError, match="serial"):
        _convert_manifest(tmp_path, {"drives": [{"id": "half-part", "partition": 1}]})


@pytest.mark.parametrize("bad", [0, -1, "two", 1.5, True])
def test_partition_must_be_a_positive_integer(tmp_path: Path, bad):
    with pytest.raises(ValueError, match="partition must be"):
        _convert_manifest(tmp_path, {"drives": [
            {"id": "badpart-aaaa", "serial": "SERIAL-AAAA", "partition": bad},
        ]})


def test_drive_without_serial_is_flagged_unknown_and_skips_the_duplicate_check(tmp_path: Path):
    # Two serial-less drives are NOT duplicates of each other (owner ruling: a drive whose
    # serial cannot be read is allowed, flagged, and excluded from the duplicate check).
    _convert_manifest(tmp_path, {"drives": [
        {"id": "unknown-one", "label": "No Serial One"},
        {"id": "unknown-two", "label": "No Serial Two"},
    ]})
    for rid in ("unknown-one", "unknown-two"):
        body = _drive_body(tmp_path, rid)
        assert "unknown" in _row(body, "Hardware identity").lower()
        assert "| Serial |" not in body and "| Partition |" not in body
        meta = _drive_meta(tmp_path, rid)
        assert "serial" not in meta and "partition" not in meta


def test_fs_uuid_alone_is_allowed_without_serial(tmp_path: Path):
    # A reformat-detection UUID is readable even when the hardware serial is not.
    _convert_manifest(tmp_path, {"drives": [
        {"id": "uuid-only", "label": "UUID Only", "fs_uuid": _FS_UUID_A},
    ]})
    body = _drive_body(tmp_path, "uuid-only")
    assert "unknown" in _row(body, "Hardware identity").lower()
    assert _FS_UUID_A in _row(body, "Filesystem UUID")


# ── acceptance 2: finddump `partition:` selector + identity in the summary ──


def test_partition_selector_picks_the_partition_on_a_shared_disk(tmp_path: Path, monkeypatch):
    sys_mp = _tree(tmp_path / "a1", "system-token")
    data_mp = _tree(tmp_path / "a2", "data-token")
    _online(
        monkeypatch,
        [("UUID-A1", "DATA", sys_mp), ("UUID-A2", "DATA", data_mp)],
        {sys_mp: "SERIAL-AAAA", data_mp: "SERIAL-AAAA"},
        {sys_mp: 1, data_mp: 2},
    )

    store = tmp_path / "store"
    fd.convert(store, _fd_cfg("disk-a-data", serial="SERIAL-AAAA", partition=2))

    shard_dir = store / "inventory" / "find-dump" / "disk-a-data"
    hay = "\n".join(p.read_text(encoding="utf-8") for p in sorted(shard_dir.glob("*.md")))
    assert "data-token" in hay
    assert "system-token" not in hay


def test_partition_not_mounted_is_skipped_without_raising(tmp_path: Path, monkeypatch):
    sys_mp = _tree(tmp_path / "a1", "system-token")
    _online(monkeypatch, [("UUID-A1", "SYS", sys_mp)], {sys_mp: "SERIAL-AAAA"}, {sys_mp: 1})

    store = tmp_path / "store"
    assert fd.convert(store, _fd_cfg("disk-a-data", serial="SERIAL-AAAA", partition=3)) == []
    assert not (store / "inventory" / "find-dump" / "disk-a-data").exists()


def test_summary_records_disk_serial_partition_and_fs_uuid(tmp_path: Path, monkeypatch):
    mp = _tree(tmp_path / "a1", "token")
    _online(monkeypatch, [(_FS_UUID_A, "DATA", mp)], {mp: "SERIAL-AAAA"}, {mp: 2})

    store = tmp_path / "store"
    fd.convert(store, _fd_cfg("disk-a", serial="SERIAL-AAAA", partition=2))

    meta = _summary(store, "disk-a").metadata
    assert meta.get("disk_serial") == "SERIAL-AAAA"
    assert meta.get("partition") == 2
    assert meta.get("fs_uuid") == _FS_UUID_A


@pytest.mark.real_lsblk_serials
def test_enumerate_partitions_reads_partn_per_mountpoint(monkeypatch):
    sample_stdout = (
        'NAME="sdx" PARTN="" MOUNTPOINT=""\n'
        'NAME="sdx1" PARTN="1" MOUNTPOINT="/mnt/example-sys"\n'
        'NAME="sdx2" PARTN="2" MOUNTPOINT="/mnt/example-data"\n'
        'NAME="sdy" PARTN="" MOUNTPOINT="/mnt/example-whole"\n'
        'NAME="sdz1" PARTN="1" MOUNTPOINT=""\n'
    )

    class _Completed:
        stdout = sample_stdout

    def _fake_run(cmd, **kwargs):
        assert "lsblk" in cmd[0]
        assert "PARTN" in ",".join(cmd)
        return _Completed()

    monkeypatch.setattr(
        fd.shutil, "which", lambda name: "/usr/bin/lsblk" if name == "lsblk" else None
    )
    monkeypatch.setattr(fd.subprocess, "run", _fake_run)

    assert fd._enumerate_partitions() == {
        Path("/mnt/example-sys"): 1,
        Path("/mnt/example-data"): 2,
    }


# ── acceptance 3: reformat detection forces a full re-list ───────────────────


def test_reformat_detected_when_fs_uuid_changes_under_the_same_identity(
    tmp_path: Path, monkeypatch
):
    mp = _tree(tmp_path / "a1", "before-token")
    _online(monkeypatch, [(_FS_UUID_A, "DATA", mp)], {mp: "SERIAL-AAAA"}, {mp: 1})
    store = tmp_path / "store"
    cfg = _fd_cfg("disk-a", serial="SERIAL-AAAA", partition=1)
    fd.convert(store, cfg)
    assert "reformat_detected" not in _summary(store, "disk-a").metadata

    # Same serial + partition, NEW filesystem UUID: the drive was reformatted.
    (mp / "Videos" / "before-token.mkv").unlink()
    _tree(mp, "after-token")
    _online(monkeypatch, [(_FS_UUID_B, "DATA", mp)], {mp: "SERIAL-AAAA"}, {mp: 1})
    fd.convert(store, cfg)

    summary = _summary(store, "disk-a")
    assert summary.metadata.get("reformat_detected") == dt.date.today().isoformat()
    assert summary.metadata.get("fs_uuid") == _FS_UUID_B
    assert "reformat" in summary.content.lower()


def test_reformat_full_relist_drops_shards_of_the_old_filesystem(tmp_path: Path, monkeypatch):
    mp = tmp_path / "a1"
    _tree(mp, "old-a-token", subdir="GroupA")
    _tree(mp, "old-b-token", subdir="GroupB")
    _online(monkeypatch, [(_FS_UUID_A, "DATA", mp)], {mp: "SERIAL-AAAA"}, {mp: 1})
    store = tmp_path / "store"
    cfg = {"drives": [{"id": "disk-a",
                       "mount": {"serial": "SERIAL-AAAA", "partition": 1}}]}
    fd.convert(store, cfg)
    shard_dir = store / "inventory" / "find-dump" / "disk-a"
    assert sorted(p.name for p in shard_dir.glob("*.md")) == ["0000.md", "0001.md"]

    # Reformatted: one group only, so the second shard has no content behind it any more.
    for stale in (mp / "GroupA" / "old-a-token.mkv", mp / "GroupB" / "old-b-token.mkv"):
        stale.unlink()
    (mp / "GroupB").rmdir()
    _tree(mp, "new-token", subdir="GroupA")
    _online(monkeypatch, [(_FS_UUID_B, "DATA", mp)], {mp: "SERIAL-AAAA"}, {mp: 1})
    fd.convert(store, cfg)

    assert sorted(p.name for p in shard_dir.glob("*.md")) == ["0000.md"]
    assert "new-token" in (shard_dir / "0000.md").read_text(encoding="utf-8")
    assert "old-b-token" not in (shard_dir / "0000.md").read_text(encoding="utf-8")


def test_same_fs_uuid_resweep_stays_a_git_no_op(tmp_path: Path, monkeypatch):
    mp = _tree(tmp_path / "a1", "token")
    _online(monkeypatch, [(_FS_UUID_A, "DATA", mp)], {mp: "SERIAL-AAAA"}, {mp: 1})
    store = tmp_path / "store"
    cfg = _fd_cfg("disk-a", serial="SERIAL-AAAA", partition=1)
    fd.convert(store, cfg)

    assert fd.convert(store, cfg) == []
    assert "reformat_detected" not in _summary(store, "disk-a").metadata


def test_reformat_marker_survives_later_unchanged_sweeps(tmp_path: Path, monkeypatch):
    mp = _tree(tmp_path / "a1", "token")
    _online(monkeypatch, [(_FS_UUID_A, "DATA", mp)], {mp: "SERIAL-AAAA"}, {mp: 1})
    store = tmp_path / "store"
    cfg = _fd_cfg("disk-a", serial="SERIAL-AAAA", partition=1)
    fd.convert(store, cfg)
    _online(monkeypatch, [(_FS_UUID_B, "DATA", mp)], {mp: "SERIAL-AAAA"}, {mp: 1})
    fd.convert(store, cfg)

    # A third, unchanged sweep must keep the marker AND stay a no-op.
    assert fd.convert(store, cfg) == []
    assert _summary(store, "disk-a").metadata.get("reformat_detected") == dt.date.today().isoformat()


# ── acceptance 4: the two plugins link by (serial, partition) ───────────────


_DRIVE_RECORD = {
    "id": "media-aaaa",
    "label": "Example Media Drive",
    "serial": "SERIAL-AAAA",
    "partition": 1,
}


def _sweep(store: Path, monkeypatch, tmp_path: Path, *, partition: int = 1) -> list[Path]:
    mp = _tree(tmp_path / "a1", "token")
    _online(monkeypatch, [(_FS_UUID_A, "DATA", mp)], {mp: "SERIAL-AAAA"}, {mp: partition})
    return fd.convert(store, _fd_cfg("disk-a", serial="SERIAL-AAAA", partition=partition))


def test_drive_md_links_to_the_matching_finddump_summary(tmp_path: Path, monkeypatch):
    store = tmp_path / "store"
    _sweep(store, monkeypatch, tmp_path)
    _convert_manifest(store, {"drives": [_DRIVE_RECORD]})

    row = _row(_drive_body(store, "media-aaaa"), "Content index")
    assert "inventory/find-dump/disk-a.md" in row


def test_finddump_summary_links_back_to_the_drive_record(tmp_path: Path, monkeypatch):
    store = tmp_path / "store"
    _convert_manifest(store, {"drives": [_DRIVE_RECORD]})
    _sweep(store, monkeypatch, tmp_path)

    assert "inventory/drives/media-aaaa.md" in _summary(store, "disk-a").content


def test_link_resolves_in_either_order_and_reruns_are_no_ops(tmp_path: Path, monkeypatch):
    store = tmp_path / "store"
    # inventory first (nothing to link to yet), then finddump, then inventory again.
    _convert_manifest(store, {"drives": [_DRIVE_RECORD]})
    _sweep(store, monkeypatch, tmp_path)
    _convert_manifest(store, {"drives": [_DRIVE_RECORD]})

    assert "inventory/find-dump/disk-a.md" in _row(
        _drive_body(store, "media-aaaa"), "Content index"
    )
    assert "inventory/drives/media-aaaa.md" in _summary(store, "disk-a").content

    # Both sides are now resolved: another run of either plugin changes nothing.
    assert _convert_manifest(store, {"drives": [_DRIVE_RECORD]}) == []
    assert _sweep(store, monkeypatch, tmp_path) == []


def test_no_link_when_the_partition_differs(tmp_path: Path, monkeypatch):
    # Both sides get a turn with the other's files already in the store, so an absent
    # link really is the identity mismatch and not an ordering artefact.
    store = tmp_path / "store"
    _convert_manifest(store, {"drives": [_DRIVE_RECORD]})  # partition 1
    _sweep(store, monkeypatch, tmp_path, partition=2)
    _convert_manifest(store, {"drives": [_DRIVE_RECORD]})

    assert "Content index" not in _drive_body(store, "media-aaaa")
    assert "inventory/drives/" not in _summary(store, "disk-a").content


def test_no_link_for_a_drive_without_a_hardware_serial(tmp_path: Path, monkeypatch):
    store = tmp_path / "store"
    _convert_manifest(store, {"drives": [{"id": "unknown-one", "label": "No Serial"}]})
    _sweep(store, monkeypatch, tmp_path)
    _convert_manifest(store, {"drives": [{"id": "unknown-one", "label": "No Serial"}]})

    assert "Content index" not in _drive_body(store, "unknown-one")
    assert "inventory/drives/" not in _summary(store, "disk-a").content
