"""A rejected login in `epsimo auth` and `scripts/auth.py login` points to the shared Epsimo AI
sign-up and to an Epsimo AI Agents API key. Neither creates an account (no POST /auth/signup)."""
import contextlib
import importlib
import io
import json
import os
import runpy
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "skills" / "epsimo-agents" / "scripts"
TOKEN = "eyJhbGciOiJub25lIn0.eyJleHAiOjQxMDI0NDQ4MDB9.LOGIN-sig"  # exp in 2100
HINT_PHRASES = (
    "https://apps.epsimoai.com/?signup=1",
    "Sign in with your Epsimo AI account",
    "API and access",
    "https://chat2.epsimoagents.com/settings/api",
    "EPSIMO_API_KEY",
)

for _name in ("requests", "yaml"):  # the code under test is mocked; stubs let it import without these
    try:
        importlib.import_module(_name)
    except ImportError:
        stub = types.ModuleType(_name)
        if _name == "requests":
            exc = types.ModuleType("requests.exceptions")
            exc.HTTPError = type("HTTPError", (Exception,), {})
            exc.RequestException = type("RequestException", (Exception,), {})
            stub.exceptions = exc
            stub.HTTPError = exc.HTTPError
            stub.get = stub.post = stub.put = stub.Session = None
            sys.modules["requests.exceptions"] = exc
        sys.modules[_name] = stub

import requests  # noqa: E402  (real module or the stub above)

sys.path.insert(0, str(ROOT))
sdk_auth = importlib.import_module("epsimo.auth")
cli = importlib.import_module("epsimo.cli")


class FakeResponse:
    def __init__(self, data, status_code=200):
        self._data = data
        self.status_code = status_code
        self.text = json.dumps(data)

    def raise_for_status(self):
        if self.status_code >= 400:
            err = requests.exceptions.HTTPError(f"{self.status_code} Client Error")
            err.response = self
            raise err

    def json(self):
        return self._data


REJECTED = FakeResponse({"detail": "Invalid email or password"}, 401)
ACCEPTED = FakeResponse({"access_token": TOKEN, "token_type": "Bearer"})


class TempHome(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.token_file = self.home / ".epsimo_token"
        env = {k: v for k, v in os.environ.items() if not k.startswith("EPSIMO_")}
        env.update(HOME=tmp.name, USERPROFILE=tmp.name)
        patcher = mock.patch.dict(os.environ, env, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def assert_only_login_posted(self, post):
        urls = [c.args[0] if c.args else c.kwargs.get("url") for c in post.call_args_list]
        self.assertEqual(len(urls), 1, urls)
        self.assertTrue(urls[0].endswith("/auth/login"), urls)
        self.assertFalse(any("/auth/signup" in u for u in urls), urls)


class EpsimoAuthTest(TempHome):
    """`epsimo auth` with a terminal: email from input(), password from getpass."""

    def run_auth(self, response):
        out, err = io.StringIO(), io.StringIO()
        post = mock.Mock(return_value=response)
        answers = mock.Mock(side_effect=["user@example.com", "y", "y"])  # a y/n prompt would get "y"
        with contextlib.ExitStack() as stack:
            stack.enter_context(mock.patch.object(sys, "argv", ["epsimo", "auth"]))
            stack.enter_context(mock.patch.object(sdk_auth, "TOKEN_FILE", self.token_file))
            stack.enter_context(mock.patch.object(sdk_auth, "stdin_is_terminal", return_value=True))
            stack.enter_context(mock.patch.object(sdk_auth.requests, "post", post, create=True))
            stack.enter_context(mock.patch.object(sdk_auth.getpass, "getpass", return_value="pw-not-real"))
            stack.enter_context(mock.patch("builtins.input", answers))
            stack.enter_context(contextlib.redirect_stdout(out))
            stack.enter_context(contextlib.redirect_stderr(err))
            with self.assertRaises(SystemExit) as ctx:
                cli.main()
        return ctx.exception.code, out.getvalue(), err.getvalue(), post, answers

    def test_rejected_login_points_to_shared_signup_and_api_key(self):
        code, out, err, post, answers = self.run_auth(REJECTED)
        self.assertEqual(code, 1)
        for phrase in HINT_PHRASES:
            self.assertIn(phrase, err)
        self.assertNotIn("create a new account", (out + err).lower())
        self.assertEqual(answers.call_count, 1)  # only the email: no "create an account? (y/n)"
        self.assert_only_login_posted(post)
        self.assertFalse(self.token_file.exists())

    def test_existing_password_still_logs_in(self):
        code, out, err, post, _ = self.run_auth(ACCEPTED)
        self.assertEqual(code, 0)
        self.assertIn("Successfully logged in", out)
        self.assertNotIn("apps.epsimoai.com", out + err)
        self.assert_only_login_posted(post)
        self.assertEqual(json.loads(self.token_file.read_text())["access_token"], TOKEN)


class ScriptLoginTest(TempHome):
    """`python scripts/auth.py login --email ... --password-stdin`."""

    def run_login(self, response):
        out, err = io.StringIO(), io.StringIO()
        post = mock.Mock(return_value=response)
        code = 0
        with contextlib.ExitStack() as stack:
            stack.enter_context(mock.patch.object(sys, "argv",
                                                  ["auth.py", "login", "--email", "user@example.com", "--password-stdin"]))
            stack.enter_context(mock.patch.object(sys, "stdin", io.StringIO("pw-not-real\n")))
            stack.enter_context(mock.patch.object(requests, "post", post, create=True))
            stack.enter_context(mock.patch("builtins.input", side_effect=AssertionError("no prompt expected")))
            stack.enter_context(contextlib.redirect_stdout(out))
            stack.enter_context(contextlib.redirect_stderr(err))
            try:
                runpy.run_path(str(SCRIPTS / "auth.py"), run_name="__main__")
            except SystemExit as e:
                code = e.code
        return code, out.getvalue(), err.getvalue(), post

    def test_rejected_login_points_to_shared_signup_and_api_key(self):
        code, out, err, post = self.run_login(REJECTED)
        self.assertEqual(code, 1)
        for phrase in HINT_PHRASES:
            self.assertIn(phrase, err)
        self.assert_only_login_posted(post)
        self.assertFalse(self.token_file.exists())

    def test_existing_password_still_logs_in(self):
        code, out, err, post = self.run_login(ACCEPTED)
        self.assertEqual(code, 0, err)
        self.assertIn("Successfully logged in", out)
        self.assertNotIn("apps.epsimoai.com", out + err)
        self.assert_only_login_posted(post)
        self.assertEqual(json.loads(self.token_file.read_text())["access_token"], TOKEN)


class NoSignupCodeTest(unittest.TestCase):
    def test_cli_and_scripts_never_call_auth_signup(self):
        for path in sorted((ROOT / "epsimo").glob("*.py")) + sorted(SCRIPTS.glob("*.py")):
            text = path.read_text(encoding="utf-8")
            with self.subTest(path.name):
                self.assertNotIn("/auth/signup", text)
                self.assertNotIn("perform_signup", text)


if __name__ == "__main__":
    unittest.main()
