"""The sign-up instructions send people to the shared Epsimo AI sign-up, then to API and access in
Epsimo AI Agents for the key (epsimoai.com mirrors them, see scripts/check-skill-facts.mjs there)."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILL_MD = ROOT / "skills" / "epsimo-agents" / "SKILL.md"
SHARED_SIGNUP = "https://apps.epsimoai.com/?signup=1"
APP_LOGIN = "https://chat2.epsimoagents.com/login"
API_KEY_PAGE = "https://chat2.epsimoagents.com/settings/api"
SIGNUP_WORDS = re.compile(r"sign[\s-]?up|register|create (an|your) account|registration", re.I)


def read(path):
    return path.read_text(encoding="utf-8")


def credentials_section(markdown):
    m = re.search(r"^## Credentials\r?\n(.*?)^## ", markdown, re.S | re.M)
    assert m, "SKILL.md has no '## Credentials' section"
    return m.group(1)


class SkillSignupTest(unittest.TestCase):
    def setUp(self):
        self.credentials = credentials_section(read(SKILL_MD))
        self.lines = self.credentials.splitlines()

    def test_signup_line_names_the_shared_signup(self):
        signup = [l for l in self.lines if l.startswith("- Sign up:")]
        self.assertEqual(len(signup), 1, self.lines)
        self.assertIn(SHARED_SIGNUP, signup[0])
        self.assertIn("Epsimo AI account", signup[0])
        self.assertIn("100 free one-time credits", signup[0])

    def test_app_login_is_never_stated_as_a_signup_url(self):
        # epsimoai.com reads every URL on a line with sign-up words as a sign-up URL.
        for line in read(SKILL_MD).splitlines():
            if SIGNUP_WORDS.search(line):
                self.assertNotIn(APP_LOGIN, line, line)

    def test_api_key_step_follows_signup(self):
        key = [l for l in self.lines if l.startswith("- Get an API key:")]
        self.assertEqual(len(key), 1, self.lines)
        for phrase in (APP_LOGIN, "Sign in with your Epsimo AI account", "API and access", API_KEY_PAGE, "shown only once"):
            self.assertIn(phrase, key[0])
        self.assertLess(self.credentials.index("- Sign up:"), self.credentials.index("- Get an API key:"))

    def test_shared_signup_accounts_use_an_api_key(self):
        self.assertRegex(self.credentials, r"no Epsimo AI Agents password.*`EPSIMO_API_KEY`")

    def test_brand_in_signup_text(self):
        for line in self.lines[:12]:
            if line.startswith(("- Sign up:", "- Get an API key:")):
                self.assertNotIn("EpsimoAgents", line)


class OtherCopiesTest(unittest.TestCase):
    def test_readme_and_getting_started(self):
        for path in (ROOT / "README.md", ROOT / "docs" / "getting-started.md"):
            text = read(path)
            self.assertIn(SHARED_SIGNUP, text, path)
            self.assertIn(API_KEY_PAGE, text, path)
            self.assertNotIn(f"account at {APP_LOGIN}", text, path)
            self.assertNotIn("the CLI will offer to create one", text, path)

    def test_auth_help_points_to_the_shared_signup(self):
        cli = read(ROOT / "epsimo" / "cli.py")
        start = cli.index('add_parser("auth"')
        auth_help = cli[start:cli.index("auth_parser.add_argument", start)]
        for phrase in (SHARED_SIGNUP, API_KEY_PAGE, "EPSIMO_API_KEY", "Epsimo AI Agents"):
            self.assertIn(phrase, auth_help)


if __name__ == "__main__":
    unittest.main()
