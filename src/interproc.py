"""Value-context summaries for small, side-effect-free Java int helper paths."""
from collections import defaultdict
from dataclasses import dataclass
import json

MIN, MAX = -(1 << 31), (1 << 31) - 1


class Unknown(Exception):
    """A call cannot safely be evaluated in our language subset."""


@dataclass(frozen=True)
class Value:
    lo: int = MIN
    hi: int = MAX
    # Inside a summary this is a formal index. At a site it is a caller name.
    origin: object = None

    def join(self, other):
        return Value(min(self.lo, other.lo), max(self.hi, other.hi),
                     self.origin if self.origin == other.origin else None)


def constant(n):
    n = (n - MIN) % (1 << 32) + MIN
    return Value(n, n)


def arithmetic(op, x, y):
    if op in ("DIVIDE", "REMAINDER") and y.lo <= 0 <= y.hi:
        raise Unknown
    if op not in ("PLUS", "MINUS", "MULTIPLY", "DIVIDE", "REMAINDER"):
        raise Unknown
    if x.lo != x.hi or y.lo != y.hi:
        return Value()
    a, b = x.lo, y.lo
    if op == "PLUS":
        return constant(a + b)
    if op == "MINUS":
        return constant(a - b)
    if op == "MULTIPLY":
        return constant(a * b)
    # Java truncates toward zero, including when exactly one operand is negative.
    q = abs(a) // abs(b) * (-1 if (a < 0) != (b < 0) else 1)
    return constant(q if op == "DIVIDE" else a - q * b)


# Normalize the comparison first, then intersect each edge with a single interval.
COMPARE = {"LESS_THAN": "<", "LESS_THAN_EQUAL": "<=", "GREATER_THAN": ">",
           "GREATER_THAN_EQUAL": ">=", "EQUAL_TO": "==", "NOT_EQUAL_TO": "!="}
REVERSE = {"<": ">", "<=": ">=", ">": "<", ">=": "<=", "==": "==", "!=": "!="}
NEGATE = {"<": ">=", "<=": ">", ">": "<=", ">=": "<", "==": "!=", "!=": "=="}


def narrow(value, op, n):
    lo, hi = value.lo, value.hi
    if op in ("<", "<="):
        hi = min(hi, n - int(op == "<"))
    elif op in (">", ">="):
        lo = max(lo, n + int(op == ">"))
    elif op == "==":
        lo, hi = max(lo, n), min(hi, n)
    else:
        # One interval can only exclude an endpoint.
        lo, hi = lo + int(lo == n), hi - int(hi == n)
    if lo <= hi:
        return Value(lo, hi, value.origin)


class Analysis:
    def __init__(self):
        self.helpers = {}
        self.edges = defaultdict(set)
        self.sites = []
        self.cache = {}
        self.active = set()

    def read(self, kind, fields, offsets):
        if kind == "edge":
            self.edges[fields[0]].add(fields[1])
            return
        try:
            code = json.loads(fields[-1])
        except RecursionError:
            # Keep call-graph edges even for excessively nested expressions.
            code = None
        if kind == "helper":
            name, a, b, params, _ = fields
            self.helpers[name] = (offsets[int(a)], offsets[int(b)],
                                  params.split(",") if params else [], code)
        else:
            a, b, names, _ = fields
            self.sites.append((offsets[int(a)], offsets[int(b)], names.split(",") if names else [], code))

    def dead(self):
        # Calls outside the private helper set (including initializers) are roots.
        live = set()
        pending = list(self.edges[""])
        while pending:
            name = pending.pop()
            if name not in live:
                live.add(name)
                pending.extend(self.edges[name])
        return [(a, b) for name, (a, b, _, _) in self.helpers.items() if name not in live]

    def call(self, name, args):
        key = name, tuple((v.lo, v.hi) for v in args)
        if key not in self.cache:
            _, _, params, body = self.helpers[name]
            if (len(params) != len(args) or name in self.active or
                    len(self.active) >= 16 or len(self.cache) >= 256):
                raise Unknown
            env = {p: Value(v.lo, v.hi, i) for i, (p, v) in enumerate(zip(params, args))}
            self.active.add(name)
            try:
                self.cache[key] = self.evaluate(body, env)
            finally:
                self.active.remove(name)
        result = self.cache[key]
        # Map the formal back to this call, even on a cache hit.
        origin = None if result.origin is None else args[result.origin].origin
        return Value(result.lo, result.hi, origin)

    def evaluate(self, node, env):
        if node is None:
            raise Unknown
        if isinstance(node, int):
            return constant(node)
        if isinstance(node, str):
            if node not in env:
                raise Unknown
            return env[node]
        op, *parts = node
        if op == "call":
            args = [self.evaluate(arg, env) for arg in parts[1:]]
            return self.call(parts[0], args)
        if op == "let":
            name, expr, rest = parts
            return self.evaluate(rest, {**env, name: self.evaluate(expr, env)})
        if op == "if":
            cond, yes, no = parts
            if not isinstance(cond, list) or cond[0] not in COMPARE:
                raise Unknown
            comparison, left, right = cond
            relation = COMPARE[comparison]
            x, y = self.evaluate(left, env), self.evaluate(right, env)
            if y.lo != y.hi:
                if x.lo != x.hi:
                    raise Unknown
                x, y, left, relation = y, x, right, REVERSE[relation]
            out = None
            for edge, branch in ((relation, yes), (NEGATE[relation], no)):
                refined = narrow(x, edge, y.lo)
                if refined is None:
                    continue
                state = {**env, left: refined} if isinstance(left, str) else env
                v = self.evaluate(branch, state)
                out = v if out is None else out.join(v)
            return out
        left, right = parts
        return arithmetic(op, self.evaluate(left, env), self.evaluate(right, env))

    def replacements(self):
        # The scanner emits enclosing calls first. Prefer an outer replacement,
        # but still try nested calls if the enclosing expression is unknown.
        end = -1
        for a, b, names, expr in self.sites:
            if a < end:
                continue
            try:
                value = self.evaluate(expr, {n: Value(origin=n) for n in names})
            except (Unknown, RecursionError):
                continue
            if value.lo == value.hi:
                # Parenthesize negatives so that x-f() cannot become x--1.
                text = str(value.lo) if value.lo >= 0 else f"({value.lo})"
            elif value.origin is not None:
                text = value.origin
            else:
                continue
            if len(text) < b - a:
                yield a, b, text
                end = b
