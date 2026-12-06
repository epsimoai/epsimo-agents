"""Mask access tokens, API keys and passwords before they are printed.

The SDK returns API responses unchanged to calling code. Only output written to
the terminal (and so possibly into an AI agent's context) goes through mask_secrets().
"""
import re

_SECRET_KEYS = {
    "access_token", "token", "jwt_token", "refresh_token", "id_token",
    "project_token", "api_key", "apikey", "password", "secret",
    "client_secret", "authorization",
}
_JWT = re.compile(r"^eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]*$")


def is_secret_key(key):
    k = str(key).lower()
    return (k in _SECRET_KEYS or k.endswith("_token") or k.endswith("_secret")
            or "password" in k or k.endswith("api_key"))


def mask_secret(value):
    """Return the first 6 characters of a secret followed by an ellipsis."""
    if not isinstance(value, str) or not value:
        return value
    return value[:6] + "…" if len(value) > 6 else "…"


def mask_secrets(value):
    """Copy value with secret fields and JWT-looking strings masked."""
    if isinstance(value, dict):
        return {k: (mask_secret(v) if is_secret_key(k) and isinstance(v, str) else mask_secrets(v))
                for k, v in value.items()}
    if isinstance(value, list):
        return [mask_secrets(v) for v in value]
    if isinstance(value, str) and _JWT.match(value):
        return mask_secret(value)
    return value
