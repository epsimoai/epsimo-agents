import warnings

from ..billing import checkout_body, choice_for_quantity


class Credits:
    """Thread balance, what is on sale and Stripe checkout (backend2 /billing/* routes)."""

    def __init__(self, client):
        self.client = client

    def get_balance(self):
        """Threads used and allowed: {thread_counter, thread_max}.

        Reads /auth/thread-info, which project-restricted keys (epsimopk_) may also call.
        status() gives the plan and pack balances as well.
        """
        return self.client.request("GET", "/auth/thread-info")

    def status(self):
        """The account's balances, plan and recent purchases (GET /billing/status).

        Returns thread_counter, thread_max, plan_allowance, plan_used, plan_remaining,
        pack_balance, subscription (None without a plan), has_billing_account and purchases.
        """
        return self.client.request("GET", "/billing/status")

    def catalog(self):
        """Plans, thread packs and the custom range with their current prices (GET /billing/catalog).

        Returns {plans, packs, custom, tax_inclusive}. Amounts are integers in the currency's
        smallest unit (cents); custom is None when custom amounts are not on sale.
        """
        return self.client.request("GET", "/billing/catalog")

    def checkout(self, pack=None, threads=None, plan=None):
        """Start a Stripe Checkout and return {id, url}. Nothing is charged until the user pays at url.

        Give exactly one of:
          pack="pack_50"  a pack id from catalog()["packs"]
          threads=300     a custom number of threads within catalog()["custom"]'s range
          plan="pro"      a plan id from catalog()["plans"]; the API answers 409 when the
                          account already has a plan
        The server checks the choice and the price; use epsimo.billing.choose() to check it
        against the catalog first.
        """
        return self.client.request("POST", "/billing/checkout", json=checkout_body(pack, threads, plan))

    def create_checkout_session(self, quantity):
        """Deprecated: use checkout(pack=...) or checkout(threads=N).

        A quantity equal to a pack's size buys that pack; another quantity within the
        catalog's custom range buys that many threads. Raises epsimo.billing.ChoiceError
        (a ValueError) for other quantities. Returns {id, url}.
        """
        warnings.warn("credits.create_checkout_session(quantity) is deprecated; use "
                      "credits.checkout(pack=...), checkout(threads=N) or checkout(plan=...)",
                      DeprecationWarning, stacklevel=2)
        return self.checkout(**choice_for_quantity(self.catalog(), quantity))
