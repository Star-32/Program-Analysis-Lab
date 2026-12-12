"""Input synthesis can change data but cannot supply Java statements."""
import json
import sys
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
from structure import Parser, local_candidates
from model import model_candidates


class TextEdits(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.parser = Parser().__enter__()
        cls.addClassCleanup(cls.parser.__exit__)

    def test_only_local_strings_are_exposed(self):
        src = '''class T {
          String field = "fixture";
          void f() {
            String x = build(123, 456);
            System.out.println("unchanged");
            verify("expected", x);
          }
        }'''
        nodes = self.parser.parse(src)
        options = {str(i) for i, n in enumerate(nodes) if n.kind == "text"}
        self.assertEqual(len(options), 1)
        key, = options
        plans = [{"strings": {key: "A>B"}}]
        with patch("model.request_plan", return_value=plans) as request:
            self.assertEqual(list(model_candidates(src, nodes, "mock")),
                             [("llm-text", src.replace("build(123, 456)", '"A>B"'))])
            self.assertTrue(request.call_args.kwargs["text_mode"])
            prompt = json.loads(request.call_args.args[0])
            self.assertEqual(set(prompt["text_inputs"]), options)

    def test_values_cannot_escape_literal(self):
        src = 'class T { void f(){ String x = buildVeryLongExampleInputForString(); check(x); } }'
        nodes = self.parser.parse(src)
        key = str(next(i for i, n in enumerate(nodes) if n.kind == "text"))
        value = '"; other(); //'
        with patch("model.request_plan", return_value=[{"strings": {key: value}}]):
            (_, reduced), = model_candidates(src, nodes, "mock")
        parsed = self.parser.parse(reduced)
        self.assertIn(json.dumps(value), reduced)
        self.assertEqual(sum(n.kind == "stmt" for n in parsed), 2)

    def test_invalid_plans_are_not_applied_even_partially(self):
        src = 'class T { void f(){ String x = "abcdef"; check(x); } }'
        nodes = self.parser.parse(src)
        key = str(next(i for i, n in enumerate(nodes) if n.kind == "text"))
        plans = [{"strings": {key: "ok", "9999": "bad"}},
                 {"strings": {key: "bad\n"}},
                 {"strings": {key: "overlong"}},
                 {"strings": {key: 42}},
                 {"strings": {key: "ok"}, "drop": [0]}]
        with patch("model.request_plan", return_value=plans):
            self.assertEqual(list(model_candidates(src, nodes, "mock")), [])

    def test_repeated_plans_are_deduplicated_and_shortest_is_first(self):
        src = 'class T { void f(){ String x = "longer"; check(x); } }'
        nodes = self.parser.parse(src)
        key = str(next(i for i, n in enumerate(nodes) if n.kind == "text"))
        plans = [{"strings": {key: value}} for value in ["abcd", "xy", "xy"]]
        with patch("model.request_plan", return_value=plans):
            results = list(model_candidates(src, nodes, "mock"))
        self.assertEqual(results, [("llm-text", src.replace("longer", v)) for v in ("xy", "abcd")])

    def test_local_deletion_of_plain_text(self):
        src = 'class T { void f(){ String x = "abcdef"; check(x); } }'
        candidates = set(local_candidates(src, self.parser.parse(src)))
        self.assertIn(("string", src.replace("abcdef", "def")), candidates)
        self.assertIn(("string", src.replace("abcdef", "abcef")), candidates)


class SemanticOracles(unittest.TestCase):
    def test_reverse_route_needs_both_edits(self):
        root = ROOT / "examples" / "semantic"
        original = (root / "RouteTest.java").read_text()
        with tempfile.TemporaryDirectory() as work:
            test = Path(work) / "RouteTest.java"
            for outbound, inbound in [(True, False), (False, True), (True, True)]:
                text = original
                if outbound:
                    text = text.replace("BRIGHTON>OAKWOOD>WATERFRONT", "A>B")
                if inbound:
                    text = text.replace("WATERFRONT>OAKWOOD>BRIGHTON", "B>A")
                test.write_text(text)
                result = subprocess.run([str(root / "check.sh"), str(test)], timeout=15)
                self.assertEqual(result.returncode == 0, outbound and inbound)

    def test_oracles_reject_other_outcomes(self):
        root = ROOT / "examples" / "semantic"
        cases = [
            ("BookingTest", 'Booking.verifyTouchingHalfOpenIntervals("[0,1)", "[2,3)")'),
            ("PriceTest", 'Prices.verifySameAmountWithDifferentScales("0.0", "0.0")'),
            ("RouteTest", 'Routes.verifyReverseTripsHaveDistinctKeys("A>B", "B>C")'),
            ("RouteTest", 'Routes.verifyReverseTripsHaveDistinctKeys("!", "!")'),
        ]
        with tempfile.TemporaryDirectory() as work:
            for name, call in cases:
                with self.subTest(call=call):
                    src = Path(work) / (name + ".java")
                    src.write_text(f"public class {name} {{ public static void main(String[] args) {{ {call}; }} }}")
                    run = subprocess.run([str(root / "check.sh"), str(src)], capture_output=True,
                                         text=True, timeout=15)
                    self.assertNotEqual(run.returncode, 0)
                    self.assertEqual(run.stderr, "")
