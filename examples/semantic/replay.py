#!/usr/bin/env python3
"""Recheck recorded inputs and model plans with javac and the original Oracle. No API."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "lib"))
from model import apply_plans, build_menu
from structure import Parser


def run_local(source, dest):
    result = subprocess.run([str(ROOT / "shrinklab"), str(source), "--oracle", str(HERE / "check.sh"),
                             "--max-checks", "250", "-o", str(dest)],
                            check=True, capture_output=True, text=True, timeout=300)
    if "budget reached" in result.stdout:
        raise RuntimeError("Validation budget exhausted")
    return dest.read_text()


def replay(name, work):
    data = json.loads((HERE / "recordings" / (name + ".json")).read_text())
    src = data["input"]
    filename = name + ".java"
    test = work / filename
    test.write_text(src)
    print(f"{name}: rechecking the local fixed point…", flush=True)
    if run_local(test, work / "local" / filename) != src:
        raise RuntimeError("Local rules now reduce this example. Refresh the evidence.")
    with Parser() as parser:
        menu = build_menu(src, parser.parse(src))
        for _, proposal in apply_plans(src, *menu, data["plans"]):
            if parser.parse(proposal) is None:
                continue
            test.write_text(proposal)
            if subprocess.run([str(HERE / "check.sh"), str(test)], timeout=30).returncode == 0:
                break
        else:
            raise RuntimeError("No recorded plan reproduced the target failure")
    dest = HERE / ".shrinklab" / "replay" / filename
    final = run_local(test, dest)
    subprocess.run([str(HERE / "check.sh"), str(dest)], check=True, timeout=30)
    if not len(final) <= len(proposal) < len(src):
        raise RuntimeError("No verified gain from recorded plan")
    print(f"{name}: local {len(src)} → recorded plan {len(proposal)} → cleanup {len(final)} chars")
    print(final)


if __name__ == "__main__":
    os.environ.pop("DEEPSEEK_API_KEY", None)
    cli = argparse.ArgumentParser(description=__doc__)
    names = sorted(p.stem for p in (HERE / "recordings").glob("*.json"))
    cli.add_argument("case", nargs="?", choices=names)
    args = cli.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        for test_name in ([args.case] if args.case else names):
            replay(test_name, Path(tmp))
