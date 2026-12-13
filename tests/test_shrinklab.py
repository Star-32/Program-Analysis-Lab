from contextlib import redirect_stderr, redirect_stdout
import io
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "shrinklab"
sys.path.insert(0, str(ROOT / "src"))
from structure import Parser, local_candidates
from model import model_candidates


class StructureTest(unittest.TestCase):
    def test_unicode_slice_and_deletions(self):
        src = """// 中文测试 🌰
class Case {
    void run() {
        int x = 5;
        int dead = x + 3;
        int[] a = {4, 5, 6,};
        if (x > 0) verify(a, x);
    }
}"""
        with Parser() as parser:
            self.assertIsNone(parser.parse("class {"))
            nodes = parser.parse(src)
            variants = list(local_candidates(src, nodes))
            self.assertIn(("slice", src.replace("        int dead = x + 3;\n", "")), variants)
            self.assertIn(("array", src.replace("4, 5, 6,", "")), variants)
            self.assertIn(("array", src.replace("5, 6,", "5,")), variants)
            self.assertIn(("branch", src.replace("if (x > 0) ", "")), variants)

    def test_linked_edits_use_java_literals_only(self):
        src = ('class T { void f(){ /* 789 */ String s789 = "789"; '
               'bug(789, 789, 1789); } }')
        with Parser() as parser:
            nodes = parser.parse(src)
        linked = [s for op, s in local_candidates(src, nodes) if op == "linked"]
        self.assertEqual(linked, [src.replace("789, 789,", f"{v}, {v},")
                                  for v in ("0", "1", "-1")])

    def test_group_overlaps_and_invalid_edits_are_rejected(self):
        src = "class T { void f(){ bug(57,57,58); } }"
        with Parser() as parser:
            nodes = parser.parse(src)
        first = str(next(i for i, n in enumerate(nodes) if n.kind == "int"))
        last = str(max(i for i, n in enumerate(nodes) if n.kind == "int"))
        plans = [{"replace": {"g0": 0, first: 1}},
                 {"replace": {"g0": "other()"}},
                 {"replace": {"g0": False}},
                 {"replace": {"g0": 0, last: 1}}]
        with patch("model.request_plan", return_value=plans):
            self.assertEqual(list(model_candidates(src, nodes, "mock")),
                             [("llm", src.replace("57,57,58", "0,0,1"))])

    def test_shift_preserves_gaps_and_rejects_unknown_anchors(self):
        src = "class T { void f(){ bug(700,703,700,9); } }"
        with Parser() as parser:
            nodes = parser.parse(src)
        plans = [{"shift": False}, {"shift": 4}, {"shift": 0, "drop": [0]}, {"shift": 1}]
        with patch("model.request_plan", return_value=plans):
            self.assertEqual(list(model_candidates(src, nodes, "mock")),
                             [("llm", src.replace("700,703,700", "1,4,1"))])

    def test_oversized_prompt_stays_offline(self):
        src = "/*" + "x" * 12000 + "*/ class T { int x = 42; }"
        with Parser() as parser:
            nodes = parser.parse(src)
        with patch("model.request_plan") as request:
            with self.assertRaisesRegex(ValueError, "context budget"):
                list(model_candidates(src, nodes, "mock"))
            request.assert_not_called()

    def test_out_of_menu_edits_are_rejected(self):
        src = "class T { int f(int x) { return x + 100; } }"
        with Parser() as parser:
            nodes = parser.parse(src)
        expr = str(next(i for i, n in enumerate(nodes) if n.kind == "expr"))
        plans = [{"drop": [123456]}, {"replace": {expr: "other()"}},
                 {"replace": {expr: "x"}}]
        with patch("model.request_plan", return_value=plans):
            self.assertEqual(list(model_candidates(src, nodes, "mock")),
                             [("llm", src.replace("x + 100", "x"))])


class CommandTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="case with spaces ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        env = patch.dict(os.environ, HOME=str(self.root), OPENAI_API_KEY="", DEEPSEEK_API_KEY="")
        env.start()
        self.addCleanup(env.stop)
        self.src = self.root / "Demo.java"
        self.original = "class Demo { void test() { int x = 7; bug(); } }\n"
        self.src.write_text(self.original)
        self.dest = self.root / ".shrinklab" / self.src.name
        self.check = self.root / "check.sh"
        self.set_script('grep -q "bug()" "$1"')

    def set_script(self, code):
        self.check.write_text("#!/bin/sh\nset -eu\n" + code + "\n")
        self.check.chmod(0o755)

    def invoke(self, *args):
        return subprocess.run([str(CLI), str(self.src), "--oracle", str(self.check), *args],
                              capture_output=True, text=True, timeout=20,
                              env={k: v for k, v in os.environ.items() if k != "DEEPSEEK_API_KEY"})

    def test_preserves_original_basename_and_budget(self):
        self.set_script('test "$(basename "$1")" = Demo.java\ngrep -q "bug()" "$1"')
        res = self.invoke("--max-checks", "1")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("3 checks", res.stdout)
        self.assertEqual(self.src.read_text(), self.original)
        self.assertIn("bug()", self.dest.read_text())
        self.assertNotIn("int x", self.dest.read_text())

    def test_unreproduced_original(self):
        self.set_script("exit 1")
        res = self.invoke()
        self.assertIn("original input did not reproduce", res.stderr)
        self.assertFalse(self.dest.exists())

    def test_failed_replay_does_not_publish(self):
        self.set_script('mkdir "$(dirname "$0")/once"')
        res = self.invoke()
        self.assertIn("final replay failed", res.stderr)
        self.assertFalse(self.dest.exists())

    def test_timeout(self):
        self.set_script("sleep 30")
        self.assertIn("timed out", self.invoke("--timeout", "0.1").stderr)

    def test_cli_guards(self):
        self.assertIn("DEEPSEEK_API_KEY", self.invoke("--llm").stderr)
        self.assertIn("refusing to overwrite", self.invoke("-o", str(self.src)).stderr)

    def test_rejected_linked_change_tries_next_value(self):
        self.src.write_text("class Demo { void test() { bug(87,87); } }")
        self.set_script(r'grep -Eq "bug\((87,87|1,1)\)" "$1"')
        result = self.invoke()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("linked", result.stdout)
        self.assertIn("bug(1,1)", self.dest.read_text())

    def test_model_failure_still_tries_linked_edits(self):
        self.src.write_text("class Demo { void test() { bug(87,87); } }")
        self.set_script(r'grep -Eq "bug\((87,87|0,0)\)" "$1"')
        args = [str(CLI), str(self.src), "--oracle", str(self.check), "--llm"]
        with patch.dict(os.environ, DEEPSEEK_API_KEY="fake-test-value"), \
                patch.object(sys, "argv", args), \
                patch("model.request_plan", side_effect=TimeoutError) as request:
            with redirect_stderr(io.StringIO()) as captured:
                runpy.run_path(str(CLI), run_name="__main__")
            self.assertIn("continuing locally", captured.getvalue())
            request.assert_called_once()
        self.assertIn("bug(0,0)", self.dest.read_text())

    def test_mock_deepseek_through_cli(self):
        # Changing just one 42 breaks the reproducer. The model must coordinate both edits.
        self.src.write_text("class Demo { void test() { bug(42,42); } }\n")
        self.set_script('test -z "${DEEPSEEK_API_KEY:-}"\ngrep -Eq "bug\\((42,42|0,0)\\)" "$1"')
        def reply(req, timeout):
            data = json.loads(req.data)
            self.assertEqual(data["model"], "deepseek-flash")
            self.assertEqual(data["max_tokens"], 384)
            self.assertEqual(data["thinking"]["type"], "disabled")
            rows = json.loads(data["messages"][1]["content"])["nodes_id_action_source_choices"]
            changes = {str(i): "0" for i, op, text, choices in rows if op == "replace" and text == "42"}
            self.assertEqual(len(changes), 2)
            content = json.dumps({"plans": [{"replace": changes}]})
            return io.BytesIO(json.dumps({"usage": {"prompt_tokens": 150, "completion_tokens": 25},
                                          "choices": [{"message": {"content": content}}]}).encode())

        args = [str(CLI), str(self.src), "--oracle", str(self.check), "--llm"]
        with patch.dict(os.environ, DEEPSEEK_API_KEY="fake-test-value", DEEPSEEK_MODEL="deepseek-flash"), \
                patch.object(sys, "argv", args), patch("urllib.request.build_opener") as opener:
            opener.return_value.open.side_effect = reply
            with redirect_stderr(io.StringIO()) as captured, redirect_stdout(io.StringIO()) as output:
                runpy.run_path(str(CLI), run_name="__main__")
            self.assertIn("llm", output.getvalue())
            self.assertNotIn("linked", output.getvalue())
            self.assertIn("150 input + 25 output", captured.getvalue())
            opener.return_value.open.assert_called_once()
        self.assertIn("bug(0,0)", self.dest.read_text())


if __name__ == "__main__":
    unittest.main()
