"""Text people read says "Epsimo AI" and "Epsimo AI Agents", never "EpsimoAgents", "Epsimo Agents",
"EpsimoAI" or "Epsimo" alone. Code identifiers (EpsimoClient, $EpsimoBin), package, command and
environment variable names (epsimo, epsimo-agents, EPSIMO_API_KEY), URLs and domains
(chat2.epsimoagents.com) are not brand text and are not renamed."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Docs, the skill (SKILL.md, references, scripts), CLI/SDK sources and templates, installers,
# package metadata and developer scripts. CHANGELOG.md is checked separately: its released
# entries are history. tests/ quote the old names on purpose.
SCANNED = [
    "README.md", "CONTRIBUTING.md", "docs", "skills", "epsimo", "bin", "dev", "install.ps1",
    "install.sh", "package.json", "pyproject.toml", ".claude-plugin", "verify_skill.py", "test_sdk.py",
    "epsimo.yaml",
]
TEXT_SUFFIXES = {".md", ".py", ".js", ".mjs", ".json", ".toml", ".yaml", ".yml", ".ps1", ".sh", ".txt",
                 ".tsx", ".ts", ".tmpl"}
SKIP_DIRS = {"__pycache__", "node_modules", ".git"}

# Old brand names. Lowercase domains (epsimoagents.com) and identifiers such as EpsimoClient
# do not match: `\bEpsimo\b` needs a non-word character after "Epsimo".
OLD_NAME = re.compile(r"EpsimoAgents?|EpsimoAI|Epsimo Agents?\b|\bEpsimo\b(?! AI\b)")

# Strings that contain "Epsimo" but are identifiers sent to the API, not brand text.
ALLOWED = [
    re.compile(r"Epsimo LLM AI"),  # model names (llm_type values) offered by `epsimo tui`
]


def scanned_files():
    for entry in SCANNED:
        path = ROOT / entry
        if path.is_file():
            yield path
        elif path.is_dir():
            for p in sorted(path.rglob("*")):
                if p.is_file() and p.suffix in TEXT_SUFFIXES and not SKIP_DIRS & set(p.parts) \
                        and ".egg-info" not in str(p):
                    yield p


def old_names(line):
    for allowed in ALLOWED:
        line = allowed.sub("", line)
    return OLD_NAME.findall(line)


class BrandNameTest(unittest.TestCase):
    def test_no_old_brand_names(self):
        found = []
        for path in scanned_files():
            for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                if old_names(line):
                    found.append(f"{path.relative_to(ROOT)}:{number}: {line.strip()[:120]}")
        self.assertEqual(found, [], "\n".join(found))

    def test_scan_covers_the_docs_and_cli(self):
        names = {p.relative_to(ROOT).as_posix() for p in scanned_files()}
        for expected in ("README.md", "skills/epsimo-agents/SKILL.md", "skills/epsimo-agents/references/api_reference.md",
                         "docs/getting-started.md", "epsimo/cli.py", "epsimo/auth.py", "epsimo/tui.py",
                         "skills/epsimo-agents/scripts/auth.py"):
            self.assertIn(expected, names)

    def test_changelog_title(self):
        first_lines = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8").splitlines()[:5]
        self.assertEqual([l for l in first_lines if old_names(l)], [])

    def test_detector(self):
        for bad in ("EpsimoAgents API key", "Epsimo Agents", "EpsimoAI Projects", "the Epsimo platform",
                    "Epsimo's storage", "Powered by Epsimo"):
            self.assertTrue(old_names(bad), bad)
        for good in ("Epsimo AI account", "Epsimo AI Agents API key", "EpsimoClient()", "$EpsimoBin",
                     "https://chat2.epsimoagents.com/login", "EPSIMO_API_KEY", "epsimo-agents",
                     '("Epsimo LLM AI (Big)", ...)'):
            self.assertFalse(old_names(good), good)


if __name__ == "__main__":
    unittest.main()
