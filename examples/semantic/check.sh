#!/bin/sh
set -eu
here=$(CDPATH= cd "$(dirname "$0")" && pwd)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
case "$(basename "$1")" in
    BookingTest.java|BookingCallsTest.java) test=$(basename "$1" .java); class=Booking; failure=FALSE_CONFLICT ;;
    PriceTest.java) test=PriceTest; class=Prices; failure=DUPLICATE_PRICE ;;
    RouteTest.java) test=RouteTest; class=Routes; failure=REVERSED_KEY ;;
    *) exit 1 ;;
esac
javac -encoding UTF-8 -proc:none -d "$work" "$here/$class.java" "$1"
if java -cp "$work" "$test" >"$work/log" 2>&1; then exit 1; fi
grep -Fq "java.lang.AssertionError: $failure " "$work/log"
grep -Fq "at $class.verify" "$work/log"
