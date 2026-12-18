# Configuration Reference

The `epsimo.yaml` file is the central configuration for your Epsimo AI Agents project. It defines your project identity, assistants, and their tools.

---

## File Location

The CLI looks for `epsimo.yaml` in the **current working directory**. Create it with:

```bash
epsimo init              # Auto-generates epsimo.yaml
```

Or create it manually.

---

## Full Schema

```yaml
# Required: Project ID (assigned by the platform)
project_id: "proj_abc123"

# Required: Human-readable project name
name: "My AI App"

# Required: List of assistant configurations
assistants:
  - name: "Assistant Name"          # Required: unique name within project
    model: "GPT-6.1 Terra"          # Optional: model label, any case (see Available Models)
    instructions: |                 # Optional: system prompt
      You are a helpful assistant.
    tools:                          # Optional: list of tools
      - type: retrieval
      - type: search_tavily
      - type: function
        name: "tool_name"
        description: "What the tool does"
        parameters:
          type: object
          properties:
            key: { type: string }
          required: ["key"]
```

---

## Fields

### Top-level

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `project_id` | string | Yes | UUID assigned when you run `epsimo init` |
| `name` | string | Yes | Display name for the project |
| `assistants` | list | Yes | One or more assistant configurations |

### Assistant

| Field | Type | Required | Default | Description |
|-------|------|----------|---------|-------------|
| `name` | string | Yes | — | Unique name within the project. Used to match during `epsimo deploy` |
| `model` | string | No | `GPT-6.1 Terra` for a new assistant; an existing one keeps its model | Model label, as shown in the model picker of Epsimo AI Agents, in any case (see [Available Models](#available-models)) |
| `instructions` | string | No | `""` for a new assistant; an existing one keeps its instructions | System prompt / instructions for the assistant |
| `tools` | list | No | `[]` for a new assistant; an existing one keeps its tools | Tools available to the assistant. When set, the list replaces the assistant's tools |

### Tool Types

#### Built-in tools

These require only a `type` field:

| Type | Description |
|------|-------------|
| `retrieval` | Search in uploaded files (RAG) |
| `search_tavily` | Web search via Tavily with source attribution |
| `ddg_search` | Web search via DuckDuckGo |

```yaml
tools:
  - type: retrieval
  - type: search_tavily
```

#### Function tools

Custom tools the assistant can call. Require `name`, `description`, and `parameters`:

```yaml
tools:
  - type: function
    name: update_database
    description: "Persist structured data to thread state."
    parameters:
      type: object
      properties:
        key:
          type: string
          description: "The data category"
        value:
          type: object
          description: "The JSON data to store"
      required: ["key", "value"]
```

---

## Examples

### Minimal configuration

```yaml
project_id: proj_abc123
name: Simple Bot
assistants:
  - name: default-assistant
    model: GPT-6.1 Terra
    instructions: You are a helpful assistant.
```

### Multi-assistant project

```yaml
project_id: proj_abc123
name: Customer Support Hub
assistants:
  - name: "Support Agent"
    model: "GPT-6.1 Terra"
    instructions: |
      You are a customer support agent. Help users with their questions.
      Save important user information using the update_database tool.
    tools:
      - type: retrieval
      - type: function
        name: update_database
        description: "Save user data to thread state"
        parameters:
          type: object
          properties:
            key: { type: string }
            value: { type: object }
          required: ["key", "value"]

  - name: "Research Assistant"
    model: "GPT-6.1 Terra"
    instructions: |
      You help with research tasks. Search the web for information
      and save findings to the database.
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

### Assistant with multiple search tools

```yaml
project_id: proj_abc123
name: Research Hub
assistants:
  - name: "Deep Researcher"
    model: "GPT-6.1 Terra"
    instructions: |
      You are a research assistant. Use Tavily for detailed searches
      and DuckDuckGo for quick lookups.
    tools:
      - type: search_tavily
      - type: ddg_search
      - type: retrieval
```

---

## Deployment

After editing `epsimo.yaml`, push changes to the platform:

```bash
epsimo deploy
```

The deploy command:
1. Reads `epsimo.yaml` from the current directory
2. Checks every `model:` (an unknown model stops the deploy before anything changes)
3. Fetches existing assistants from the platform
4. **Creates** new assistants that don't exist yet (matched by `name`), with the `model:` given or GPT-6.1 Terra
5. **Updates** existing assistants that match by `name`. Their model changes only when `epsimo.yaml` sets `model:`; without it, the assistant keeps its current model, for example one chosen in Epsimo AI Agents.

Assistants that exist on the platform but are not in `epsimo.yaml` are **not deleted** — deploy is additive.

### What deploy changes on an existing assistant

The platform stores the whole configuration it receives on an update, so deploy first reads the assistant as it is saved and sends that configuration back with only the fields below replaced. A field changes only when the assistant's entry in `epsimo.yaml` sets it; a field that is missing, or left empty (`instructions:` with no value), keeps the saved value. An empty string or list that you type (`instructions: ""`, `tools: []`) is a value and is sent.

| `epsimo.yaml` field | What deploy writes |
|---------------------|--------------------|
| `name` | `name` (also how deploy finds the assistant) |
| `model` | `type==agent/agent_type` in `config.configurable` |
| `instructions` | `type==agent/system_message` in `config.configurable` |
| `tools` | `type==agent/tools` in `config.configurable`: the whole list, so tools added in the app are replaced (leave `tools:` out to keep them) |

Deploy also sets `config.configurable.type` to `agent`. Everything else stays as saved, for example the access mode (`type==agent/access_mode`), the public link token and its credit limit (`type==agent/public_token`, `type==agent/public_max_credits`), the retrieval description, an OpenAI account set for a public assistant, the public flag, any other key in `config`, and the metadata (`config.metadata`). Deploy no longer sends an empty `metadata`.

`client.assistants.update(project_id, assistant_id, payload)` in the SDK does the same: it reads the saved assistant and replaces only the keys `payload` has (`merge=False` sends `payload` as it is and replaces the whole configuration). `scripts/assistant.py update` changes only the flags given (`--name`, `--model`, `--instructions`, `--tools`).

---

## Available Models

The `model` field takes a model label as shown in the model picker of Epsimo AI Agents (https://chat2.epsimoagents.com). The default is **GPT-6.1 Terra**; otherwise use the model you choose there. Each model has its own price per thread.

`epsimo deploy`, `client.assistants.create(model=...)`, the `epsimo tui` wizard and `scripts/assistant.py --model` send that label to the API (`type==agent/agent_type`), spelled as the platform spells it: the case you type does not matter (`claude sonnet 5.5` is sent as `Claude Sonnet 5.5`). Any other name, including retired labels such as `gpt-4o` or `GPT 4o`, is an error that lists the valid labels. Assistants that already have a retired label keep working: the platform runs its current replacement (GPT-6.1 Terra for GPT-4o).

The list of labels comes from the platform (`GET /runs/config_schema`, the list the model picker shows; `client.models.list()` in the SDK). When the platform cannot be reached, the CLI uses the list it was released with (`epsimo/models.py`).

An existing assistant keeps its model when `epsimo.yaml` has no `model:` for it. One exception: assistants created by the SDK, `epsimo deploy` or the TUI wizard up to 0.3.7 have the model `agent`, which runs GPT-6.1 Terra but was billed as a model with no price set; their next `epsimo deploy` sets them to GPT-6.1 Terra.

---

## Environment Variables

These override or supplement `epsimo.yaml`:

| Variable | Description |
|----------|-------------|
| `EPSIMO_API_URL` | Override the API base URL (default: `https://backend2.epsimoagents.com`) |
| `EPSIMO_API_KEY` | Epsimo AI Agents API key (`epsimo_...`, from https://chat2.epsimoagents.com/settings/api), sent as a Bearer token |
| `EPSIMO_EMAIL` | Email for automatic authentication |
| `EPSIMO_PASSWORD` | Password for automatic authentication |

The SDK, the `epsimo` commands and the skill's helper scripts pick the credential in one order: `EPSIMO_API_KEY`, then the token cached in `~/.epsimo_token` by `epsimo auth` (expired tokens are skipped), then a login with `EPSIMO_EMAIL` and `EPSIMO_PASSWORD`. In the SDK, an `api_key` passed to `EpsimoClient(...)` comes first. While `EPSIMO_API_KEY` is set, the cached login token is not used.

Project-restricted keys (`epsimopk_...`) cannot call `/projects/*`, which the SDK, the CLI and the scripts use to get a project token. Use a normal key (`epsimo_...`) or a login with these tools.

---

## Tool Library

Pre-built tool schemas are available in `epsimo/tools/library.yaml`. See the [README](../README.md#-tool-library) for the full list.
