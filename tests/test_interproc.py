"""Inspect summaries and proposed Java edits without relying on the oracle."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from structure import Parser, local_candidates


class InterprocTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.parser = Parser().__enter__()
        cls.addClassCleanup(cls.parser.__exit__)

    def analyze(self, helpers, body):
        self.src = ("class T { /* 🍎 */ " + helpers +
                    " void test(int x, int y) { " + body + " } }")
        self.tree = self.parser.parse(self.src)
        self.calls = self.tree.calls
        return [text for a, b, text in self.calls.replacements()]

    def test_contexts_and_cache_rebind_formals(self):
        values = self.analyze("""
            static int pick(int mode, int a, int b) {
                if (mode == 0) return a;
                return b;
            }
            static int outer(int m, int a, int b) {
                int index = m - 1;
                return pick(index, a, b);
            }
        """, "use(outer(1,x,y), T.outer(2,x,y), outer(1,y,x));")
        self.assertEqual(values, ["x", "y", "y"])
        self.assertEqual(len([k for k in self.calls.cache if k[0] == "outer"]), 2)
        candidates = local_candidates(self.src, self.tree)
        label, result = next(candidates)
        self.assertEqual(label, "specialize")
        self.assertIn("use(x, y, y)", result)
        self.assertIn("use(x, T.outer(2,x,y), outer(1,y,x))", next(candidates)[1])

    def test_refined_edge_propagates_into_callee(self):
        values = self.analyze("""
            static int sign(int n) { return n > 0 ? 1 : 0; }
            static int range(int n) {
                if (n <= 0) return 1;
                return sign(n);
            }
        """, "use(range(x), sign(x));")
        self.assertEqual(values, ["1"])

    def test_constant_on_left_and_impossible_edges(self):
        values = self.analyze("""
            static int f(int n) {
                if (0 > n) return 4;
                if (n != 0) return 4;
                return n + 4;
            }
            static int g(int n) { return n >= -2147483648 ? 2 : external(); }
        """, "use(f(x), g(y));")
        self.assertEqual(values, ["4", "2"])

    def test_join_cannot_choose_one_unknown_branch(self):
        values = self.analyze("""
            static int f(int n, int a, int b) {
                if (n == 2) { return a; } else { return b; }
            }
            static int g(int n, int a) { return n < 0 ? a : a; }
        """, "use(f(x, 1, 2), f(x, x, y), g(x,y));")
        self.assertEqual(values, ["y"])

    def test_java_integer_semantics_and_nested_calls(self):
        values = self.analyze("""
            static int inc(int n) { return n + 1; }
            static int div(int n, int m) { return n / m; }
            static int rem(int n, int m) { return n % m; }
        """, """use(inc(inc(1)), inc(2147483647), div(-5,2), rem(-5,2),
                      div(-2147483648,-1), div(1,0), div(1,x));""")
        self.assertEqual(values, ["3", "(-2147483648)", "(-2)", "(-1)", "(-2147483648)"])

    def test_do_not_erase_argument_effects_or_exceptions(self):
        self.assertEqual(self.analyze("""
            static int ignore(int n) { return 1; }
            static int mutate(int n) { log(n); return 1; }
            static int loop(int n) { return loop(n); }
            static int field;
        """, """use(ignore(x++), ignore(next()), ignore(5/x), ignore(field),
                    mutate(0), loop(x), Other.ignore(x));"""), [])

    def test_overloads_and_nested_classes(self):
        method = "static int value(int n) { return n; }"
        for extra in ("static int value(long n) { return 42; }", "class Nested {}"):
            self.assertEqual(self.analyze(method + extra, "use(value(2));"), [])

    def test_reachable_methods_references_and_dead_cycle(self):
        self.analyze("""
            private static int root(int n) { return child(n); }
            private static int child(int n) { return n; }
            private static int left(int n) { return right(n); }
            private static int right(int n) { return left(n); }
            static int api(int n) { return n; }
        """, "java.util.function.IntUnaryOperator op = T::root;")
        label, result = next(local_candidates(self.src, self.tree))
        self.assertEqual(label, "dead-fn")
        for name in ("left", "right"):
            self.assertNotIn(name, result)
        for name in ("root", "child", "api"):
            self.assertIn("int " + name, result)

    def test_unsupported_body_preserves_its_edges(self):
        self.analyze("""
            private static int write(int x) { log(x); return child(x); }
            private static int child(int x) { return x; }
        """, "use(write(x));")
        self.assertEqual(self.calls.dead(), [])
