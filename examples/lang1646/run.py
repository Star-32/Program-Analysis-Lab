"""Reproduce LANG-1646 with pinned inputs and a recorded model response."""
import json
import os
import subprocess
import sys
from hashlib import sha256

from prepare import HERE, WORK, main as prepare

ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "lib"))
from model import apply_plans, build_menu
from structure import Parser

NAME = "NumberUtilsTest.java"


def reduce(test, stage):
    dest = WORK / stage / NAME
    subprocess.run([ROOT / "shrinklab", test, "--oracle", HERE / "check.sh",
                    "--max-checks", "220", "--timeout", "30", "-o", dest],
                   check=True, timeout=900)
    return dest


def replay(local):
    record = json.loads((HERE / "recording.json").read_text())
    if sha256(local.read_bytes()).hexdigest() != record["source_sha256"]:
        raise RuntimeError("Local reduction changed. Do not apply stale node IDs.")
    src = local.read_text(encoding="utf-8")
    model_test = WORK / "proposal" / NAME
    model_test.parent.mkdir(exist_ok=True)
    with Parser() as parser:
        menu = build_menu(src, parser.parse(src))
        for _, candidate in apply_plans(src, *menu, record["plans"]):
            if parser.parse(candidate) is None:
                continue
            model_test.write_text(candidate, encoding="utf-8")
            trial = subprocess.run([HERE / "check.sh", model_test], capture_output=True, timeout=30)
            if trial.returncode == 0:
                print(f"Accepted recorded edit: {len(src)} → {len(candidate)} chars", flush=True)
                return model_test
            print(f"Rejected recorded edit: {len(candidate)} chars", flush=True)
    raise RuntimeError("No recorded plan preserved the original failure")


def main():
    os.environ.pop("DEEPSEEK_API_KEY", None)
    prepare()
    original = WORK / "input" / NAME
    local = reduce(original, "local")
    proposal = replay(local)
    result = reduce(proposal, "result")
    subprocess.run([HERE / "check.sh", result], check=True, timeout=30)
    sizes = [len(p.read_text(encoding="utf-8")) for p in (original, local, proposal, result)]
    if not sizes[0] > sizes[1] > sizes[2] > sizes[3]:
        raise RuntimeError(f"Expected reductions at each stage, got {sizes}")
    print("Verified LANG-1646:", " → ".join(map(str, sizes)), "chars")
    print(result.read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()
