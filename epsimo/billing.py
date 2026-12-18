"""What backend2 sells (GET /billing/catalog) and how to read it.

Nothing here knows a price or a pack size: every amount, pack, plan and custom range comes
from the catalog. Amounts are Stripe's integers in the currency's smallest unit (cents for
EUR) and are shown as returned, never converted, with en-US number formats ("€5", "€24.90",
"€0.08 per thread", "5,000").
"""

CUSTOM_PACK_ID = "custom"  # item_id of a custom number of threads in POST /billing/checkout

# Stripe currencies without a minor unit (amounts are already whole units).
ZERO_DECIMAL_CURRENCIES = frozenset({
    "bif", "clp", "djf", "gnf", "jpy", "kmf", "krw", "mga", "pyg", "rwf", "ugx", "vnd", "vuv",
    "xaf", "xof", "xpf",
})
# Symbols en-US puts before the amount; other currencies show their code ("CHF 5").
CURRENCY_SYMBOLS = {"eur": "€", "usd": "$", "gbp": "£", "jpy": "¥"}


class ChoiceError(ValueError):
    """The requested pack, number of threads or plan is not on sale in the catalog."""


# --- Formatting ----------------------------------------------------------------------


def _minor_digits(currency):
    return 0 if (currency or "").lower() in ZERO_DECIMAL_CURRENCIES else 2


def _trim(text, min_digits):
    """Drop trailing zeros after the decimal point, keeping at least min_digits."""
    if "." not in text:
        return text
    whole, frac = text.split(".")
    frac = frac.rstrip("0").ljust(min_digits, "0")
    return f"{whole}.{frac}" if frac else whole


def _money(value, currency, min_digits, max_digits):
    text = _trim(f"{value:,.{max_digits}f}", min_digits)
    code = (currency or "").lower()
    symbol = CURRENCY_SYMBOLS.get(code)
    return f"{symbol}{text}" if symbol else f"{code.upper()} {text}"


def format_price(amount, currency):
    """A Stripe amount (smallest currency unit) as a price: "€5", "€24.90"."""
    digits = _minor_digits(currency)
    value = amount / (10 ** digits)
    if value == int(value):
        return _money(value, currency, 0, 0)
    return _money(value, currency, digits, digits)


def format_per_thread(amount, threads, currency):
    """Price of one thread when `threads` threads cost `amount`: "€0.10", "€0.075"."""
    digits = _minor_digits(currency)
    return _money(amount / threads / (10 ** digits), currency, digits, digits + 1)


def format_threads(value):
    """A number of threads; balances can be fractional: "5,000", "12.5"."""
    return _trim(f"{value:,.1f}", 0)


# --- Reading the catalog -------------------------------------------------------------


def tier_for(custom, threads):
    """The volume tier of a custom purchase: the highest min_threads not above `threads`."""
    tiers = sorted(custom.get("tiers") or [], key=lambda t: t["min_threads"])
    if not tiers:
        raise ChoiceError("Custom amounts are not on sale right now.")
    tier = tiers[0]
    for candidate in tiers:
        if threads >= candidate["min_threads"]:
            tier = candidate
    return tier


def custom_amount(custom, threads):
    """What backend2 charges for a custom purchase: every thread at its tier's rate."""
    tier = tier_for(custom, threads)
    return tier["unit_amount"] * threads, tier["currency"]


def _is_count(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _ids(items):
    return ", ".join(item["id"] for item in items)


def choose(catalog, pack=None, threads=None, plan=None):
    """Check one choice against the catalog and describe it.

    Exactly one of pack (a pack id such as the catalog's first pack), threads (a custom
    number within the catalog's range) or plan (a plan id) is given. Returns a dict with
    kind, item_id, threads (custom only), label, amount, currency and interval (plans only).
    Raises ChoiceError with a message for the user when the choice is not on sale.
    """
    given = [name for name, value in (("pack", pack), ("threads", threads), ("plan", plan))
             if value is not None]
    if len(given) != 1:
        raise ChoiceError("Choose exactly one: a pack, a number of threads or a plan.")
    packs = catalog.get("packs") or []
    plans = catalog.get("plans") or []
    custom = catalog.get("custom")

    if pack is not None:
        if pack == CUSTOM_PACK_ID:
            raise ChoiceError("For a custom amount, give the number of threads instead of a pack.")
        item = next((p for p in packs if p["id"] == pack), None)
        if item is None:
            if not packs:
                raise ChoiceError("No thread packs are on sale right now.")
            raise ChoiceError(f"Unknown pack '{pack}'. Packs on sale: {_ids(packs)}.")
        return {"kind": "pack", "item_id": item["id"], "label": f"{item['name']} ({item['id']})",
                "amount": item["amount"], "currency": item["currency"]}

    if threads is not None:
        if not _is_count(threads):
            raise ChoiceError("The number of threads must be a whole number.")
        if not custom:
            raise ChoiceError("Custom amounts are not on sale right now."
                              + (f" Packs on sale: {_ids(packs)}." if packs else ""))
        low, high = custom["min_threads"], custom["max_threads"]
        if not low <= threads <= high:
            raise ChoiceError(f"{format_threads(threads)} threads is out of range: choose between "
                              f"{format_threads(low)} and {format_threads(high)} threads.")
        amount, currency = custom_amount(custom, threads)
        return {"kind": "pack", "item_id": CUSTOM_PACK_ID, "threads": threads,
                "label": f"{format_threads(threads)} threads "
                         f"({format_per_thread(amount, threads, currency)} per thread)",
                "amount": amount, "currency": currency}

    item = next((p for p in plans if p["id"] == plan), None)
    if item is None:
        if not plans:
            raise ChoiceError("No plans are on sale right now.")
        raise ChoiceError(f"Unknown plan '{plan}'. Plans on sale: {_ids(plans)}.")
    return {"kind": "plan", "item_id": item["id"],
            "label": f"{item['name']} plan, {format_threads(item['threads_per_month'])} threads a month",
            "amount": item["amount"], "currency": item["currency"],
            "interval": item.get("interval") or "month"}


def choice_for_quantity(catalog, quantity):
    """Map an old `quantity` (number of threads) to a choice.

    A quantity equal to a pack's size buys that pack; any other quantity within the custom
    range buys that many threads. Returns {"pack": id} or {"threads": quantity}.
    """
    if not _is_count(quantity):
        raise ChoiceError("The number of threads must be a whole number.")
    packs = catalog.get("packs") or []
    for item in packs:
        if item.get("threads") == quantity:
            return {"pack": item["id"]}
    custom = catalog.get("custom")
    if custom and custom["min_threads"] <= quantity <= custom["max_threads"]:
        return {"threads": quantity}
    options = []
    if packs:
        options.append("packs of " + ", ".join(format_threads(p["threads"]) for p in packs) + " threads")
    if custom:
        options.append(f"{format_threads(custom['min_threads'])} to "
                       f"{format_threads(custom['max_threads'])} threads")
    if not options:
        raise ChoiceError("No threads are on sale right now.")
    raise ChoiceError(f"{format_threads(quantity)} threads is not on sale: choose "
                      + " or ".join(options) + ".")


def checkout_body(pack=None, threads=None, plan=None):
    """The POST /billing/checkout body for one choice (shape only; the server checks it)."""
    given = [value for value in (pack, threads, plan) if value is not None]
    if len(given) != 1:
        raise ValueError("Give exactly one of pack, threads or plan.")
    if pack is not None:
        if not isinstance(pack, str) or not pack or pack == CUSTOM_PACK_ID:
            raise ValueError("pack must be a pack id from the catalog (use threads=N for a custom amount).")
        return {"kind": "pack", "item_id": pack}
    if threads is not None:
        if not _is_count(threads) or threads < 1:
            raise ValueError("threads must be a positive whole number.")
        return {"kind": "pack", "item_id": CUSTOM_PACK_ID, "threads": threads}
    if not isinstance(plan, str) or not plan:
        raise ValueError("plan must be a plan id from the catalog.")
    return {"kind": "plan", "item_id": plan}


def price_text(choice):
    """The price of a choice from choose(): "€5", "€29/month"."""
    text = format_price(choice["amount"], choice["currency"])
    return f"{text}/{choice['interval']}" if choice.get("interval") else text


def catalog_lines(catalog):
    """What is on sale, as lines of text for a terminal. Empty when nothing is on sale."""
    lines = []
    packs = catalog.get("packs") or []
    if packs:
        lines.append("Thread packs (one-time payment):")
        width = max(len(p["id"]) for p in packs)
        for p in packs:
            lines.append(f"  {p['id']:<{width}}  {format_threads(p['threads'])} threads, "
                         f"{format_price(p['amount'], p['currency'])}"
                         + (f"  {p['description']}" if p.get("description") else ""))
    custom = catalog.get("custom")
    if custom and custom.get("tiers"):
        if lines:
            lines.append("")
        lines.append(f"Custom amount (one-time payment): {format_threads(custom['min_threads'])} to "
                     f"{format_threads(custom['max_threads'])} threads, every thread at the rate of "
                     "the tier the total falls in:")
        for tier in sorted(custom["tiers"], key=lambda t: t["min_threads"]):
            lines.append(f"  from {format_threads(tier['min_threads'])} threads: "
                         f"{format_per_thread(tier['unit_amount'], 1, tier['currency'])} per thread")
    plans = catalog.get("plans") or []
    if plans:
        if lines:
            lines.append("")
        lines.append("Monthly plans (one per account):")
        width = max(len(p["id"]) for p in plans)
        for p in plans:
            interval = p.get("interval") or "month"
            lines.append(f"  {p['id']:<{width}}  {p['name']}: {format_threads(p['threads_per_month'])} "
                         f"threads a {interval}, {format_price(p['amount'], p['currency'])}/{interval}"
                         + (f"  {p['description']}" if p.get("description") else ""))
    if lines and catalog.get("tax_inclusive"):
        lines += ["", "Prices include VAT."]
    return lines
