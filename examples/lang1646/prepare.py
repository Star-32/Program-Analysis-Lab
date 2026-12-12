"""Fetch immutable inputs, build two versions of NumberUtils, extract one JUnit test."""
from hashlib import sha256
from pathlib import Path
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
WORK = HERE / ".shrinklab"
CACHE = WORK / "cache"
BEFORE = "0cfc31b98778767cb2f8db93bc2f488abe058e2e"
AFTER = "a2b2b35ac3b969686c647e57f5ca3bacc63f2c56"
GIT = "https://raw.githubusercontent.com/apache/commons-lang"
MAVEN = "https://repo.maven.apache.org/maven2"
PACKAGE = "org/apache/commons/lang3/math"

FILES = {
    "before/NumberUtils.java": (
        f"{GIT}/{BEFORE}/src/main/java/{PACKAGE}/NumberUtils.java",
        "22c50743af59e70a8d1361a2fbbf0581c5b3e266a15d4da9c50d7f73a5a34a00"),
    "after/NumberUtils.java": (
        f"{GIT}/{AFTER}/src/main/java/{PACKAGE}/NumberUtils.java",
        "e393b0fa3a4cadbfd97369065c308b1cc9dfd145309caf8f37212c90dd5afe3f"),
    "test/NumberUtilsTest.java": (
        f"{GIT}/{AFTER}/src/test/java/{PACKAGE}/NumberUtilsTest.java",
        "5bd91b7db11bc0590d56e00d2f86d82610a647ef4052b6ae21b6fe13a5cb7ca0"),
    "lang-3.13.0.jar": (
        f"{MAVEN}/org/apache/commons/commons-lang3/3.13.0/commons-lang3-3.13.0.jar",
        "82f528cf718c7a3c2f30fc5bc784e3c6a0a10b17605dadb9e16c82ede11e6064"),
    "junit.jar": (
        f"{MAVEN}/org/junit/platform/junit-platform-console-standalone/1.10.2/"
        "junit-platform-console-standalone-1.10.2.jar",
        "a1de557821293ce903c213c694165fff532cf92081bac4238b9e05b35f04f43f"),
}


def fetch(name, url, digest):
    dest = CACHE / name
    if dest.exists() and sha256(dest.read_bytes()).hexdigest() == digest:
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    print("Downloading", name, flush=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        file = Path(tmp) / "download"
        subprocess.run(["curl", "-fsSL", "--retry", "2", "--max-time", "60",
                        "--output", file, url], check=True)
        if sha256(file.read_bytes()).hexdigest() != digest:
            raise ValueError(f"SHA-256 mismatch for {name}")
        file.replace(dest)


def extract(source):
    # Line numbers refer only to the verified upstream blob. Keep both methods'
    # executable lines verbatim. Exclude blank lines and full-line comments.
    lines = source.splitlines()
    selected = [17, 19, 32, 37, *range(680, 725)]
    code = [lines[i-1] for i in selected if lines[i-1].strip()
            and not lines[i-1].lstrip().startswith("//")]
    return "\n".join(code + ["}", ""])


def main():
    for name, (url, digest) in FILES.items():
        fetch(name, url, digest)
    for dest, src in (("before", CACHE / "before/NumberUtils.java"),
                      ("after", CACHE / "after/NumberUtils.java"),
                      ("runner", HERE / "Check.java")):
        subprocess.run(["javac", "-encoding", "UTF-8", "-proc:none", "-cp",
                        f"{CACHE}/junit.jar:{CACHE}/lang-3.13.0.jar", "-d", CACHE / dest, src],
                       check=True)
    original = CACHE / "test/NumberUtilsTest.java"
    fixture = WORK / "input/NumberUtilsTest.java"
    fixture.parent.mkdir(parents=True, exist_ok=True)
    fixture.write_text(extract(original.read_text(encoding="utf-8")), encoding="utf-8")
    for test in (original, fixture):
        print("Checking", test.relative_to(HERE), flush=True)
        subprocess.run([HERE / "check.sh", test], check=True)


if __name__ == "__main__":
    main()
