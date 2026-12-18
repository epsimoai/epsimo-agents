"""`epsimo credits`, the SDK's client.credits and scripts/credits.py use backend2's billing routes:
GET /billing/catalog (what is on sale, public), GET /billing/status (balances and plan) and
POST /billing/checkout with {kind: "pack", item_id} | {kind: "pack", item_id: "custom", threads}
| {kind: "plan", item_id}. Every pack, plan, range and price comes from the catalog.

All HTTP is mocked (no purchase, no live call); HOME/USERPROFILE point to a temp folder.
The catalog below uses made-up ids, sizes and prices on purpose: if the code knew backend2's
real packs or prices, these tests would see them."""
import contextlib
import importlib
import io
import json
import os
import re
import sys
import tempfile
import unittest
import warnings
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "skills" / "epsimo-agents" / "scripts"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from test_credentials_and_exit_codes import (  # noqa: E402  (also installs the requests/yaml stubs)
    FakeResponse, TempHome, http_error, load_script, API_KEY,
)

billing = importlib.import_module("epsimo.billing")
credits_module = importlib.import_module("epsimo.resources.credits")
cli = importlib.import_module("epsimo.cli")
cli_smart = importlib.import_module("epsimo.cli_smart")
sdk_auth = importlib.import_module("epsimo.auth")
tui = importlib.import_module("epsimo.tui")

CATALOG = {
    "plans": [
        {"id": "solo", "name": "Solo", "description": "One person", "threads_per_month": 120,
         "interval": "month", "amount": 1150, "currency": "eur"},
        {"id": "crew", "name": "Crew", "description": "", "threads_per_month": 2400,
         "interval": "month", "amount": 123456, "currency": "eur"},
    ],
    "packs": [
        {"id": "pk_small", "name": "40 threads", "description": "Light", "threads": 40,
         "amount": 433, "currency": "eur"},
        {"id": "pk_big", "name": "120 threads", "description": "Heavy", "threads": 120,
         "amount": 1190, "currency": "eur"},
    ],
    "custom": {"min_threads": 7, "max_threads": 900, "tiers": [
        {"min_threads": 300, "unit_amount": 9, "currency": "eur"},  # unsorted on purpose
        {"min_threads": 7, "unit_amount": 13, "currency": "eur"},
    ]},
    "tax_inclusive": True,
}
SESSION = {"id": "cs_test_123", "url": "https://checkout.stripe.com/c/pay/cs_test_123"}


def fake_api(catalog=CATALOG, checkout=SESSION, status=None):
    """A mock client.request that answers the billing routes and records the calls."""
    calls = []

    def request(method, path, quiet=False, **kwargs):
        calls.append((method, path, kwargs.get("json")))
        if (method, path) == ("GET", "/billing/catalog"):
            return catalog
        if (method, path) == ("POST", "/billing/checkout"):
            if isinstance(checkout, Exception):
                raise checkout
            return checkout
        if (method, path) == ("GET", "/billing/status"):
            if isinstance(status, Exception):
                raise status
            return status
        if (method, path) == ("GET", "/auth/thread-info"):
            return {"thread_counter": 3, "thread_max": 50}
        raise AssertionError((method, path))

    client = mock.Mock()
    client.request.side_effect = request
    client.calls = calls
    return client


def checkout_bodies(client):
    return [body for method, path, body in client.calls if (method, path) == ("POST", "/billing/checkout")]


class FormatTest(unittest.TestCase):
    def test_en_us_prices_from_stripe_amounts(self):
        self.assertEqual(billing.format_price(500, "eur"), "€5")
        self.assertEqual(billing.format_price(2490, "eur"), "€24.90")
        self.assertEqual(billing.format_price(123456, "eur"), "€1,234.56")
        self.assertEqual(billing.format_price(500, "jpy"), "¥500")
        self.assertEqual(billing.format_price(900, "chf"), "CHF 9")
        self.assertEqual(billing.format_per_thread(8, 1, "eur"), "€0.08")
        self.assertEqual(billing.format_per_thread(15, 2, "eur"), "€0.075")
        self.assertEqual(billing.format_threads(5000), "5,000")
        self.assertEqual(billing.format_threads(12.5), "12.5")
        self.assertEqual(billing.format_threads(45.0), "45")


class ChooseTest(unittest.TestCase):
    def test_pack_custom_and_plan_from_the_catalog(self):
        pack = billing.choose(CATALOG, pack="pk_small")
        self.assertEqual((pack["kind"], pack["item_id"], pack["amount"]), ("pack", "pk_small", 433))
        self.assertEqual(billing.price_text(pack), "€4.33")
        custom = billing.choose(CATALOG, threads=350)  # tier from 300: 9 cents
        self.assertEqual((custom["item_id"], custom["threads"], custom["amount"]), ("custom", 350, 3150))
        self.assertEqual(billing.choose(CATALOG, threads=10)["amount"], 130)  # first tier: 13 cents
        plan = billing.choose(CATALOG, plan="crew")
        self.assertEqual(billing.price_text(plan), "€1,234.56/month")

    def test_refusals_name_what_is_on_sale(self):
        with self.assertRaisesRegex(billing.ChoiceError, "pk_small, pk_big"):
            billing.choose(CATALOG, pack="pack_50")
        with self.assertRaisesRegex(billing.ChoiceError, "out of range: choose between 7 and 900"):
            billing.choose(CATALOG, threads=901)
        with self.assertRaisesRegex(billing.ChoiceError, "out of range"):
            billing.choose(CATALOG, threads=6)
        with self.assertRaisesRegex(billing.ChoiceError, "solo, crew"):
            billing.choose(CATALOG, plan="pro")
        with self.assertRaisesRegex(billing.ChoiceError, "not on sale"):
            billing.choose(dict(CATALOG, custom=None), threads=100)
        with self.assertRaises(billing.ChoiceError):
            billing.choose(CATALOG, pack="pk_small", plan="solo")
        with self.assertRaises(billing.ChoiceError):
            billing.choose(CATALOG, threads=True)

    def test_quantity_mapping_uses_the_catalog_sizes(self):
        self.assertEqual(billing.choice_for_quantity(CATALOG, 120), {"pack": "pk_big"})
        self.assertEqual(billing.choice_for_quantity(CATALOG, 50), {"threads": 50})
        with self.assertRaisesRegex(billing.ChoiceError, "packs of 40, 120 threads or 7 to 900 threads"):
            billing.choice_for_quantity(CATALOG, 1000)

    def test_listing_shows_the_catalog_as_returned(self):
        text = "\n".join(billing.catalog_lines(CATALOG))
        for expected in ("pk_small", "40 threads, €4.33", "pk_big", "€11.90", "7 to 900 threads",
                         "from 7 threads: €0.13 per thread", "from 300 threads: €0.09 per thread",
                         "solo", "120 threads a month, €11.50/month", "crew", "2,400 threads a month",
                         "Prices include VAT."):
            self.assertIn(expected, text)
        self.assertLess(text.index("from 7 threads"), text.index("from 300 threads"))
        self.assertEqual(billing.catalog_lines({"plans": [], "packs": [], "custom": None}), [])


class SdkTest(unittest.TestCase):
    def credits(self, **kwargs):
        api = fake_api(**kwargs)
        return credits_module.Credits(api), api

    def test_checkout_bodies(self):
        credits, api = self.credits()
        self.assertEqual(credits.checkout(pack="pk_small"), SESSION)
        credits.checkout(threads=350)
        credits.checkout(plan="solo")
        self.assertEqual(checkout_bodies(api), [
            {"kind": "pack", "item_id": "pk_small"},
            {"kind": "pack", "item_id": "custom", "threads": 350},
            {"kind": "plan", "item_id": "solo"},
        ])

    def test_checkout_needs_exactly_one_choice(self):
        credits, api = self.credits()
        for kwargs in ({}, {"pack": "pk_small", "threads": 10}, {"threads": True}, {"threads": 0},
                       {"pack": "custom"}, {"plan": ""}):
            with self.subTest(kwargs), self.assertRaises(ValueError):
                credits.checkout(**kwargs)
        self.assertEqual(checkout_bodies(api), [])

    def test_catalog_and_status_routes(self):
        credits, api = self.credits(status={"thread_counter": 1})
        self.assertEqual(credits.catalog(), CATALOG)
        self.assertEqual(credits.status(), {"thread_counter": 1})
        self.assertEqual([(m, p) for m, p, _ in api.calls], [("GET", "/billing/catalog"), ("GET", "/billing/status")])

    def test_deprecated_wrapper_maps_quantities(self):
        credits, api = self.credits()
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            self.assertEqual(credits.create_checkout_session(40), SESSION)
            credits.create_checkout_session(250)
        self.assertTrue(caught and all(issubclass(w.category, DeprecationWarning) for w in caught))
        self.assertEqual(checkout_bodies(api), [
            {"kind": "pack", "item_id": "pk_small"},
            {"kind": "pack", "item_id": "custom", "threads": 250},
        ])
        self.assertNotIn(("POST", "/checkout/create-checkout-session"), [(m, p) for m, p, _ in api.calls])

    def test_deprecated_wrapper_refuses_out_of_range(self):
        credits, api = self.credits()
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", DeprecationWarning)
            with self.assertRaises(ValueError):
                credits.create_checkout_session(5)
            with self.assertRaises(ValueError):
                credits.create_checkout_session(901)
        self.assertEqual(checkout_bodies(api), [])

    @unittest.skipIf(getattr(importlib.import_module("requests"), "Session", None) is None,
                     "needs the real requests package")
    def test_client_posts_to_the_api_host(self):
        client_module = importlib.import_module("epsimo.client")
        client = client_module.EpsimoClient(api_key=API_KEY, base_url="http://localhost:8000")
        response = mock.Mock(ok=True, status_code=200)
        response.json.return_value = SESSION
        with mock.patch.object(client._session, "request", return_value=response) as request:
            client.credits.checkout(threads=12)
        self.assertEqual(request.call_args.args, ("POST", "http://localhost:8000/billing/checkout"))
        self.assertEqual(request.call_args.kwargs["json"], {"kind": "pack", "item_id": "custom", "threads": 12})


class CliBuyTest(TempHome):
    def run_cli(self, argv, client):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(sys, "argv", ["epsimo"] + argv), \
                mock.patch.object(sdk_auth, "TOKEN_FILE", self.token_file), \
                mock.patch.object(cli, "EpsimoClient", return_value=client), \
                mock.patch.object(cli_smart, "EpsimoClient", return_value=client), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            with self.assertRaises(SystemExit) as ctx:
                cli.main()
        return ctx.exception.code, out.getvalue(), err.getvalue()

    def sdk_client(self, **kwargs):
        """A mock EpsimoClient whose credits is the real SDK class over the fake API."""
        api = fake_api(**kwargs)
        api.credits = credits_module.Credits(api)
        return api

    def test_buy_without_option_lists_the_catalog_without_credentials(self):
        client = self.sdk_client()
        code, out, _ = self.run_cli(["credits", "buy"], client)
        self.assertEqual(code, 0)
        for expected in ("pk_small", "€4.33", "7 to 900 threads", "€0.13 per thread", "Solo", "€11.50/month",
                         "--pack pk_small", "--threads 7", "--plan solo"):
            self.assertIn(expected, out)
        self.assertEqual(checkout_bodies(client), [])

    def test_buy_pack(self):
        os.environ["EPSIMO_API_KEY"] = API_KEY
        client = self.sdk_client()
        code, out, _ = self.run_cli(["credits", "buy", "--pack", "pk_big"], client)
        self.assertEqual(code, 0)
        self.assertEqual(checkout_bodies(client), [{"kind": "pack", "item_id": "pk_big"}])
        self.assertIn("€11.90", out)
        self.assertIn(SESSION["url"], out)

    def test_buy_custom_threads_shows_the_tier_price(self):
        os.environ["EPSIMO_API_KEY"] = API_KEY
        client = self.sdk_client()
        code, out, _ = self.run_cli(["credits", "buy", "--threads", "350"], client)
        self.assertEqual(code, 0)
        self.assertEqual(checkout_bodies(client), [{"kind": "pack", "item_id": "custom", "threads": 350}])
        self.assertIn("350 threads (€0.09 per thread), €31.50", out)

    def test_buy_plan(self):
        os.environ["EPSIMO_API_KEY"] = API_KEY
        client = self.sdk_client()
        code, _, _ = self.run_cli(["credits", "buy", "--plan", "crew"], client)
        self.assertEqual(code, 0)
        self.assertEqual(checkout_bodies(client), [{"kind": "plan", "item_id": "crew"}])

    def test_plan_409_says_the_account_has_a_plan(self):
        os.environ["EPSIMO_API_KEY"] = API_KEY
        client = self.sdk_client(checkout=http_error(409, "You already have a subscription."))
        code, _, err = self.run_cli(["credits", "buy", "--plan", "solo"], client)
        self.assertEqual(code, 1)
        self.assertIn("already has a plan", err)
        self.assertIn("Manage subscription", err)
        self.assertIn("https://chat2.epsimoagents.com/settings", err)

    def test_out_of_range_and_unknown_ids_are_refused_before_checkout(self):
        os.environ["EPSIMO_API_KEY"] = API_KEY
        for argv, message in ((["--threads", "901"], "choose between 7 and 900 threads"),
                              (["--threads", "3"], "out of range"),
                              (["--pack", "pack_50"], "Packs on sale: pk_small, pk_big"),
                              (["--plan", "pro"], "Plans on sale: solo, crew")):
            with self.subTest(argv):
                client = self.sdk_client()
                code, _, err = self.run_cli(["credits", "buy"] + argv, client)
                self.assertEqual(code, 2)
                self.assertIn(message, err)
                self.assertIn("epsimo credits buy", err)
                self.assertEqual(checkout_bodies(client), [])

    def test_server_400_is_reported(self):
        os.environ["EPSIMO_API_KEY"] = API_KEY
        client = self.sdk_client(checkout=http_error(400, "Choose between 10 and 5000 threads"))
        code, _, err = self.run_cli(["credits", "buy", "--threads", "8"], client)
        self.assertEqual(code, 1)
        self.assertIn("Choose between 10 and 5000 threads", err)

    def test_deprecated_quantity_maps_to_pack_or_custom(self):
        os.environ["EPSIMO_API_KEY"] = API_KEY
        client = self.sdk_client()
        code, _, err = self.run_cli(["credits", "buy", "--quantity", "40"], client)
        self.assertEqual(code, 0)
        self.assertIn("deprecated", err)
        self.run_cli(["credits", "buy", "--quantity", "41"], client)
        self.assertEqual(checkout_bodies(client), [{"kind": "pack", "item_id": "pk_small"},
                                                   {"kind": "pack", "item_id": "custom", "threads": 41}])

    def test_options_are_exclusive(self):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(sys, "argv", ["epsimo", "credits", "buy", "--pack", "a", "--plan", "b"]), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), \
                self.assertRaises(SystemExit) as ctx:
            cli.main()
        self.assertEqual(ctx.exception.code, 2)

    def test_checkout_without_credentials_exit_1(self):
        client = self.sdk_client()
        code, out, err = self.run_cli(["credits", "buy", "--pack", "pk_small"], client)
        self.assertEqual(code, 1)
        self.assertIn("EPSIMO_API_KEY", out + err)
        self.assertEqual(checkout_bodies(client), [])

    def test_buy_help_lists_the_options(self):
        out = io.StringIO()
        with mock.patch.object(sys, "argv", ["epsimo", "credits", "buy", "--help"]), \
                contextlib.redirect_stdout(out), self.assertRaises(SystemExit):
            cli.main()
        for option in ("--pack", "--threads", "--plan", "--quantity", "Deprecated", "/billing/catalog"):
            self.assertIn(option, out.getvalue())

    def test_balance_reads_billing_status(self):
        os.environ["EPSIMO_API_KEY"] = API_KEY
        client = self.sdk_client(status={
            "thread_counter": 45.5, "thread_max": 1720.0, "plan_allowance": 600.0, "plan_used": 20.0,
            "plan_remaining": 580.0, "pack_balance": 1094.5,
            "subscription": {"plan_id": "pro", "plan_name": "Pro", "status": "active",
                             "cancel_at_period_end": False},
        })
        code, out, _ = self.run_cli(["credits", "balance"], client)
        self.assertEqual(code, 0)
        self.assertEqual([p for _, p, _ in client.calls], ["/billing/status"])
        for expected in ("45.5", "1,720", "1,674.5", "Pro (active)", "580 of 600", "1,094.5"):
            self.assertIn(expected, out)

    def test_balance_with_restricted_key_falls_back_to_thread_info(self):
        os.environ["EPSIMO_API_KEY"] = "epsimopk_TEST-not-real"
        client = self.sdk_client(status=http_error(403, "Not allowed"))
        code, out, _ = self.run_cli(["credits", "balance"], client)
        self.assertEqual(code, 0)
        self.assertEqual([p for _, p, _ in client.calls], ["/billing/status", "/auth/thread-info"])
        self.assertIn("Threads Remaining: 47", out)


class TuiBuyTest(unittest.TestCase):
    def test_custom_amount_from_the_catalog(self):
        api = fake_api()
        api.credits = credits_module.Credits(api)
        screen = tui.TUI()
        screen.client = api
        # Picks: 1-2 packs, 3 custom, 4-5 plans. Then the number of threads, confirm, Enter.
        with mock.patch("builtins.input", side_effect=["3", "350", "y", ""]), \
                mock.patch.object(screen, "_clear", create=True), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            screen.buy_credits()
        self.assertEqual(checkout_bodies(api), [{"kind": "pack", "item_id": "custom", "threads": 350}])
        self.assertIn("€31.50", out.getvalue())
        self.assertIn(SESSION["url"], out.getvalue())


class ScriptBuyTest(TempHome):
    def run_script(self, argv, get, post):
        module = load_script("credits")
        out, err = io.StringIO(), io.StringIO()
        code = None
        with mock.patch.object(module.requests, "get", get, create=True), \
                mock.patch.object(module.requests, "post", post, create=True), \
                mock.patch.object(sys, "argv", ["credits.py"] + argv), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                module.run_cli(module.main)
            except SystemExit as e:
                code = e.code
        return code, out.getvalue(), err.getvalue(), module

    def test_bodies_and_routes(self):
        os.environ["EPSIMO_API_KEY"] = API_KEY
        for argv, body in ((["--pack", "pk_small"], {"kind": "pack", "item_id": "pk_small"}),
                           (["--threads", "350"], {"kind": "pack", "item_id": "custom", "threads": 350}),
                           (["--plan", "solo"], {"kind": "plan", "item_id": "solo"}),
                           (["--quantity", "120"], {"kind": "pack", "item_id": "pk_big"})):
            with self.subTest(argv):
                get = mock.Mock(return_value=FakeResponse(CATALOG))
                post = mock.Mock(return_value=FakeResponse(SESSION))
                code, out, _, module = self.run_script(["buy"] + argv, get, post)
                self.assertIsNone(code)
                self.assertEqual(get.call_args.args[0], f"{module.API_BASE_URL}/billing/catalog")
                self.assertEqual(post.call_args.args[0], f"{module.API_BASE_URL}/billing/checkout")
                self.assertEqual(post.call_args.kwargs["json"], body)
                self.assertIn(SESSION["url"], out)

    def test_list_and_refusals(self):
        os.environ["EPSIMO_API_KEY"] = API_KEY
        get = mock.Mock(return_value=FakeResponse(CATALOG))
        post = mock.Mock(return_value=FakeResponse(SESSION))
        code, out, _, _ = self.run_script(["buy"], get, post)
        self.assertIsNone(code)
        for expected in ("--pack pk_small", "€4.33", "€0.13 per thread", "--plan crew", "€1,234.56/month"):
            self.assertIn(expected, out)
        code, _, err, _ = self.run_script(["buy", "--threads", "901"], get, post)
        self.assertEqual(code, 2)
        self.assertIn("choose between 7 and 900 threads", err)
        post.assert_not_called()

    def test_plan_409(self):
        os.environ["EPSIMO_API_KEY"] = API_KEY
        get = mock.Mock(return_value=FakeResponse(CATALOG))
        post = mock.Mock(return_value=FakeResponse({"detail": "You already have a subscription."}, 409))
        code, _, err, _ = self.run_script(["buy", "--plan", "solo"], get, post)
        self.assertEqual(code, 1)
        self.assertIn("already has a plan", err)

    def test_balance_reads_billing_status(self):
        os.environ["EPSIMO_API_KEY"] = API_KEY
        get = mock.Mock(return_value=FakeResponse({"thread_counter": 5, "thread_max": 100, "pack_balance": 95}))
        code, out, _, module = self.run_script(["balance"], get, mock.Mock())
        self.assertIsNone(code)
        self.assertEqual(get.call_args.args[0], f"{module.API_BASE_URL}/billing/status")
        self.assertIn("Pack Threads Left: 95", out)


class NoHardcodedPricesTest(unittest.TestCase):
    """Billing code reads packs, plans, ranges and prices from the catalog only.

    Comments and docstrings (format examples such as "€24.90") are not code and are skipped."""

    FILES = [ROOT / "epsimo" / "billing.py", ROOT / "epsimo" / "resources" / "credits.py",
             SCRIPTS / "credits.py", ROOT / "epsimo" / "tui.py", ROOT / "epsimo" / "cli.py"]

    @staticmethod
    def code_lines(path):
        import ast
        import tokenize
        text = path.read_text(encoding="utf-8")
        skip = set()
        for node in ast.walk(ast.parse(text)):
            body = getattr(node, "body", None)
            if isinstance(body, list) and body and isinstance(body[0], ast.Expr) \
                    and isinstance(getattr(body[0], "value", None), ast.Constant) \
                    and isinstance(body[0].value.value, str):
                skip.update(range(body[0].lineno, body[0].end_lineno + 1))
        lines = text.splitlines()
        for tok in tokenize.generate_tokens(io.StringIO(text).readline):
            if tok.type == tokenize.COMMENT:
                row, col = tok.start
                lines[row - 1] = lines[row - 1][:col]
        return [line for number, line in enumerate(lines, 1) if number not in skip]

    def test_no_prices_or_old_route(self):
        price = re.compile(r"[€$£¥]\s?\d|\b\d+[.,]\d+\s?(€|EUR\b)|\b0\.(0\d|10)\b")
        for path in self.FILES:
            text = path.read_text(encoding="utf-8")
            with self.subTest(path.name):
                self.assertEqual([l.strip() for l in self.code_lines(path) if price.search(l)], [])
                self.assertNotIn("/checkout/create-checkout-session", text)
                self.assertNotIn("total_amount", text)

    def test_no_pack_sizes_or_range(self):
        # backend2's current pack sizes, custom range and tier starts must not be written in the code.
        sizes = re.compile(r"\b(50|100|250|500|1000|5000|5,000)\b\s*(threads|,)|\bmin_threads\s*=\s*\d|"
                           r"\bmax_threads\s*=\s*\d")
        for path in self.FILES[:4]:
            with self.subTest(path.name):
                self.assertEqual([l.strip() for l in self.code_lines(path) if sizes.search(l)], [])

    def test_scanner_sees_code(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "x.py"
            path.write_text('"""Doc "€5"."""\nPRICE = "€9"  # €7\n', encoding="utf-8")
            self.assertEqual(self.code_lines(path), ['PRICE = "€9"  '])


if __name__ == "__main__":
    unittest.main()
