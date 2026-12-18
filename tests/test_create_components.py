"""`epsimo create` copies the bundled UI components (epsimo/templates/components/) into
<app>/components/epsimo/, where the scaffolded app/page.tsx imports them from, fails when they
are missing, and the components ship in the sdist and the wheel."""
import argparse
import contextlib
import filecmp
import io
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from epsimo import cli

ROOT = Path(__file__).resolve().parent.parent
COMPONENTS = ROOT / "epsimo" / "templates" / "components"
SHARED_SIGNUP = "https://apps.epsimoai.com/?signup=1"
API_KEY_NOTE = "Signed up with your Epsimo AI account? Use an API key from API and access."
DOTFILES = ("epsimo/templates/next-mvp/.env.example.tmpl", "epsimo/templates/next-mvp/.gitignore.tmpl")


def component_files():
    return sorted(p.relative_to(COMPONENTS).as_posix() for p in COMPONENTS.rglob("*") if p.is_file())


def isolated_env(home):
    env = dict(os.environ)
    for name in ("EPSIMO_API_KEY", "EPSIMO_EMAIL", "EPSIMO_PASSWORD"):
        env.pop(name, None)
    env.update(HOME=home, USERPROFILE=home, PYTHONUTF8="1", PYTHONPATH=str(ROOT))
    return env


class CreateCopiesComponentsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="epsimo-create-")
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_components_are_bundled(self):
        files = component_files()
        self.assertIn("AuthModal/AuthModal.tsx", files)
        self.assertIn("ThreadChat/ThreadChat.tsx", files)
        self.assertIn("DatabasePanel/DatabasePanel.tsx", files)

    def test_create_command_scaffolds_the_components(self):
        result = subprocess.run(
            [sys.executable, "-m", "epsimo", "create", "Test App"],
            cwd=self.tmp, env=isolated_env(self.tmp), capture_output=True, text=True,
            encoding="utf-8", timeout=60,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn("not bundled", result.stdout)
        app = Path(self.tmp) / "test-app"
        dest = app / "components" / "epsimo"

        copied = sorted(p.relative_to(dest).as_posix() for p in dest.rglob("*") if p.is_file())
        self.assertEqual(copied, component_files())
        for rel in copied:
            with self.subTest(rel):
                self.assertTrue(filecmp.cmp(COMPONENTS / rel, dest / rel, shallow=False))

        modal = " ".join((dest / "AuthModal" / "AuthModal.tsx").read_text(encoding="utf-8").split())
        self.assertIn(f"const SHARED_SIGNUP_URL = '{SHARED_SIGNUP}';", modal)
        self.assertIn("href={SHARED_SIGNUP_URL}", modal)
        self.assertIn("Create your free Epsimo AI account", modal)
        self.assertIn(API_KEY_NOTE, modal)
        self.assertNotIn("/auth/signup", modal)

        # app/page.tsx imports the panel from the copied folder.
        page = (app / "app" / "page.tsx").read_text(encoding="utf-8")
        self.assertIn('from "@/components/epsimo/DatabasePanel/DatabasePanel"', page)
        self.assertTrue((dest / "DatabasePanel" / "DatabasePanel.tsx").is_file())

        # The dot-file templates are written without .tmpl.
        self.assertTrue((app / ".env.example").is_file())
        self.assertTrue((app / ".gitignore").is_file())
        self.assertFalse((app / ".env.example.tmpl").exists())

    def test_copy_function_copies_into_components_epsimo(self):
        dest = cli.copy_ui_components(self.tmp)
        self.assertEqual(Path(dest), Path(self.tmp) / "components" / "epsimo")
        modal = (Path(dest) / "AuthModal" / "AuthModal.tsx").read_text(encoding="utf-8")
        self.assertIn(SHARED_SIGNUP, modal)

    def test_copy_function_fails_when_source_is_missing(self):
        with self.assertRaises(FileNotFoundError):
            cli.copy_ui_components(self.tmp, os.path.join(self.tmp, "missing"))
        empty = os.path.join(self.tmp, "empty")
        os.makedirs(empty)
        with self.assertRaises(FileNotFoundError):
            cli.copy_ui_components(self.tmp, empty)

    def test_create_fails_loudly_when_components_are_missing(self):
        cwd = os.getcwd()
        os.chdir(self.tmp)
        self.addCleanup(os.chdir, cwd)
        err = io.StringIO()
        with mock.patch.object(cli, "COMPONENTS_TEMPLATE_DIR", os.path.join("templates", "missing")), \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            code = cli.cmd_create(argparse.Namespace(name="Broken App"))
        self.assertEqual(code, 1)
        self.assertIn("UI components template directory not found", err.getvalue())
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "broken-app")))


class PackageDataTest(unittest.TestCase):
    """Build the sdist (and the wheel, or the files the wheel is made from) from a copy of the repo."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="epsimo-pkg-")
        cls.src = Path(cls.tmp) / "src"
        cls.src.mkdir()
        for name in ("pyproject.toml", "README.md", "LICENSE"):
            shutil.copy2(ROOT / name, cls.src / name)
        shutil.copytree(ROOT / "epsimo", cls.src / "epsimo",
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.egg-info"))
        cls.env = isolated_env(cls.tmp)
        cls.env.pop("PYTHONPATH")
        # Every template file: the components and the next-mvp app files `epsimo create` writes.
        templates = ROOT / "epsimo" / "templates"
        cls.expected = {f"epsimo/templates/{p.relative_to(templates).as_posix()}"
                        for p in templates.rglob("*") if p.is_file() and "__pycache__" not in p.parts}
        assert {f"epsimo/templates/components/{rel}" for rel in component_files()} <= cls.expected
        # rglob("*") includes dot-files: check the ones package-data "templates/**/*" would skip.
        assert set(DOTFILES) <= cls.expected

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, True)

    def run_python(self, code, *args):
        result = subprocess.run([sys.executable, "-c", code, *args], cwd=self.src, env=self.env,
                                capture_output=True, text=True, encoding="utf-8", timeout=180)
        if result.returncode != 0:
            self.fail(result.stdout + result.stderr)
        return result.stdout.strip().splitlines()

    def test_sdist_contains_the_components(self):
        name = self.run_python("import setuptools.build_meta as b; print(b.build_sdist('dist'))")[-1]
        with tarfile.open(self.src / "dist" / name) as tar:
            names = {n.split("/", 1)[1] for n in tar.getnames() if "/" in n}
        self.assertEqual(self.expected - names, set())
        self.assertEqual(set(DOTFILES) - names, set())

    def test_wheel_contains_the_components(self):
        try:
            import wheel  # noqa: F401  (setuptools < 70.1 needs it to build a wheel)
            has_wheel = True
        except ImportError:
            import setuptools
            has_wheel = tuple(int(x) for x in setuptools.__version__.split(".")[:2]) >= (70, 1)
        if has_wheel:
            name = self.run_python("import setuptools.build_meta as b; print(b.build_wheel('whl'))")[-1]
            with zipfile.ZipFile(self.src / "whl" / name) as whl:
                names = set(whl.namelist())
        else:
            # Without `wheel`, check build_py: the wheel holds exactly what it collects.
            self.run_python("from setuptools import setup; setup()", "-q", "build_py", "-d", "buildlib")
            lib = self.src / "buildlib"
            names = {p.relative_to(lib).as_posix() for p in lib.rglob("*") if p.is_file()}
        self.assertEqual(self.expected - names, set())
        self.assertEqual(set(DOTFILES) - names, set())


if __name__ == "__main__":
    unittest.main()
