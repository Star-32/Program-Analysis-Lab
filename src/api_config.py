"""User-scoped Chat Completions configuration. Never pass credentials on argv."""
import argparse
from dataclasses import dataclass, field
import getpass
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
from urllib.parse import urlsplit
import warnings

DEEPSEEK = "https://api.deepseek.com"
DEFAULT_MODEL = "deepseek-flash"
SECRET_VARS = ("OPENAI_API_KEY", "DEEPSEEK_API_KEY")


def child_env():
    return {name: value for name, value in os.environ.items() if name not in SECRET_VARS}


def config_path():
    return Path.home() / ".config" / "shrinklab" / "api.json"


@dataclass(frozen=True)
class API:
    base_url: str
    model: str
    key: str = field(repr=False)

    @property
    def deepseek(self):
        return urlsplit(self.base_url).hostname == "api.deepseek.com"


def build(base_url, model, key):
    if not all(isinstance(s, str) for s in (base_url, model, key)):
        raise ValueError("Invalid API configuration")
    base_url = base_url.rstrip("/")
    url = urlsplit(base_url)
    try:
        port = url.port
    except ValueError as exc:
        raise ValueError("Invalid API port") from exc
    local = url.hostname in ("localhost", "127.0.0.1", "::1")
    if (not url.hostname or port == 0 or url.username is not None or url.query or url.fragment
            or any(ch.isspace() for ch in base_url) or "\\" in base_url
            or (url.scheme != "https" and not (url.scheme == "http" and local))):
        raise ValueError("Use an HTTPS base URL without credentials, query or fragment")
    if url.path.endswith("/chat/completions"):
        raise ValueError("Provide the base URL only, without /chat/completions")
    if not model.strip() or not model.isprintable():
        raise ValueError("Specify a model with --model or OPENAI_MODEL")
    if not key or not key.isascii() or not key.isprintable() or any(c.isspace() for c in key):
        raise ValueError("Enter a nonempty API key without whitespace")
    return API(base_url, model.strip(), key)


def resolve(model=None):
    # Select a complete credential source, never mix a stored key with another URL.
    if os.getenv("OPENAI_API_KEY"):
        base = os.getenv("OPENAI_BASE_URL")
        if not base:
            raise ValueError("Set OPENAI_BASE_URL for OPENAI_API_KEY to choose the destination")
        return build(base, model or os.getenv("OPENAI_MODEL", ""), os.environ["OPENAI_API_KEY"]), "OPENAI_API_KEY"
    if os.getenv("DEEPSEEK_API_KEY"):
        return build(DEEPSEEK, model or os.getenv("DEEPSEEK_MODEL", DEFAULT_MODEL),
                     os.environ["DEEPSEEK_API_KEY"]), "DEEPSEEK_API_KEY"
    path = config_path()
    if not path.exists():
        return None, None
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise ValueError(f"Expected a private file owned by the current user (chmod 600): {path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return build(data["base_url"], model or data["model"], data["key"]), str(path)
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(f"Invalid {path}. Run './shrinklab api set' again.") from exc


def save(api):
    path = config_path()
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        private = Path(tmp) / "api.json"
        with private.open("x", encoding="utf-8") as out:
            os.fchmod(out.fileno(), 0o600)
            json.dump(vars(api), out)
        private.replace(path)


def configure(argv):
    cli = argparse.ArgumentParser(prog="shrinklab api", description=__doc__)
    sub = cli.add_subparsers(dest="action", required=True)
    add = sub.add_parser("set", help="save or replace a private API configuration")
    add.add_argument("--base-url", default=DEEPSEEK, help="API root, without /chat/completions")
    add.add_argument("--model", help="model ID (required for custom endpoints)")
    add.add_argument("--api-key-stdin", action="store_true", help="read one key from stdin instead of prompting")
    sub.add_parser("status", help="show selected endpoint and model without making a request")
    sub.add_parser("remove", help="delete only the saved file, leaving environment variables intact")
    args = cli.parse_args(argv)
    if args.action == "remove":
        config_path().unlink(missing_ok=True)
        print("No saved API configuration. Environment variables are unchanged.")
        return
    if args.action == "set":
        model = args.model or (DEFAULT_MODEL if args.base_url.rstrip("/") == DEEPSEEK else "")
        build(args.base_url, model, "placeholder")
        if args.api_key_stdin:
            if sys.stdin.isatty():
                cli.error("Use a pipe for --api-key-stdin or omit it for hidden input")
            key = sys.stdin.readline().strip()
        else:
            print(f"Saving to {config_path()} (plaintext, mode 600).")
            try:
                with warnings.catch_warnings():
                    warnings.simplefilter("error", getpass.GetPassWarning)
                    key = getpass.getpass("API key (sk-..., hidden): ").strip()
            except (EOFError, getpass.GetPassWarning):
                cli.error("No private terminal. Use --api-key-stdin with a pipe.")
        api = build(args.base_url, model, key)
        save(api)
        print(f"Saved {api.base_url} ({api.model}).")
        if any(os.getenv(name) for name in SECRET_VARS):
            print("An environment key takes priority. See './shrinklab api status'.")
        return
    api, source = resolve()
    if api:
        print(f"Source: {source}\nURL: {api.base_url}/chat/completions\nModel: {api.model}")
    else:
        print("No API key configured. Run './shrinklab api set' to enable --llm.")
