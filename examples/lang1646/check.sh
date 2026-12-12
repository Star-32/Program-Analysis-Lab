#!/bin/sh
set -eu
here=$(CDPATH= cd "$(dirname "$0")" && pwd)
cache="$here/.shrinklab/cache"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
libs="$cache/junit.jar:$cache/lang-3.13.0.jar"
javac -encoding UTF-8 -proc:none -cp "$libs" -d "$work" "$1"
for rev in before after; do
    java -cp "$cache/runner:$cache/$rev:$work:$libs" Check "$cache/$rev" "$rev"
done
