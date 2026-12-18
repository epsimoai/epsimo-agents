# Epsimo AI Agent Framework

> **Beta Release (v0.3.3)** — Build AI-powered applications with agents, persistent threads, and Virtual Database state management.

The Epsimo AI Agent Framework provides a unified **CLI**, **Python SDK**, and **React UI Kit** for building AI applications with:

- 🤖 Multi-agent orchestration with streaming responses
- 💾 Virtual Database — thread-based persistent state (no DB server needed)
- 🖥️ Interactive TUI dashboard with live data
- 🎨 Pre-built React chat components
- 🔌 Extensible tool library (web search, retrieval, task management)
- ⚡ One-command project scaffolding with Next.js

**API Base URL:** `https://backend2.epsimoagents.com`
**Web App:** [chat2.epsimoagents.com](https://chat2.epsimoagents.com/login)

This repository holds the `epsimo-agents` agent skill (in [`skills/epsimo-agents/`](skills/epsimo-agents/SKILL.md)) and the source of the `epsimo` CLI, Python SDK and React UI Kit for [Epsimo AI Agents](https://chat2.epsimoagents.com/login). It is maintained by Epsimo AI.

## Install the agent skill

```bash
npx skills add epsimoai/epsimo-agents
```

The `skills` CLI needs Node.js 22.20 or later. The skill runs the `epsimo` command, which needs Python 3.8 or later. Install the command with one of the options under [Installation](#-installation): the `epsimo-cli` npm package at a pinned version, or from a release tag of the source.

### Claude Code

Install it as a plugin from the [Epsimo AI marketplace](https://github.com/epsimoai/marketplace). In a Claude Code session:

```
/plugin marketplace add epsimoai/marketplace
/plugin install epsimo-agents@epsimoai
```

From a terminal, the same steps are `claude plugin marketplace add epsimoai/marketplace` and `claude plugin install epsimo-agents@epsimoai`. The plugin's skill runs as `/epsimo-agents:epsimo-agents`.

Or install it as a personal skill in `~/.claude/skills/epsimo-agents/` (drop `-g` for the project folder `.claude/skills/epsimo-agents/`):

```bash
npx skills add epsimoai/epsimo-agents -a claude-code -g
```

### Claude.ai and Claude Desktop

Build a ZIP that contains the skill folder, not loose files:

```bash
git clone https://github.com/epsimoai/epsimo-agents
cd epsimo-agents/skills && zip -r epsimo-agents.zip epsimo-agents
```

In Claude, open Customize > Skills and upload `epsimo-agents.zip`. Skills need "Code execution and file creation" turned on in Settings > Capabilities. For the skill to call the Epsimo AI Agents API, also allow network egress (on Team and Enterprise plans, an owner controls the allowed domains).

### Kiro

```bash
npx skills add epsimoai/epsimo-agents -a kiro-cli
```

This installs into `.kiro/skills/epsimo-agents/` (with `-g`, `~/.kiro/skills/epsimo-agents/`). In the Kiro IDE you can instead open the Agent Steering & Skills panel, choose + > Import a skill > Import skill from a repository URL, and paste `https://github.com/epsimoai/epsimo-agents/tree/main/skills/epsimo-agents`.

### Cursor

```bash
npx skills add epsimoai/epsimo-agents -a cursor
```

This installs into `.agents/skills/epsimo-agents/` (with `-g`, `~/.cursor/skills/epsimo-agents/`). Invoke it with `/` in Agent chat.

### OpenAI Codex

```bash
npx skills add epsimoai/epsimo-agents -a codex
```

This installs into `.agents/skills/epsimo-agents/` (with `-g`, `~/.agents/skills/epsimo-agents/`). In Codex you can also ask `$skill-installer` to install `https://github.com/epsimoai/epsimo-agents/tree/main/skills/epsimo-agents`. Invoke it with `$epsimo-agents` or `/skills`.

### Any agent that supports Agent Skills

Run `npx skills add epsimoai/epsimo-agents` and pick your agent, or copy the `skills/epsimo-agents/` folder into the agent's skills folder. See the [skills CLI agent list](https://github.com/vercel-labs/skills/blob/main/docs/agents.md) for supported agents and their paths.

### Former skill name

This skill was previously published as `epsimo-agent`. If you installed it under that name, remove it and install the new one:

```bash
npx skills remove epsimo-agent
npx skills add epsimoai/epsimo-agents
```

### Credentials


| Variable | Status | Where to get it |
| --- | --- | --- |
| `EPSIMO_API_KEY` | Recommended | An Epsimo AI Agents API key (`epsimo_...`). The Python SDK, the `epsimo` CLI and the helper scripts send it as an `Authorization: Bearer` token |
| `EPSIMO_EMAIL`, `EPSIMO_PASSWORD` | Optional alternative to `EPSIMO_API_KEY` | Your Epsimo AI Agents account email and password. `epsimo auth` uses them to log in and caches a token in `~/.epsimo_token` |
| `EPSIMO_API_URL` | Optional | API base URL; set it only to target another API |

Create your Epsimo AI account at https://apps.epsimoai.com/?signup=1: the same account signs in to LeadGenius, ContentGenius and Epsimo AI Agents, and new accounts get 100 free one-time credits. To get an API key, sign in to Epsimo AI Agents at https://chat2.epsimoagents.com/login with "Sign in with your Epsimo AI account", open the account menu, then API and access (https://chat2.epsimoagents.com/settings/api), create a key and copy it; it is shown only once. An account created at the Epsimo AI sign-up has no Epsimo AI Agents password, so it uses `EPSIMO_API_KEY`, not `EPSIMO_EMAIL` and `EPSIMO_PASSWORD`. Keep keys and passwords out of chats, prompts and commits.

The SDK, the `epsimo` CLI and the helper scripts use the same order: `EPSIMO_API_KEY`, then the token cached in `~/.epsimo_token` by `epsimo auth` (or `scripts/auth.py login` from the skill directory), then a login with `EPSIMO_EMAIL` and `EPSIMO_PASSWORD`. Project-restricted keys (`epsimopk_...`) cannot call `/projects/*`, which these tools need; use a normal key.

### Sample prompt

> List my Epsimo AI Agents projects and the assistants in the first project, then start a new thread with one of those assistants and show its Virtual Database state.

[Epsimo AI Agents homepage](https://chat2.epsimoagents.com/login)

---

## Table of Contents

- [Installation](#-installation)
- [Quick Start](#-quick-start)
- [CLI Reference](#-cli-reference)
- [Interactive TUI Dashboard](#-interactive-tui-dashboard)
- [Python SDK](#-python-sdk)
- [React UI Kit](#-react-ui-kit)
- [Virtual Database](#-virtual-database)
- [Tool Library](#-tool-library)
- [Authentication & Security](#-authentication--security)
- [Project Structure](#-project-structure)
- [Documentation](#-documentation)
- [Contributing](#-contributing)
- [License](#-license)

---

## 📦 Installation

### For AI Coding Agents (Recommended)

Install as a skill for Claude Code, Cursor, Cline, Windsurf, and 30+ other AI coding agents:

```bash
npx skills add epsimoai/epsimo-agents
```

### npm (Global, recommended)

Needs Node.js 14+ and Python 3.8+.

```bash
npm install -g epsimo-cli@0.3.8
```

npm does not install the Python packages: if `requests` or `pyyaml` is missing, run `python3 -m pip install "requests>=2.28.0" "pyyaml>=6.0"` (Windows: `py -3 -m pip install ...`). Since 0.3.7 the npm wrapper tries `py -3`, `python` and `python3` on Windows (`python3` alone is often the Microsoft Store stub); set `EPSIMO_PYTHON` to choose another Python.

### Installer scripts (macOS / Linux / Windows)

The installers need git and Python 3.8+. Do not pipe `install.sh` or `install.ps1` from the network into a shell. Download the file from the release tag, read it, then run it:

```bash
curl -fsSLO https://raw.githubusercontent.com/epsimoai/epsimo-agents/v0.3.8/install.sh
less install.sh
EPSIMO_VERSION=v0.3.8 bash install.sh
```

Windows (PowerShell):

```powershell
Invoke-WebRequest -UseBasicParsing -OutFile install.ps1 https://raw.githubusercontent.com/epsimoai/epsimo-agents/v0.3.8/install.ps1
notepad install.ps1
$env:EPSIMO_VERSION = "v0.3.8"; powershell -ExecutionPolicy Bypass -File .\install.ps1
```

The installer clones the release tag in `EPSIMO_VERSION` (default: the release it ships with), never a branch, into `~/.epsimo/repo`, and installs it in the virtual environment `~/.epsimo/venv`.

### Python (from source)

The Python package is not on PyPI. Install it from a release tag, not `main`:

```bash
git clone https://github.com/epsimoai/epsimo-agents.git
cd epsimo-agents
git checkout v0.3.8
pip install .
```

---

## 🚀 Quick Start

```bash
# 1. Authenticate
epsimo auth

# 2. Scaffold a new Next.js project
epsimo create "My AI App"

# 3. Link to platform and deploy
cd my-ai-app
epsimo init
epsimo deploy

# 4. Chat with your assistant
epsimo chat

# 5. Or launch the interactive dashboard
epsimo tui
```

See [docs/getting-started.md](docs/getting-started.md) for a detailed walkthrough.

---

## 🛠️ CLI Reference

### Core Commands

| Command | Description |
|---------|-------------|
| `epsimo auth` | Interactive login (email/password) |
| `epsimo auth --force` | Re-authenticate even if already logged in |
| `epsimo whoami` | Show current user email and thread usage |
| `epsimo create <name>` | Scaffold a new Next.js app with Epsimo AI UI Kit |
| `epsimo init` | Link current directory to a new Epsimo AI Agents project |
| `epsimo init --name "Bot"` | Use a custom project name |
| `epsimo deploy` | Sync `epsimo.yaml` assistants to the platform (creates missing ones; on existing ones changes only the fields `epsimo.yaml` sets) |

### Chat & Interaction

| Command | Description |
|---------|-------------|
| `epsimo chat` | Interactive chat with real-time tool call visibility |
| `epsimo chat --tools search_tavily,ddg_search` | Chat with specific tools enabled |
| `epsimo run` | Simple interactive chat (auto-selects project/assistant) |
| `epsimo run --project-id <ID> --assistant-id <ID>` | Chat with a specific assistant |
| `epsimo tui` | Launch the interactive terminal dashboard |

### Resource Management

| Command | Description |
|---------|-------------|
| `epsimo projects` | List all projects |
| `epsimo projects --json` | Output as JSON |
| `epsimo assistants --project-id <ID>` | List assistants in a project |
| `epsimo assistants --project-id <ID> --json` | Output as JSON |
| `epsimo threads --project-id <ID>` | List threads in a project |

### Virtual Database

| Command | Description |
|---------|-------------|
| `epsimo db query --project-id <ID> --thread-id <ID>` | View all stored key-value pairs |
| `epsimo db get --project-id <ID> --thread-id <ID> --key <K>` | Get a specific key |
| `epsimo db set --project-id <ID> --thread-id <ID> --key <K> --value <V>` | Set a key-value pair |

### Tools & Search

| Command | Description |
|---------|-------------|
| `epsimo tools` | List available tools |
| `epsimo tools --json` | Output tool list as JSON |
| `epsimo tools health <type>` | Health-check a tool (e.g. `ddg_search`) |
| `epsimo search "query"` | Web search via assistant |
| `epsimo search "query" --tool ddg_search` | Search with a specific provider |
| `epsimo exec "code"` | Send code to assistant for execution |
| `epsimo exec --file script.py` | Execute a file |

### Credits & Billing

| Command | Description |
|---------|-------------|
| `epsimo credits balance` | Thread usage, remaining balance, plan and pack threads (`GET /billing/status`) |
| `epsimo credits buy` | List the thread packs, the custom range with its volume tiers and the monthly plans on sale, with their prices (`GET /billing/catalog`) |
| `epsimo credits buy --pack pack_50` | Generate a Stripe checkout URL for a thread pack |
| `epsimo credits buy --threads 300` | Generate a Stripe checkout URL for a custom number of threads (within the listed range) |
| `epsimo credits buy --plan pro` | Generate a Stripe checkout URL for a monthly plan (one plan per account) |

**Pricing:** prices, pack sizes, plans and the custom range come from the API (`GET /billing/catalog`) and are shown as returned, VAT included; run `epsimo credits buy` to see them. Nothing is charged until you pay on the Stripe page. To change or cancel a plan, use Manage subscription in Settings (https://chat2.epsimoagents.com/settings). `--quantity N` still works but is deprecated: a pack's size buys that pack, another number in range buys that many threads.

---

## 🖥️ Interactive TUI Dashboard

Launch with `epsimo tui` for a full terminal dashboard with live data:

```
┌─────────────────────────────────────────────────────────┐
│  EPSIMO TUI                                             │
│  [1] Status  [2] Projects  [3] Assistants               │
│  [4] Threads [5] DB        [6] Tools                    │
├─────────────────────────────────────────────────────────┤
│  Navigate: Arrow keys / Number keys                     │
│  [P] Switch project  [R] Refresh  [Enter] Drill in     │
│  [Q] Quit                                               │
└─────────────────────────────────────────────────────────┘
```

**Features:**
- 6 tabs: Status, Projects, Assistants, Threads, Virtual DB, Tools
- Live animated spinners during data loading
- Slash commands inside chat: `/help`, `/status`, `/credits`, `/db`, `/tools`, `/threads`, `/switch`, `/create`, `/buy`, `/clear`
- Real-time streaming with tool call visualization

See [docs/tui-guide.md](docs/tui-guide.md) for the full TUI reference.

---

## 📚 Python SDK

```python
from epsimo import EpsimoClient

# Initialize (uses EPSIMO_API_KEY, else the token in ~/.epsimo_token)
client = EpsimoClient()

# Or with explicit token
client = EpsimoClient(api_key="your-jwt-token")
```

### Resource Clients

| Resource | Access | Purpose |
|----------|--------|---------|
| Projects | `client.projects` | Top-level containers |
| Assistants | `client.assistants` | AI agents with instructions & tools |
| Threads | `client.threads` | Persistent conversations |
| Files | `client.files` | Document uploads for retrieval |
| Credits | `client.credits` | Billing & usage |
| Database | `client.db` | Virtual DB access |
| Models | `client.models` | Model labels an assistant can use (`list()`, `resolve(name)`) |

### Examples

```python
# List projects
projects = client.projects.list()

# Create a project
project = client.projects.create(name="My Project", description="...")

# Create an assistant
assistant = client.assistants.create(
    project_id="proj_abc",
    name="Support Agent",
    model="GPT-6.1 Terra",  # a model label, any case (default GPT-6.1 Terra); an unknown name raises an error
    instructions="You are a helpful support agent.",
    tools=[{"type": "search_tavily"}]
)

# Change only the instructions: update() reads the saved assistant and keeps everything else
# (model, tools, access mode, public link, metadata). merge=False replaces the whole config.
client.assistants.update("proj_abc", assistant["assistant_id"], {
    "config": {"configurable": {"type==agent/system_message": "Answer in French."}}
})

# Stream a conversation
for chunk in client.threads.run_stream(
    project_id="proj_abc",
    thread_id="thread_123",
    assistant_id="asst_xyz",
    message="Hello!"
):
    print(chunk, end="", flush=True)

# Virtual Database
db_state = client.db.get_all("proj_abc", "thread_123")
client.db.set("proj_abc", "thread_123", "status", "active")
```

---

## 🎨 React UI Kit

### ThreadChat Component

```tsx
import { ThreadChat } from "@/components/epsimo";

export default function App() {
  return (
    <ThreadChat
      assistantId="asst_xyz"
      projectId="proj_abc"
      placeholder="Ask me anything..."
      theme="dark"
    />
  );
}
```

### useChat Hook (Headless)

```tsx
import { useChat } from "@/hooks/epsimo";

export default function CustomChat() {
  const { messages, sendMessage, isLoading, error } = useChat({
    projectId: "proj_abc",
    threadId: "thread_123",
    assistantId: "asst_xyz"
  });

  return (
    <div>
      {messages.map(msg => (
        <div key={msg.id} className={msg.role}>{msg.content}</div>
      ))}
      <button onClick={() => sendMessage("Hello")} disabled={isLoading}>
        {isLoading ? "Sending..." : "Send"}
      </button>
      {error && <div className="error">{error}</div>}
    </div>
  );
}
```

**Features:** Real-time streaming, tool call visualization, message history, dark/light themes, mobile responsive.

---

## 💾 Virtual Database

Threads serve as persistent, structured storage — no separate database needed.

### How It Works

1. **Agent writes** using the `update_database` tool during conversation
2. **Data persists** in thread state, partitioned per thread
3. **Query anywhere** — from SDK, CLI, or frontend

```python
# SDK: read
prefs = client.db.get("proj_abc", "thread_123", "user_preferences")

# SDK: write
client.db.set("proj_abc", "thread_123", "status", "active")
```

```bash
# CLI: read
epsimo db query --project-id proj_abc --thread-id thread_123

# CLI: write
epsimo db set --project-id proj_abc --thread-id thread_123 \
  --key "status" --value '"completed"'
```

**Benefits:** Zero configuration · Data partitioned by conversation · Agent always aware of its state · Queryable from any client

See [docs/virtual_db_guide.md](docs/virtual_db_guide.md) for the full guide.

---

## 🔧 Tool Library

Reusable tool schemas in `epsimo/tools/library.yaml`:

| Tool | Type | Description |
|------|------|-------------|
| `database_sync` | function | Persist structured JSON to thread state |
| `web_search_tavily` | search_tavily | Advanced web search with source attribution |
| `web_search_ddg` | ddg_search | Fast DuckDuckGo search |
| `retrieval_optimized` | retrieval | Document search in uploaded files |
| `task_management` | function | Track and update user tasks |

### Using Tools in epsimo.yaml

```yaml
assistants:
  - name: "Research Assistant"
    model: "GPT-6.1 Terra"
    instructions: "You help with research tasks."
    tools:
      - type: search_tavily
      - type: function
        name: update_database
        description: "Save research findings"
        parameters:
          type: object
          properties:
            key: { type: string }
            value: { type: object }
          required: ["key", "value"]
```

See [docs/configuration.md](docs/configuration.md) for the full `epsimo.yaml` reference.

On an existing assistant, `epsimo deploy` changes only the fields its entry sets: `name`, `model` (`type==agent/agent_type`), `instructions` (`type==agent/system_message`) and `tools` (`type==agent/tools`, the whole list). Settings made in the app that `epsimo.yaml` does not manage stay as saved: access mode, public link and its credit limit, tools when `tools:` is left out, the public flag and the metadata. See [What deploy changes](docs/configuration.md#what-deploy-changes-on-an-existing-assistant).

---

## 🔐 Authentication & Security

### Login

```bash
epsimo auth                    # Interactive prompt
epsimo auth --force            # Force re-authentication
```

Or set environment variables:

```bash
export EPSIMO_EMAIL=your@email.com
export EPSIMO_PASSWORD=your-password
```

### Token Storage

Tokens are stored in `~/.epsimo_token` as JSON and expire after **1 hour**. The CLI auto-refreshes from env vars when expired.

### Security Best Practices

- Never commit `.epsimo_token` or `.env` files
- Use `EPSIMO_API_KEY` environment variable in production
- Use project-specific tokens for multi-tenant apps
- Rotate tokens regularly

---

## 📁 Project Structure

```
epsimo-agents/
├── epsimo/
│   ├── cli.py              # Main CLI (argparse)
│   ├── cli_smart.py        # Smart commands: chat, exec, search, tools
│   ├── tui.py              # Interactive TUI dashboard
│   ├── client.py           # SDK client (EpsimoClient)
│   ├── auth.py             # Authentication & token management
│   ├── resources/          # Resource-specific SDK clients
│   │   ├── projects.py
│   │   ├── assistants.py
│   │   ├── threads.py
│   │   ├── files.py
│   │   ├── credits.py
│   │   └── db.py
│   ├── tools/
│   │   └── library.yaml    # Reusable tool schemas
│   └── templates/          # Project scaffolding templates
│       ├── next-mvp/       # Next.js starter template
│       └── components/     # React UI Kit components
├── skills/
│   └── epsimo-agents/      # The agent skill (installed by `npx skills add`)
│       ├── SKILL.md        # Skill documentation
│       ├── scripts/        # Helper scripts (no tests; those are in tests/ and dev/)
│       └── references/     # API reference documentation
├── docs/                   # Guides and tutorials
├── tests/                  # Offline unit tests (pytest / npm test)
├── dev/live_checks/        # Live checks against the API (developer use)
├── install.sh              # macOS/Linux installer
├── install.ps1             # Windows installer
├── epsimo.yaml             # Example configuration
├── pyproject.toml          # Python package config
├── package.json            # npm package config
├── CONTRIBUTING.md         # Contribution guidelines
├── CHANGELOG.md            # Version history
└── LICENSE                 # MIT License
```

---

## 📖 Documentation

| Document | Description |
|----------|-------------|
| [Getting Started](docs/getting-started.md) | Step-by-step tutorial for new users |
| [TUI Guide](docs/tui-guide.md) | Interactive dashboard reference |
| [Virtual DB Guide](docs/virtual_db_guide.md) | Thread-based storage patterns |
| [Configuration Reference](docs/configuration.md) | `epsimo.yaml` schema and options |
| [API Reference](skills/epsimo-agents/references/api_reference.md) | Complete REST API documentation |
| [SKILL.md](skills/epsimo-agents/SKILL.md) | Full skill documentation for AI agents |
| [CONTRIBUTING.md](CONTRIBUTING.md) | How to contribute |
| [CHANGELOG.md](CHANGELOG.md) | Version history |

---

## 🤝 Contributing

Contributions are welcome! See [CONTRIBUTING.md](CONTRIBUTING.md) for guidelines.

---

## 📄 License

MIT License — see [LICENSE](LICENSE) for details.

---

## 🔗 Links

- **GitHub:** [github.com/epsimoai/epsimo-agents](https://github.com/epsimoai/epsimo-agents)
- **npm:** [npmjs.com/package/epsimo-cli](https://www.npmjs.com/package/epsimo-cli)
- **Web App:** [chat2.epsimoagents.com](https://chat2.epsimoagents.com/login)
- **API:** `https://backend2.epsimoagents.com`
- **Skills:** `npx skills add epsimoai/epsimo-agents`

---

**Maintained by:** Epsimo AI · **Questions?** [Open an issue](https://github.com/epsimoai/epsimo-agents/issues)
