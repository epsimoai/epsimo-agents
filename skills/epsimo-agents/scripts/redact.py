"""Mask access tokens, API keys and passwords before the helper scripts print them.

Same rules as epsimo/redact.py in the SDK. Pass --show-secrets to a script only
when the user asks to see a token; the agent never prints tokens on its own.
"""
import json
import re
import sys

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


def ascii_json():
    """True when stdout is not UTF-8 (e.g. a Windows cp1252 pipe): JSON then escapes non-ASCII."""
    encoding = getattr(sys.stdout, "encoding", None)  # None for in-memory streams (str, no encoding)
    return bool(encoding) and encoding.lower().replace("-", "").replace("_", "") != "utf8"


def print_json(data, show_secrets=False, indent=2):
    """Print data as JSON, with secrets masked unless show_secrets is True."""
    print(json.dumps(data if show_secrets else mask_secrets(data), indent=indent, ensure_ascii=ascii_json()))


def safe_text(text):
    """Mask secrets in an API response body (JSON or plain text) before printing it."""
    try:
        return json.dumps(mask_secrets(json.loads(text)), ensure_ascii=ascii_json())
    except (ValueError, TypeError):
        return text
