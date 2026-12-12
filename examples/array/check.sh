#!/bin/sh
set -eu
here=$(CDPATH= cd "$(dirname "$0")" && pwd)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
javac -encoding UTF-8 -proc:none -d "$work" "$here/Search.java" "$1"
if java -cp "$work" SearchTest >"$work/log" 2>&1; then exit 1; fi
grep -qx FIRST_INDEX_MISMATCH "$work/log" && grep -q 'at Search.verify(' "$work/log"
