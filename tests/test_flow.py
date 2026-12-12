"""Check graph facts directly, before the Oracle can mask an analysis error."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
from flow import bits, control_dependencies, data_dependencies, points_to
from structure import Parser, slice_candidates


class FlowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.parser = Parser().__enter__()
        cls.addClassCleanup(cls.parser.__exit__)

    def parse(self, body):
        self.src = "class T { void f(boolean flag, int n) { " + body + " } }"
        self.tree = self.parser.parse(self.src)
        self.method, = self.tree.methods
        self.points = self.method.points
        self.text = [self.src[p.start:p.end] for p in self.points]
        self.data = data_dependencies(self.points, self.method.entry)
        self.control = control_dependencies(self.points)

    def sources(self, stmt):
        return {self.text[i] for i in bits(self.data[self.text.index(stmt)])}

    def successors(self, stmt):
        return {self.text[i] for i in self.points[self.text.index(stmt)].successors}

    def test_branch_join_and_kill(self):
        self.parse("int x = 0; x = 9; if(flag) x = 1; else x = 2; verify(x);")
        self.assertEqual(self.sources("verify(x);"), {"x = 1;", "x = 2;"})
        self.assertEqual(self.control[self.text.index("verify(x);")], set())
        first = next(slice_candidates(self.src, self.tree))[1]
        self.assertIn("int x = 0;", first)
        self.assertNotIn("x = 9;", first)

    def test_early_return_controls_later_check(self):
        self.parse("if(flag) return; verify(n);")
        branch = self.text.index("if(flag) return;")
        self.assertEqual(self.control[self.text.index("verify(n);")], {branch})
        self.assertEqual(self.successors("return;"), {""})

    def test_loop_carried_dependency_and_zero_iterations(self):
        self.parse("int x=0; while(n>0){ x+=n; n--; } verify(x);")
        self.assertEqual(self.sources("verify(x);"), {"x+=n;", "int x=0;"})
        self.assertIn("x+=n;", self.sources("x+=n;"))
        self.assertIn("n--;", self.sources("x+=n;"))

    def test_do_while_runs_once(self):
        self.parse("int x=0; do { x=1; } while(flag); verify(x);")
        self.assertEqual(self.sources("verify(x);"), {"x=1;"})

    def test_for_continue_uses_update_and_break_exits(self):
        self.parse("int z=0; for(int i=0;i<n;i++){ if(flag) continue; "
                   "if(i==7) break; z+=i; } verify(z);")
        self.assertEqual(self.successors("continue;"), {"i++"})
        self.assertEqual(self.successors("break;"), {"verify(z);"})
        self.assertIn("i++", self.sources("z+=i;"))

    def test_alias_chain_field_and_method_writes(self):
        self.parse("Box a=new Box(); Box b=a; Box c=b; Box other=new Box(); "
                   "other.x=2; c.x=3; b.set(7); verify(a.x);")
        pts = points_to(self.points)
        self.assertEqual(pts["a"], pts["c"])
        self.assertTrue(pts["a"].isdisjoint(pts["other"]))
        self.assertEqual(self.sources("verify(a.x);"),
                         {"Box a=new Box();", "c.x=3;", "b.set(7);"})
        first = next(slice_candidates(self.src, self.tree))[1]
        self.assertNotIn("other", first)
        self.assertIn("Box b=a;", first)

    def test_may_alias_across_a_join(self):
        self.parse("int[] a=new int[2]; int[] b=new int[2]; int[] p=a; "
                   "if(flag) p=b; p[1]=n; verify(a[1], b[1]);")
        pts = points_to(self.points)
        self.assertEqual(pts["p"], pts["a"] | pts["b"])
        self.assertIn("p[1]=n;", self.sources("verify(a[1], b[1]);"))

    def test_hidden_call_fallback(self):
        self.parse("int x=3; int noise=1; prepare(x); verify(n);")
        variants = [s for _, s in slice_candidates(self.src, self.tree)]
        self.assertEqual(len(variants), 2)
        self.assertNotIn("prepare", variants[0])
        self.assertIn("prepare(x)", variants[1])
        self.assertNotIn("noise", variants[1])

    def test_dead_nested_region_is_removed_once(self):
        self.parse("int x=0; if(flag){while(x<n){x++;}} verify(n);")
        first = next(slice_candidates(self.src, self.tree))[1]
        self.assertNotIn("while", first)
        self.assertNotIn("if(", first)
        self.assertIn("verify(n)", first)

    def test_unsupported_method_does_not_disable_others(self):
        tree = self.parser.parse("class T { void f(){ try{ run(); } finally { done(); } } "
                                 "void g(){ int k=0; verify(0); } }")
        self.assertEqual([m.name for m in tree.methods], ["g"])
        self.assertTrue(any(n.kind == "stmt" for n in tree))

    def test_duplicate_names_do_not_merge_scopes(self):
        tree = self.parser.parse("class T { void f(){ { int x=2; } { int x=3; check(x); } } }")
        self.assertFalse(tree.methods)
