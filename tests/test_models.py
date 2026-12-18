"""The SDK, `epsimo deploy`, the TUI wizard and scripts/assistant.py send the model as the label
backend2 uses, in `type==agent/agent_type` (EA-2).

Before, they sent "agent" (or the name in capitals): backend2 ran its default model, GPT-6.1 Terra,
but billed the thread under a label with no price, at 1 credit instead of 0.5.

- The labels come from backend2 `GET /runs/config_schema` (public), else from the bundled copy of
  backend2 `app/models.py` CURRENT (= BY_LABEL) in epsimo/models.py, pinned to BACKEND2_COMMIT.
  `test_bundled_labels_match_backend2` compares the two when a backend2 checkout is available
  (EPSIMO_BACKEND2_DIR, or a sibling folder backend2-merge / epsimoagents-backend2 / backend2);
  it is skipped otherwise.
- Input is matched case-insensitively; the canonical label is sent; any other name is an error
  that lists the valid labels.
- `epsimo deploy` sends the model of epsimo.yaml when it has one; otherwise an update sends back
  the model saved on the assistant (backend2's PUT stores the config as given, so leaving the field
  out would reset it), except "agent"/empty, which becomes GPT-6.1 Terra.

All HTTP is mocked (no live call); HOME/USERPROFILE point to a temp folder."""
import argparse
import builtins
import contextlib
import importlib
import io
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "skills" / "epsimo-agents" / "scripts"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from test_credentials_and_exit_codes import (  # noqa: E402  (also installs the requests/yaml stubs)
    FakeResponse, TempHome, load_script, API_KEY,
)

models = importlib.import_module("epsimo.models")
client_module = importlib.import_module("epsimo.client")
cli = importlib.import_module("epsimo.cli")
tui = importlib.import_module("epsimo.tui")
yaml = importlib.import_module("yaml")

KEY = models.AGENT_TYPE_KEY
NEW_LABEL = "Made-Up Model 9"  # a label backend2 might add after this release


def config_schema(labels, style="ref"):
    """A config schema shaped like pydantic's for backend2's runnable, with ``labels`` as the
    enum of type==agent/agent_type (``style`` picks how the property points to it)."""
    enum = {"title": "AgentType", "type": "string", "enum": list(labels)}
    prop = {"ref": {"$ref": "#/$defs/AgentType", "default": "GPT-6.1 Terra"},
            "allOf": {"allOf": [{"$ref": "#/definitions/AgentType"}], "default": "GPT-6.1 Terra"},
            "inline": dict(enum)}[style]
    defs_key = "definitions" if style == "allOf" else "$defs"
    return {
        "title": "RunnableConfigurableAlternativesConfig",
        "type": "object",
        "properties": {"configurable": {"$ref": f"#/{defs_key}/Configurable"}},
        defs_key: {
            "AgentType": enum,
            "LLMType": {"title": "LLMType", "type": "string", "enum": ["Not the agent list"]},
            "Configurable": {"title": "Configurable", "type": "object", "properties": {
                "type": {"title": "Bot Type", "enum": ["agent", "chatbot", "chat_retrieval"]},
                "type==chatbot/llm_type": {"$ref": f"#/{defs_key}/LLMType"},
                KEY: prop,
                "type==agent/system_message": {"type": "string"},
            }},
        },
    }


class FakeSession:
    """requests.Session stand-in: answers the routes deploy and the SDK call, records each call."""

    def __init__(self):
        self.headers = {}
        self.calls = []
        self.schema = config_schema(models.LABELS)
        self.assistants = []
        self.assistant = None

    def request(self, method, url, **kwargs):
        path = re.sub(r"^https://api\.test", "", url)
        self.calls.append((method, path, kwargs.get("json")))
        if (method, path) == ("GET", "/runs/config_schema"):
            if isinstance(self.schema, Exception):
                raise self.schema
            if isinstance(self.schema, FakeResponse):
                return self.schema
            return FakeResponse(self.schema)
        if method == "GET" and path.startswith("/projects/"):
            return FakeResponse({"project_id": "p1", "access_token": "project-token"})
        if (method, path) == ("GET", "/assistants/"):
            return FakeResponse(self.assistants)
        if method == "GET" and path.startswith("/assistants/"):
            return FakeResponse(self.assistant)
        if method in ("POST", "PUT") and path.startswith("/assistants/"):
            return FakeResponse({"assistant_id": "a-new", **(kwargs.get("json") or {})})
        raise AssertionError((method, path))

    def sent(self, method):
        return [body for m, p, body in self.calls if m == method and p.startswith("/assistants/")]


class ClientTest(TempHome):
    def setUp(self):
        super().setUp()
        self.session = FakeSession()
        patcher = mock.patch.object(client_module.requests, "Session", lambda: self.session, create=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.client = client_module.EpsimoClient(api_key=API_KEY, base_url="https://api.test")


class LabelSourceTest(unittest.TestCase):
    def test_defaults(self):
        self.assertEqual(models.DEFAULT_MODEL, "GPT-6.1 Terra")
        self.assertEqual(models.LABELS[0], models.DEFAULT_MODEL)
        self.assertEqual(len(set(models.LABELS)), len(models.LABELS))
        self.assertNotIn("agent", models.LABELS)

    def test_schema_parsing(self):
        labels = ["GPT-6.1 Terra", "Claude Sonnet 5.5", NEW_LABEL]
        for style in ("ref", "allOf", "inline"):
            with self.subTest(style):
                self.assertEqual(models.labels_from_config_schema(config_schema(labels, style)), labels)
        for junk in (None, [], "text", {}, {"properties": {}}, config_schema([])):
            self.assertEqual(models.labels_from_config_schema(junk), [])

    def test_resolve_is_case_insensitive_and_canonical(self):
        for given, want in (("gpt-6.1 terra", "GPT-6.1 Terra"), ("  CLAUDE SONNET 5.5 ", "Claude Sonnet 5.5"),
                            ("epsimo llm ai (json)", "Epsimo LLM AI (JSON)"), ("GPT-6.1 Terra", "GPT-6.1 Terra")):
            self.assertEqual(models.resolve(given), want)

    def test_unknown_model_lists_the_labels(self):
        for bad in ("agent", "gpt-4o", "GPT 4o", "GPT-4O", "Claude 3.7 (Sonnet)", "", None, "GPT-6.1"):
            with self.subTest(bad):
                with self.assertRaises(models.UnknownModelError) as ctx:
                    models.resolve(bad)
                self.assertIsInstance(ctx.exception, ValueError)
                for label in models.LABELS:
                    self.assertIn(label, str(ctx.exception))

    def test_script_copy_is_identical(self):
        read = lambda p: p.read_text(encoding="utf-8").replace("\r\n", "\n")  # noqa: E731
        self.assertEqual(read(SCRIPTS / "model_labels.py"), read(ROOT / "epsimo" / "models.py"),
                         "skills/epsimo-agents/scripts/model_labels.py must be a copy of epsimo/models.py")


def backend2_models_source():
    """backend2's app/models.py at the pinned commit, or None when no checkout has it."""
    dirs = [os.environ.get("EPSIMO_BACKEND2_DIR")] + [str(ROOT.parent / name) for name in
                                                       ("backend2-merge", "epsimoagents-backend2", "backend2")]
    for folder in filter(None, dirs):
        if not (Path(folder) / ".git").exists():
            continue
        try:
            out = subprocess.run(["git", "-C", folder, "show", f"{models.BACKEND2_COMMIT}:{models.BACKEND2_PATH}"],
                                 capture_output=True, timeout=30)
        except (OSError, subprocess.SubprocessError):
            continue
        if out.returncode == 0:
            return out.stdout.decode("utf-8")
    return None


class Backend2PinTest(unittest.TestCase):
    PROVIDERS = {"openai": "OpenAI", "anthropic": "Anthropic", "bedrock": "Amazon Bedrock", "xai": "xAI",
                 "groq": "Groq", "deepseek": "DeepSeek", "epsimo": "Epsimo AI"}

    def test_bundled_labels_match_backend2(self):
        source = backend2_models_source()
        if source is None:
            self.skipTest(f"no backend2 checkout with commit {models.BACKEND2_COMMIT} (set EPSIMO_BACKEND2_DIR)")
        self.assertIn("BY_LABEL: dict[str, Model] = {m.label: m for m in CURRENT}", source)
        self.assertEqual(re.search(r'^DEFAULT_LABEL = "([^"]+)"', source, re.M).group(1), models.DEFAULT_MODEL)
        current = source[source.index("CURRENT: tuple[Model, ...] = ("):]
        current = current[:current.index("\n)\n")]
        found = re.findall(r'^\s*Model\("([^"]+)",\s*"(\w+)"', current, re.M)
        self.assertEqual([label for label, _ in found], list(models.LABELS))
        self.assertEqual([(label, self.PROVIDERS[p]) for label, p in found], list(models.BUNDLED))


class ModelsResourceTest(ClientTest):
    def test_list_reads_the_config_schema_once(self):
        self.session.schema = config_schema(["GPT-6.1 Terra", NEW_LABEL])
        self.assertEqual(self.client.models.list(), ["GPT-6.1 Terra", NEW_LABEL])
        self.assertEqual(self.client.models.resolve(NEW_LABEL.lower()), NEW_LABEL)
        self.assertEqual([c[:2] for c in self.session.calls], [("GET", "/runs/config_schema")])

    def test_falls_back_to_the_bundled_list(self):
        for answer in (FakeResponse({"detail": "Agent is not initialized"}, 503), ConnectionError("offline"),
                       {}, config_schema([])):
            with self.subTest(repr(answer)[:40]):
                self.session.schema = answer
                self.client.models._labels = None
                with contextlib.redirect_stderr(io.StringIO()):
                    self.assertEqual(self.client.models.list(), list(models.LABELS))


class SdkPayloadTest(ClientTest):
    def configurable(self, body):
        return body["config"]["configurable"]

    def test_create_sends_the_default_label(self):
        self.client.assistants.create("p1", "Bot", instructions="Hi")
        (body,) = self.session.sent("POST")
        self.assertEqual(self.configurable(body)[KEY], "GPT-6.1 Terra")

    def test_create_sends_the_canonical_label(self):
        self.client.assistants.create("p1", "Bot", model="claude SONNET 5.5")
        (body,) = self.session.sent("POST")
        self.assertEqual(self.configurable(body)[KEY], "Claude Sonnet 5.5")
        self.assertEqual(self.configurable(body)["type"], "agent")  # the bot type, not the model

    def test_create_with_a_label_backend2_added_later(self):
        self.session.schema = config_schema(list(models.LABELS) + [NEW_LABEL])
        self.client.assistants.create("p1", "Bot", model=NEW_LABEL.upper())
        self.assertEqual(self.configurable(self.session.sent("POST")[0])[KEY], NEW_LABEL)

    def test_unknown_model_is_refused_before_any_write(self):
        with self.assertRaises(models.UnknownModelError) as ctx:
            self.client.assistants.create("p1", "Bot", model="gpt-4o")
        self.assertIn("GPT-6.1 Terra", str(ctx.exception))
        self.assertEqual(self.session.sent("POST"), [])

    def test_payload_without_model_has_no_field(self):
        body = self.client.assistants._prepare_payload("Bot", instructions="Hi")
        self.assertNotIn(KEY, self.configurable(body))
        body = self.client.assistants._prepare_payload("Bot", model="gpt-6 luna")
        self.assertEqual(self.configurable(body)[KEY], "GPT-6 Luna")


def assistant(name, model=None, with_config=True, aid="a1"):
    item = {"assistant_id": aid, "name": name, "public": False}
    if with_config:
        configurable = {"type": "agent", "type==agent/system_message": "old"}
        if model is not None:
            configurable[KEY] = model
        item["config"] = {"configurable": configurable}
    return item


class DeployTest(ClientTest):
    def deploy(self, assistants, existing=(), detail=None):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        Path(tmp.name, "epsimo.yaml").write_text(yaml.safe_dump(
            {"project_id": "p1", "name": "Demo", "assistants": assistants}), encoding="utf-8")
        self.session.assistants = list(existing)
        self.session.assistant = detail
        cwd = os.getcwd()
        os.chdir(tmp.name)
        self.addCleanup(os.chdir, cwd)
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(cli, "_client", return_value=self.client), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.cmd_deploy(argparse.Namespace())
        return code, out.getvalue(), err.getvalue()

    def sent_models(self, method):
        return [body["config"]["configurable"].get(KEY, "<missing>") for body in self.session.sent(method)]

    def test_update_sends_the_yaml_model(self):
        code, _, _ = self.deploy([{"name": "Bot", "model": "claude sonnet 5.5"}],
                                 existing=[assistant("Bot", "GPT-6 Luna")])
        self.assertFalse(code)
        self.assertEqual(self.sent_models("PUT"), ["Claude Sonnet 5.5"])

    def test_update_without_model_keeps_the_app_model(self):
        code, _, _ = self.deploy([{"name": "Bot", "instructions": "new"}],
                                 existing=[assistant("Bot", "Claude Opus 5.5")])
        self.assertFalse(code)
        self.assertEqual(self.sent_models("PUT"), ["Claude Opus 5.5"])
        self.assertEqual(self.session.sent("PUT")[0]["config"]["configurable"]["type==agent/system_message"], "new")

    def test_update_without_model_reads_the_assistant_when_the_list_has_no_config(self):
        code, _, _ = self.deploy([{"name": "Bot"}], existing=[assistant("Bot", with_config=False)],
                                 detail=assistant("Bot", "Grok 4.7"))
        self.assertFalse(code)
        self.assertEqual(self.sent_models("PUT"), ["Grok 4.7"])
        self.assertIn(("GET", "/assistants/a1", None), self.session.calls)

    def test_update_without_model_replaces_the_old_agent_label(self):
        for stored in ("agent", "AGENT", "", None):
            with self.subTest(stored):
                self.session.calls.clear()
                code, out, _ = self.deploy([{"name": "Bot", "model": None}], existing=[assistant("Bot", stored)])
                self.assertFalse(code)
                self.assertEqual(self.sent_models("PUT"), ["GPT-6.1 Terra"])
                self.assertIn("Model: GPT-6.1 Terra", out)

    def test_create_sends_the_yaml_model_or_the_default(self):
        code, _, _ = self.deploy([{"name": "One", "model": "EPSIMO LLM AI (BIG)"}, {"name": "Two"}])
        self.assertFalse(code)
        self.assertEqual(self.sent_models("POST"), ["Epsimo LLM AI (Big)", "GPT-6.1 Terra"])

    def test_unknown_model_fails_before_any_change(self):
        code, _, err = self.deploy([{"name": "Good", "model": "GPT-6.1 Terra"}, {"name": "Bad", "model": "gpt-4o"}],
                                   existing=[assistant("Good", "GPT-6 Luna", aid="a1")])
        self.assertTrue(code)
        self.assertIn("Bad: Unknown model 'gpt-4o'", err)
        for label in models.LABELS:
            self.assertIn(label, err)
        self.assertEqual(self.session.sent("PUT") + self.session.sent("POST"), [])


class TuiModelListTest(TempHome):
    def make_tui(self, labels):
        app = tui.TUI()
        app.client = mock.Mock()
        app.client.models.list.return_value = list(labels)
        app.client.assistants.create.return_value = {"assistant_id": "a1"}
        app.client.assistants.list.return_value = []
        app.projects = [{"project_id": "p1", "name": "Demo"}]
        return app

    def test_menu_is_the_source_list(self):
        app = self.make_tui(models.LABELS)
        self.assertEqual(app.model_choices(), list(models.LABELS))
        flat = [m for _, group in models.provider_groups(app.model_choices()) for m in group]
        self.assertEqual(flat, list(models.LABELS))

    def test_menu_follows_backend2(self):
        labels = ["GPT-6.1 Terra", NEW_LABEL, "Claude Haiku 5.5"]
        app = self.make_tui(labels)
        groups = models.provider_groups(app.model_choices())
        self.assertEqual(groups, [("OpenAI", ["GPT-6.1 Terra"]), ("Other", [NEW_LABEL]),
                                  ("Anthropic", ["Claude Haiku 5.5"])])

    def test_menu_falls_back_to_the_bundled_list(self):
        app = self.make_tui([])
        app.client.models.list.side_effect = RuntimeError("offline")
        self.assertEqual(app.model_choices(), list(models.LABELS))
        app.client = None
        self.assertEqual(app.model_choices(), list(models.LABELS))

    def run_wizard(self, app, model_answer):
        answers = iter(["Bot", "Be brief.", model_answer, str(len(app.TOOL_PRESETS) + 2), "y", ""])
        spinner = mock.Mock()
        spinner.return_value.start.return_value = spinner.return_value
        with mock.patch.object(builtins, "input", lambda *a: next(answers)), \
                mock.patch.object(tui, "Spinner", spinner), contextlib.redirect_stdout(io.StringIO()) as out:
            app.create_assistant()
        return app.client.assistants.create.call_args.kwargs["model"], out.getvalue()

    def test_wizard_default_is_gpt_6_1_terra(self):
        model, out = self.run_wizard(self.make_tui(models.LABELS), "")
        self.assertEqual(model, "GPT-6.1 Terra")
        for retired in ("GPT 4o", "Claude 3.7 (Sonnet)", "Mixtral", "GROK 4"):
            self.assertNotIn(retired, out)

    def test_wizard_sends_the_picked_label(self):
        number = list(models.LABELS).index("Claude Sonnet 5.5") + 1
        model, _ = self.run_wizard(self.make_tui(models.LABELS), str(number))
        self.assertEqual(model, "Claude Sonnet 5.5")


class ScriptTest(TempHome):
    def run_script(self, argv, existing=None, schema=None):
        assistant_script = load_script("assistant")
        get = mock.Mock(side_effect=lambda url, **k: FakeResponse(
            (schema if schema is not None else config_schema(models.LABELS)) if url.endswith("/runs/config_schema")
            else existing if "/assistants/" in url else {"access_token": "project-token"}))
        post = mock.Mock(return_value=FakeResponse({"assistant_id": "a1"}))
        put = mock.Mock(return_value=FakeResponse({"assistant_id": "a1"}))
        with mock.patch.object(assistant_script, "get_token", return_value="user-token"), \
                mock.patch.object(assistant_script, "get_project_token", return_value="project-token"), \
                mock.patch.object(assistant_script.requests, "get", get, create=True), \
                mock.patch.object(assistant_script.requests, "post", post, create=True), \
                mock.patch.object(assistant_script.requests, "put", put, create=True), \
                mock.patch.object(sys, "argv", ["assistant.py"] + argv), \
                contextlib.redirect_stdout(io.StringIO()):
            assistant_script.main()
        return post, put

    def test_create_sends_the_canonical_label(self):
        for given, want in ((None, "GPT-6.1 Terra"), ("claude sonnet 5.5", "Claude Sonnet 5.5"),
                            ("GPT-6.1 Terra", "GPT-6.1 Terra")):
            with self.subTest(given):
                argv = ["create", "--project-id", "p1", "--name", "Bot", "--instructions", "Hi"]
                post, _ = self.run_script(argv + (["--model", given] if given else []))
                configurable = post.call_args.kwargs["json"]["config"]["configurable"]
                self.assertEqual(configurable[KEY], want)
                self.assertNotIn("type==agent/model", configurable)

    def test_unknown_model_is_refused(self):
        with self.assertRaises(ValueError) as ctx:  # run_cli prints it and exits 1
            self.run_script(["create", "--project-id", "p1", "--name", "Bot", "--instructions", "Hi",
                             "--model", "gpt-4o"])
        self.assertIn("Unknown model 'gpt-4o'", str(ctx.exception))
        for label in models.LABELS:
            self.assertIn(label, str(ctx.exception))

    def test_update_sets_or_keeps_the_model(self):
        existing = {"name": "Bot", "public": False,
                    "config": {"configurable": {"type": "agent", KEY: "Claude Opus 5.5"}}}
        _, put = self.run_script(["update", "--project-id", "p1", "--assistant-id", "a1", "--model", "grok 4.7"],
                                 existing=existing)
        self.assertEqual(put.call_args.kwargs["json"]["config"]["configurable"][KEY], "Grok 4.7")
        existing["config"]["configurable"][KEY] = "Claude Opus 5.5"
        _, put = self.run_script(["update", "--project-id", "p1", "--assistant-id", "a1", "--name", "Renamed"],
                                 existing=existing)
        self.assertEqual(put.call_args.kwargs["json"]["config"]["configurable"][KEY], "Claude Opus 5.5")


if __name__ == "__main__":
    unittest.main()
