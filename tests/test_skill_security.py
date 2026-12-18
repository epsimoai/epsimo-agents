"""Assistants are private by default, printed output masks tokens, and the skill folder
carries only what the skill needs (security review fixes, see CHANGELOG)."""
import argparse
import contextlib
import importlib
import io
import json
import os
import re
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
SKILL = ROOT / "skills" / "epsimo-agents"
SCRIPTS = SKILL / "scripts"
PROJECT_TOKEN = "eyJhbGciOiJIUzI1NiJ9.eyJwcm9qZWN0IjoicCJ9.PROJECT-TOKEN-SIGNATURE"
API_KEY = "sk-live-API-KEY-0123456789"

for _name in ("requests", "yaml"):  # the code under test is mocked; stubs let it import without these
    try:
        importlib.import_module(_name)
    except ImportError:
        stub = types.ModuleType(_name)
        if _name == "requests":
            exc = types.ModuleType("requests.exceptions")
            exc.HTTPError = type("HTTPError", (Exception,), {})
            stub.exceptions = exc
            stub.get = stub.post = stub.put = stub.Session = None
            sys.modules["requests.exceptions"] = exc
        sys.modules[_name] = stub


class FakeResponse:
    def __init__(self, data, status_code=200):
        self._data = data
        self.status_code = status_code
        self.ok = status_code < 400
        self.text = json.dumps(data)

    def raise_for_status(self):
        if not self.ok:
            raise sys.modules["requests"].exceptions.HTTPError(str(self.status_code))

    def json(self):
        return self._data


def load_script(name):
    """Import a skill script fresh, with scripts/ on sys.path for its `from auth import ...`."""
    for mod in ("auth", "redact", name):
        sys.modules.pop(mod, None)
    sys.path.insert(0, str(SCRIPTS))
    try:
        return importlib.import_module(name)
    finally:
        sys.path.remove(str(SCRIPTS))


def run_main(module, argv):
    out = io.StringIO()
    with mock.patch.object(sys, "argv", argv), contextlib.redirect_stdout(out):
        module.main()
    return out.getvalue()


class PrivateByDefaultTest(unittest.TestCase):
    def create_with(self, extra_args):
        assistant = load_script("assistant")
        post = mock.Mock(return_value=FakeResponse({"assistant_id": "a1", "public": "--public" in extra_args}))
        schema = mock.Mock(return_value=FakeResponse({}))  # GET /runs/config_schema: no labels, bundled list
        with mock.patch.object(assistant, "get_token", return_value="user-token"), \
                mock.patch.object(assistant, "get_project_token", return_value=PROJECT_TOKEN), \
                mock.patch.object(assistant.requests, "get", schema, create=True), \
                mock.patch.object(assistant.requests, "post", post, create=True):
            run_main(assistant, ["assistant.py", "create", "--project-id", "p1", "--name", "Bot",
                                 "--instructions", "Be brief."] + extra_args)
        return post.call_args.kwargs["json"]

    def test_script_creates_private_assistant_by_default(self):
        self.assertIs(self.create_with([])["public"], False)

    def test_script_public_only_with_flag(self):
        self.assertIs(self.create_with(["--public"])["public"], True)

    def test_sdk_create_defaults_to_private(self):
        sys.path.insert(0, str(ROOT))
        self.addCleanup(sys.path.remove, str(ROOT))
        assistants_mod = importlib.import_module("epsimo.resources.assistants")
        client = mock.Mock()
        client.get_project_headers.return_value = {}
        client.models.list.return_value = ["GPT-6.1 Terra"]
        assistants_mod.Assistants(client).create("p1", "Bot", instructions="Hi")
        self.assertIs(client.request.call_args.kwargs["json"]["public"], False)
        assistants_mod.Assistants(client).create("p1", "Bot", public=True)
        self.assertIs(client.request.call_args.kwargs["json"]["public"], True)


class TokenMaskingTest(unittest.TestCase):
    PROJECTS = [{"project_id": "p1", "name": "Demo", "access_token": PROJECT_TOKEN,
                 "settings": {"api_key": API_KEY, "note": PROJECT_TOKEN}}]

    def assert_masked(self, text):
        self.assertNotIn("PROJECT-TOKEN", text)
        self.assertNotIn("API-KEY", text)
        self.assertIn("eyJhbG…", text)
        self.assertIn("sk-liv…", text)

    def test_project_script_masks_tokens(self):
        project = load_script("project")
        for argv in (["project.py", "list"], ["project.py", "get", "--id", "p1"]):
            with self.subTest(argv[1]):
                data = self.PROJECTS if argv[1] == "list" else self.PROJECTS[0]
                with mock.patch.object(project, "get_token", return_value="user-token"), \
                        mock.patch.object(project.requests, "get", return_value=FakeResponse(data), create=True):
                    self.assert_masked(run_main(project, argv))

    def test_project_script_show_secrets(self):
        project = load_script("project")
        with mock.patch.object(project, "get_token", return_value="user-token"), \
                mock.patch.object(project.requests, "get", return_value=FakeResponse(self.PROJECTS), create=True):
            out = run_main(project, ["project.py", "list", "--show-secrets"])
        self.assertIn(PROJECT_TOKEN, out)

    def test_script_error_body_is_masked(self):
        project = load_script("project")
        error = FakeResponse({"detail": "bad", "access_token": PROJECT_TOKEN}, 400)
        out = io.StringIO()
        with mock.patch.object(project, "get_token", return_value="user-token"), \
                mock.patch.object(project.requests, "post", return_value=error, create=True), \
                mock.patch.object(sys, "argv", ["project.py", "create", "--name", "x"]), \
                contextlib.redirect_stdout(out), self.assertRaises(Exception):
            project.main()
        self.assertNotIn("PROJECT-TOKEN", out.getvalue())

    def cli_projects(self, **flags):
        sys.path.insert(0, str(ROOT))
        self.addCleanup(sys.path.remove, str(ROOT))
        cli = importlib.import_module("epsimo.cli")
        client = mock.Mock()
        client.projects.list.return_value = self.PROJECTS
        args = argparse.Namespace(json=False, show_secrets=False)
        vars(args).update(flags)
        out = io.StringIO()
        with mock.patch.object(cli, "get_token", return_value="user-token"), \
                mock.patch.object(cli, "EpsimoClient", return_value=client), \
                contextlib.redirect_stdout(out):
            cli.cmd_projects(args)
        return out.getvalue()

    def test_cli_projects_json_masks_tokens(self):
        out = self.cli_projects(json=True)
        self.assert_masked(out)
        self.assertEqual(json.loads(out)[0]["project_id"], "p1")

    def test_cli_projects_table_has_no_tokens(self):
        out = self.cli_projects()
        self.assertIn("Demo", out)
        self.assertNotIn("PROJECT-TOKEN", out)
        self.assertNotIn("eyJ", out)

    def test_cli_projects_show_secrets(self):
        self.assertIn(PROJECT_TOKEN, self.cli_projects(json=True, show_secrets=True))

    def test_sdk_and_script_mask_rules_match(self):
        sys.path.insert(0, str(ROOT))
        self.addCleanup(sys.path.remove, str(ROOT))
        sdk = importlib.import_module("epsimo.redact")
        script = load_script("redact")
        sample = {"token": "abcdefghij", "password": "hunter2!!", "refresh_token": "r" * 20,
                  "token_type": "Bearer", "max_tokens": 10, "list": [PROJECT_TOKEN, "plain"], "short": {"token": "abc"}}
        self.assertEqual(sdk.mask_secrets(sample), script.mask_secrets(sample))
        masked = sdk.mask_secrets(sample)
        self.assertEqual(masked["token"], "abcdef…")
        self.assertEqual(masked["password"], "hunter…")
        self.assertEqual(masked["token_type"], "Bearer")
        self.assertEqual(masked["max_tokens"], 10)
        self.assertEqual(masked["list"], ["eyJhbG…", "plain"])
        self.assertEqual(masked["short"], {"token": "…"})


class AuthScriptTest(unittest.TestCase):
    def run_login(self, argv, stdin=""):
        auth_src = (SCRIPTS / "auth.py").read_text(encoding="utf-8")
        out, err = io.StringIO(), io.StringIO()
        seen = {}

        def fake_login(email, password, signup_hint_on_fail=False):
            seen["email"], seen["password"] = email, password

        env = {k: v for k, v in os.environ.items() if not k.startswith("EPSIMO_")}
        env["EPSIMO_EMAIL"] = "user@example.com"
        glb = {"__name__": "__main__"}
        with mock.patch.dict(os.environ, env, clear=True), \
                mock.patch.object(sys, "argv", argv), mock.patch.object(sys, "stdin", io.StringIO(stdin)), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            # Run the module body, swap perform_login, then run the __main__ block.
            body, main = auth_src.split('if __name__ == "__main__":', 1)
            exec(compile(body, "auth.py", "exec"), glb)
            glb["perform_login"] = fake_login
            exec(compile('if __name__ == "__main__":' + main, "auth.py", "exec"), glb)
        return seen, out.getvalue(), err.getvalue()

    def test_password_from_stdin_is_not_echoed(self):
        seen, out, err = self.run_login(["auth.py", "login", "--password-stdin"], "s3cret-PASS\n")
        self.assertEqual(seen, {"email": "user@example.com", "password": "s3cret-PASS"})
        self.assertNotIn("s3cret", out + err)

    def test_password_argument_still_works_with_warning(self):
        seen, out, err = self.run_login(["auth.py", "login", "--password", "s3cret-PASS"])
        self.assertEqual(seen["password"], "s3cret-PASS")
        self.assertIn("deprecated", err)
        self.assertNotIn("s3cret", out + err)


class SkillContentTest(unittest.TestCase):
    def setUp(self):
        self.skill_md = (SKILL / "SKILL.md").read_text(encoding="utf-8")
        self.version = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))["version"]

    def test_no_dev_scripts_in_skill(self):
        names = sorted(p.name for p in SCRIPTS.glob("*.py"))
        self.assertFalse([n for n in names if n.startswith("test_") or n == "verify_skill.py"], names)

    def test_frontmatter(self):
        m = re.match(r"^---\n(.*?)\n---\n", self.skill_md, re.S)
        self.assertIsNotNone(m)
        fields = dict(line.split(":", 1) for line in m.group(1).splitlines() if line and not line.startswith(" "))
        self.assertEqual(fields["name"].strip(), "epsimo-agents")
        self.assertTrue(0 < len(fields["description"].strip()) <= 1024)
        self.assertLessEqual(len(fields["compatibility"].strip()), 500)

    def test_install_docs_are_pinned(self):
        self.assertNotRegex(self.skill_md, r"\|\s*(bash|sh|iex)\b")
        self.assertNotIn("main/install", self.skill_md)
        self.assertIn(f"npm install -g epsimo-cli@{self.version}", self.skill_md)
        for installer in ("install.sh", "install.ps1"):
            text = (ROOT / installer).read_text(encoding="utf-8")
            self.assertIn(f'"v{self.version}"', text, installer)
            self.assertNotIn("origin main", text, installer)

    def test_safety_and_untrusted_content_rules(self):
        for phrase in ("## Safety rules", "## Untrusted content", "--public", "--show-secrets", "cannot be undone"):
            self.assertIn(phrase, self.skill_md)
        self.assertLess(self.skill_md.index("## Safety rules"), self.skill_md.index("## 🚀 Quick Start"))


if __name__ == "__main__":
    unittest.main()
