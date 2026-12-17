
import os
import json
import time
import base64
import requests
import getpass
import sys
import subprocess
from pathlib import Path

# Configuration
API_BASE_URL = os.environ.get("EPSIMO_API_URL", "https://backend2.epsimoagents.com")
TOKEN_FILE = Path.home() / ".epsimo_token"

# Shown after a failed interactive login. No account is created here: people sign up
# once at the shared Epsimo AI sign-up, then use an Epsimo AI Agents API key.
SIGNUP_HINT = (
    "No Epsimo AI account yet, or you signed up with the Epsimo AI sign-up?\n"
    "1. Create your Epsimo AI account at https://apps.epsimoai.com/?signup=1 "
    "(one account for LeadGenius, ContentGenius and Epsimo AI Agents).\n"
    "2. Sign in to Epsimo AI Agents at https://chat2.epsimoagents.com/login with "
    "\"Sign in with your Epsimo AI account\", open API and access "
    "(https://chat2.epsimoagents.com/settings/api) and create an API key.\n"
    "3. Set the key as EPSIMO_API_KEY in your environment. An account created at the "
    "Epsimo AI sign-up has no Epsimo AI Agents password, so `epsimo auth` cannot log in with it."
)


def _write_token_file(data):
    """Write the login response to TOKEN_FILE, readable only by the current user (mode 600)."""
    fd = os.open(TOKEN_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    # os.open's mode only applies to a new file; tighten an existing one too.
    os.chmod(TOKEN_FILE, 0o600)
    with os.fdopen(fd, 'w') as f:
        json.dump(data, f)


def _is_token_expired(token):
    """Check if a JWT token is expired."""
    try:
        payload = token.split(".")[1]
        # Fix base64 padding
        payload += "=" * (-len(payload) % 4)
        data = json.loads(base64.urlsafe_b64decode(payload))
        exp = data.get("exp")
        if exp is None:
            return False
        # Treat as expired if less than 60s remaining
        return time.time() > (exp - 60)
    except Exception:
        return True


def api_key_from_env():
    """The EPSIMO_API_KEY environment variable, or None when it is unset or blank."""
    key = os.environ.get("EPSIMO_API_KEY", "").strip()
    return key or None


def get_token():
    """Return the credential to send as a Bearer token, or None.

    Order: EPSIMO_API_KEY, then the unexpired token cached in ~/.epsimo_token by
    `epsimo auth`, then a fresh login with EPSIMO_EMAIL and EPSIMO_PASSWORD.
    """
    key = api_key_from_env()
    if key:
        return key

    token = get_cached_token()
    if token:
        return token

    if os.environ.get("EPSIMO_EMAIL") and os.environ.get("EPSIMO_PASSWORD"):
        return perform_login(os.environ.get("EPSIMO_EMAIL"), os.environ.get("EPSIMO_PASSWORD"))

    # Return None instead of raising Error to let caller handle it (e.g. prompt login)
    return None


def get_cached_token():
    """The unexpired token cached by an earlier login, or None."""
    if TOKEN_FILE.exists():
        try:
            # Files written before 0600 was enforced may be readable by other users.
            os.chmod(TOKEN_FILE, 0o600)
        except OSError:
            pass
        try:
            with open(TOKEN_FILE, 'r') as f:
                data = json.load(f)
                token = data.get('access_token') or data.get('token') or data.get('jwt_token')
                if token and not _is_token_expired(token):
                    return token
        except (json.JSONDecodeError, OSError, AttributeError):
            pass
    return None

def get_input_via_applescript(prompt, hidden=False):
    """Get input using macOS native dialog."""
    try:
        script = f'display dialog "{prompt}" default answer ""'
        if hidden:
            script += ' with hidden answer'
        script += ' buttons {"Cancel", "OK"} default button "OK"'
        
        cmd = ['osascript', '-e', script]
        result = subprocess.run(cmd, capture_output=True, text=True, check=True)
        # Parse result: button returned:OK, text returned:foobar
        output = result.stdout.strip()
        if "text returned:" in output:
            return output.split("text returned:")[-1]
        return ""
    except subprocess.CalledProcessError:
        return None

def stdin_is_terminal():
    """True when stdin is an interactive terminal.

    On Windows sys.stdin.isatty() is also True for NUL (stdin redirected from NUL),
    so check that the handle is a real console there.
    """
    try:
        if not sys.stdin or not sys.stdin.isatty():
            return False
    except (AttributeError, ValueError):
        return False
    if os.name != "nt":
        return True
    try:
        import ctypes
        import msvcrt
        mode = ctypes.c_uint32()
        handle = msvcrt.get_osfhandle(sys.stdin.fileno())
        return bool(ctypes.windll.kernel32.GetConsoleMode(handle, ctypes.byref(mode)))
    except Exception:
        return True


def login_interactive():
    """Interactive login flow."""
    use_modal = os.environ.get("USE_GUI_PROMPT") == "1"
    if not stdin_is_terminal() and not (use_modal and sys.platform == 'darwin'):
        raise RuntimeError("epsimo auth needs a terminal to ask for the email and password. "
                           "Without one, set EPSIMO_API_KEY (or EPSIMO_EMAIL and EPSIMO_PASSWORD) "
                           "and run the command you need directly.")
    
    email = None
    if use_modal and sys.platform == 'darwin':
        email = get_input_via_applescript("Enter your Epsimo AI Agents email:")
    else:
        email = input("Email: ")

    if not email:
        print("Email is required.")
        return

    password = None
    if 'EPSIMO_PASSWORD' in os.environ:
        password = os.environ['EPSIMO_PASSWORD']
    elif use_modal and sys.platform == 'darwin':
        password = get_input_via_applescript("Enter your Epsimo AI Agents password:", hidden=True)
    else:
        password = getpass.getpass("Password: ")

    if not password:
         print("Password is required.")
         return

    try:
        perform_login(email, password, signup_hint_on_fail=True)
    except Exception:
        pass

def perform_login(email, password, signup_hint_on_fail=False):
    """Log in with an existing email and password and cache the token.

    With signup_hint_on_fail, a rejected login also prints where to create an Epsimo AI
    account and an API key. It never creates an account.
    """
    if not email or not password:
        raise ValueError("Email and password are required.")

    url = f"{API_BASE_URL}/auth/login"
    payload = {
        "email": email,
        "password": password
    }
    
    try:
        response = requests.post(url, json=payload)
        response.raise_for_status()
        
        data = response.json()
        token = data.get('access_token') or data.get('token') or data.get('jwt_token')
        
        if not token:
            raise ValueError("Failed to obtain access token from login response.")

        # Save token
        _write_token_file(data)
            
        print(f"✅ Successfully logged in as {email}")
        return token

    except requests.exceptions.HTTPError as e:
        print(f"❌ Login failed: {e}")
        if signup_hint_on_fail:
            print("\nThis email has no Epsimo AI Agents password, or the password is wrong.",
                  file=sys.stderr)
            print(SIGNUP_HINT, file=sys.stderr)
        raise
