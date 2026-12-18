#!/usr/bin/env python3
import argparse
import sys
import os
import json
import shutil
import yaml
from .client import EpsimoClient
from .redact import mask_secrets
from .auth import login_interactive, get_token, get_cached_token, api_key_from_env, TOKEN_FILE
from .cli_smart import (cmd_chat, cmd_exec, cmd_search, cmd_tools, cmd_tools_health, _pick,
                        _fail, _status_of, _ascii_json, _setup_stdio, NO_CREDENTIALS)
from .tui import cmd_tui
from .billing import ChoiceError, catalog_lines, choice_for_quantity, choose, format_threads, price_text
from .models import AGENT_TYPE_KEY, DEFAULT_MODEL, UnknownModelError, model_to_keep, stored_model

# Settings page of Epsimo AI Agents: balance, plan, Manage subscription.
SETTINGS_URL = "https://chat2.epsimoagents.com/settings"
# UI components shipped in the package, copied by `epsimo create` into
# <app>/components/epsimo/ (app/page.tsx imports "@/components/epsimo/...").
COMPONENTS_TEMPLATE_DIR = os.path.join("templates", "components")
COMPONENTS_DEST_DIR = os.path.join("components", "epsimo")


def copy_ui_components(target_dir, components_dir=None):
    """Copy the bundled UI components into <target_dir>/components/epsimo/.

    Raises FileNotFoundError if the bundled components folder is missing or empty.
    Returns the destination folder.
    """
    if components_dir is None:
        components_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), COMPONENTS_TEMPLATE_DIR)
    if not os.path.isdir(components_dir) or not os.listdir(components_dir):
        raise FileNotFoundError(f"UI components template directory not found or empty: {components_dir}")
    dest_dir = os.path.join(target_dir, COMPONENTS_DEST_DIR)
    shutil.copytree(components_dir, dest_dir, dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".DS_Store", "node_modules"))
    return dest_dir


def _client():
    """EpsimoClient with the credential from get_token(); raises when there is none."""
    token = get_token()
    if not token:
        raise RuntimeError(NO_CREDENTIALS)
    return EpsimoClient(api_key=token)


def _credential_label():
    """Where the credential in use comes from (never the value itself)."""
    key = api_key_from_env()
    if key:
        kind = "project-restricted API key" if key.startswith("epsimopk_") else "API key"
        return f"EPSIMO_API_KEY ({kind})"
    return f"login token cached in {TOKEN_FILE}"


def cmd_whoami(args):
    """Show the signed-in account and its thread usage."""
    print("👤 Fetching user info...")
    token = get_token()
    if not token:
        return _fail(NO_CREDENTIALS)

    client = EpsimoClient(api_key=token)
    try:
        user = client.request("GET", "/auth/user-info", quiet=True)
    except Exception as e:
        if _status_of(e) != 403:
            return _fail(f"Failed to fetch user info: {e}")
        # Project-restricted keys (epsimopk_) may only call thread, run and assistant routes.
        user = None

    if user:
        print(f"Logged in as: {user.get('email') or user.get('user_id') or 'unknown'}")
    else:
        print("Logged in as: (not available: this key is limited to one project)")
    print(f"Credential:   {_credential_label()}")

    try:
        info = client.request("GET", "/auth/thread-info", quiet=True)
        print(f"Threads Used: {info.get('thread_counter')}/{info.get('thread_max')}")
    except Exception as e:
        print(f"Threads Used: unknown ({e})")
    return 0

def cmd_balance(args):
    """Check the current thread and credit balance."""
    print("💳 Checking balance...")
    try:
        client = _client()
        try:
            data = client.credits.status()
        except Exception as e:
            if _status_of(e) != 403:
                raise
            # Project-restricted keys (epsimopk_) may not read /billing/status.
            data = client.credits.get_balance()

        thread_count = data.get("thread_counter") or 0
        thread_max = data.get("thread_max") or 0

        print("\n=== Thread Balance ===")
        print(f"Threads Used:      {format_threads(thread_count)}")
        print(f"Total Allowance:   {format_threads(thread_max)}")
        print(f"Threads Remaining: {format_threads(max(0, thread_max - thread_count))}")
        sub = data.get("subscription")
        if sub:
            name = sub.get("plan_name") or sub.get("plan_id") or "unknown"
            note = ", cancels at the end of the period" if sub.get("cancel_at_period_end") else ""
            print(f"Plan:              {name} ({sub.get('status')}{note})")
        if "plan_allowance" in data and (sub or data.get("plan_allowance")):
            print(f"Plan Threads Left: {format_threads(data.get('plan_remaining') or 0)} of "
                  f"{format_threads(data.get('plan_allowance') or 0)} this month")
        if "pack_balance" in data:
            print(f"Pack Threads Left: {format_threads(data.get('pack_balance') or 0)}")
        print("======================\n")

    except Exception as e:
        return _fail(f"Failed to check balance: {e}")


def _api_detail(exc):
    """The API's error message (FastAPI's `detail`) from a requests.HTTPError, or None."""
    try:
        detail = exc.response.json().get("detail")
    except Exception:
        return None
    return detail if isinstance(detail, str) else None


def cmd_buy(args):
    """List what is on sale, or start a Stripe checkout for one pack, custom amount or plan."""
    pack, threads, plan = args.pack, args.threads, args.plan
    token = get_token()
    wants_checkout = any(v is not None for v in (pack, threads, plan, args.quantity))
    if wants_checkout and not token:
        return _fail(NO_CREDENTIALS)

    try:
        # The catalog is public: listing it needs no credentials.
        client = EpsimoClient(api_key=token)
        catalog = client.credits.catalog()
    except Exception as e:
        return _fail(f"Failed to load what is on sale (GET /billing/catalog): {e}")

    if not wants_checkout:
        lines = catalog_lines(catalog)
        if not lines:
            return _fail("Nothing is on sale right now. Try again later.")
        print("\n".join(lines))
        print("\nBuy with one of:")
        if catalog.get("packs"):
            print(f"  epsimo credits buy --pack {catalog['packs'][0]['id']}")
        if catalog.get("custom"):
            print(f"  epsimo credits buy --threads {catalog['custom']['min_threads']}")
        if catalog.get("plans"):
            print(f"  epsimo credits buy --plan {catalog['plans'][0]['id']}")
        return 0

    try:
        if args.quantity is not None:
            print("⚠️  --quantity is deprecated: use --pack <id> or --threads N.", file=sys.stderr)
            mapped = choice_for_quantity(catalog, args.quantity)
            pack, threads = mapped.get("pack"), mapped.get("threads")
        choice = choose(catalog, pack=pack, threads=threads, plan=plan)
    except ChoiceError as e:
        _fail(str(e))
        print("   Run 'epsimo credits buy' to see what is on sale.", file=sys.stderr)
        return 2

    print(f"🛒 Preparing checkout: {choice['label']}, {price_text(choice)}"
          + (" (VAT included)" if catalog.get("tax_inclusive") else "") + "...")
    try:
        if choice["kind"] == "plan":
            data = client.credits.checkout(plan=choice["item_id"])
        elif "threads" in choice:
            data = client.credits.checkout(threads=choice["threads"])
        else:
            data = client.credits.checkout(pack=choice["item_id"])
    except Exception as e:
        status = _status_of(e)
        detail = _api_detail(e)
        if status == 409:
            return _fail("This account already has a plan (one plan per account). Change or cancel it "
                         f"with Manage subscription in Settings: {SETTINGS_URL}")
        if status == 400:
            return _fail(f"The API refused this choice: {detail or e}. "
                         "Run 'epsimo credits buy' to see what is on sale.")
        if status == 403:
            return _fail("This credential may not buy credits (a project-restricted key cannot). "
                         "Use a full API key or 'epsimo auth'.")
        if status == 503:
            return _fail(f"Payments are not available right now: {detail or e}. Try again later.")
        return _fail(f"Failed to create checkout session: {e}")

    checkout_url = (data or {}).get("url")
    if not checkout_url:
        return _fail("No checkout URL returned from server.")
    print("\n✅ Checkout session created!")
    print(f"Complete your purchase here:\n\n{checkout_url}\n")
    print("Nothing is charged until you pay on that page. The threads appear in your balance "
          "once Stripe confirms the payment.")
    return 0

def cmd_auth(args):
    """Handle authentication."""
    print("🔐 Authenticating Epsimo AI Agents CLI...")
    if api_key_from_env():
        print("ℹ️  EPSIMO_API_KEY is set: commands use it before any login token. "
              "Unset it to use the login from 'epsimo auth'.")

    # Skip the login when a valid login token is already cached
    before = get_cached_token()
    if before and not args.force:
        print("✅ Already logged in. Use 'epsimo auth --force' to re-authenticate.")
        return 0

    try:
        login_interactive()
    except Exception as e:
        return _fail(f"Error during auth: {e}")
    after = get_cached_token()
    if after and after != before:  # login_interactive reports its own errors and returns
        print("✅ Successfully logged in!")
        return 0
    return _fail("Login failed (no token found).")

def cmd_projects(args):
    """List projects."""
    if not args.json:
        print("📁 Fetching projects...")
    try:
        client = _client()
        projects = client.projects.list()
        
        if args.json:
            # Project objects carry project access tokens: masked unless --show-secrets.
            print(json.dumps(projects if args.show_secrets else mask_secrets(projects), ensure_ascii=_ascii_json()))
            return

        if not projects:
            print("No projects found.")
            return
            
        print(f"{'ID':<40} | {'Name':<20}")
        print("-" * 65)
        for p in projects:
            print(f"{p['project_id']:<40} | {p['name']:<20}")
            
    except Exception as e:
        if args.json:
            print(json.dumps({"error": str(e)}))
            return 1
        return _fail(f"Failed to fetch projects: {e}")

def cmd_assistants(args):
    """List assistants in a project."""
    if not args.json:
        print(f"🤖 Fetching assistants for project {args.project_id}...")
    try:
        client = _client()
        assistants = client.assistants.list(args.project_id)
        
        if args.json:
            print(json.dumps(assistants if args.show_secrets else mask_secrets(assistants), ensure_ascii=_ascii_json()))
            return

        if not assistants:
            print("No assistants found.")
            return
            
        print(f"{'ID':<40} | {'Name':<20}")
        print("-" * 65)
        for a in assistants:
            print(f"{a['assistant_id']:<40} | {a['name']:<20}")
            
    except Exception as e:
        if args.json:
            print(json.dumps({"error": str(e)}))
            return 1
        return _fail(f"Failed to fetch assistants: {e}")

def cmd_threads(args):
    """List threads in a project."""
    print(f"🧵 Fetching threads for project {args.project_id}...")
    try:
        client = _client()
        threads = client.threads.list(args.project_id)
        
        if not threads:
            print("No threads found.")
            return
            
        print(f"{'ID':<40} | {'Name':<20}")
        print("-" * 65)
        for t in threads:
            print(f"{t['thread_id']:<40} | {t['name']:<20}")
            
    except Exception as e:
        return _fail(f"Failed to fetch threads: {e}")

def cmd_init(args):
    """Initialize a new Epsimo AI Agents project in the current directory."""
    print("🚀 Initializing Epsimo AI Agents project...")
    
    if os.path.exists("epsimo.yaml"):
        print("⚠️  epsimo.yaml already exists in this directory.")
        choice = input("Do you want to overwrite it? (y/n): ")
        if choice.lower() != 'y':
            return

    # 1. Auth & Client
    try:
        token = get_token()
        if not token:
            print("🔐 Authentication required.")
            login_interactive()
            token = get_token()
        if not token:
            return _fail(NO_CREDENTIALS)

        client = EpsimoClient(api_key=token)
    except Exception as e:
        return _fail(f"Auth failed: {e}")

    # 2. Project Selection/Creation
    project_name = args.name or os.path.basename(os.getcwd())
    print(f"📁 Project Name: {project_name}")
    
    try:
        print("Creating project on Epsimo AI Agents platform...")
        project = client.projects.create(name=project_name)
        project_id = project["project_id"]
        print(f"✅ Project Created: {project_id}")
    except Exception as e:
        return _fail(f"Failed to create project: {e}")

    # 3. Generate epsimo.yaml
    config = {
        "project_id": project_id,
        "name": project_name,
        "assistants": [
            {
                "name": "default-assistant",
                "model": "GPT-6.1 Terra",
                "instructions": "You are a helpful AI assistant created via the Epsimo AI Agents CLI.",
                "tools": [
                    {"type": "retrieval"}
                ]
            }
        ]
    }
    
    try:
        with open("epsimo.yaml", "w") as f:
            yaml.dump(config, f, sort_keys=False)
        print("✅ Created epsimo.yaml")
        print("\nNext steps:")
        print("1. Edit epsimo.yaml to configure your assistants.")
        print(f"2. Run 'epsimo deploy' to sync changes (coming soon).")
        print(f"3. Chat with your assistant: 'epsimo run --project-id {project_id} --assistant-id <ID>'")
    except Exception as e:
        return _fail(f"Failed to write epsimo.yaml: {e}")

def cmd_deploy(args):
    """Deploy configuration from epsimo.yaml to the platform."""
    print("🚀 Deploying configuration...")
    
    if not os.path.exists("epsimo.yaml"):
        return _fail("epsimo.yaml not found. Run 'epsimo init' first.")

    # 1. Load config
    try:
        with open("epsimo.yaml", "r") as f:
            config = yaml.safe_load(f)
    except Exception as e:
        return _fail(f"Failed to load epsimo.yaml: {e}")

    project_id = config.get("project_id")
    if not project_id:
        return _fail("project_id missing in epsimo.yaml")

    # 2. Auth & Client
    try:
        client = _client()
    except Exception as e:
        return _fail(f"Auth failed: {e}")

    # 3. Process Assistants
    assistants_config = config.get("assistants", [])
    print(f"📦 Found {len(assistants_config)} assistants in config.")

    # Check every `model:` before changing anything. A model is sent only when epsimo.yaml sets
    # one (or when an assistant is created, with the default); otherwise an update keeps the
    # model saved on the assistant, which the user may have changed in the app.
    models = {}
    try:
        for asst_cfg in assistants_config:
            name = asst_cfg.get("name")
            wanted = asst_cfg.get("model")
            if name and wanted not in (None, ""):
                models[name] = client.assistants.resolve_model(wanted)
    except UnknownModelError as e:
        return _fail(f"{asst_cfg.get('name')}: {e}")
    except Exception as e:
        return _fail(f"Deployment failed: {e}")

    try:
        # Fetch current assistants to match by name
        current_assistants = client.assistants.list(project_id)
        asst_map = {a["name"]: a for a in current_assistants}
        
        for asst_cfg in assistants_config:
            name = asst_cfg.get("name")
            if not name: continue
            
            model = models.get(name)
            
            if name in asst_map:
                asst_id = asst_map[name]["assistant_id"]
                print(f"🔄 Updating assistant: {name} ({asst_id})...")
                # backend2 replaces the whole config on PUT. Send only what epsimo.yaml sets
                # (DEPLOY_MANAGED_KEYS in epsimo/resources/assistants.py); update() merges it into
                # the saved assistant, so settings made in the app (access mode, public token and
                # credit limit, tools when epsimo.yaml has no `tools:`, metadata...) stay.
                saved = client.assistants.get(project_id, asst_id) or asst_map[name]
                payload = client.assistants._prepare_payload(
                    name=name,
                    model=model,
                    instructions=asst_cfg.get("instructions"),
                    tools=asst_cfg.get("tools"),
                )
                if model is None:
                    stored = stored_model(saved)
                    kept = model_to_keep(stored)
                    if kept != stored:
                        had = f"it had {stored!r}" if str(stored or "").strip() else "it had no model saved"
                        print(f"   Model: {kept} ({had}, which runs {DEFAULT_MODEL} "
                              f"but is billed as a model with no price)")
                        payload["config"]["configurable"][AGENT_TYPE_KEY] = kept
                client.assistants.update(project_id, asst_id, payload, saved=saved)
            else:
                print(f"✨ Creating assistant: {name}...")
                client.assistants.create(
                    project_id=project_id,
                    name=name,
                    model=model or DEFAULT_MODEL,
                    instructions=asst_cfg.get("instructions") or "",
                    tools=asst_cfg.get("tools") or []
                )
        
        print("✅ Deployment complete!")
        
    except Exception as e:
        return _fail(f"Deployment failed: {e}")

def cmd_db(args):
    """Query the structured state (virtual database) of a thread."""
    print(f"📊 Querying Virtual Database for thread {args.thread_id}...")
    try:
        client = _client()
        state = client.threads.get_state(args.project_id, args.thread_id)
        
        # The state typically has 'values' which is our DB
        values = state.get("values", {})
        
        if not values:
            print("📭 Database is empty.")
            return
            
        print("\n=== Current State (JSON) ===")
        print(json.dumps(values, indent=2))
        print("============================\n")
            
    except Exception as e:
        return _fail(f"Failed to query database: {e}")

def cmd_db_set(args):
    """Set a value in the thread's virtual database."""
    print(f"📝 Setting {args.key} = {args.value} in thread {args.thread_id}...")
    try:
        # Parse value as JSON if possible, otherwise keep as string
        try:
            val = json.loads(args.value)
        except (json.JSONDecodeError, ValueError):
            val = args.value
            
        client = _client()
        client.threads.set_state(args.project_id, args.thread_id, {args.key: val})
        print("✅ State updated successfully.")
            
    except Exception as e:
        return _fail(f"Failed to update database: {e}")

def cmd_create(args):
    """Scaffold a new Epsimo AI Agents MVP project."""
    project_name = args.name
    project_slug = project_name.lower().replace(" ", "-")
    target_dir = os.path.abspath(project_slug)
    
    print(f"🏗️  Creating new Epsimo AI Agents MVP project: {project_name}...")
    
    if os.path.exists(target_dir):
        return _fail(f"Directory {project_slug} already exists.")

    # Path to templates inside the skill
    base_dir = os.path.dirname(os.path.abspath(__file__))
    template_dir = os.path.join(base_dir, "templates", "next-mvp")
    components_dir = os.path.join(base_dir, COMPONENTS_TEMPLATE_DIR)
    
    if not os.path.exists(template_dir):
        return _fail(f"Template directory not found at {template_dir}")
    if not os.path.isdir(components_dir) or not os.listdir(components_dir):
        return _fail(f"UI components template directory not found or empty at {components_dir}. "
                     "The epsimo package is incomplete; reinstall it.")

    try:
        os.makedirs(target_dir)
        
        # 1. Walk through template dir and copy/transform files
        for root, dirs, files in os.walk(template_dir):
            rel_path = os.path.relpath(root, template_dir)
            
            # Create subdirectories
            for d in dirs:
                os.makedirs(os.path.join(target_dir, rel_path, d), exist_ok=True)
            
            # Copy files
            for f in files:
                if not f.endswith(".tmpl"): continue
                
                src_path = os.path.join(root, f)
                dest_filename = f.replace(".tmpl", "")
                dest_path = os.path.join(target_dir, rel_path, dest_filename)
                
                with open(src_path, "r", encoding="utf-8") as src_f:
                    content = src_f.read()
                
                # Replace placeholders
                content = content.replace("{{PROJECT_NAME}}", project_name)
                content = content.replace("{{PROJECT_SLUG}}", project_slug)
                content = content.replace("{{ASSISTANT_ID}}", "TODO_DEPLOY_FIRST")
                
                os.makedirs(os.path.dirname(dest_path), exist_ok=True)
                with open(dest_path, "w", encoding="utf-8") as dest_f:
                    dest_f.write(content)

        # 2. Copy the UI components (ThreadChat, DatabasePanel, AuthModal, BuyCredits)
        print("📦 Injecting Epsimo AI UI Kit...")
        copy_ui_components(target_dir, components_dir)
        
        print(f"\n✅ Project {project_name} created successfully at ./{project_slug}")
        print("\nNext steps:")
        print(f"1. cd {project_slug}")
        print("2. npm install")
        print("3. epsimo init (to link to platform)")
        print("4. epsimo deploy (to create assistants)")
        print("5. npm run dev")
        
    except Exception as e:
        return _fail(f"Failed to create project: {e}")



def cmd_run(args):
    """Run an interactive chat with an assistant."""
    # 1. Initialize Client
    try:
        client = _client()
    except Exception as e:
        return _fail(f"Auth failed: {e}. Try 'epsimo auth'.")

    # 2. Resolve project
    project_id = getattr(args, "project_id", None)
    if not project_id:
        projects = client.projects.list()
        if not projects:
            return _fail("No projects found. Run 'epsimo init' to create one.")
        picked = _pick(projects, "project")
        if not picked:
            return
        project_id = picked["project_id"]

    # 3. Resolve assistant
    assistant_id = getattr(args, "assistant_id", None)
    if not assistant_id:
        assistants = client.assistants.list(project_id)
        if not assistants:
            return _fail("No assistants found in this project.")
        picked = _pick(assistants, "assistant")
        if not picked:
            return
        assistant_id = picked["assistant_id"]

    print(f"▶️  Running Assistant: {assistant_id[:8]}…")

    # 4. Create Thread
    print("🧵 Creating session thread...")
    try:
        thread = client.threads.create(project_id, "CLI Session", assistant_id)
        thread_id = thread["thread_id"]
    except Exception as e:
        return _fail(f"Failed to create thread: {e}")

    # 5. Chat Loop
    print(f"✅ Ready! (Thread: {thread_id})")
    print("Type 'exit' to quit.\n")
    
    while True:
        try:
            user_input = input("You > ")
            if user_input.lower() in ["exit", "quit"]:
                break
            
            print("Bot > ", end="", flush=True)
            stream = client.threads.run_stream(
                project_id=project_id,
                thread_id=thread_id,
                assistant_id=assistant_id,
                message=user_input
            )
            
            last_printed_len = 0
            spinner = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"
            spin_idx = 0
            active_tool = None
            seen_tool_ids = set()
            for chunk in stream:
                if not isinstance(chunk, list) or len(chunk) != 1:
                    continue
                item = chunk[0]
                if not isinstance(item, dict):
                    continue
                msg_type = item.get("type", "")
                msg_id = item.get("id") or item.get("tool_call_id", "")

                # Tool response — show result once
                if msg_type == "tool":
                    if msg_id and msg_id in seen_tool_ids:
                        continue
                    if msg_id:
                        seen_tool_ids.add(msg_id)
                    if active_tool:
                        content = item.get("content", "")
                        result = str(content)[:500] if content else ""
                        sys.stdout.write(f"\r✅ {active_tool} done          \n")
                        if result.strip():
                            sys.stdout.write(f"   📎 {result.strip()}\n")
                        sys.stdout.flush()
                        active_tool = None
                        last_printed_len = 0
                    continue

                if msg_type not in ("ai", "AIMessageChunk"):
                    continue

                # Detect tool calls (only before tool result)
                tool_calls = item.get("tool_calls", [])
                if tool_calls and not seen_tool_ids:
                    for tc in tool_calls:
                        name = tc.get("name", "")
                        if name and name != active_tool:
                            active_tool = name
                    spin_idx = (spin_idx + 1) % len(spinner)
                    sys.stdout.write(f"\r{spinner[spin_idx]} Calling {active_tool}...")
                    sys.stdout.flush()
                    continue
                elif tool_calls and seen_tool_ids:
                    # After tool result, skip replayed tool_call chunks with no content
                    content = item.get("content")
                    if not content:
                        continue

                content = item.get("content")
                if content and isinstance(content, str):
                    new_text = content[last_printed_len:]
                    if new_text:
                        sys.stdout.write(new_text)
                        sys.stdout.flush()
                        last_printed_len = len(content)
            print("\n")
            
        except KeyboardInterrupt:
            break
        except Exception as e:
            print(file=sys.stderr)
            return _fail(f"Error: {e}")

def _print_help_of(subparser):
    """Handler for a command run without its subcommand: print its help, exit 2 (usage error)."""
    def handler(args):
        subparser.print_help()
        return 2
    return handler


def _run(func, args):
    """Run a command handler and turn its result into an exit code (0 ok, non-zero error)."""
    try:
        rc = func(args)
    except KeyboardInterrupt:
        print(file=sys.stderr)
        return 130
    except Exception as e:
        return _fail(str(e))
    return rc if isinstance(rc, int) else 0


def main():
    _setup_stdio()
    F = argparse.RawDescriptionHelpFormatter

    parser = argparse.ArgumentParser(
        prog="epsimo",
        description="Epsimo AI Agent Framework CLI — build and manage AI-powered applications",
        formatter_class=F,
        epilog="""quick start:
  epsimo auth                  Log in to your account
  epsimo create "My AI App"    Scaffold a new project
  cd my-ai-app && epsimo init  Link directory to platform
  epsimo deploy                Push config to Epsimo AI Agents cloud

docs: https://github.com/epsimoai/epsimo-agents"""
    )
    parser.add_argument("--version", action="version", version="epsimo 0.3.8")
    subparsers = parser.add_subparsers(dest="command", help="Command to run")

    # epsimo init
    init_parser = subparsers.add_parser("init",
        help="Link current directory to a new Epsimo AI Agents project on the platform",
        formatter_class=F,
        epilog="""examples:
  epsimo init                  Use current directory name as project name
  epsimo init --name "My Bot"  Use a custom project name

Creates epsimo.yaml with project config and a default assistant.""")
    init_parser.add_argument("--name", help="Project name (defaults to current directory name)")
    init_parser.set_defaults(func=cmd_init)

    # epsimo deploy
    deploy_parser = subparsers.add_parser("deploy",
        help="Sync local epsimo.yaml configuration to the Epsimo AI Agents platform",
        formatter_class=F,
        epilog="""examples:
  epsimo deploy                Push assistants and config to the cloud

Reads epsimo.yaml from the current directory. Creates new assistants
or updates existing ones that match by name.""")
    deploy_parser.set_defaults(func=cmd_deploy)

    # epsimo create
    create_parser = subparsers.add_parser("create",
        help="Scaffold a new Next.js project with Epsimo AI UI Kit pre-configured",
        formatter_class=F,
        epilog="""examples:
  epsimo create "Customer Support Bot"
  epsimo create "Research Assistant"

Creates a ready-to-run Next.js app with chat UI, streaming, and
Virtual Database integration. Follow up with: cd <project> && npm install""")
    create_parser.add_argument("name", help="Display name for the new project (e.g. \"My AI App\")")
    create_parser.set_defaults(func=cmd_create)

    # epsimo auth
    auth_parser = subparsers.add_parser("auth",
        help="Authenticate with your Epsimo AI Agents account (interactive email/password login)",
        formatter_class=F,
        epilog="""examples:
  epsimo auth                  Interactive login prompt
  epsimo auth --force          Re-authenticate even if already logged in

You can also set EPSIMO_EMAIL and EPSIMO_PASSWORD environment variables.

No account yet? Create your Epsimo AI account at
https://apps.epsimoai.com/?signup=1, then sign in to Epsimo AI Agents
with "Sign in with your Epsimo AI account" and create an API key in
API and access (https://chat2.epsimoagents.com/settings/api).
Such an account has no Epsimo AI Agents password: set the key as
EPSIMO_API_KEY instead of running epsimo auth.""")
    auth_parser.add_argument("--force", action="store_true",
        help="Force re-authentication even if a valid token exists")
    auth_parser.set_defaults(func=cmd_auth)

    # epsimo whoami
    whoami_parser = subparsers.add_parser("whoami",
        help="Display your login email and current thread usage",
        formatter_class=F,
        epilog="""examples:
  epsimo whoami

output:
  Logged in as: user@example.com
  Threads Used: 45/100""")
    whoami_parser.set_defaults(func=cmd_whoami)

    # epsimo projects
    projects_parser = subparsers.add_parser("projects",
        help="List all projects in your account",
        formatter_class=F,
        epilog="""examples:
  epsimo projects              Show projects as a table
  epsimo projects --json       Output as JSON (for scripting)

Project access tokens in the JSON output are masked (first 6 characters
and ...) unless --show-secrets is given.""")
    projects_parser.add_argument("--json", action="store_true",
        help="Output project list as JSON instead of a table")
    projects_parser.add_argument("--show-secrets", action="store_true",
        help="Print project access tokens in full in --json output (default: masked)")
    projects_parser.set_defaults(func=cmd_projects)

    # epsimo credits {balance, buy}
    credits_parser = subparsers.add_parser("credits",
        help="Check thread balance or purchase additional threads",
        formatter_class=F,
        epilog="""examples:
  epsimo credits balance              Show threads used/remaining, plan and pack balances
  epsimo credits buy                  List the packs, custom range and plans on sale
  epsimo credits buy --pack pack_50   Checkout URL for a thread pack
  epsimo credits buy --threads 300    Checkout URL for a custom number of threads
  epsimo credits buy --plan pro       Checkout URL for a monthly plan""")
    credits_subparsers = credits_parser.add_subparsers(dest="credits_command", help="Credits action")
    credits_parser.set_defaults(func=_print_help_of(credits_parser))

    balance_parser = credits_subparsers.add_parser("balance",
        help="Show current thread usage, total allowance, remaining threads and plan")
    balance_parser.set_defaults(func=cmd_balance)

    buy_parser = credits_subparsers.add_parser("buy",
        help="List what is on sale, or generate a Stripe checkout URL for a pack, custom amount or plan",
        formatter_class=F,
        description="""Without an option, lists the thread packs, the custom range (with its volume
tiers) and the monthly plans on sale, with the prices from GET /billing/catalog.
With one option, checks it against that catalog and prints a Stripe checkout URL.
Nothing is charged until you pay on the Stripe page.""",
        epilog="""examples:
  epsimo credits buy                  List what is on sale
  epsimo credits buy --pack pack_50
  epsimo credits buy --threads 300
  epsimo credits buy --plan pro

An account has at most one plan: to change or cancel it, use Manage subscription
in Settings (https://chat2.epsimoagents.com/settings).""")
    buy_choice = buy_parser.add_mutually_exclusive_group()
    buy_choice.add_argument("--pack", metavar="PACK_ID",
        help="Buy a thread pack by its id (see the list)")
    buy_choice.add_argument("--threads", type=int, metavar="N",
        help="Buy a custom number of threads, within the range in the list")
    buy_choice.add_argument("--plan", metavar="PLAN_ID",
        help="Subscribe to a monthly plan by its id (see the list)")
    buy_choice.add_argument("--quantity", type=int, metavar="N",
        help="Deprecated: a pack's size buys that pack, another number in range buys that many threads")
    buy_parser.set_defaults(func=cmd_buy)

    # epsimo assistants --project-id X
    assistants_parser = subparsers.add_parser("assistants",
        help="List all AI assistants in a project",
        formatter_class=F,
        epilog="""examples:
  epsimo assistants --project-id proj_abc123
  epsimo assistants --project-id proj_abc123 --json""")
    assistants_parser.add_argument("--project-id", required=True,
        help="ID of the project to list assistants from (see 'epsimo projects')")
    assistants_parser.add_argument("--json", action="store_true",
        help="Output assistant list as JSON instead of a table")
    assistants_parser.add_argument("--show-secrets", action="store_true",
        help="Print tokens and keys in full in --json output (default: masked)")
    assistants_parser.set_defaults(func=cmd_assistants)

    # epsimo threads --project-id X
    threads_parser = subparsers.add_parser("threads",
        help="List all conversation threads in a project",
        formatter_class=F,
        epilog="""examples:
  epsimo threads --project-id proj_abc123""")
    threads_parser.add_argument("--project-id", required=True,
        help="ID of the project to list threads from (see 'epsimo projects')")
    threads_parser.set_defaults(func=cmd_threads)

    # epsimo run --project-id X --assistant-id Y
    run_parser = subparsers.add_parser("run",
        help="Start an interactive terminal chat session with an assistant",
        formatter_class=F,
        epilog="""examples:
  epsimo run                                     Auto-select project and assistant
  epsimo run --project-id proj_abc123            Pick assistant interactively
  epsimo run --project-id proj_abc --assistant-id asst_xyz

Creates a new thread and opens a live chat. Type 'exit' to quit.""")
    run_parser.add_argument("--project-id",
        help="Project ID (omit to choose interactively)")
    run_parser.add_argument("--assistant-id",
        help="Assistant ID (omit to choose interactively)")
    run_parser.set_defaults(func=cmd_run)

    # epsimo db query --project-id X --thread-id Y
    db_parser = subparsers.add_parser("db",
        help="Read and write structured data in the Virtual Database (thread state)",
        formatter_class=F,
        epilog="""examples:
  epsimo db query --project-id proj_abc --thread-id thread_123
  epsimo db set --project-id proj_abc --thread-id thread_123 \\
    --key "status" --value '"completed"'

The Virtual Database stores persistent key-value data per thread.""")
    db_subparsers = db_parser.add_subparsers(dest="db_command", help="Virtual Database action")
    db_parser.set_defaults(func=_print_help_of(db_parser))

    query_parser = db_subparsers.add_parser("query",
        help="Display all stored key-value pairs for a thread")
    query_parser.add_argument("--project-id", required=True,
        help="ID of the project containing the thread")
    query_parser.add_argument("--thread-id", required=True,
        help="ID of the thread to query state from")
    query_parser.set_defaults(func=cmd_db)

    set_parser = db_subparsers.add_parser("set",
        help="Write or update a key-value pair in a thread's state")
    set_parser.add_argument("--project-id", required=True,
        help="ID of the project containing the thread")
    set_parser.add_argument("--thread-id", required=True,
        help="ID of the thread to update")
    set_parser.add_argument("--key", required=True,
        help="Key name to set (e.g. \"user_preferences\", \"status\")")
    set_parser.add_argument("--value", required=True,
        help="Value to store — supports JSON (e.g. '\"done\"', '{\"a\":1}')")
    set_parser.set_defaults(func=cmd_db_set)

    # --- Smart Commands (cli_smart.py) ---

    # Helper to add common smart-command args
    def _add_smart_args(p):
        p.add_argument("--project-id",
            help="Project ID (default: read from epsimo.yaml in current directory)")
        p.add_argument("--assistant-id",
            help="Assistant ID (default: auto-detected from project)")
        p.add_argument("--base-url",
            help="Backend API URL override (e.g. http://localhost:8000)")

    # epsimo chat
    chat_parser = subparsers.add_parser("chat",
        help="Interactive chat with real-time tool call visibility",
        formatter_class=F,
        epilog="""examples:
  epsimo chat                                    Auto-detect project/assistant
  epsimo chat --tools search_tavily,ddg_search   Enable specific tools
  epsimo chat --base-url http://localhost:8000    Use local backend

Like 'run' but shows when the assistant calls tools in real time.""")
    _add_smart_args(chat_parser)
    chat_parser.add_argument("--tools",
        help="Comma-separated tool types to enable (e.g. search_tavily,dall_e)")
    chat_parser.set_defaults(func=cmd_chat)

    # epsimo exec
    exec_parser = subparsers.add_parser("exec",
        help="Send code to a backend assistant for execution",
        formatter_class=F,
        epilog="""examples:
  epsimo exec "print('Hello world')"
  epsimo exec --file script.py
  epsimo exec "2 + 2" --base-url http://localhost:8000""")
    exec_parser.add_argument("code", nargs="?", default=None,
        help="Python code string to execute (e.g. \"print('hello')\")")
    exec_parser.add_argument("--file",
        help="Path to a code file to execute instead of inline code")
    _add_smart_args(exec_parser)
    exec_parser.set_defaults(func=cmd_exec)

    # epsimo search
    search_parser = subparsers.add_parser("search",
        help="Perform a web search through a backend assistant",
        formatter_class=F,
        epilog="""examples:
  epsimo search "latest AI news"
  epsimo search "Python async patterns" --tool search_tavily
  epsimo search "Docker best practices" --tool ddg_search""")
    search_parser.add_argument("query", help="Search query text (e.g. \"LangChain agents\")")
    search_parser.add_argument("--tool", default="search_tavily",
        help="Search provider: search_tavily (default) or ddg_search")
    _add_smart_args(search_parser)
    search_parser.set_defaults(func=cmd_search)

    # epsimo tools [list | health <type>]
    tools_parser = subparsers.add_parser("tools",
        help="List available tools or check their health status",
        formatter_class=F,
        epilog="""examples:
  epsimo tools                           List all available tools
  epsimo tools --json                    Output tool list as JSON
  epsimo tools health ddg_search         Check if DuckDuckGo search is working
  epsimo tools health search_tavily      Check Tavily search health""")
    tools_parser.add_argument("--base-url",
        help="Backend API URL override (e.g. http://localhost:8000)")
    tools_parser.add_argument("--json", action="store_true",
        help="Output tool list as JSON instead of a table")
    tools_subparsers = tools_parser.add_subparsers(dest="tools_command")
    tools_parser.set_defaults(func=cmd_tools)

    tools_health_parser = tools_subparsers.add_parser("health",
        help="Run a health check on a specific tool to verify it is working")
    tools_health_parser.add_argument("tool_type",
        help="Tool type to check (e.g. ddg_search, search_tavily, dall_e)")
    tools_health_parser.add_argument("--json", action="store_true",
        help="Output health check result as JSON")
    tools_health_parser.add_argument("--base-url",
        help="Backend API URL override (e.g. http://localhost:8000)")
    tools_health_parser.set_defaults(func=cmd_tools_health)

    # epsimo tui
    tui_parser = subparsers.add_parser("tui",
        help="Launch an interactive terminal dashboard with live data",
        formatter_class=F,
        epilog="""examples:
  epsimo tui

Navigate with arrow keys or number keys [1-6] to switch tabs.
Tabs: Status, Projects, Assistants, Threads, DB, Tools.
Press [P] to switch project, [R] to refresh, [Enter] to drill in, [Q] to quit.""")
    tui_parser.set_defaults(func=cmd_tui)

    args = parser.parse_args()

    if not hasattr(args, "func"):
        parser.print_help()
        sys.exit(2)
    sys.exit(_run(args.func, args))

if __name__ == "__main__":
    main()
