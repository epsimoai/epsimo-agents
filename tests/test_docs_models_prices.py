"""Docs name current models and type no prices.

- Model: the platform's default is GPT-6.1 Terra (backend2 `app/models.py` DEFAULT_LABEL). Retired
  labels and model ids (gpt-4o, GPT 4o, GPT-4.1, GPT-5.x, Claude 3.x, Llama, Mixtral, Gemini,
  Grok 2/4, ...) still run on backend2 as aliases of a current model, so docs must not offer them.
  A line that says "retired" may name one on purpose.
- Prices: packs, plans, the custom range, its volume tiers and every price come from
  `GET /billing/catalog` and are set in Stripe, so docs show no amounts (no "€0.10", "€29/month",
  "10 EUR"). The billing code and templates are checked by test_cli_billing.py and
  test_template_billing.py.

The CLI's code (epsimo/tui.py model list, SDK and script defaults) and dev/live_checks are not
docs and are not scanned here; CHANGELOG.md is history."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# What people and agents read: README, contributing guide, docs/, the skill's Markdown
# (SKILL.md, references), the example epsimo.yaml and the scaffold's Markdown/YAML templates.
DOC_FILES = ["README.md", "CONTRIBUTING.md", "epsimo.yaml"]
DOC_DIRS = {"docs": {".md"}, "skills": {".md"}, "epsimo/templates": {".md", ".tmpl", ".yaml", ".yml"}}

RETIRED_MODEL = re.compile(
    r"\bgpt[- ]?(?:3(?:\.5)?|4(?:\.\d)?|4o|5(?:\.\d)?)(?![\w.])(?:[- ](?:mini|nano|turbo|vision))?"
    r"|\bgpt-4o\b"
    r"|\bclaude[- ]?[23](?:[.-]\d)?\b"
    r"|\b(?:llama|mixtral|gemini|fireworks)\b"
    r"|\bgrok[- ]?[24]\b(?!\.\d)",
    re.IGNORECASE,
)
PRICE = re.compile(
    r"[€£$]\s?\d"                                # €0.10, € 5, $9
    r"|\b\d+(?:[.,]\d+)?\s?(?:€|eur\b|euros?\b)",  # 0.10€, 10 EUR, 5 euros
    re.IGNORECASE,
)


def doc_files():
    for name in DOC_FILES:
        path = ROOT / name
        if path.is_file():
            yield path
    for folder, suffixes in DOC_DIRS.items():
        for path in sorted((ROOT / folder).rglob("*")):
            if path.is_file() and path.suffix in suffixes and "node_modules" not in path.parts:
                yield path


def retired_models(line):
    if "retired" in line.lower():
        return []
    return [m.group(0) for m in RETIRED_MODEL.finditer(line)]


def typed_prices(line):
    return [m.group(0) for m in PRICE.finditer(line)]


def scan(check):
    found = []
    for path in doc_files():
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            hits = check(line)
            if hits:
                found.append(f"{path.relative_to(ROOT).as_posix()}:{number}: {hits} in {line.strip()[:120]}")
    return found


class DocsModelsAndPricesTest(unittest.TestCase):
    def test_no_retired_model_names_in_docs(self):
        found = scan(retired_models)
        self.assertEqual(found, [], "Use GPT-6.1 Terra (the default) or 'the model you choose':\n"
                         + "\n".join(found))

    def test_no_typed_prices_in_docs(self):
        found = scan(typed_prices)
        self.assertEqual(found, [], "Read prices from GET /billing/catalog instead of typing them:\n"
                         + "\n".join(found))

    def test_scan_covers_the_docs(self):
        names = {p.relative_to(ROOT).as_posix() for p in doc_files()}
        for expected in ("README.md", "epsimo.yaml", "docs/configuration.md", "docs/getting-started.md",
                         "docs/tui-guide.md", "docs/virtual_db_guide.md", "skills/epsimo-agents/SKILL.md",
                         "skills/epsimo-agents/references/api_reference.md",
                         "epsimo/templates/next-mvp/epsimo.yaml.tmpl"):
            self.assertIn(expected, names)

    def test_api_reference_points_to_the_catalog(self):
        text = (ROOT / "skills/epsimo-agents/references/api_reference.md").read_text(encoding="utf-8")
        for expected in ("### GET /billing/catalog", "### GET /billing/status", "### POST /billing/checkout",
                         '"tiers"', '"unit_amount"', '"tax_inclusive"'):
            self.assertIn(expected, text)

    def test_model_detector(self):
        for bad in ('model: "gpt-4o"', "gpt-4o-mini", "GPT 4o", "GPT-4O", "GPT-4.1", "GPT-4", "gpt-3.5",
                    "GPT-5.5", "GPT-5 Mini", "Claude 3.7 (Sonnet)", "claude-3-opus-20240229", "Claude 3 (Opus)",
                    "Groq Llama 4 Scout 17B", "Mixtral", "GEMINI", "GROK 2", "GROK 4"):
            self.assertTrue(retired_models(bad), bad)
        for good in ("GPT-6.1 Terra", "GPT-6 Luna", "gpt-6.1-terra", "Groq GPT-OSS 120B", "Grok 4.7",
                     "Claude Sonnet 5.5", "Claude Opus 4.6 (Bedrock)", "Epsimo LLM AI (Big)",
                     "Retired labels such as `gpt-4o` still work", "the model you choose"):
            self.assertFalse(retired_models(good), good)

    def test_price_detector(self):
        for bad in ("| < 500 | €0.10 |", "€29/month", "€ 5", "$9 a month", "0.08€ per thread", "10 EUR",
                    "5 euros"):
            self.assertTrue(typed_prices(bad), bad)
        for good in ("GET /billing/catalog", '"currency": "string, e.g. eur"', "$TOKEN", "${EPSIMO_API_KEY}",
                     "smallest currency unit (cents for `eur`)", "50 threads", "Europe"):
            self.assertFalse(typed_prices(good), good)


if __name__ == "__main__":
    unittest.main()
