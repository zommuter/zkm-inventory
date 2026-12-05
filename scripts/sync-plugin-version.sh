#!/usr/bin/env bash
# Re-stamp the four copies of the plugin version from pyproject.toml (id:8276ed).
#
# pyproject.toml's [project] version is the single truth. This script is the ONLY writer of
# its copies: both `version:` lines in plugin.yaml and the PLUGIN_VERSION constants in
# convert.py and finddump.py. It never writes pyproject.toml.
#
# Targets resolve from this script's own location, not the caller's cwd (a relay
# `release_hook` runs from wherever the integrator is). stdout is exactly the repo-relative
# paths it changed, one per line (release_hook contract); a tree already in lockstep prints
# nothing. An unreadable version is a loud non-zero failure.
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
pyproject="$root/pyproject.toml"

[ -f "$pyproject" ] || { echo "sync-plugin-version: $pyproject not found" >&2; exit 1; }

version="$(awk '
  /^\[/ { in_project = ($0 == "[project]"); next }
  in_project && /^version[[:space:]]*=/ {
    v = $0
    sub(/^version[[:space:]]*=[[:space:]]*"/, "", v)
    sub(/".*$/, "", v)
    print v
    exit
  }
' "$pyproject")"

if [ -z "$version" ]; then
  echo "sync-plugin-version: no [project] version found in $pyproject" >&2
  exit 1
fi

# restamp <relpath> <sed-expression>: rewrite in place only when the result differs.
restamp() {
  local rel="$1" expr="$2" file="$root/$1" tmp
  [ -f "$file" ] || { echo "sync-plugin-version: $file not found" >&2; exit 1; }
  tmp="$(mktemp)"
  sed -E "$expr" "$file" >"$tmp"
  if ! cmp -s "$file" "$tmp"; then
    cat "$tmp" >"$file" # cat, not mv: keeps the file's mode and ownership
    echo "$rel"
  fi
  rm -- "$tmp"
}

restamp plugin.yaml "s/^version:.*\$/version: $version/"
restamp convert.py "s/^PLUGIN_VERSION = \".*\"/PLUGIN_VERSION = \"$version\"/"
restamp finddump.py "s/^PLUGIN_VERSION = \".*\"/PLUGIN_VERSION = \"$version\"/"
