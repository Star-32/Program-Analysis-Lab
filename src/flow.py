"""Intraprocedural slicing on the CFG emitted by Ast.java. All edits require replay."""
from collections import defaultdict, deque
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Point:
    start: int
    end: int
    parent: int
    successors: tuple
    defines: str
    copy: str
    uses: frozenset
    tags: frozenset


EXIT = Point(0, 0, -1, (), "", "", frozenset(), frozenset())


@dataclass
class Method:
    name: str
    entry: int
    points: list = field(default_factory=lambda: [EXIT])

    def append(self, fields, offsets):
        start, end, parent, successors, name, copy, reads, tags = fields
        self.points.append(Point(
            offsets[int(start)], offsets[int(end)], int(parent),
            tuple(map(int, successors.split(","))), name, copy,
            frozenset(filter(None, reads.split(","))), frozenset(filter(None, tags.split(",")))))


def bits(mask):
    while mask:
        bit = mask & -mask
        yield bit.bit_length() - 1
        mask ^= bit


def points_to(points):
    """Allocation sites and inclusion constraints for direct reference copies."""
    targets = defaultdict(set)
    copies = defaultdict(set)
    declared = {p.defines for p in points if "decl" in p.tags}
    for i, p in enumerate(points):
        if "alloc" in p.tags:
            targets[p.defines].add(i)
        if p.copy:
            copies[p.copy].add(p.defines)
        # Unresolved names (parameters, fields) may denote the same external object.
        for name in p.uses - declared:
            targets[name].add(0)
    queue = deque(targets)
    while queue:
        source = queue.popleft()
        for dest in copies[source]:
            if not targets[source] <= targets[dest]:
                targets[dest].update(targets[source])
                queue.append(dest)
    return targets


def data_dependencies(points, entry):
    """Forward may-reaching definitions. Separate scalar and heap bit ranges."""
    count = len(points)
    targets = points_to(points)
    definitions = defaultdict(int)
    writers = defaultdict(int)
    objects = [set() for _ in points]
    for i, p in enumerate(points):
        if p.defines:
            definitions[p.defines] |= 1 << i
        for name in p.uses:
            objects[i].update(targets.get(name, ()))
        if "effect" in p.tags:
            for obj in objects[i]:
                writers[obj] |= 1 << (count + i)

    # A local assignment overwrites earlier definitions. A possible mutation
    # may touch only part of an object, so retain earlier heap definitions.
    incoming = [0] * count
    outgoing = [None] * count
    work = deque([entry])
    while work:
        i = work.popleft()
        p = points[i]
        facts = incoming[i]
        if p.defines:
            facts = (facts & ~definitions[p.defines]) | (1 << i)
        if "effect" in p.tags and objects[i]:
            facts |= 1 << (count + i)
        if outgoing[i] == facts:
            continue
        outgoing[i] = facts
        for j in p.successors:
            joined = incoming[j] | facts
            if outgoing[j] is None or incoming[j] != joined:
                incoming[j] = joined
                work.append(j)

    # Keep dense dependency sets as bitsets, particularly for long call sequences.
    deps = [0] * count
    scalar_mask = (1 << count) - 1
    for i, p in enumerate(points):
        uses = 0
        for var in p.uses:
            uses |= definitions[var]
        for obj in objects[i]:
            uses |= writers[obj]
        relevant = incoming[i] & uses
        deps[i] = (relevant & scalar_mask) | (relevant >> count)
    return deps


def control_dependencies(points):
    """Postdominator fixed point and control dependence for branch edges."""
    pred = [[] for _ in points]
    for i, p in enumerate(points):
        for j in p.successors:
            pred[j].append(i)
    post = [(1 << len(points)) - 1] * len(points)
    post[0] = 1
    work = deque(range(1, len(points)))
    while work:
        i = work.popleft()
        first, *rest = points[i].successors
        common = post[first]
        for j in rest:
            common &= post[j]
        updated = (1 << i) | common
        if post[i] != updated:
            post[i] = updated
            work.extend(pred[i])
    deps = [set() for _ in points]
    for i, p in enumerate(points):
        if len(p.successors) > 1:
            for j in p.successors:
                for k in bits(post[j] & ~post[i]):
                    deps[k].add(i)
    return deps


def slice_spans(method):
    """Yield batches of non-overlapping statements outside the backward slice."""
    points = method.points
    roots = {i for i, p in enumerate(points) if "root" in p.tags}
    calls = {i for i, p in enumerate(points) if "call" in p.tags}
    if not roots and not calls:
        return

    data = data_dependencies(points, method.entry)
    control = control_dependencies(points)
    decl = {p.defines: i for i, p in enumerate(points) if "decl" in p.tags}
    for i, p in enumerate(points):
        # A declaration can be required even after its initializer was killed.
        for var in p.uses | {p.defines}:
            if var in decl:
                data[i] |= 1 << decl[var]
        if p.parent >= 0:
            control[i].add(p.parent)
            # Loop headers and unbraced bodies share syntax with their owner.
            if "cut" not in p.tags:
                control[p.parent].add(i)
        if "jump" in p.tags:
            owner = p.parent
            while owner >= 0:
                control[owner].add(i)
                owner = points[owner].parent

    # If the main slice lost a hidden effect, try retaining every direct call.
    previous = None
    for seeds in (roots, roots | calls):
        if not seeds:
            continue
        keep = 0
        # A pending bitset avoids queuing a writer many times on dense heap edges.
        pending = sum(1 << i for i in seeds)
        while pending:
            bit = pending & -pending
            i = bit.bit_length() - 1
            keep |= bit
            pending |= data[i]
            for guard in control[i]:
                pending |= 1 << guard
            pending &= ~keep
        # Do not edit a subtree when deleting its containing statement.
        spans = sorted((p.start, p.end) for i, p in enumerate(points)
                       if "cut" in p.tags and not keep & (1 << i)
                       and (p.parent < 0 or keep & (1 << p.parent)))
        if not spans:
            break
        if spans != previous:
            yield spans
        previous = spans
        if calls <= roots:
            break
