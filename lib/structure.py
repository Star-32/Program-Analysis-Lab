"""Candidate transformations over javac source spans. No edits to production files."""
import base64
import os
import re
import subprocess
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Node:
    kind: str
    group: int
    start: int
    end: int
    defines: str
    uses: frozenset


class Parser:
    """One javac process per reduction, with parse-only requests for successive inputs."""

    def __enter__(self):
        self.proc = subprocess.Popen(
            ["java", str(Path(__file__).with_name("Ast.java"))],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, encoding="utf-8",
            env={k: v for k, v in os.environ.items() if k != "DEEPSEEK_API_KEY"})
        return self

    def __exit__(self, *_):
        self.proc.stdin.close()
        self.proc.stdout.close()
        self.proc.wait()

    def parse(self, src):
        # javac uses UTF-16 code units, Python uses Unicode code points.
        offsets = [0]
        for pos, ch in enumerate(src):
            if ord(ch) > 0xffff:
                offsets.append(pos)
            offsets.append(pos + 1)
        self.proc.stdin.write(base64.b64encode(src.encode()).decode() + "\n")
        self.proc.stdin.flush()
        nodes = []
        invalid = False
        for row in self.proc.stdout:
            if row == ".\n":
                return None if invalid else nodes
            if row == "ERROR\n":
                invalid = True
                continue
            kind, group, start, end, name, uses = row.rstrip("\n").split("\t")
            nodes.append(Node(kind, int(group), offsets[int(start)], offsets[int(end)],
                              name, frozenset(uses.split(",")) if uses else frozenset()))
        raise RuntimeError("Java parser stopped. Check that java is from JDK 17+.")


def remove_span(src, start, end):
    """Include indentation and newline only for a whole-line deletion."""
    left = src.rfind("\n", 0, start) + 1
    right = src.find("\n", end)
    right = len(src) if right < 0 else right + 1
    if not src[left:start].strip() and not src[end:right].strip():
        return left, right, ""
    return start, end, ""


def edit(src, changes):
    parts = []
    cursor = 0
    for start, end, replacement in sorted(changes):
        if start < cursor or start < 0 or end > len(src) or end <= start:
            return None
        parts.extend([src[cursor:start], replacement])
        cursor = end
    return "".join(parts) + src[cursor:]


def groups(nodes):
    result = defaultdict(list)
    for node in nodes:
        if node.group >= 0:
            result[node.group].append(node)
    return list(result.values())


def slice_candidates(src, nodes):
    # Block-local backward liveness. Treat calls/control flow as roots. This
    # only ranks removals: shadowing, aliases and side effects require replay.
    for block in groups(nodes):
        if block[0].kind != "stmt":
            continue
        live, dead = set(), []
        for stmt in reversed(block):
            if stmt.defines and stmt.defines not in live:
                dead.append(remove_span(src, stmt.start, stmt.end))
            else:
                live.discard(stmt.defines)
                live.update(stmt.uses)
        if dead:
            yield "slice", edit(src, dead)


def array_span(src, block, i, j):
    # Consume one adjacent separator when deleting a run of elements.
    if j < len(block):
        return block[i].start, block[j].start, ""
    if i > 0:
        return block[i - 1].end, block[-1].end, ""
    trailing = re.match(r"\s*,", src[block[-1].end:])
    return block[0].start, block[-1].end + (trailing.end() if trailing else 0), ""


def integer_groups(src, nodes):
    """Group source-identical int literals, never substrings in comments or identifiers."""
    occurrences = defaultdict(list)
    for node in nodes:
        if node.kind == "int" and node.end - node.start > 1:
            occurrences[src[node.start:node.end]].append(node)
    for literal, matches in occurrences.items():
        if len(matches) > 1:
            yield literal, matches


def integer_choices(text):
    return [v for v in ("0", "1", "-1") if len(v) < len(text)]


def shifts(src, nodes):
    """Translate multi-digit decimal inputs together while preserving their differences."""
    items = []
    for n in nodes:
        if n.kind != "int":
            continue
        raw = src[n.start:n.end]
        if re.fullmatch(r"-?[1-9][0-9]{1,9}", raw):
            items.append((n, int(raw)))
    if not items:
        return
    low = min(value for _, value in items)
    high = max(value for _, value in items)
    if low == high:
        return
    for anchor in (0, 1):
        if high - low + anchor > 2147483647:
            continue
        changes = [(n.start, n.end, str(value - low + anchor)) for n, value in items]
        if all(len(v) < end - start for start, end, v in changes):
            yield anchor, changes


def local_candidates(src, nodes, *, include_literals=True):
    yield from slice_candidates(src, nodes)
    blocks = []
    for group in groups(nodes):
        if group[0].kind != "if":
            blocks.append(group)
            continue
        guard = group[0]
        for branch in group[1:]:
            body = src[branch.start:branch.end]
            yield "branch", edit(src, [(guard.start, guard.end, body)])
    blocks.sort(key=len, reverse=True)
    # Coarse to fine chunk deletion. Restart after acceptance to refresh all spans.
    granularity = 1
    while blocks:
        remaining = []
        for block in blocks:
            size = len(block)
            width = (size + granularity - 1) // granularity
            if width > 1:
                remaining.append(block)
            for i in range(0, size, width):
                j = min(i + width, size)
                kind = block[0].kind
                if kind == "array":
                    span = array_span(src, block, i, j)
                else:
                    span = remove_span(src, block[i].start, block[j-1].end)
                yield kind, edit(src, [span])
        granularity *= 2
        blocks = remaining
    if not include_literals:
        return
    for _, changes in shifts(src, nodes):
        yield "shift", edit(src, changes)
    # Try one atomic change for all matching literals before individual edits.
    for literal, matches in integer_groups(src, nodes):
        for value in integer_choices(literal):
            yield "linked", edit(src, [(n.start, n.end, value) for n in matches])
    for node in nodes:
        if node.kind == "int":
            for value in integer_choices(src[node.start:node.end]):
                yield "integer", edit(src, [(node.start, node.end, value)])
