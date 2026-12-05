"""One version number, five places. Spec for ROADMAP id:8276ed.

# roadmap:8276ed

`pyproject.toml`'s `[project] version` is the single truth. `plugin.yaml`'s two plugin
documents and `convert.PLUGIN_VERSION` / `finddump.PLUGIN_VERSION` are copies of it, because
both converters stamp `processor_version: <PLUGIN_VERSION>` into every document and every
find-dump shard they write, and zkm's plugin registry reads `plugin.yaml`'s `version`
(ARCHITECTURE.md, "One version number, five places (lockstep)").

Nothing kept the copies in lockstep: relay's integrate-time `version-bump.sh` edits
`pyproject.toml` only, so the tree drifted to 0.11.1 vs 0.7.0. These tests are the contract
for the repair: the equality itself, plus `scripts/sync-plugin-version.sh` as the ONLY writer
of the four copies, behaving as a relay `release_hook` must (print every repo-relative path
it changed, one per line, and nothing else).

Authored RED by the 2026-12-05 handoff; the executor makes them pass without editing them.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest
import yaml

_REPO = Path(__file__).resolve().parent.parent
_SYNC_SCRIPT_REL = "scripts/sync-plugin-version.sh"
_COPY_PATHS = ("plugin.yaml", "convert.py", "finddump.py")
_TREE_PATHS = ("pyproject.toml", *_COPY_PATHS)
_CONSTANT_RE = re.compile(r'^PLUGIN_VERSION\s*=\s*"([^"]*)"', re.MULTILINE)


def _pyproject_version(root: Path) -> str:
    return tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))["project"][
        "version"
    ]


def _plugin_yaml_versions(root: Path) -> list[str]:
    docs = [
        doc
        for doc in yaml.safe_load_all((root / "plugin.yaml").read_text(encoding="utf-8"))
        if doc
    ]
    return [str(doc["version"]) for doc in docs]


def _constant_version(root: Path, module: str) -> str:
    match = _CONSTANT_RE.search((root / f"{module}.py").read_text(encoding="utf-8"))
    assert match, f"no PLUGIN_VERSION constant found in {module}.py"
    return match.group(1)


def _all_copies(root: Path) -> dict[str, str]:
    """Every copy of the version in a tree, keyed by a readable site name."""
    yaml_versions = _plugin_yaml_versions(root)
    sites = {f"plugin.yaml[{i}]": v for i, v in enumerate(yaml_versions)}
    sites["convert.PLUGIN_VERSION"] = _constant_version(root, "convert")
    sites["finddump.PLUGIN_VERSION"] = _constant_version(root, "finddump")
    return sites


def _set_version_everywhere(root: Path, version: str) -> None:
    """Force the four copies in a SCRATCH tree to `version` (never the real repo)."""
    assert root != _REPO, "refusing to rewrite the real checkout"
    plugin_yaml = root / "plugin.yaml"
    plugin_yaml.write_text(
        re.sub(
            r"^version:.*$",
            f"version: {version}",
            plugin_yaml.read_text(encoding="utf-8"),
            flags=re.MULTILINE,
        ),
        encoding="utf-8",
    )
    for module in ("convert", "finddump"):
        path = root / f"{module}.py"
        path.write_text(
            _CONSTANT_RE.sub(f'PLUGIN_VERSION = "{version}"', path.read_text(encoding="utf-8")),
            encoding="utf-8",
        )


def _set_pyproject_version(root: Path, version: str) -> None:
    assert root != _REPO, "refusing to rewrite the real checkout"
    path = root / "pyproject.toml"
    path.write_text(
        re.sub(
            r'^version = ".*"$',
            f'version = "{version}"',
            path.read_text(encoding="utf-8"),
            count=1,
            flags=re.MULTILINE,
        ),
        encoding="utf-8",
    )


@pytest.fixture
def scratch_tree(tmp_path: Path) -> Path:
    """A throwaway copy of the four version sites plus the sync script.

    The copy lives at `tmp_path/repo`, and every invocation below runs with `cwd=tmp_path`,
    i.e. OUTSIDE it: the script must resolve its targets from its own location, not from the
    caller's working directory (a `release_hook` is run by the integrator, from wherever).
    """
    root = tmp_path / "repo"
    (root / "scripts").mkdir(parents=True)
    for rel in _TREE_PATHS:
        shutil.copy2(_REPO / rel, root / rel)
    script = _REPO / _SYNC_SCRIPT_REL
    if script.exists():
        shutil.copy2(script, root / _SYNC_SCRIPT_REL)
    return root


def _run_sync(root: Path) -> subprocess.CompletedProcess[str]:
    script = root / _SYNC_SCRIPT_REL
    if not script.exists():
        pytest.fail(
            f"{_SYNC_SCRIPT_REL} does not exist -- it is the deliverable of ROADMAP id:8276ed"
        )
    return subprocess.run(
        [str(script)],
        cwd=root.parent,
        capture_output=True,
        text=True,
        check=False,
    )


# --- clause 1: the tree itself is in lockstep -------------------------------------------


def test_plugin_yaml_documents_match_pyproject_version() -> None:
    expected = _pyproject_version(_REPO)
    versions = _plugin_yaml_versions(_REPO)
    assert len(versions) == 2, "plugin.yaml must still ship exactly two plugin documents"
    assert versions == [expected, expected]


def test_module_plugin_version_constants_match_pyproject_version() -> None:
    expected = _pyproject_version(_REPO)
    import convert
    import finddump

    assert (convert.PLUGIN_VERSION, finddump.PLUGIN_VERSION) == (expected, expected)
    # The source constants too, so a monkeypatch elsewhere cannot make this pass.
    assert _constant_version(_REPO, "convert") == expected
    assert _constant_version(_REPO, "finddump") == expected


def test_no_version_site_is_left_out_of_this_spec() -> None:
    """Four copies, enumerated: a fifth site added later must join them here."""
    assert set(_all_copies(_REPO)) == {
        "plugin.yaml[0]",
        "plugin.yaml[1]",
        "convert.PLUGIN_VERSION",
        "finddump.PLUGIN_VERSION",
    }


# --- clauses 2-5: the sync script is the writer -----------------------------------------


@pytest.mark.parametrize("target", ["9.9.9", "1.0.0", "0.12.3"])
def test_sync_script_rewrites_all_four_copies_from_pyproject(
    scratch_tree: Path, target: str
) -> None:
    """Three distinct targets: a hard-coded single version cannot pass this."""
    _set_pyproject_version(scratch_tree, target)
    _set_version_everywhere(scratch_tree, "0.0.1")

    result = _run_sync(scratch_tree)

    assert result.returncode == 0, result.stderr
    assert set(_all_copies(scratch_tree).values()) == {target}


def test_sync_script_never_writes_pyproject(scratch_tree: Path) -> None:
    _set_pyproject_version(scratch_tree, "9.9.9")
    _set_version_everywhere(scratch_tree, "0.0.1")
    before = (scratch_tree / "pyproject.toml").read_bytes()

    result = _run_sync(scratch_tree)

    assert result.returncode == 0, result.stderr
    assert (scratch_tree / "pyproject.toml").read_bytes() == before
    assert _SYNC_SCRIPT_REL not in result.stdout


def test_sync_script_prints_exactly_the_paths_it_changed(scratch_tree: Path) -> None:
    _set_pyproject_version(scratch_tree, "9.9.9")
    _set_version_everywhere(scratch_tree, "0.0.1")

    result = _run_sync(scratch_tree)

    assert result.returncode == 0, result.stderr
    printed = [line for line in result.stdout.splitlines() if line.strip()]
    assert set(printed) == set(_COPY_PATHS), result.stdout
    assert len(printed) == len(set(printed)), f"a path was printed twice: {printed}"


def test_sync_script_prints_only_the_sites_that_actually_changed(scratch_tree: Path) -> None:
    """One stale site: the other two are already right and must NOT be reported."""
    _set_pyproject_version(scratch_tree, "9.9.9")
    _set_version_everywhere(scratch_tree, "9.9.9")
    stale = scratch_tree / "finddump.py"
    stale.write_text(
        _CONSTANT_RE.sub('PLUGIN_VERSION = "0.0.1"', stale.read_text(encoding="utf-8")),
        encoding="utf-8",
    )

    result = _run_sync(scratch_tree)

    assert result.returncode == 0, result.stderr
    assert [line for line in result.stdout.splitlines() if line.strip()] == ["finddump.py"]
    assert set(_all_copies(scratch_tree).values()) == {"9.9.9"}


def test_sync_script_is_a_clean_no_op_when_already_in_lockstep(scratch_tree: Path) -> None:
    _set_pyproject_version(scratch_tree, "9.9.9")
    _set_version_everywhere(scratch_tree, "9.9.9")
    before = {rel: (scratch_tree / rel).read_bytes() for rel in _TREE_PATHS}

    result = _run_sync(scratch_tree)

    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "", f"a no-op must print nothing: {result.stdout!r}"
    assert {rel: (scratch_tree / rel).read_bytes() for rel in _TREE_PATHS} == before


def test_sync_script_fails_loudly_when_pyproject_has_no_version(scratch_tree: Path) -> None:
    """No readable version is a loud failure, never a silent skip or an empty write."""
    path = scratch_tree / "pyproject.toml"
    path.write_text(
        re.sub(r'^version = ".*"$\n', "", path.read_text(encoding="utf-8"), flags=re.MULTILINE),
        encoding="utf-8",
    )
    _set_version_everywhere(scratch_tree, "0.0.1")
    before = {rel: (scratch_tree / rel).read_bytes() for rel in _COPY_PATHS}

    result = _run_sync(scratch_tree)

    assert result.returncode != 0, "a missing version must not exit 0"
    assert "pyproject.toml" in result.stderr
    assert {rel: (scratch_tree / rel).read_bytes() for rel in _COPY_PATHS} == before


def test_sync_script_is_executable() -> None:
    script = _REPO / _SYNC_SCRIPT_REL
    assert script.exists(), f"{_SYNC_SCRIPT_REL} is the deliverable of ROADMAP id:8276ed"
    assert script.stat().st_mode & 0o111, f"{_SYNC_SCRIPT_REL} must be executable"


def test_sync_script_rewrites_both_plugin_yaml_documents(scratch_tree: Path) -> None:
    """A regex that stops at the first match would leave the second plugin at 0.0.1."""
    _set_pyproject_version(scratch_tree, "9.9.9")
    _set_version_everywhere(scratch_tree, "0.0.1")

    result = _run_sync(scratch_tree)

    assert result.returncode == 0, result.stderr
    assert _plugin_yaml_versions(scratch_tree) == ["9.9.9", "9.9.9"]


def test_scratch_tree_fixture_cannot_touch_the_real_checkout(tmp_path: Path) -> None:
    """Guard on this spec's own helpers: they refuse to rewrite the checkout."""
    with pytest.raises(AssertionError):
        _set_version_everywhere(_REPO, "0.0.1")
    with pytest.raises(AssertionError):
        _set_pyproject_version(_REPO, "0.0.1")
    assert sys.version_info >= (3, 11), "tomllib needs 3.11+"
    assert tmp_path.is_dir()
