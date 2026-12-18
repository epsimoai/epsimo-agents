"""The scaffold's credit components show what backend2 sells, at backend2's prices.

BuyCreditsModal lists GET /billing/catalog and starts POST /billing/checkout; CreditsDisplay
reads GET /billing/status. No pack size or price is written in the templates (backend2 owns
them in app/billing/catalog.py and Stripe). Offline: reads the template files only."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEMPLATES = ROOT / "epsimo" / "templates"
BUY = TEMPLATES / "components" / "BuyCredits"
CLIENT = TEMPLATES / "next-mvp" / "lib" / "api-client.ts.tmpl"
CONTEXT = TEMPLATES / "next-mvp" / "contexts" / "AuthContext.tsx.tmpl"

# Thread counts backend2 sells (packs, plans, custom limits) as standalone numbers in code.
PACK_SIZE_RE = re.compile(r"(?<![\w.#])(?:50|100|150|250|500|600|1000|2000|5000)(?![\w.%])")
# A written price: a euro/pound sign, "$" before a digit, a currency code, a 2-decimal amount,
# or rounding money by hand.
PRICE_RE = re.compile(r"[€£]|\$\s*\d|['\"](?:eur|EUR|usd|USD)['\"]|(?<![\w.])\d+\.\d{2}(?![\w])|toFixed\(")


def code_files():
    """The billing code of the templates: BuyCredits components and the api-client."""
    files = sorted(p for p in BUY.iterdir() if p.suffix in (".ts", ".tsx"))
    return files + [CLIENT]


def strip_comments(source):
    source = re.sub(r"/\*.*?\*/", "", source, flags=re.S)
    return re.sub(r"(?m)(?<!:)//.*$", "", source)


def read(path):
    return path.read_text(encoding="utf-8")


class TemplateBillingTest(unittest.TestCase):
    def test_the_billing_files_are_scanned(self):
        names = [p.name for p in code_files()]
        for name in ("BuyCreditsModal.tsx", "CreditsDisplay.tsx", "format.ts", "api-client.ts.tmpl"):
            self.assertIn(name, names)

    def test_no_pack_sizes_or_prices_in_the_templates(self):
        for path in code_files():
            code = strip_comments(read(path))
            with self.subTest(path.relative_to(ROOT).as_posix()):
                self.assertEqual(PACK_SIZE_RE.findall(code), [])
                self.assertEqual(PRICE_RE.findall(code), [])

    def test_the_checks_catch_the_old_modal(self):
        old = ("const packages = [{ name: 'Pro', threads: 500, price: 45, popular: true }];\n"
               "tokenPrice = 0.10\n<div>€{pkg.price}</div>\n(quantity * tokenPrice).toFixed(2)\n"
               "useState<number>(100)")
        self.assertEqual(PACK_SIZE_RE.findall(old), ["500", "100"])
        self.assertEqual(len(PRICE_RE.findall(old)), 3)
        self.assertEqual(PRICE_RE.findall("currency: 'eur'"), ["'eur'"])
        self.assertEqual(PRICE_RE.findall("price: $9 or `${amount}`"), ["$9"])
        self.assertEqual(PACK_SIZE_RE.findall("width: '100%', fontWeight: 600px, x2500"), [])

    def test_old_routes_and_fields_are_gone(self):
        for path in sorted(TEMPLATES.rglob("*")):
            if not path.is_file() or path.suffix not in (".ts", ".tsx", ".tmpl"):
                continue
            source = read(path)
            with self.subTest(path.relative_to(ROOT).as_posix()):
                for old in ("/checkout/create-checkout-session", "total_amount", "tokenPrice",
                            "thread_count", "max_thread_count"):
                    self.assertNotRegex(source, rf"{re.escape(old)}\b")

    def test_api_client_has_typed_billing_calls(self):
        client = read(CLIENT)
        self.assertIn("request<BillingCatalog>('GET', '/billing/catalog'", client)
        self.assertIn("request<BillingStatus>('GET', '/billing/status'", client)
        self.assertIn("request<CheckoutSession>('POST', '/billing/checkout', { body })", client)
        self.assertIn("export const CUSTOM_PACK_ID = 'custom';", client)
        for name in ("BillingCatalog", "BillingPack", "BillingPlan", "CustomThreadsOffer",
                     "ThreadPriceTier", "BillingStatus", "CheckoutSession"):
            self.assertRegex(client, rf"export interface {name}\b")
        self.assertIn("| { kind: 'plan'; item_id: string }", client)
        self.assertIn("| { kind: 'pack'; item_id: string; threads?: number }", client)

    def test_modal_loads_the_catalog_and_starts_the_checkout(self):
        modal = read(BUY / "BuyCreditsModal.tsx")
        self.assertIn("billing.catalog(controller.signal)", modal)
        self.assertIn("await billing.checkout(body)", modal)
        self.assertIn("window.location.href = session.url;", modal)
        # The bodies backend2's CheckoutRequest accepts (app/billing/router.py).
        self.assertIn("body = { kind: 'pack', item_id: pack.id };", modal)
        self.assertIn("body = { kind: 'plan', item_id: plan.id };", modal)
        self.assertIn("body = { kind: 'pack', item_id: CUSTOM_PACK_ID, threads: customThreads };", modal)
        # Lists come from the catalog; the custom limits are backend2's.
        for expr in ("catalog.packs.map(", "catalog.plans.map(", "custom.tiers", "min={custom.min_threads}",
                     "max={custom.max_threads}", "catalog.tax_inclusive"):
            self.assertIn(expr, modal)
        # Loading, error (with retry) and empty states.
        self.assertIn("Loading what is on sale", modal)
        self.assertIn("setAttempt((n) => n + 1)", modal)
        self.assertIn("Threads are not on sale right now.", modal)

    def test_credits_display_reads_the_billing_status(self):
        display = read(BUY / "CreditsDisplay.tsx")
        self.assertIn("billing.status(signal)", display)
        self.assertIn("status.thread_max - status.thread_counter", display)
        self.assertIn("return null;", display)
        self.assertNotIn("user.thread", display)
        self.assertNotIn("thread_count?:", read(CONTEXT))

    def test_prices_use_intl_in_en_us(self):
        fmt = read(BUY / "format.ts")
        self.assertIn("export const APP_LOCALE = 'en-US';", fmt)
        self.assertIn("new Intl.NumberFormat(APP_LOCALE, { ...options, style: 'currency'", fmt)
        for path in code_files():
            code = strip_comments(read(path))
            with self.subTest(path.relative_to(ROOT).as_posix()):
                self.assertNotRegex(code, r"Intl\.NumberFormat\((?!APP_LOCALE)")
                self.assertNotRegex(code, r"toLocaleString\(")

    def test_brand_in_text_people_read(self):
        modal = read(BUY / "BuyCreditsModal.tsx")
        self.assertIn("Settings in Epsimo AI Agents", modal)
        self.assertNotRegex(modal, r"Epsimo(?! AI)")


if __name__ == "__main__":
    unittest.main()
