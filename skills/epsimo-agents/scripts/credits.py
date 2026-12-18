#!/usr/bin/env python3
import sys
import os
import argparse
import json
from auth import get_token, run_cli, API_BASE_URL
import requests  # imported after auth, which explains how to install it if missing
from redact import safe_text

# Every call goes to the one API host (EPSIMO_API_URL, default https://backend2.epsimoagents.com),
# which serves GET /billing/catalog, GET /billing/status and POST /billing/checkout.
BASE_URL = API_BASE_URL
SETTINGS_URL = "https://chat2.epsimoagents.com/settings"
CUSTOM_PACK_ID = "custom"

# Prices, pack sizes, plans and the custom range all come from GET /billing/catalog.
# Amounts are Stripe integers in the smallest currency unit (cents), shown in en-US format.
ZERO_DECIMAL = {"bif", "clp", "djf", "gnf", "jpy", "kmf", "krw", "mga", "pyg", "rwf", "ugx", "vnd",
                "vuv", "xaf", "xof", "xpf"}
SYMBOLS = {"eur": "€", "usd": "$", "gbp": "£", "jpy": "¥"}


def _trim(text, min_digits):
    if "." not in text:
        return text
    whole, frac = text.split(".")
    frac = frac.rstrip("0").ljust(min_digits, "0")
    return f"{whole}.{frac}" if frac else whole


def _money(value, currency, min_digits, max_digits):
    text = _trim(f"{value:,.{max_digits}f}", min_digits)
    code = (currency or "").lower()
    return f"{SYMBOLS[code]}{text}" if code in SYMBOLS else f"{code.upper()} {text}"


def _digits(currency):
    return 0 if (currency or "").lower() in ZERO_DECIMAL else 2


def format_price(amount, currency):
    """Stripe amount as a price: "€5", "€24.90"."""
    value = amount / (10 ** _digits(currency))
    if value == int(value):
        return _money(value, currency, 0, 0)
    return _money(value, currency, _digits(currency), _digits(currency))


def format_per_thread(amount, currency):
    """Stripe per-thread amount as a price: "€0.08", "€0.075"."""
    return _money(amount / (10 ** _digits(currency)), currency, _digits(currency), _digits(currency) + 1)


def format_threads(value):
    return _trim(f"{value:,.1f}", 0)


def _headers():
    token = get_token()
    return {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}


def _detail(response):
    try:
        detail = response.json().get("detail")
    except Exception:
        detail = None
    return detail if isinstance(detail, str) else safe_text(response.text)


def get_catalog():
    """What is on sale (public route, no credential needed)."""
    response = requests.get(f"{BASE_URL}/billing/catalog")
    if response.status_code != 200:
        raise RuntimeError(f"Error loading what is on sale ({response.status_code}): {_detail(response)}")
    return response.json()


def check_balance():
    """Check the current thread balance, plan and pack threads."""
    headers = _headers()
    response = requests.get(f"{BASE_URL}/billing/status", headers=headers)
    if response.status_code == 403:
        # Project-restricted keys (epsimopk_) may only read /auth/thread-info.
        response = requests.get(f"{BASE_URL}/auth/thread-info", headers=headers)

    if response.status_code != 200:
        raise RuntimeError(f"Error checking balance ({response.status_code}): {safe_text(response.text)}")

    data = response.json()
    thread_count = data.get("thread_counter") or 0
    thread_max = data.get("thread_max") or 0

    print("\n=== Thread Balance ===")
    print(f"Threads Used:      {format_threads(thread_count)}")
    print(f"Total Allowance:   {format_threads(thread_max)}")
    print(f"Threads Remaining: {format_threads(max(0, thread_max - thread_count))}")
    sub = data.get("subscription")
    if sub:
        print(f"Plan:              {sub.get('plan_name') or sub.get('plan_id')} ({sub.get('status')})")
        print(f"Plan Threads Left: {format_threads(data.get('plan_remaining') or 0)} of "
              f"{format_threads(data.get('plan_allowance') or 0)} this month")
    if "pack_balance" in data:
        print(f"Pack Threads Left: {format_threads(data.get('pack_balance') or 0)}")
    print("======================\n")


def list_offers(catalog):
    packs, custom, plans = catalog.get("packs") or [], catalog.get("custom"), catalog.get("plans") or []
    if not (packs or custom or plans):
        raise RuntimeError("Nothing is on sale right now. Try again later.")
    if packs:
        print("Thread packs (one-time payment):")
        for p in packs:
            print(f"  --pack {p['id']}: {format_threads(p['threads'])} threads, "
                  f"{format_price(p['amount'], p['currency'])}")
    if custom:
        print(f"Custom amount (one-time payment): --threads N, N from {format_threads(custom['min_threads'])} "
              f"to {format_threads(custom['max_threads'])}; every thread at the rate of the tier the total falls in:")
        for t in sorted(custom.get("tiers") or [], key=lambda t: t["min_threads"]):
            print(f"  from {format_threads(t['min_threads'])} threads: "
                  f"{format_per_thread(t['unit_amount'], t['currency'])} per thread")
    if plans:
        print("Monthly plans (one per account):")
        for p in plans:
            print(f"  --plan {p['id']}: {p['name']}, {format_threads(p['threads_per_month'])} threads a month, "
                  f"{format_price(p['amount'], p['currency'])}/month")
    if catalog.get("tax_inclusive"):
        print("Prices include VAT.")


def resolve(catalog, pack=None, threads=None, plan=None, quantity=None):
    """Check the choice against the catalog. Returns (checkout body, description)."""
    packs, custom, plans = catalog.get("packs") or [], catalog.get("custom"), catalog.get("plans") or []
    if quantity is not None:
        print("Warning: --quantity is deprecated: use --pack <id> or --threads N.", file=sys.stderr)
        match = next((p for p in packs if p.get("threads") == quantity), None)
        if match:
            pack = match["id"]
        else:
            threads = quantity
    if pack is not None:
        item = next((p for p in packs if p["id"] == pack), None)
        if item is None:
            raise ValueError(f"Unknown pack '{pack}'. Packs on sale: {', '.join(p['id'] for p in packs) or 'none'}.")
        return ({"kind": "pack", "item_id": item["id"]},
                f"{item['name']}, {format_price(item['amount'], item['currency'])}")
    if threads is not None:
        if not custom:
            raise ValueError("Custom amounts are not on sale right now.")
        low, high = custom["min_threads"], custom["max_threads"]
        if not low <= threads <= high:
            raise ValueError(f"{format_threads(threads)} threads is out of range: choose between "
                             f"{format_threads(low)} and {format_threads(high)} threads.")
        tier = sorted(custom["tiers"], key=lambda t: t["min_threads"])[0]
        for t in custom["tiers"]:
            if threads >= t["min_threads"] >= tier["min_threads"]:
                tier = t
        total = tier["unit_amount"] * threads
        return ({"kind": "pack", "item_id": CUSTOM_PACK_ID, "threads": threads},
                f"{format_threads(threads)} threads, {format_price(total, tier['currency'])}")
    item = next((p for p in plans if p["id"] == plan), None)
    if item is None:
        raise ValueError(f"Unknown plan '{plan}'. Plans on sale: {', '.join(p['id'] for p in plans) or 'none'}.")
    return ({"kind": "plan", "item_id": item["id"]},
            f"{item['name']} plan, {format_price(item['amount'], item['currency'])}/month")


def buy_credits(pack=None, threads=None, plan=None, quantity=None):
    """List what is on sale, or create a Stripe checkout session for one choice."""
    catalog = get_catalog()
    if all(v is None for v in (pack, threads, plan, quantity)):
        list_offers(catalog)
        return

    headers = _headers()
    try:
        body, description = resolve(catalog, pack, threads, plan, quantity)
    except ValueError as e:
        print(f"{e} Run 'credits.py buy' to see what is on sale.", file=sys.stderr)
        sys.exit(2)

    vat = " (VAT included)" if catalog.get("tax_inclusive") else ""
    print(f"Creating checkout session: {description}{vat}...")
    response = requests.post(f"{BASE_URL}/billing/checkout", json=body, headers=headers)

    if response.status_code == 409:
        raise RuntimeError("This account already has a plan (one plan per account). Change or cancel it "
                           f"with Manage subscription in Settings: {SETTINGS_URL}")
    if response.status_code != 200:
        raise RuntimeError(f"Error creating checkout session ({response.status_code}): {_detail(response)}")

    checkout_url = response.json().get("url")
    if not checkout_url:
        raise RuntimeError("No checkout URL returned from server.")
    print("\nCheckout session created successfully!")
    print(f"Please visit this URL to complete your purchase:\n\n{checkout_url}\n")


def main():
    parser = argparse.ArgumentParser(description="Manage credits and thread usage")
    subparsers = parser.add_subparsers(dest="command", help="Command to run")

    # Balance command
    subparsers.add_parser("balance", help="Check current credit balance")

    # Buy command
    buy_parser = subparsers.add_parser(
        "buy", help="List what is on sale, or create a checkout URL for a pack, custom amount or plan")
    choice = buy_parser.add_mutually_exclusive_group()
    choice.add_argument("--pack", help="Pack id from the list (e.g. pack_50)")
    choice.add_argument("--threads", type=int, help="Custom number of threads, within the listed range")
    choice.add_argument("--plan", help="Monthly plan id from the list (e.g. pro)")
    choice.add_argument("--quantity", type=int,
                        help="Deprecated: a pack's size buys that pack, another number in range that many threads")

    args = parser.parse_args()

    if args.command == "balance":
        check_balance()
    elif args.command == "buy":
        buy_credits(args.pack, args.threads, args.plan, args.quantity)
    else:
        parser.print_help()
        sys.exit(2)

if __name__ == "__main__":
    run_cli(main)
