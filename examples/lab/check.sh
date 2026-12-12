#!/bin/sh
set -eu
: "${SA_HANDOUT:?Set SA_HANDOUT to your built sa-labs/handout directory}"
here=$(CDPATH= cd "$(dirname "$0")" && pwd)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
javac -encoding UTF-8 -proc:none -d "$work" \
  "$SA_HANDOUT/benchmark/internal/Benchmark.java" "$1" "$here/Probe.java"
java -cp "$work" benchmark.internal.Probe > "$work/trace"
grep -qx WITNESS "$work/trace"
SA_PROFILE=b1 "$SA_HANDOUT/run_test.sh" "$1" "$work/result.txt"
grep -qx '1: unreachable' "$work/result.txt"
