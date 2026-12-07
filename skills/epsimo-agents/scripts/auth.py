
import os
import json
import time
import base64
import argparse
import getpass
import shutil
import sys
import subprocess
from pathlib import Path


def python_command():
    """How to run this Python again: its short name when that resolves to the same
    interpreter on PATH (python3 on macOS/Linux, python on Windows), else its full path."""
    exe = sys.executable or ""
    name = os.path.splitext(os.path.basename(exe))[0] or ("python" if os.name == "nt" else "python3")
    found = shutil.which(name)
    if exe and found and os.path.normcase(os.path.realpath(found)) == os.path.normcase(os.path.realpath(exe)):
        return name
    if not exe:
        return name
    return f'"{exe}"' if " " in exe else exe


PY = python_command()


def missing_requests_message():
    """What to do when `requests` is not installed for the running interpreter."""
    script = os.path.basename(sys.argv[0]) if sys.argv and sys.argv[0] else "auth.py"
    if os.name == "nt":
        venv_python = r"%USERPROFILE%\.epsimo\venv\Scripts\python.exe"
    else:
        venv_python = "~/.epsimo/venv/bin/python"
    return (
        f"Error: the Python package 'requests' is not installed for {sys.executable or PY}.\n"
        f"Run the script with the Python of the epsimo installer (install.sh / install.ps1):\n"
        f"  {venv_python} scripts/{script} ...\n"
        f"or install requests for this Python:\n"
        f"  {PY} -m pip install requests"
    )


try:
    import requests
except ImportError:
    sys.exit(missing_requests_message())

# Configuration
API_BASE_URL = os.environ.get("EPSIMO_API_URL", "https://backend2.epsimoagents.com")
TOKEN_FILE = Path.home() / ".epsimo_token"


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


def setup_stdio():
    """Replace characters the console or pipe cannot encode (e.g. emoji on a Windows
    cp1252 pipe) instead of failing with UnicodeEncodeError."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass


def run_cli(main):
    """Run a script's main(): print errors without a traceback and exit non-zero."""
    setup_stdio()
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(130)
    except requests.exceptions.HTTPError as e:
        from redact import safe_text
        body = getattr(getattr(e, "response", None), "text", "") or ""
        print(f"Error: {e}", file=sys.stderr)
        if body:
            print(f"Response: {safe_text(body)}", file=sys.stderr)
        status = getattr(getattr(e, "response", None), "status_code", None)
        if status == 401:
            if api_key_from_env():
                print("The API rejected EPSIMO_API_KEY. Check it, or create a new key at "
                      "https://chat2.epsimoagents.com/settings/api.", file=sys.stderr)
            else:
                print(f"The API rejected the cached login token. Run `{PY} scripts/auth.py login`, "
                      "or set EPSIMO_API_KEY.", file=sys.stderr)
        sys.exit(1)
    except (RuntimeError, ValueError, OSError, requests.exceptions.RequestException) as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)


def _write_token_file(data):
    """Write the login response to TOKEN_FILE, readable only by the current user (mode 600)."""
    fd = os.open(TOKEN_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    # os.open's mode only applies to a new file; tighten an existing one too.
    os.chmod(TOKEN_FILE, 0o600)
    with os.fdopen(fd, 'w') as f:
        json.dump(data, f)


def _is_token_expired(token):
    """True if a JWT's exp is past (or within 60 s). Tokens that are not JWTs count as expired."""
    try:
        payload = token.split(".")[1]
        payload += "=" * (-len(payload) % 4)
        exp = json.loads(base64.urlsafe_b64decode(payload)).get("exp")
        return exp is not None and time.time() > (exp - 60)
    except Exception:
        return True


def api_key_from_env():
    """The EPSIMO_API_KEY environment variable, or None when it is unset or blank."""
    key = os.environ.get("EPSIMO_API_KEY", "").strip()
    return key or None


def get_cached_token():
    """The unexpired token cached by an earlier login, or None."""
    if not TOKEN_FILE.exists():
        return None
    try:
        # Files written before 0600 was enforced may be readable by other users.
        os.chmod(TOKEN_FILE, 0o600)
    except OSError:
        pass
    try:
        with open(TOKEN_FILE, 'r') as f:
            data = json.load(f)
        token = data.get('access_token') or data.get('token') or data.get('jwt_token')
    except (json.JSONDecodeError, OSError, AttributeError):
        return None
    if token and not _is_token_expired(token):
        return token
    return None


def get_token():
    """Return the credential to send as a Bearer token.

    Order (same as the epsimo SDK and CLI): EPSIMO_API_KEY, then the unexpired token
    cached in ~/.epsimo_token by `auth.py login` or `epsimo auth`, then a login with
    EPSIMO_EMAIL and EPSIMO_PASSWORD. Raises RuntimeError when none is available.
    """
    key = api_key_from_env()
    if key:
        return key

    token = get_cached_token()
    if token:
        return token

    if os.environ.get("EPSIMO_EMAIL") and os.environ.get("EPSIMO_PASSWORD"):
        return perform_login(os.environ.get("EPSIMO_EMAIL"), os.environ.get("EPSIMO_PASSWORD"))

    raise RuntimeError(
        "Authentication required. Set EPSIMO_API_KEY in your environment, "
        f"or run `{PY} scripts/auth.py login` from the skill directory, "
        "or set EPSIMO_EMAIL and EPSIMO_PASSWORD."
    )

def get_project_token(project_id):
    """Get a project-specific token."""
    token = get_token()
    headers = {"Authorization": f"Bearer {token}"}
    response = requests.get(f"{API_BASE_URL}/projects/{project_id}", headers=headers)
    response.raise_for_status()
    data = response.json()
    project_token = data.get('access_token') or data.get('token') or data.get('jwt_token')
    if not project_token:
        raise ValueError(f"Failed to obtain project token for project {project_id}")
    return project_token

def perform_signup(email, password):
    """Register a new user."""
    print(f"Attempting to register new user: {email}")
    url = f"{API_BASE_URL}/auth/signup"
    payload = {
        "email": email,
        "password": password
    }
    
    try:
        response = requests.post(url, json=payload)
        response.raise_for_status()
        print("✅ Signup successful! Logging in...")
        return perform_login(email, password)
    except requests.exceptions.HTTPError as e:
        if e.response.status_code == 400: # Usually "User already exists" or validation error
             print(f"⚠️ Signup failed: {e.response.text}")
        else:
             print(f"❌ Signup failed: {e}")
        raise

def get_input_via_applescript(prompt, hidden=False):
    """Ask for input in a macOS dialog (opt-in: --modal or USE_GUI_PROMPT=1).

    With hidden=True the dialog masks what the user types. The value is returned
    to the caller only; it is never printed or logged.
    """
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

def perform_login(email, password, attempt_signup_on_fail=False):
    """Login logic."""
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
        
        token = data.get('access_token')
        
        if not token:
             token = data.get('token')
             
        if not token:
             token = data.get('jwt_token')
             
        if not token:
            print(f"⚠️ Login response has no token field (keys: {list(data.keys())})")
            raise ValueError("Failed to obtain access token from login response.")

        # Save token
        _write_token_file(data)
            
        print(f"✅ Successfully logged in as {email}")
        return token

    except requests.exceptions.HTTPError as e:
        print(f"❌ Login failed: {e}")
        # If UNAUTHORIZED, it might mean user doesn't exist OR bad password.
        if attempt_signup_on_fail and stdin_is_terminal():
             print("\nUser might not exist or password is wrong.")
             
             # Check if we should use GUI for prompt
             if sys.platform == 'darwin' and os.environ.get("USE_GUI_PROMPT"):
                 # Simple popup confirming desire to signup? Hard to do strictly y/n
                 # Just use CLI for choices for simplicity, or assume yes if they explicitly ran setup
                 pass
                 
             choice = input("Do you want to create a new account with these credentials? (y/n): ")
             if choice.lower() == 'y':
                 return perform_signup(email, password)
        raise

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="EpsimoAI Authentication")
    subparsers = parser.add_subparsers(dest="command", help="Commands")

    # Login command
    login_parser = subparsers.add_parser("login", help="Authenticate with EpsimoAI")
    login_parser.add_argument("--email", help="Your email address (default: EPSIMO_EMAIL, else a prompt)")
    login_parser.add_argument("--password-stdin", action="store_true",
        help="Read the password from standard input (for scripts); otherwise EPSIMO_PASSWORD or a hidden prompt is used")
    login_parser.add_argument("--password",
        help="Deprecated: a password on the command line is visible in the process list and shell history. "
             "Use EPSIMO_PASSWORD, --password-stdin or the hidden prompt.")
    login_parser.add_argument("--modal", action="store_true",
        help="Ask for email and password in macOS dialogs (osascript); the password field is hidden")

    args = parser.parse_args()
    setup_stdio()

    if args.command == "login":
        email = args.email or os.environ.get("EPSIMO_EMAIL")
        password = args.password
        if password:
            print("⚠ --password is deprecated: the password is visible in the process list and shell history. "
                  "Use EPSIMO_PASSWORD, --password-stdin or the hidden prompt.", file=sys.stderr)
        elif args.password_stdin:
            password = sys.stdin.readline().rstrip("\r\n")
        use_modal = args.modal or os.environ.get("USE_GUI_PROMPT") == "1"

        if not email:
            if use_modal and sys.platform == 'darwin':
                email = get_input_via_applescript("Enter your Epsimo Email:")
            elif not stdin_is_terminal():
                print("Error: no email given, and there is no terminal to ask for it. "
                      "Pass --email or set EPSIMO_EMAIL.", file=sys.stderr)
                sys.exit(1)
            else:
                email = input("Email: ")
        
        if not email:
            print("Email is required.")
            sys.exit(1)

        if not password:
            if 'EPSIMO_PASSWORD' in os.environ:
                password = os.environ['EPSIMO_PASSWORD']
            elif use_modal and sys.platform == 'darwin':
                password = get_input_via_applescript("Enter your Epsimo Password:", hidden=True)
            elif not stdin_is_terminal():
                # On Windows getpass reads the console, not stdin: it would wait forever.
                print("Error: no password given, and there is no terminal to ask for it. "
                      "Use --password-stdin or set EPSIMO_PASSWORD.", file=sys.stderr)
                sys.exit(1)
            else:
                password = getpass.getpass("Password: ")
        
        if not password:
             print("Password is required.")
             sys.exit(1)

        try:
            # We enable auto-signup prompt for interactive login
            # Pass choice to use GUI prompts if needed
            if use_modal:
                os.environ["USE_GUI_PROMPT"] = "1"
            perform_login(email, password, attempt_signup_on_fail=True)
        except requests.exceptions.HTTPError:
            sys.exit(1)  # perform_login printed the error
        except Exception as e:
            print(f"Error: login failed: {e}", file=sys.stderr)
            sys.exit(1)
            
    else:
        # Default behavior: report which credential the scripts will use (never its value)
        if api_key_from_env():
            print("API key found (EPSIMO_API_KEY). The scripts use it before any cached login token.")
        else:
            try:
                token = get_token()
            except Exception as e:
                print(f"Error: {e}", file=sys.stderr)
                sys.exit(1)
            print("Token found.")
