"""An app made by `epsimo create` has what `npm install` + `npm run build` need: a tsconfig.json
that maps `@/` to the app root, next-env.d.ts, a file behind every `@/...` and relative import,
the names it imports from them, and every npm package it imports in package.json.
The real `next build` runs in .github/workflows/scaffold-build.yml (too slow for this suite)."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEMPLATES = ROOT / "epsimo" / "templates"
CODE_SUFFIXES = (".ts", ".tsx")
RESOLVE_SUFFIXES = ("", ".ts", ".tsx", ".d.ts", ".js", ".jsx")
DEFAULT_API_URL = "https://backend2.epsimoagents.com"

IMPORT_RE = re.compile(
    r"""^\s*(?:import|export)\s+(?:type\s+)?(?P<clause>[\w*\s{},$]*?)\s*(?:from\s+)?['"](?P<spec>[^'"]+)['"]""",
    re.M,
)


def isolated_env(home):
    env = dict(os.environ)
    for name in ("EPSIMO_API_KEY", "EPSIMO_EMAIL", "EPSIMO_PASSWORD"):
        env.pop(name, None)
    env.update(HOME=home, USERPROFILE=home, PYTHONUTF8="1", PYTHONPATH=str(ROOT))
    return env


def imports(source):
    """(clause, specifier) for each import/export-from statement."""
    for m in IMPORT_RE.finditer(source):
        yield " ".join(m.group("clause").split()), m.group("spec")


def named_imports(clause):
    """Names in `{ A, B as C }` (the exported names A and B)."""
    m = re.search(r"\{([^}]*)\}", clause)
    if not m:
        return []
    names = []
    for part in m.group(1).split(","):
        part = part.strip()
        if part.startswith("type "):
            part = part[5:].strip()
        if part:
            names.append(part.split(" as ")[0].strip())
    return names


def default_import(clause):
    head = clause.split("{")[0].strip().rstrip(",").strip()
    return head if head and not head.startswith("*") else None


def exports_name(source, name):
    if re.search(rf"\bexport\s+(?:declare\s+)?(?:const|let|var|function\*?|async\s+function|class|interface|type|enum)\s+{re.escape(name)}\b", source):
        return True
    for m in re.finditer(r"\bexport\s*\{([^}]*)\}", source):
        for part in m.group(1).split(","):
            alias = part.strip().split(" as ")[-1].strip()
            if alias == name:
                return True
    return False


def has_default_export(source):
    return bool(re.search(r"\bexport\s+default\b", source))


def package_name(spec):
    parts = spec.split("/")
    return "/".join(parts[:2]) if spec.startswith("@") else parts[0]


class ScaffoldImportsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="epsimo-scaffold-")
        result = subprocess.run(
            [sys.executable, "-m", "epsimo", "create", "Scaffold Check"],
            cwd=cls.tmp, env=isolated_env(cls.tmp), capture_output=True, text=True,
            encoding="utf-8", timeout=60,
        )
        if result.returncode != 0:
            raise AssertionError(result.stdout + result.stderr)
        cls.app = Path(cls.tmp) / "scaffold-check"
        cls.code_files = sorted(p for p in cls.app.rglob("*") if p.is_file() and p.suffix in CODE_SUFFIXES
                                and "node_modules" not in p.parts)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, True)

    def resolve(self, importer, spec):
        if spec.startswith("@/"):
            base = self.app / spec[2:]
        else:
            base = (importer.parent / spec).resolve()
        for suffix in RESOLVE_SUFFIXES:
            candidate = Path(str(base) + suffix)
            if candidate.is_file():
                return candidate
        for name in ("index.ts", "index.tsx"):
            if (base / name).is_file():
                return base / name
        return None

    def local_imports(self):
        for path in self.code_files:
            for clause, spec in imports(path.read_text(encoding="utf-8")):
                if spec.startswith(("@/", "./", "../")):
                    yield path, clause, spec

    def test_tsconfig_maps_the_alias_to_the_app_root(self):
        config = json.loads((self.app / "tsconfig.json").read_text(encoding="utf-8"))
        self.assertEqual(config["compilerOptions"]["paths"], {"@/*": ["./*"]})
        self.assertIn("next-env.d.ts", config["include"])
        self.assertTrue((self.app / "next-env.d.ts").is_file())

    def test_app_has_env_example_and_gitignore(self):
        self.assertFalse(any(p.name.endswith(".tmpl") for p in self.app.rglob("*")))
        env = (self.app / ".env.example").read_text(encoding="utf-8")
        self.assertIn(f"NEXT_PUBLIC_EPSIMO_API_URL={DEFAULT_API_URL}\n", env)
        self.assertIn("NEXT_PUBLIC_EPSIMO_ASSISTANT_ID=\n", env)
        ignored = (self.app / ".gitignore").read_text(encoding="utf-8").splitlines()
        for pattern in ("/node_modules", "/.next/", "/out/", "/coverage", ".env*.local",
                        "*.tsbuildinfo", "next-env.d.ts"):
            self.assertIn(pattern, ignored)
        self.assertNotIn(".env.example", ignored)

    def test_next_and_eslint_config_next_versions_match(self):
        pkg = json.loads((self.app / "package.json").read_text(encoding="utf-8"))
        self.assertRegex(pkg["dependencies"]["next"], r"^14\.2\.\d+$")
        self.assertEqual(pkg["devDependencies"]["eslint-config-next"], pkg["dependencies"]["next"])
        self.assertEqual(pkg["dependencies"]["react"], "^18")

    def test_the_known_imports_are_scanned(self):
        specs = {spec for _, _, spec in self.local_imports()}
        for expected in ("@/lib/api-client", "@/contexts/AuthContext", "@/components/ui/Modal/Modal",
                         "@/components/ui/Input/Input", "@/components/ui/Button/Button", "@/components/epsimo"):
            self.assertIn(expected, specs)

    def test_every_local_import_resolves_to_a_file(self):
        missing = []
        for path, _, spec in self.local_imports():
            if self.resolve(path, spec) is None:
                missing.append(f"{path.relative_to(self.app).as_posix()}: {spec}")
        self.assertEqual(missing, [])

    def test_imported_names_are_exported(self):
        missing = []
        for path, clause, spec in self.local_imports():
            target = self.resolve(path, spec)
            if target is None or target.suffix not in CODE_SUFFIXES:
                continue  # CSS modules; unresolved imports fail the test above
            source = target.read_text(encoding="utf-8")
            where = f"{path.relative_to(self.app).as_posix()}: {spec}"
            for name in named_imports(clause):
                found = has_default_export(source) if name == "default" else exports_name(source, name)
                if not found:
                    missing.append(f"{where} has no export {name}")
            if default_import(clause) and not has_default_export(source):
                missing.append(f"{where} has no default export")
        self.assertEqual(missing, [])

    def test_page_renders_thread_chat_with_its_props(self):
        page = (self.app / "app" / "page.tsx").read_text(encoding="utf-8")
        self.assertIn('import { ThreadChat, AuthModal } from "@/components/epsimo";', page)
        self.assertIn("threadId={threadId}", page)
        self.assertNotIn("assistantId=", page)
        self.assertNotIn("onThreadCreated", page)
        layout = (self.app / "app" / "layout.tsx").read_text(encoding="utf-8")
        self.assertIn("<AuthProvider>{children}</AuthProvider>", layout)

    def test_every_imported_package_is_in_package_json(self):
        pkg = json.loads((self.app / "package.json").read_text(encoding="utf-8"))
        declared = set(pkg["dependencies"]) | set(pkg["devDependencies"])
        missing = set()
        for path in self.code_files:
            for _, spec in imports(path.read_text(encoding="utf-8")):
                if not spec.startswith(("@/", ".")) and package_name(spec) not in declared:
                    missing.add(f"{path.relative_to(self.app).as_posix()}: {spec}")
        self.assertEqual(missing, set())
        for name in ("remark-gfm", "react-syntax-highlighter", "react-markdown", "next", "react"):
            self.assertIn(name, pkg["dependencies"])
        self.assertIn("@types/react-syntax-highlighter", pkg["devDependencies"])

    def test_css_module_classes_exist(self):
        missing = []
        for path in self.code_files:
            source = path.read_text(encoding="utf-8")
            m = re.search(r"""import\s+styles\s+from\s+['"]([^'"]+\.module\.css)['"]""", source)
            if not m:
                continue
            css = self.resolve(path, m.group(1)).read_text(encoding="utf-8")
            for name in sorted(set(re.findall(r"styles\.(\w+)", source))):
                if not re.search(rf"\.{name}\b", css):
                    missing.append(f"{path.relative_to(self.app).as_posix()}: .{name}")
        self.assertEqual(missing, [])


class TemplateAuthStorageTest(unittest.TestCase):
    """The sign-in token stays in memory: no localStorage or cookies, one API base URL setting."""

    def template_sources(self):
        for path in sorted(TEMPLATES.rglob("*")):
            if path.is_file() and path.suffix in (".ts", ".tsx", ".tmpl"):
                yield path, path.read_text(encoding="utf-8")

    def test_no_browser_storage_or_cookies(self):
        storage = re.compile(r"\b(?:localStorage|sessionStorage|document\.cookie)\b\s*[.\[=]")
        for path, source in self.template_sources():
            with self.subTest(path.relative_to(ROOT).as_posix()):
                self.assertEqual(storage.findall(source), [])
        self.assertTrue(storage.search("localStorage.getItem('jwt_token')"))
        self.assertTrue(storage.search("document.cookie = 'a=b'"))

    def test_api_base_url_setting(self):
        client = (TEMPLATES / "next-mvp" / "lib" / "api-client.ts.tmpl").read_text(encoding="utf-8")
        self.assertIn(f"process.env.NEXT_PUBLIC_EPSIMO_API_URL || '{DEFAULT_API_URL}'", client)
        readme = (TEMPLATES / "next-mvp" / "README.md.tmpl").read_text(encoding="utf-8")
        self.assertIn("NEXT_PUBLIC_EPSIMO_API_URL", readme)
        self.assertIn(DEFAULT_API_URL, readme)
        for path, source in self.template_sources():
            with self.subTest(path.relative_to(ROOT).as_posix()):
                self.assertNotIn("NEXT_PUBLIC_API_URL", source)

    def test_auth_modal_offers_an_api_key_sign_in(self):
        modal = (TEMPLATES / "components" / "AuthModal" / "AuthModal.tsx").read_text(encoding="utf-8")
        self.assertIn("loginWithApiKey(apiKey)", modal)
        self.assertIn('label="Epsimo AI Agents API key"', modal)
        context = (TEMPLATES / "next-mvp" / "contexts" / "AuthContext.tsx.tmpl").read_text(encoding="utf-8")
        self.assertIn("setAuthToken(key)", context)
        self.assertIn("setAuthToken(null)", context)

    def test_template_dotfiles_are_packaged(self):
        # package-data "templates/**/*" skips names that start with a dot; "templates/**/.*" adds them.
        dotfiles = sorted(p.relative_to(TEMPLATES).as_posix() for p in TEMPLATES.rglob(".*"))
        self.assertEqual(dotfiles, ["next-mvp/.env.example.tmpl", "next-mvp/.gitignore.tmpl"])
        pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        self.assertIn('"templates/**/.*"', pyproject)

    def test_env_example_has_the_settings_and_no_secrets(self):
        lines = (TEMPLATES / "next-mvp" / ".env.example.tmpl").read_text(encoding="utf-8").splitlines()
        settings = dict(line.split("=", 1) for line in lines if line.strip() and not line.startswith("#"))
        self.assertEqual(settings, {"NEXT_PUBLIC_EPSIMO_API_URL": DEFAULT_API_URL,
                                    "NEXT_PUBLIC_EPSIMO_ASSISTANT_ID": ""})
        readme = (TEMPLATES / "next-mvp" / "README.md.tmpl").read_text(encoding="utf-8")
        self.assertIn("copy `.env.example` to `.env.local`", readme)
        self.assertNotIn("NEXT_PUBLIC_EPSIMO_ASSISTANT_ID=", readme)


if __name__ == "__main__":
    unittest.main()
