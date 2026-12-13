"""Exercise the public CLI with an isolated home and a local HTTP transport stub."""
from contextlib import redirect_stdout, redirect_stderr
import io
import json
import os
from pathlib import Path
import runpy
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "shrinklab"
sys.path.insert(0, str(ROOT / "src"))
from api_config import build, child_env, config_path, configure, resolve


class APITest(unittest.TestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        env = patch.dict(os.environ, HOME=home.name, OPENAI_API_KEY="", OPENAI_MODEL="",
                         OPENAI_BASE_URL="", DEEPSEEK_API_KEY="", DEEPSEEK_MODEL="deepseek-flash")
        env.start()
        self.addCleanup(env.stop)
        self.root = Path(home.name)
        self.key = "sk-" + "private-test-value"

    def cli(self, *args, key=""):
        result = subprocess.run([CLI, *args], text=True, input=key, capture_output=True, timeout=20)
        self.assertNotIn(self.key, result.stdout + result.stderr)
        return result

    def test_prompt_status_and_remove(self):
        with patch("getpass.getpass", return_value=self.key) as prompt, redirect_stdout(io.StringIO()):
            configure(["set"])
        prompt.assert_called_once()
        self.assertEqual(stat.S_IMODE(config_path().stat().st_mode), 0o600)
        self.assertEqual(resolve()[0].key, self.key)
        self.assertNotIn(self.key, repr(resolve()[0]))
        self.assertIn("api.deepseek.com/chat/completions", self.cli("api", "status").stdout)
        self.assertEqual(self.cli("api", "remove").returncode, 0)
        self.assertFalse(config_path().exists())
        self.assertIn("No API key", self.cli("api", "status").stdout)

    def test_custom_provider_through_cli(self):
        url = "https://provider.example/v1/"
        added = self.cli("api", "set", "--base-url", url, "--model", "small",
                         "--api-key-stdin", key=self.key + "\n")
        self.assertEqual(added.returncode, 0, added.stderr)
        self.assertEqual(resolve()[0].model, "small")
        self.assertIn(url + "chat/completions", self.cli("api", "status").stdout)
        src = self.root / "Test.java"
        src.write_text("class Test { void f(){ bug(42,42); } }")
        oracle = self.root / "check.sh"
        oracle.write_text('#!/bin/sh\nset -eu\ntest -z "${OPENAI_API_KEY:-}${DEEPSEEK_API_KEY:-}"\n'
                          'grep -Eq "bug\\((42,42|0,0)\\)" "$1"\n')
        oracle.chmod(0o700)
        argv = [str(CLI), str(src), "--oracle", str(oracle), "--llm", "--model", "override"]
        response = {"choices": [{"message": {"content": '{"plans":[{"replace":{"g0":"0"}}]}'}}]}
        out = io.StringIO()
        with patch.object(sys, "argv", argv), patch("urllib.request.build_opener") as opener, \
                redirect_stdout(out), redirect_stderr(out):
            opener.return_value.open.return_value = io.BytesIO(json.dumps(response).encode())
            runpy.run_path(str(CLI), run_name="__main__")
        opener.return_value.open.assert_called_once()
        req, = opener.return_value.open.call_args.args
        self.assertEqual(req.full_url, url + "chat/completions")
        self.assertEqual(req.get_header("Authorization"), "Bearer " + self.key)
        body = json.loads(req.data)
        self.assertEqual(body["model"], "override")
        self.assertNotIn("thinking", body)
        self.assertNotIn(self.key, out.getvalue())
        self.assertIn("llm ", out.getvalue())
        self.assertIn("bug(0,0)", (self.root / ".shrinklab/Test.java").read_text())

    def test_environment_selects_matching_credentials(self):
        self.assertEqual(self.cli("api", "set", "--api-key-stdin", key=self.key).returncode, 0)
        os.environ.update(OPENAI_BASE_URL="https://other.example/v1", OPENAI_MODEL="example")
        self.assertTrue(resolve()[0].deepseek)
        os.environ["DEEPSEEK_API_KEY"] = "sk-deepseek-test"
        self.assertTrue(resolve()[0].deepseek)
        os.environ["OPENAI_API_KEY"] = "sk-compatible-test"
        api, source = resolve()
        self.assertEqual((api.key, api.model, source), ("sk-compatible-test", "example", "OPENAI_API_KEY"))
        self.assertNotIn("OPENAI_API_KEY", child_env())
        self.assertNotIn("DEEPSEEK_API_KEY", child_env())
        del os.environ["OPENAI_BASE_URL"]
        with self.assertRaises(ValueError):
            resolve()

    def test_reject_unsafe_or_incomplete_config(self):
        for url in ("http://remote.example", "https://key@host", "https://host/v1/chat/completions",
                    "https://host?key=x", "https://host:bad", "file:///data"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                build(url, "m", self.key)
        self.assertFalse(build("http://127.0.0.1:9000/v1", "m", self.key).deepseek)
        self.assertNotEqual(self.cli("api", "set", "--api-key-stdin", key="\n").returncode, 0)
        self.assertFalse(config_path().exists())
        self.assertEqual(self.cli("api", "set", "--api-key-stdin", key=self.key).returncode, 0)
        config_path().chmod(0o644)
        self.assertNotEqual(self.cli("api", "status").returncode, 0)

    def test_offline_does_not_load_broken_config_or_inherit_keys(self):
        config_path().parent.mkdir(parents=True)
        config_path().write_text("invalid json")
        os.environ.update(OPENAI_API_KEY=self.key, DEEPSEEK_API_KEY=self.key)
        test = self.root / "Test.java"
        test.write_text("class Test {}")
        oracle = self.root / "check.sh"
        oracle.write_text('#!/bin/sh\ntest -z "${OPENAI_API_KEY:-}${DEEPSEEK_API_KEY:-}"\n')
        oracle.chmod(0o700)
        result = self.cli(test, "--oracle", oracle)
        self.assertEqual(result.returncode, 0, result.stderr)
