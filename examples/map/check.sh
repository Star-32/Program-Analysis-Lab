#!/bin/sh
set -eu
here=$(CDPATH= cd "$(dirname "$0")" && pwd)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
javac -encoding UTF-8 -proc:none -d "$work" "$here/TinyMap.java" "$1"
if java -cp "$work" MapTest >"$work/log" 2>&1; then exit 1; fi
grep -qx UNRELATED_KEY_LOST "$work/log" && grep -q 'at TinyMap.checkAgainstReference(' "$work/log"
