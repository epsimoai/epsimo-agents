"""The login token file is private (mode 600) and no token text reaches stdout."""
import base64
import contextlib
import importlib.util
import io
import json
import os
import stat
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
FAKE_TOKEN = "header.payload-FAKE-TOKEN-0123456789.signature"
# An unsigned JWT that expires in 2100, so the cached-token expiry check accepts it.
FAKE_JWT = ".".join([
    base64.urlsafe_b64encode(b'{"alg":"none"}').decode().rstrip("="),
    base64.urlsafe_b64encode(b'{"exp":4102444800}').decode().rstrip("="),
    "FAKE-TOKEN-signature",
])
# Windows has no POSIX permission bits: os.chmod only sets the read-only flag.
POSIX_MODES = os.name != "nt"

try:
    import requests  # noqa: F401
except ImportError:  # requests is mocked below; a stub lets the modules import without it.
    _requests = types.ModuleType("requests")
    _exceptions = types.ModuleType("requests.exceptions")

    class HTTPError(Exception):
        pass

    _exceptions.HTTPError = HTTPError
    _requests.exceptions = _exceptions
    _requests.post = None
    _requests.get = None
    _requests.Session = None
    sys.modules["requests"] = _requests
    sys.modules["requests.exceptions"] = _exceptions


class FakeResponse:
    def __init__(self, data, status_code=200):
        self._data = data
        self.status_code = status_code
        self.ok = status_code < 400
        self.text = json.dumps(data)

    def raise_for_status(self):
        if not self.ok:
            raise sys.modules["requests"].exceptions.HTTPError(f"{self.status_code} error")

    def json(self):
        return self._data


def load(relpath, name):
    spec = importlib.util.spec_from_file_location(name, ROOT / relpath)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


AUTH_MODULES = [
    ("epsimo/auth.py", "epsimo_auth_under_test"),
    ("skills/epsimo-agents/scripts/auth.py", "skill_auth_under_test"),
]


class TokenFileTest(unittest.TestCase):
    def assert_private(self, path):
        if POSIX_MODES:
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)

    def setUp(self):
        self.home = tempfile.TemporaryDirectory()
        self.addCleanup(self.home.cleanup)
        self.old_umask = os.umask(0o022)
        self.addCleanup(os.umask, self.old_umask)

    def login(self, module, data):
        module.TOKEN_FILE = Path(self.home.name) / ".epsimo_token"
        out = io.StringIO()
        with mock.patch.object(module.requests, "post", return_value=FakeResponse(data)), \
                contextlib.redirect_stdout(out):
            try:
                result = module.perform_login("user@example.com", "pw")
            except ValueError:
                result = None
        return result, out.getvalue(), module.TOKEN_FILE

    def test_new_token_file_is_mode_600(self):
        for relpath, name in AUTH_MODULES:
            with self.subTest(relpath):
                module = load(relpath, name)
                token, stdout, path = self.login(module, {"access_token": FAKE_TOKEN})
                self.assertEqual(token, FAKE_TOKEN)
                self.assert_private(path)
                self.assertEqual(json.loads(path.read_text())["access_token"], FAKE_TOKEN)
                self.assertNotIn("FAKE-TOKEN", stdout)
                path.unlink()

    def test_existing_world_readable_file_is_tightened(self):
        for relpath, name in AUTH_MODULES:
            with self.subTest(relpath):
                module = load(relpath, name)
                path = Path(self.home.name) / ".epsimo_token"
                path.write_text("{}")
                os.chmod(path, 0o644)
                self.login(module, {"access_token": FAKE_TOKEN})
                self.assert_private(path)
                path.unlink()

    def test_reading_tightens_world_readable_file(self):
        for relpath, name in AUTH_MODULES:
            with self.subTest(relpath):
                module = load(relpath, name)
                module.TOKEN_FILE = Path(self.home.name) / ".epsimo_token"
                module.TOKEN_FILE.write_text(json.dumps({"access_token": FAKE_TOKEN}))
                os.chmod(module.TOKEN_FILE, 0o644)
                with mock.patch.object(module, "_is_token_expired", return_value=False, create=True):
                    self.assertEqual(module.get_token(), FAKE_TOKEN)
                self.assert_private(module.TOKEN_FILE)
                module.TOKEN_FILE.unlink()

    def test_response_without_access_token_is_not_printed(self):
        for relpath, name in AUTH_MODULES:
            with self.subTest(relpath):
                module = load(relpath, name)
                _, stdout, _ = self.login(module, {"refresh_token": FAKE_TOKEN})
                self.assertNotIn("FAKE-TOKEN", stdout)

    def test_skill_script_status_does_not_print_token(self):
        path = Path(self.home.name) / ".epsimo_token"
        path.write_text(json.dumps({"access_token": FAKE_JWT}))
        script = (ROOT / "skills/epsimo-agents/scripts/auth.py").read_text(encoding="utf-8")
        out = io.StringIO()
        env = {k: v for k, v in os.environ.items() if not k.startswith("EPSIMO_")}
        env.update(HOME=self.home.name, USERPROFILE=self.home.name)  # Path.home() reads USERPROFILE on Windows
        with mock.patch.dict(os.environ, env, clear=True), \
                mock.patch.object(sys, "argv", ["auth.py"]), \
                contextlib.redirect_stdout(out):
            exec(compile(script, "auth.py", "exec"), {"__name__": "__main__"})
        self.assertIn("Token found", out.getvalue())
        self.assertNotIn("FAKE", out.getvalue())

    def test_client_error_output_redacts_tokens(self):
        sys.path.insert(0, str(ROOT))
        self.addCleanup(sys.path.remove, str(ROOT))
        with mock.patch.dict(os.environ, {"HOME": self.home.name, "USERPROFILE": self.home.name}):
            client_module = importlib.import_module("epsimo.client")
        session = mock.Mock()
        session.headers = {}
        session.request.return_value = FakeResponse(
            {"detail": "bad", "token": FAKE_TOKEN, "nested": [{"refresh_token": FAKE_TOKEN}]}, 400)
        with mock.patch.object(client_module.requests, "Session", return_value=session, create=True):
            client = client_module.EpsimoClient(api_key="k")
        out = io.StringIO()
        with contextlib.redirect_stderr(out), self.assertRaises(Exception):  # errors go to stderr
            client.request("GET", "/x")
        self.assertIn("[redacted]", out.getvalue())
        self.assertNotIn("FAKE-TOKEN", out.getvalue())


if __name__ == "__main__":
    unittest.main()
