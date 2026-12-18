"""One credential order everywhere (API key, cached login token, email/password), non-zero exit
codes on errors, whoami with an API key, the credits help, the single API host and Windows hints.
All HTTP is mocked; no real credentials are read (TOKEN_FILE points into a temp folder)."""
import argparse
import base64
import contextlib
import importlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
SKILL = ROOT / "skills" / "epsimo-agents"
SCRIPTS = SKILL / "scripts"
API_KEY = "epsimo_TEST-KEY-not-real"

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
cli_smart = importlib.import_module("epsimo.cli_smart")
tui = importlib.import_module("epsimo.tui")


def jwt(exp=4102444800, tag="CACHED"):
    """Unsigned JWT-shaped string with an exp claim (2100 by default)."""
    enc = lambda raw: base64.urlsafe_b64encode(raw).decode().rstrip("=")  # noqa: E731
    return ".".join([enc(b'{"alg":"none"}'), enc(json.dumps({"exp": exp}).encode()), f"{tag}-sig"])


CACHED = jwt()


class FakeResponse:
    def __init__(self, data, status_code=200):
        self._data = data
        self.status_code = status_code
        self.ok = status_code < 400
        self.text = json.dumps(data)

    def raise_for_status(self):
        if not self.ok:
            err = requests.exceptions.HTTPError(f"{self.status_code} Client Error")
            err.response = self
            raise err

    def json(self):
        return self._data


def http_error(status, detail="nope"):
    err = requests.exceptions.HTTPError(f"{status} Client Error")
    err.response = FakeResponse({"detail": detail}, status)
    return err


def load_script(name):
    for mod in ("auth", "redact", name):
        sys.modules.pop(mod, None)
    sys.path.insert(0, str(SCRIPTS))
    try:
        return importlib.import_module(name)
    finally:
        sys.path.remove(str(SCRIPTS))


class TempHome(unittest.TestCase):
    """Each test gets a clean environment and a token file in a temp folder."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.token_file = Path(tmp.name) / ".epsimo_token"
        env = {k: v for k, v in os.environ.items() if not k.startswith("EPSIMO_")}
        env.update(HOME=tmp.name, USERPROFILE=tmp.name)
        patcher = mock.patch.dict(os.environ, env, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def cache(self, token=CACHED):
        self.token_file.write_text(json.dumps({"jwt_token": token}))


class CredentialOrderTest(TempHome):
    def modules(self):
        script_auth = load_script("auth")
        for module in (sdk_auth, script_auth):
            patcher = mock.patch.object(module, "TOKEN_FILE", self.token_file)
            patcher.start()
            self.addCleanup(patcher.stop)
        return {"sdk": sdk_auth, "script": script_auth}

    def test_api_key_wins_over_cached_token(self):
        self.cache()
        os.environ["EPSIMO_API_KEY"] = API_KEY
        for label, module in self.modules().items():
            with self.subTest(label):
                self.assertEqual(module.get_token(), API_KEY)

    def test_cached_token_without_api_key(self):
        self.cache()
        for label, module in self.modules().items():
            with self.subTest(label):
                self.assertEqual(module.get_token(), CACHED)

    def test_blank_api_key_is_ignored(self):
        self.cache()
        os.environ["EPSIMO_API_KEY"] = "  "
        for label, module in self.modules().items():
            with self.subTest(label):
                self.assertEqual(module.get_token(), CACHED)

    def test_email_password_last(self):
        os.environ.update(EPSIMO_EMAIL="user@example.com", EPSIMO_PASSWORD="pw")
        self.cache(jwt(exp=1))  # expired: skipped
        for label, module in self.modules().items():
            with self.subTest(label), mock.patch.object(module, "perform_login", return_value="LOGIN") as login:
                self.assertEqual(module.get_token(), "LOGIN")
                login.assert_called_once_with("user@example.com", "pw")

    def test_api_key_means_no_login(self):
        os.environ.update(EPSIMO_API_KEY=API_KEY, EPSIMO_EMAIL="user@example.com", EPSIMO_PASSWORD="pw")
        for label, module in self.modules().items():
            with self.subTest(label), mock.patch.object(module, "perform_login") as login:
                self.assertEqual(module.get_token(), API_KEY)
                login.assert_not_called()

    def test_nothing_available(self):
        mods = self.modules()
        self.assertIsNone(mods["sdk"].get_token())
        with self.assertRaises(RuntimeError) as ctx:
            mods["script"].get_token()
        message = str(ctx.exception)
        self.assertIn("EPSIMO_API_KEY", message)
        self.assertIn(f"{mods['script'].PY} scripts/auth.py login", message)

    def test_sdk_client_order(self):
        client_module = importlib.import_module("epsimo.client")
        self.cache()
        with mock.patch.object(sdk_auth, "TOKEN_FILE", self.token_file), \
                mock.patch.object(client_module.requests, "Session", return_value=mock.Mock(headers={}), create=True):
            self.assertEqual(client_module.EpsimoClient().api_key, CACHED)
            os.environ["EPSIMO_API_KEY"] = API_KEY
            self.assertEqual(client_module.EpsimoClient().api_key, API_KEY)
            self.assertEqual(client_module.EpsimoClient(api_key="explicit").api_key, "explicit")
            self.assertEqual(client_module.EpsimoClient()._session.headers["Authorization"], f"Bearer {API_KEY}")


class CliTest(TempHome):
    def run_cli(self, argv, client=None):
        out, err = io.StringIO(), io.StringIO()
        patches = [mock.patch.object(sys, "argv", ["epsimo"] + argv),
                   mock.patch.object(sdk_auth, "TOKEN_FILE", self.token_file)]
        if client is not None:
            patches += [mock.patch.object(cli, "EpsimoClient", return_value=client),
                        mock.patch.object(cli_smart, "EpsimoClient", return_value=client)]
        with contextlib.ExitStack() as stack:
            for p in patches:
                stack.enter_context(p)
            stack.enter_context(contextlib.redirect_stdout(out))
            stack.enter_context(contextlib.redirect_stderr(err))
            with self.assertRaises(SystemExit) as ctx:
                cli.main()
        return ctx.exception.code, out.getvalue(), err.getvalue()

    def test_no_credentials_exit_1(self):
        for argv in (["projects"], ["projects", "--json"], ["whoami"], ["threads", "--project-id", "p"],
                     ["credits", "balance"], ["tools"]):
            with self.subTest(argv):
                code, out, err = self.run_cli(argv)
                self.assertEqual(code, 1)
                self.assertIn("EPSIMO_API_KEY", out + err)

    def test_api_error_exit_1_with_key_hint(self):
        os.environ["EPSIMO_API_KEY"] = "invalid_test_key"
        client = mock.Mock()
        client.projects.list.side_effect = http_error(401, "Invalid token: Not enough segments")
        code, out, err = self.run_cli(["projects"], client)
        self.assertEqual(code, 1)
        self.assertIn("EPSIMO_API_KEY was rejected", err)

    def test_json_error_exit_1(self):
        os.environ["EPSIMO_API_KEY"] = API_KEY
        client = mock.Mock()
        client.projects.list.side_effect = http_error(401)
        code, out, _ = self.run_cli(["projects", "--json"], client)
        self.assertEqual(code, 1)
        self.assertIn("error", json.loads(out))

    def test_success_exit_0(self):
        os.environ["EPSIMO_API_KEY"] = API_KEY
        client = mock.Mock()
        client.projects.list.return_value = [{"project_id": "p1", "name": "Demo"}]
        code, out, _ = self.run_cli(["projects"], client)
        self.assertEqual(code, 0)
        self.assertIn("Demo", out)

    def whoami_client(self, user_info):
        client = mock.Mock()

        def request(method, path, quiet=False, **kwargs):
            if path == "/auth/user-info":
                if isinstance(user_info, Exception):
                    raise user_info
                return user_info
            if path == "/auth/thread-info":
                return {"thread_counter": 3, "thread_max": 100}
            raise AssertionError(path)

        client.request.side_effect = request
        return client

    def test_whoami_with_api_key(self):
        os.environ["EPSIMO_API_KEY"] = API_KEY
        code, out, _ = self.run_cli(["whoami"], self.whoami_client({"email": "user@example.com"}))
        self.assertEqual(code, 0)
        self.assertIn("user@example.com", out)
        self.assertIn("EPSIMO_API_KEY (API key)", out)
        self.assertIn("3/100", out)
        self.assertNotIn(API_KEY, out)

    def test_whoami_with_restricted_key(self):
        os.environ["EPSIMO_API_KEY"] = "epsimopk_TEST-not-real"
        code, out, _ = self.run_cli(["whoami"], self.whoami_client(http_error(403)))
        self.assertEqual(code, 0)
        self.assertIn("limited to one project", out)
        self.assertIn("3/100", out)

    def test_whoami_rejected_key(self):
        os.environ["EPSIMO_API_KEY"] = "invalid_test_key"
        code, _, err = self.run_cli(["whoami"], self.whoami_client(http_error(401)))
        self.assertEqual(code, 1)
        self.assertIn("EPSIMO_API_KEY was rejected", err)

    def test_whoami_with_cached_login(self):
        self.cache()
        code, out, _ = self.run_cli(["whoami"], self.whoami_client({"email": "user@example.com"}))
        self.assertEqual(code, 0)
        self.assertIn("login token cached in", out)

    def test_credits_without_subcommand_prints_credits_help(self):
        code, out, _ = self.run_cli(["credits"])
        self.assertEqual(code, 2)
        self.assertIn("epsimo credits", out)
        self.assertIn("balance", out)
        self.assertIn("buy", out)
        self.assertNotIn("deploy", out)

    def test_db_without_subcommand_prints_db_help(self):
        code, out, _ = self.run_cli(["db"])
        self.assertEqual(code, 2)
        self.assertIn("query", out)

    def test_auth_with_api_key_set_still_logs_in(self):
        os.environ["EPSIMO_API_KEY"] = API_KEY

        def fake_login():
            self.token_file.write_text(json.dumps({"jwt_token": CACHED}))

        with mock.patch.object(cli, "login_interactive", side_effect=fake_login) as login:
            code, out, _ = self.run_cli(["auth"])
        login.assert_called_once()
        self.assertEqual(code, 0)
        self.assertIn("EPSIMO_API_KEY is set", out)

    def test_failed_login_exit_1(self):
        with mock.patch.object(cli, "login_interactive"):
            code, _, err = self.run_cli(["auth"])
        self.assertEqual(code, 1)
        self.assertIn("Login failed", err)

    def test_tool_health_unhealthy_exit_1(self):
        os.environ["EPSIMO_API_KEY"] = API_KEY
        client = mock.Mock()
        client.request.return_value = {"status": "error"}
        code, _, _ = self.run_cli(["tools", "health", "ddg_search"], client)
        self.assertEqual(code, 1)

    def test_picker_without_input_exit_1(self):
        os.environ["EPSIMO_API_KEY"] = API_KEY
        client = mock.Mock()
        client.projects.list.return_value = [{"project_id": "p1", "name": "A"}, {"project_id": "p2", "name": "B"}]
        with mock.patch("builtins.input", side_effect=EOFError):
            code, _, err = self.run_cli(["run"], client)
        self.assertEqual(code, 1)
        self.assertIn("--project-id", err)

    def test_auth_without_terminal_exit_1(self):
        with mock.patch.object(sys, "stdin", io.StringIO("")):
            code, _, err = self.run_cli(["auth"])
        self.assertEqual(code, 1)
        self.assertIn("needs a terminal", err)
        self.assertIn("EPSIMO_API_KEY", err)

    def test_tui_without_credentials_exit_1(self):
        code, out, err = self.run_cli(["tui"])
        self.assertEqual(code, 1)
        self.assertIn("EPSIMO_API_KEY", err)

    def test_tui_rejected_key_exit_1(self):
        os.environ["EPSIMO_API_KEY"] = "invalid_test_key"
        client = mock.Mock()
        client.projects.list.side_effect = http_error(401, "Invalid token: Not enough segments")
        with mock.patch.object(tui, "_client", return_value=client), \
                mock.patch("builtins.input", side_effect=EOFError):
            code, out, err = self.run_cli(["tui"])
        self.assertEqual(code, 1)
        self.assertIn("EPSIMO_API_KEY was rejected", err)
        self.assertNotIn("Connected", out)

    def test_tui_quit_exit_0(self):
        os.environ["EPSIMO_API_KEY"] = API_KEY
        client = mock.Mock()
        client.projects.list.return_value = [{"project_id": "p1", "name": "Demo"}]
        with mock.patch.object(tui, "_client", return_value=client), \
                mock.patch("builtins.input", side_effect=EOFError):
            code, out, _ = self.run_cli(["tui"])
        self.assertEqual(code, 0)
        self.assertIn("Connected", out)


class ScriptTest(TempHome):
    def run_script(self, name, argv, **patches):
        module = load_script(name)
        out, err = io.StringIO(), io.StringIO()
        with contextlib.ExitStack() as stack:
            for attr, value in patches.items():
                stack.enter_context(mock.patch.object(module.requests, attr, value, create=True))
            stack.enter_context(mock.patch.object(sys, "argv", [f"{name}.py"] + argv))
            stack.enter_context(contextlib.redirect_stdout(out))
            stack.enter_context(contextlib.redirect_stderr(err))
            code = None  # run_cli returns on success and calls sys.exit on errors
            try:
                module.run_cli(module.main)
            except SystemExit as e:
                code = e.code
        return code, out.getvalue(), err.getvalue(), module

    def test_project_list_with_api_key(self):
        os.environ["EPSIMO_API_KEY"] = API_KEY
        get = mock.Mock(return_value=FakeResponse([{"project_id": "p1", "name": "Demo"}]))
        module = load_script("project")
        with mock.patch.object(module.requests, "get", get, create=True), \
                mock.patch.object(sys, "argv", ["project.py", "list"]), \
                contextlib.redirect_stdout(io.StringIO()):
            module.main()
        self.assertEqual(get.call_args.kwargs["headers"]["Authorization"], f"Bearer {API_KEY}")

    def test_no_credentials_exit_1(self):
        code, _, err, _ = self.run_script("project", ["list"])
        self.assertEqual(code, 1)
        self.assertIn("EPSIMO_API_KEY", err)
        self.assertNotIn("Traceback", err)

    def test_http_error_exit_1(self):
        os.environ["EPSIMO_API_KEY"] = "invalid_test_key"
        code, _, err, _ = self.run_script(
            "project", ["list"], get=mock.Mock(return_value=FakeResponse({"detail": "Invalid API key"}, 401)))
        self.assertEqual(code, 1)
        self.assertIn("Invalid API key", err)
        self.assertIn("EPSIMO_API_KEY", err)

    def test_credits_balance_error_exit_1(self):
        os.environ["EPSIMO_API_KEY"] = API_KEY
        code, _, err, _ = self.run_script(
            "credits", ["balance"], get=mock.Mock(return_value=FakeResponse({"detail": "x"}, 500)))
        self.assertEqual(code, 1)
        self.assertIn("Error checking balance", err)

    def test_credits_without_command_exit_2(self):
        code, out, _, _ = self.run_script("credits", [])
        self.assertEqual(code, 2)
        self.assertIn("balance", out)

    def test_upload_missing_file_exit_1(self):
        os.environ["EPSIMO_API_KEY"] = API_KEY
        get = mock.Mock(return_value=FakeResponse({"jwt_token": "project-token"}))
        code, _, err, _ = self.run_script(
            "files", ["upload", "--project-id", "p", "--assistant-id", "a", "--file", "no-such-file.pdf"], get=get)
        self.assertEqual(code, 1)
        self.assertIn("File not found", err)

    def test_checkout_uses_the_api_host(self):
        os.environ["EPSIMO_API_KEY"] = API_KEY
        catalog = {"packs": [{"id": "pk_a", "name": "A", "threads": 3, "amount": 1, "currency": "eur"}]}
        get = mock.Mock(return_value=FakeResponse(catalog))
        post = mock.Mock(return_value=FakeResponse({"url": "https://checkout.stripe.com/c/test"}))
        code, out, _, module = self.run_script("credits", ["buy", "--pack", "pk_a"], get=get, post=post)
        self.assertIsNone(code)  # success: run_cli returned without sys.exit
        self.assertEqual(post.call_args.args[0], f"{module.API_BASE_URL}/billing/checkout")
        self.assertTrue(post.call_args.args[0].startswith("https://backend2.epsimoagents.com/"))
        self.assertNotIn("api.epsimoagents.com", (SCRIPTS / "credits.py").read_text(encoding="utf-8"))

    def test_checkout_honours_epsimo_api_url(self):
        os.environ.update(EPSIMO_API_KEY=API_KEY, EPSIMO_API_URL="http://localhost:8000")
        catalog = {"packs": [{"id": "pk_a", "name": "A", "threads": 3, "amount": 1, "currency": "eur"}]}
        get = mock.Mock(return_value=FakeResponse(catalog))
        post = mock.Mock(return_value=FakeResponse({"url": "https://checkout.stripe.com/c/test"}))
        self.run_script("credits", ["buy", "--pack", "pk_a"], get=get, post=post)
        self.assertEqual(get.call_args.args[0], "http://localhost:8000/billing/catalog")
        self.assertEqual(post.call_args.args[0], "http://localhost:8000/billing/checkout")


class InterpreterHintTest(unittest.TestCase):
    def test_hint_uses_running_interpreter(self):
        auth = load_script("auth")
        expected = os.path.splitext(os.path.basename(sys.executable))[0]
        self.assertTrue(auth.PY == expected or auth.PY.strip('"') == sys.executable, auth.PY)

    def test_missing_requests_message(self):
        auth = load_script("auth")
        with mock.patch.object(sys, "argv", ["project.py", "list"]):
            message = auth.missing_requests_message()
        venv = r"%USERPROFILE%\.epsimo\venv\Scripts\python.exe" if os.name == "nt" else "~/.epsimo/venv/bin/python"
        self.assertIn(f"{venv} scripts/project.py", message)
        self.assertIn(f"{auth.PY} -m pip install requests", message)

    def test_scripts_import_auth_before_requests(self):
        for path in SCRIPTS.glob("*.py"):
            if path.name in ("auth.py", "redact.py", "model_labels.py"):
                continue
            src = path.read_text(encoding="utf-8")
            with self.subTest(path.name):
                self.assertLess(src.index("from auth import"), src.index("import requests"))
                self.assertIn("run_cli(main)", src)

    def test_no_hardcoded_python3_in_script_messages(self):
        for path in SCRIPTS.glob("*.py"):
            src = path.read_text(encoding="utf-8")
            with self.subTest(path.name):
                self.assertNotRegex(src, r"[\"'`][^\"'`\n]*python3 scripts/")

    def test_script_without_requests_explains_fix(self):
        code = ("import sys, builtins\n"
                "real = builtins.__import__\n"
                "def fake(name, *a, **k):\n"
                "    if name == 'requests' or name.startswith('requests.'):\n"
                "        raise ImportError(name)\n"
                "    return real(name, *a, **k)\n"
                "builtins.__import__ = fake\n"
                f"sys.path.insert(0, {str(SCRIPTS)!r})\n"
                "sys.argv = ['project.py', 'list']\n"
                "import runpy; runpy.run_path(sys.path[0] + '/project.py', run_name='__main__')\n")
        result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
        self.assertEqual(result.returncode, 1)
        self.assertIn("pip install requests", result.stderr)
        self.assertIn(".epsimo", result.stderr)
        self.assertNotIn("Traceback", result.stderr)


@unittest.skipIf(getattr(requests, "Session", None) is None, "needs the real requests package")
class ScriptLoginWithoutTerminalTest(TempHome):
    """scripts/auth.py login run by an agent: stdin is not a terminal."""

    def login(self, argv, stdin=None):
        env = dict(os.environ, EPSIMO_API_URL="http://127.0.0.1:9", PYTHONIOENCODING="utf-8")
        return subprocess.run([sys.executable, str(SCRIPTS / "auth.py"), "login"] + argv, env=env,
                              input=stdin, stdin=None if stdin is not None else subprocess.DEVNULL,
                              capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)

    def test_no_email_exit_1_without_traceback(self):
        result = self.login([])
        self.assertEqual(result.returncode, 1)
        self.assertIn("--email", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_no_password_does_not_wait_for_the_console(self):
        result = self.login(["--email", "nobody@example.invalid"])  # getpass would block on Windows
        self.assertEqual(result.returncode, 1)
        self.assertIn("--password-stdin", result.stderr)

    def test_network_error_is_reported(self):
        result = self.login(["--email", "nobody@example.invalid", "--password-stdin"], stdin="not-a-password\n")
        self.assertEqual(result.returncode, 1)
        self.assertIn("login failed", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    @unittest.skipIf(not hasattr(sys.modules.get("yaml"), "safe_load"), "needs the real pyyaml package")
    def test_epsimo_auth_with_stdin_from_nul(self):
        # On Windows isatty() is True for NUL; the CLI must still see that there is no terminal.
        env = dict(os.environ, EPSIMO_API_URL="http://127.0.0.1:9", PYTHONIOENCODING="utf-8")
        result = subprocess.run([sys.executable, "-m", "epsimo", "auth"], cwd=str(ROOT), env=env,
                                stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8",
                                errors="replace", timeout=60)
        self.assertEqual(result.returncode, 1)
        self.assertIn("needs a terminal", result.stderr)
        self.assertNotIn("Traceback", result.stderr)


class InstallerTest(unittest.TestCase):
    def test_install_ps1_pip_steps_work_in_windows_powershell(self):
        # Windows PowerShell 5.1 with $ErrorActionPreference = "Stop" turns redirected native stderr
        # into a terminating error, and pip.exe cannot upgrade itself: the installer stopped there.
        text = (ROOT / "install.ps1").read_text(encoding="utf-8")
        self.assertNotIn("$PipExe", text)
        pip_upgrade = text.index("-m pip install --quiet --upgrade pip")
        self.assertLess(text.rindex('$ErrorActionPreference = "Continue"', 0, pip_upgrade), pip_upgrade)
        self.assertIn("$PipExit = $LASTEXITCODE", text)
        self.assertIn("if ($PipExit -ne 0 -or -not (Test-Path $EpsimoBin))", text)


class ReleaseMetadataTest(unittest.TestCase):
    def test_versions_match(self):
        version = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))["version"]
        plugin = json.loads((ROOT / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))["version"]
        pyproject = re.search(r'^version = "([^"]+)"', (ROOT / "pyproject.toml").read_text(encoding="utf-8"), re.M)
        self.assertEqual(plugin, version)
        self.assertEqual(pyproject.group(1), version)
        self.assertIn(f'version="epsimo {version}"', (ROOT / "epsimo" / "cli.py").read_text(encoding="utf-8"))


class DocsTest(unittest.TestCase):
    def setUp(self):
        self.skill_md = (SKILL / "SKILL.md").read_text(encoding="utf-8")
        self.version = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))["version"]

    def test_one_credential_order(self):
        self.assertNotIn("a cached token is used before `EPSIMO_API_KEY`", self.skill_md)
        for path in (SKILL / "SKILL.md", ROOT / "docs" / "configuration.md", ROOT / "README.md"):
            with self.subTest(path.name):
                text = path.read_text(encoding="utf-8")
                self.assertIn("`EPSIMO_API_KEY`, then the token cached", text)

    def test_windows_python_and_requests_hints(self):
        for phrase in ("py -3", "%USERPROFILE%\\.epsimo\\venv\\Scripts\\python.exe", "~/.epsimo/venv/bin/python",
                       "pip install requests"):
            self.assertIn(phrase, self.skill_md)

    def test_agent_never_runs_show_secrets(self):
        self.assertNotRegex(self.skill_md, r"`[^`\n]*(scripts/|epsimo )[^`\n]*--show-secrets[^`\n]*`")
        self.assertIn("Never run `--show-secrets` yourself", self.skill_md)

    def test_install_docs_lead_with_npm(self):
        for path in (SKILL / "SKILL.md", ROOT / "README.md", ROOT / "docs" / "getting-started.md"):
            with self.subTest(path.name):
                text = path.read_text(encoding="utf-8")
                npm = text.index(f"npm install -g epsimo-cli@{self.version}")
                for installer in ("install.sh", "install.ps1"):
                    url = f"https://raw.githubusercontent.com/epsimoai/epsimo-agents/v{self.version}/{installer}"
                    self.assertIn(url, text)
                    self.assertLess(npm, text.index(url))
                self.assertNotIn("main/install", text)

    def test_checkout_host_is_the_api_host(self):
        self.assertNotIn("api.epsimoagents.com", self.skill_md)


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class NpmWrapperTest(unittest.TestCase):
    def test_wrapper_runs_python_package(self):
        env = dict(os.environ, EPSIMO_PYTHON=sys.executable)
        try:
            import requests as _r, yaml as _y  # noqa: F401
            has_deps = hasattr(_r, "Session") and _r.Session is not None
        except ImportError:
            has_deps = False
        result = subprocess.run(["node", str(ROOT / "bin" / "epsimo.js"), "--version"],
                                capture_output=True, text=True, env=env)
        if has_deps:
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("epsimo ", result.stdout)
        else:
            self.assertEqual(result.returncode, 1)
            self.assertIn("pip install", result.stderr)

    def test_wrapper_reports_missing_python(self):
        env = dict(os.environ, EPSIMO_PYTHON="no-such-python-xyz")
        result = subprocess.run(["node", str(ROOT / "bin" / "epsimo.js"), "--version"],
                                capture_output=True, text=True, env=env)
        self.assertEqual(result.returncode, 1)
        self.assertIn("EPSIMO_PYTHON", result.stderr)


if __name__ == "__main__":
    unittest.main()
