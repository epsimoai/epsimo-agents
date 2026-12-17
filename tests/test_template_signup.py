"""The app templates scaffolded by `epsimo create` never create an account with POST /auth/signup
(that route makes an Epsimo AI Agents-only account). The sign-in modal links to the shared
Epsimo AI sign-up instead, in a new tab."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEMPLATES = ROOT / "epsimo" / "templates"
AUTH_MODAL = TEMPLATES / "components" / "AuthModal" / "AuthModal.tsx"
AUTH_MODAL_CSS = TEMPLATES / "components" / "AuthModal" / "AuthModal.module.css"
SHARED_SIGNUP = "https://apps.epsimoai.com/?signup=1"
CODE_SUFFIXES = {".ts", ".tsx", ".js", ".jsx", ".mjs", ".tmpl", ".json", ".yaml"}


def template_files():
    for path in sorted(TEMPLATES.rglob("*")):
        if path.is_file() and path.suffix in CODE_SUFFIXES and "node_modules" not in path.parts:
            yield path


class TemplateSignupTest(unittest.TestCase):
    def setUp(self):
        self.modal = AUTH_MODAL.read_text(encoding="utf-8")

    def test_templates_never_call_auth_signup(self):
        files = list(template_files())
        self.assertIn(AUTH_MODAL, files)
        for path in files:
            with self.subTest(path.relative_to(ROOT).as_posix()):
                self.assertNotIn("/auth/signup", path.read_text(encoding="utf-8"))

    def test_modal_has_no_signup_tab(self):
        self.assertNotIn("'signup'", self.modal)
        self.assertNotIn("setMode", self.modal)
        self.assertNotIn("Create Account", self.modal)

    def test_modal_links_to_the_shared_signup_in_a_new_tab(self):
        self.assertIn(f"const SHARED_SIGNUP_URL = '{SHARED_SIGNUP}';", self.modal)
        anchors = re.findall(r"<a\b(.*?)>(.*?)</a>", self.modal, re.S)
        links = [(attrs, " ".join(text.split())) for attrs, text in anchors if "SHARED_SIGNUP_URL" in attrs]
        self.assertEqual(len(links), 1, anchors)
        attrs, text = links[0]
        self.assertIn("href={SHARED_SIGNUP_URL}", attrs)
        self.assertIn('target="_blank"', attrs)
        self.assertIn('rel="noopener noreferrer"', attrs)
        self.assertEqual(text, "Create your free Epsimo AI account")
        self.assertIn("No account yet?", self.modal)

    def test_modal_tells_shared_accounts_to_use_an_api_key(self):
        self.assertIn(
            "Signed up with your Epsimo AI account? Use an API key from API and access.",
            " ".join(self.modal.split()),
        )

    def test_modal_still_signs_in_with_email_and_password(self):
        self.assertIn("api.post('/auth/login'", self.modal)
        self.assertIn("body: { email, password }", self.modal)
        self.assertIn('type="password"', self.modal)
        self.assertIn("login(response.jwt_token", self.modal)

    def test_css_classes_used_by_the_modal_exist(self):
        css = AUTH_MODAL_CSS.read_text(encoding="utf-8")
        for name in set(re.findall(r"styles\.(\w+)", self.modal)):
            with self.subTest(name):
                self.assertRegex(css, rf"\.{name}\b")


if __name__ == "__main__":
    unittest.main()
