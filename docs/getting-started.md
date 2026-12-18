# Getting Started with Epsimo AI Agents

This guide walks you through installing the Epsimo AI Agents CLI, creating your first project, and chatting with an AI assistant — all from the terminal.

---

## Prerequisites

- **Python 3.8+** — [python.org/downloads](https://www.python.org/downloads/)
- **Node.js 14+** — [nodejs.org](https://nodejs.org/) (for npm install method)
- **Git** — for the installer scripts and the source install

---

## Step 1: Install the CLI

Choose one method:

### Option A: npm (recommended)

Needs Node.js and Python 3.8+.

```bash
npm install -g epsimo-cli@0.3.6
```

npm does not install the Python packages. If `epsimo` reports that `requests` or `pyyaml` is missing, run `python3 -m pip install "requests>=2.28.0" "pyyaml>=6.0"` (Windows: `py -3 -m pip install ...`).

On Windows, epsimo-cli 0.3.6 starts Python as `python3`, which is usually the Microsoft Store stub ("Python was not found"). Use Option B on Windows until a later npm release, which tries `py -3`, `python` and `python3`.

### Option B: Installer script

The installer needs git and Python 3.8+. Download it from the release tag, read it, then run it. Do not pipe it into a shell.

macOS / Linux:

```bash
curl -fsSLO https://raw.githubusercontent.com/epsimoai/epsimo-agents/v0.3.6/install.sh
less install.sh
EPSIMO_VERSION=v0.3.6 bash install.sh
```

Windows (PowerShell):

```powershell
Invoke-WebRequest -UseBasicParsing -OutFile install.ps1 https://raw.githubusercontent.com/epsimoai/epsimo-agents/v0.3.6/install.ps1
notepad install.ps1
$env:EPSIMO_VERSION = "v0.3.6"; powershell -ExecutionPolicy Bypass -File .\install.ps1
```

The installer clones the release tag into `~/.epsimo/repo`, installs it in the virtual environment `~/.epsimo/venv` and puts `epsimo` on the PATH.

### Option C: From source

```bash
git clone https://github.com/epsimoai/epsimo-agents.git
cd epsimo-agents
git checkout v0.3.6
pip install .
```

Verify the installation:

```bash
epsimo --version
# epsimo 0.3.6
```

---

## Step 2: Authenticate

The simplest way is an API key: create one at https://chat2.epsimoagents.com/settings/api and set it as `EPSIMO_API_KEY` in your environment (shell profile or a secrets manager). Or log in with your email and password:

```bash
epsimo auth
```

You'll be prompted for your email and password.

No account yet? Create your Epsimo AI account at https://apps.epsimoai.com/?signup=1 (one account for LeadGenius, ContentGenius and Epsimo AI Agents; new accounts get 100 free one-time credits). Then sign in to Epsimo AI Agents at https://chat2.epsimoagents.com/login with "Sign in with your Epsimo AI account", open API and access (https://chat2.epsimoagents.com/settings/api) and create an API key. An account created this way has no Epsimo AI Agents password, so set the key as `EPSIMO_API_KEY` in your environment instead of running `epsimo auth`.

The CLI uses `EPSIMO_API_KEY` first, then the token cached by `epsimo auth`, then `EPSIMO_EMAIL` and `EPSIMO_PASSWORD`. Check with `epsimo whoami`.

Alternatively, set environment variables:

```bash
export EPSIMO_EMAIL=your@email.com
export EPSIMO_PASSWORD=your-password
epsimo auth
```

Verify you're logged in:

```bash
epsimo whoami
# Logged in as: your@email.com
# Credential:   EPSIMO_API_KEY (API key)
# Threads Used: 0/100
```

---

## Step 3: Create a Project

### Option A: Scaffold a full Next.js app

```bash
epsimo create "My AI App"
cd my-ai-app
npm install
```

This creates a ready-to-run Next.js project with the Epsimo AI React UI Kit pre-configured.

### Option B: Initialize in an existing directory

```bash
cd my-existing-project
epsimo init
```

This creates an `epsimo.yaml` file and registers the project on the platform.

Either way, you'll get an `epsimo.yaml` like this:

```yaml
project_id: proj_abc123
name: My AI App
assistants:
  - name: default-assistant
    model: gpt-4o
    instructions: You are a helpful AI assistant created via the Epsimo AI Agents CLI.
    tools:
      - type: retrieval
```

---

## Step 4: Deploy Your Configuration

Push the assistant configuration to the Epsimo AI Agents platform:

```bash
epsimo deploy
```

Output:
```
🚀 Deploying configuration...
📦 Found 1 assistants in config.
✨ Creating assistant: default-assistant...
✅ Deployment complete!
```

---

## Step 5: Chat with Your Assistant

### Interactive chat

```bash
epsimo chat
```

The CLI auto-detects your project and assistant from `epsimo.yaml`. You'll see real-time streaming responses with tool call visibility.

### Simple run mode

```bash
epsimo run
```

Creates a new thread and opens a live chat. Type `exit` to quit.

### Specify project and assistant

```bash
epsimo run --project-id proj_abc123 --assistant-id asst_xyz789
```

---

## Step 6: Explore the TUI Dashboard

Launch the interactive terminal dashboard:

```bash
epsimo tui
```

Navigate with number keys `[1-6]` to switch between tabs:
- **Status** — Account info and balance
- **Projects** — Browse your projects
- **Assistants** — View and manage assistants
- **Threads** — List conversation threads
- **DB** — Inspect Virtual Database state
- **Tools** — Available tool types

Press `Q` to quit, `R` to refresh, `P` to switch projects.

---

## Step 7: Use the Virtual Database

The Virtual Database lets your assistant store structured data in thread state.

### Add the storage tool to your assistant

Edit `epsimo.yaml`:

```yaml
assistants:
  - name: default-assistant
    model: gpt-4o
    instructions: |
      You are a helpful assistant. Save important user information
      using the update_database tool.
    tools:
      - type: retrieval
      - type: function
        name: update_database
        description: "Persist structured data to thread state."
        parameters:
          type: object
          properties:
            key: { type: string }
            value: { type: object }
          required: ["key", "value"]
```

Redeploy:

```bash
epsimo deploy
```

### Query the database

```bash
# View all stored data
epsimo db query --project-id proj_abc --thread-id thread_123

# Set a value manually
epsimo db set --project-id proj_abc --thread-id thread_123 \
  --key "status" --value '"active"'
```

See [virtual_db_guide.md](virtual_db_guide.md) for the full guide.

---

## Step 8: Check Your Balance

```bash
epsimo credits balance
```

Output:
```
=== Thread Balance ===
Threads Used:      5
Total Allowance:   100
Threads Remaining: 95
Pack Threads Left: 95
======================
```

With a monthly plan, the balance also shows the plan and the plan threads left this month.

Need more threads? List what is on sale (thread packs, a custom number of threads with volume tiers, monthly plans), with the prices from the API, then start a checkout for one of them:

```bash
epsimo credits buy                  # list the packs, the custom range and the plans
epsimo credits buy --pack pack_50   # a thread pack
epsimo credits buy --threads 300    # a custom number of threads, within the listed range
epsimo credits buy --plan pro       # a monthly plan (one per account)
```

Each prints a Stripe checkout URL. Nothing is charged until you pay on that page; the threads appear in your balance once Stripe confirms the payment. An account has at most one plan: to change or cancel it, use Manage subscription in Settings (https://chat2.epsimoagents.com/settings).

---

## What's Next?

- **[TUI Guide](tui-guide.md)** — Master the interactive dashboard
- **[Configuration Reference](configuration.md)** — Full `epsimo.yaml` schema
- **[Virtual DB Guide](virtual_db_guide.md)** — Thread-based storage patterns
- **[API Reference](../references/api_reference.md)** — REST API documentation
- **[Python SDK](../README.md#-python-sdk)** — Programmatic access

---

## Troubleshooting

### "Not logged in" error

```bash
epsimo auth          # Re-authenticate
epsimo auth --force  # Force re-authentication
```

### Token expired

Tokens expire after 1 hour. Run `epsimo auth` again, or set `EPSIMO_EMAIL` and `EPSIMO_PASSWORD` environment variables for automatic refresh.

### "No projects found"

```bash
epsimo init          # Create a project in the current directory
```

### Deploy fails

Make sure `epsimo.yaml` exists in the current directory and contains a valid `project_id`:

```bash
cat epsimo.yaml      # Check the file
epsimo deploy        # Try again
```
