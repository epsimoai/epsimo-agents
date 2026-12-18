"""`epsimo deploy`, `client.assistants.update` and `scripts/assistant.py update` keep the settings
they do not manage.

backend2's `PUT /assistants/{id}` stores the config it receives as the whole new config
(app/api/assistants.py `upsert_assistant` -> `_stored_config`), and stores the `metadata` field as
`config.metadata`. Before, deploy sent only name/model/instructions/tools and `metadata: {}`, so the
access mode, public token and credit limit, tools added in the app, an OpenAI account and the
metadata were lost on every deploy; `assistant.py update` wrote `config.system_prompt` and
`config.tools`, which backend2 never reads.

Now the saved assistant is read first and only the fields epsimo.yaml (or the script's flags) set
are replaced. All HTTP is mocked (no live call); HOME/USERPROFILE point to a temp folder."""
import copy
import importlib
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

import test_models as tm  # noqa: E402  (module import: its test classes are not collected again here)

assistants_module = importlib.import_module("epsimo.resources.assistants")
merge_payload = assistants_module.merge_payload

KEY = tm.KEY
SYS = "type==agent/system_message"
TOOLS = "type==agent/tools"
APP_TOOL = {"id": "mcp-1", "name": "CRM", "type": "mcp", "description": "Added in the app",
            "config": {"url": "https://crm.example.test/mcp"}}
METADATA = {"source": "chat2", "label": "support"}


def app_assistant(aid="a1"):
    """An assistant as its owner reads it after changing settings in Epsimo AI Agents."""
    return {
        "assistant_id": aid,
        "name": "Bot",
        "public": True,
        "config": {
            "configurable": {
                "type": "agent",
                KEY: "Claude Opus 5.5",
                SYS: "Saved instructions",
                TOOLS: [copy.deepcopy(APP_TOOL)],
                "type==agent/access_mode": "public_token",
                "type==agent/public_token": "epsimo_pub_made_up",
                "type==agent/public_max_credits": 25,
                "type==agent/retrieval_description": "Product docs",
                "openai_account": {"api_key": "made-up", "base_url": "https://api.example.test"},
            },
            "metadata": copy.deepcopy(METADATA),
        },
    }


def without(configurable, *keys):
    return {k: v for k, v in configurable.items() if k not in keys}


class DeployKeepsSettingsTest(tm.ClientTest):
    deploy = tm.DeployTest.deploy

    def run_deploy(self, entry):
        saved = app_assistant()
        code, out, err = self.deploy([entry], existing=[copy.deepcopy(saved)], detail=copy.deepcopy(saved))
        self.assertFalse(code, err)
        (body,) = self.session.sent("PUT")
        self.assertIn(("GET", "/assistants/a1", None), self.session.calls)
        return saved, body

    def test_deploy_with_only_a_name_changes_nothing(self):
        saved, body = self.run_deploy({"name": "Bot"})
        self.assertEqual(body["config"], saved["config"])
        self.assertEqual(body["metadata"], METADATA)
        self.assertTrue(body["public"])
        self.assertEqual(body["name"], "Bot")

    def test_deploy_never_sends_empty_metadata(self):
        _, body = self.run_deploy({"name": "Bot", "instructions": "New"})
        self.assertEqual(body["metadata"], METADATA)
        self.assertEqual(body["config"]["metadata"], METADATA)

    def test_managed_keys_overwrite_and_the_rest_stays(self):
        saved, body = self.run_deploy({"name": "Bot", "model": "grok 4.7", "instructions": "New instructions",
                                       "tools": ["retrieval", {"type": "search_tavily", "max_results": 3}]})
        configurable = body["config"]["configurable"]
        self.assertEqual(configurable[KEY], "Grok 4.7")
        self.assertEqual(configurable[SYS], "New instructions")
        self.assertEqual([t["type"] for t in configurable[TOOLS]], ["retrieval", "search_tavily"])
        self.assertEqual(configurable[TOOLS][1]["config"], {"max_results": 3})
        self.assertEqual(without(configurable, KEY, SYS, TOOLS),
                         without(saved["config"]["configurable"], KEY, SYS, TOOLS))
        self.assertEqual(body["metadata"], METADATA)
        self.assertTrue(body["public"])

    def test_without_tools_the_app_tools_stay(self):
        _, body = self.run_deploy({"name": "Bot", "instructions": "New"})
        self.assertEqual(body["config"]["configurable"][TOOLS], [APP_TOOL])
        self.assertEqual(body["config"]["configurable"][KEY], "Claude Opus 5.5")

    def test_empty_values_in_the_yaml_are_set(self):
        _, body = self.run_deploy({"name": "Bot", "instructions": "", "tools": []})
        self.assertEqual(body["config"]["configurable"][SYS], "")
        self.assertEqual(body["config"]["configurable"][TOOLS], [])

    def test_a_new_assistant_gets_the_defaults_and_no_metadata(self):
        code, _, err = self.deploy([{"name": "New"}])
        self.assertFalse(code, err)
        (body,) = self.session.sent("POST")
        configurable = body["config"]["configurable"]
        self.assertEqual((configurable[KEY], configurable[SYS], configurable[TOOLS]), ("GPT-6.1 Terra", "", []))
        self.assertNotIn("metadata", body)
        self.assertIs(body["public"], False)


class SdkUpdateMergesTest(tm.ClientTest):
    def test_update_reads_the_saved_assistant_and_merges(self):
        self.session.assistant = app_assistant()
        payload = self.client.assistants._prepare_payload("Bot", instructions="Changed")
        self.client.assistants.update("p1", "a1", payload)
        self.assertEqual([c[:2] for c in self.session.calls if c[1].startswith("/assistants/")],
                         [("GET", "/assistants/a1"), ("PUT", "/assistants/a1")])
        (body,) = self.session.sent("PUT")
        saved = app_assistant()
        self.assertEqual(body["config"]["configurable"], {**saved["config"]["configurable"], SYS: "Changed"})
        self.assertEqual(body["metadata"], METADATA)
        self.assertTrue(body["public"])

    def test_update_without_merge_sends_the_payload_as_given(self):
        payload = {"name": "Bot", "config": {"configurable": {SYS: "Only this"}}, "public": False}
        self.client.assistants.update("p1", "a1", copy.deepcopy(payload), merge=False)
        self.assertEqual(self.session.sent("PUT"), [payload])
        self.assertNotIn("GET", [c[0] for c in self.session.calls if c[1].startswith("/assistants/")])

    def test_payload_has_only_the_fields_given(self):
        body = self.client.assistants._prepare_payload("Bot")
        self.assertEqual(body["config"], {"configurable": {"type": "agent"}})
        self.assertNotIn("metadata", body)
        self.assertNotIn("public", body)


class MergePayloadTest(unittest.TestCase):
    def test_inputs_are_not_modified(self):
        saved, payload = app_assistant(), {"name": "Bot", "config": {"configurable": {SYS: "x"}}}
        before = (copy.deepcopy(saved), copy.deepcopy(payload))
        merged = merge_payload(saved, payload)
        merged["config"]["configurable"][TOOLS].append("changed")
        self.assertEqual((saved, payload), before)

    def test_payload_metadata_name_and_public_win(self):
        merged = merge_payload(app_assistant(), {"name": "Renamed", "public": False, "metadata": {"source": "cli"},
                                                 "config": {"configurable": {}}})
        self.assertEqual((merged["name"], merged["public"]), ("Renamed", False))
        self.assertEqual(merged["metadata"], {"source": "cli"})
        self.assertEqual(merged["config"]["metadata"], {"source": "cli"})

    def test_top_level_config_keys_merge_too(self):
        saved = app_assistant()
        saved["config"]["recursion_limit"] = 10
        merged = merge_payload(saved, {"config": {"tags": ["a"], "configurable": {}}})
        self.assertEqual((merged["config"]["recursion_limit"], merged["config"]["tags"]), (10, ["a"]))

    def test_no_saved_metadata_sends_none(self):
        saved = app_assistant()
        del saved["config"]["metadata"]
        self.assertNotIn("metadata", merge_payload(saved, {"config": {"configurable": {SYS: "x"}}}))
        self.assertNotIn("metadata", merge_payload(None, {"name": "Bot", "config": {"configurable": {}}}))


class ScriptUpdateTest(tm.TempHome):
    run_script = tm.ScriptTest.run_script

    def update(self, *flags):
        saved = app_assistant()
        _, put = self.run_script(["update", "--project-id", "p1", "--assistant-id", "a1", *flags],
                                 existing=copy.deepcopy(saved))
        return saved, put.call_args.kwargs["json"]

    def test_instructions_write_the_system_message_key(self):
        saved, body = self.update("--instructions", "Be brief.")
        config = body["config"]
        self.assertEqual(config["configurable"][SYS], "Be brief.")
        self.assertNotIn("system_prompt", config)
        self.assertEqual(without(config["configurable"], SYS), without(saved["config"]["configurable"], SYS))
        self.assertEqual(config["metadata"], METADATA)
        self.assertTrue(body["public"])

    def test_tools_write_the_tools_key(self):
        saved, body = self.update("--tools", "Retrieval", "DuckDuckGo")
        config = body["config"]
        self.assertEqual([t["type"] for t in config["configurable"][TOOLS]], ["retrieval", "ddg_search"])
        self.assertNotIn("tools", config)
        self.assertEqual(without(config["configurable"], TOOLS), without(saved["config"]["configurable"], TOOLS))
        self.assertEqual(config["metadata"], METADATA)

    def test_empty_tools_clear_the_list(self):
        _, body = self.update("--tools")
        self.assertEqual(body["config"]["configurable"][TOOLS], [])

    def test_other_flags_keep_instructions_and_tools(self):
        saved, body = self.update("--name", "Renamed")
        self.assertEqual(body["name"], "Renamed")
        self.assertEqual(body["config"], saved["config"])

    def test_instructions_on_an_assistant_without_a_type(self):
        _, put = self.run_script(["update", "--project-id", "p1", "--assistant-id", "a1", "--instructions", "Hi"],
                                 existing={"name": "Bot", "config": {}})
        self.assertEqual(put.call_args.kwargs["json"]["config"]["configurable"], {"type": "agent", SYS: "Hi"})


class DocsListManagedKeysTest(unittest.TestCase):
    def test_configuration_doc_lists_the_managed_keys(self):
        text = (ROOT / "docs" / "configuration.md").read_text(encoding="utf-8")
        for field, key in assistants_module.DEPLOY_MANAGED_KEYS.items():
            with self.subTest(field):
                self.assertIn(f"`{field}`", text)
                self.assertIn(f"`{key}`", text)


if __name__ == "__main__":
    unittest.main()
