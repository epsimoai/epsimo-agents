# Changelog

All notable changes to the Epsimo AI Agents CLI are documented here.

---

## [0.3.9] - 2026-12-18

### Fixed
- `epsimo deploy` no longer wipes settings made in the app. backend2's `PUT /assistants/{id}` stores the config it receives as the whole new config, and deploy sent only the type, instructions, tools and model plus `metadata: {}`, so every deploy reset the access mode, the public link token and its credit limit, the retrieval description, an OpenAI account, tools added in the app, any other config key and the metadata; an entry without `instructions:` or `tools:` also cleared them. Deploy now reads the saved assistant (`GET /assistants/{id}`) and sends it back with only the fields the `epsimo.yaml` entry sets replaced: `name`, `model` → `type==agent/agent_type`, `instructions` → `type==agent/system_message`, `tools` → `type==agent/tools` (the whole list), plus `type: agent`. The public flag and `config.metadata` stay as saved; no empty `metadata` is sent. The keys are listed in `epsimo.resources.assistants.DEPLOY_MANAGED_KEYS` and in `docs/configuration.md` ("What deploy changes on an existing assistant").
- SDK: `client.assistants.update(project_id, assistant_id, payload)` now merges `payload` into the saved assistant (new `epsimo.resources.assistants.merge_payload`): the keys of `payload` win, every other saved key, `public` and the metadata stay. `merge=False` keeps the old behaviour (send `payload` as it is); `saved=` skips the extra read when the caller already has the assistant. `_prepare_payload` leaves out instructions, tools and public when they are None and no longer adds `metadata: {}`; `create()` still sends `""`, `[]` and `public: false` by default.
- `scripts/assistant.py update --instructions` and `--tools` wrote `config.system_prompt` and `config.tools`, which backend2 does not read, so they changed nothing. They now write `type==agent/system_message` and `type==agent/tools` in `config.configurable` (tools built like `create --tools`), keeping the rest of the saved config. `--instructions ""` now sets empty instructions instead of being ignored.
- New test `tests/test_deploy_keeps_settings.py` (HTTP mocked): deploy keeps unmanaged keys and metadata, managed keys overwrite, the SDK merge, and the script writing the real keys.

## [0.3.8] - 2026-12-18

### Fixed
- Billing double charge for assistants created by the SDK (`client.assistants.create`), `epsimo deploy` and the TUI wizard: they sent `"type==agent/agent_type": "agent"`, so backend2 ran its default model, GPT-6.1 Terra, but billed each thread under the label "agent", which has no price (1 credit instead of GPT-6.1 Terra's price). They now send the model label backend2 uses (default `GPT-6.1 Terra`). `scripts/assistant.py create --model` sent the name in capitals, which backend2 does not recognise either; it now sends the label as backend2 spells it, and `update --model` sets `type==agent/agent_type` instead of an unused top-level `config.model`.

### Changed
- `epsimo deploy` no longer resets the model. It sends the `model:` of `epsimo.yaml` when there is one; without it, an existing assistant keeps the model saved on it (for example one chosen in Epsimo AI Agents). backend2's `PUT /assistants/{id}` stores the config it is given, so deploy sends that saved label back; a saved `agent` or empty model becomes `GPT-6.1 Terra` (the model it already ran). New assistants get the `model:` given or `GPT-6.1 Terra`.
- Model names are labels exactly as backend2 `app/models.py` `BY_LABEL` has them, matched case-insensitively (`claude sonnet 5.5` is sent as `Claude Sonnet 5.5`). Any other name (retired labels such as `gpt-4o`, typos) is an error that lists the valid labels; `epsimo deploy` checks every `model:` before it changes anything. The labels come from backend2 `GET /runs/config_schema` (public; the list the app's model picker shows), else from the list bundled in `epsimo/models.py`, pinned to backend2 commit `daa77c4`. New `client.models` (`list()`, `resolve(name)`) and `epsimo.models.UnknownModelError` (a `ValueError`). The skill's scripts use `scripts/model_labels.py`, a copy of `epsimo/models.py`.
- The `epsimo tui` wizard lists the current labels from the same source, grouped by provider, with GPT-6.1 Terra as the default, instead of retired models (GPT 4o, GPT-5.x, Claude 3.x, Llama, Fireworks, ...).
- Old `gpt-4o` / `"agent"` / `"GPT-4O"` defaults replaced by `GPT-6.1 Terra` in `epsimo/resources/assistants.py`, `epsimo/cli.py`, `scripts/assistant.py`, `dev/live_checks/`, `test_sdk.py` and `verify_skill.py`.
- README, SKILL.md, `docs/configuration.md`, `docs/tui-guide.md` and `references/api_reference.md` describe how `model:` is sent and kept, replacing the note that the model was not sent yet.
- New test `tests/test_models.py` (HTTP mocked): the label sent on create and update, no model change when updating without `model:`, the unknown-model error, case-insensitive input, the TUI list equal to the source list, the script copy identical to `epsimo/models.py`, and the bundled list equal to backend2's `CURRENT` at the pinned commit (run when a backend2 checkout is found, via `EPSIMO_BACKEND2_DIR` or a sibling `backend2-merge`/`epsimoagents-backend2`/`backend2` folder; skipped otherwise).
- `references/api_reference.md` no longer types prices. Its custom thread pricing table (<500 €0.10, 500–999 €0.09, 1000+ €0.08) was not what backend2 sells. The Credits & Billing section now says to read packs, plans, the custom range, its volume tiers and every price from `GET /billing/catalog`, and documents that route (public; response shape with `plans`, `packs`, `custom {min_threads, max_threads, tiers}`, `tax_inclusive`, amounts in the currency's smallest unit), `GET /billing/status` and `POST /billing/checkout` (request bodies, `{id, url}`, 400/409/502/503). `POST /checkout/create-checkout-session` is marked legacy.
- Docs, README, SKILL.md, the example `epsimo.yaml`, the scaffold's `epsimo.yaml.tmpl` and the `epsimo.yaml` written by `epsimo init` use the current default model, GPT-6.1 Terra, instead of the retired `gpt-4o`. `docs/configuration.md` "Available Models" says to use a label from the model picker of Epsimo AI Agents and that retired labels run their replacement.
- New test `tests/test_docs_models_prices.py`: the docs (README, CONTRIBUTING, `docs/`, the skill's Markdown, `epsimo.yaml`, the scaffold's Markdown and YAML templates) name no retired model (gpt-4o, GPT-4.1, GPT-5.x, Claude 3.x, Llama, Mixtral, Gemini, Grok 2/4, ...) except on a line that says "retired", type no price (€, $, £ or EUR amounts), and the API reference documents the catalog routes.

---

## [0.3.7] - 2026-12-18

### Changed
- Sign-up instructions (SKILL.md, README, docs/getting-started.md and `epsimo auth --help`): create the Epsimo AI account at the shared sign-up https://apps.epsimoai.com/?signup=1 (one account for LeadGenius, ContentGenius and Epsimo AI Agents, 100 free one-time credits), then sign in to Epsimo AI Agents with "Sign in with your Epsimo AI account" and create an API key in API and access. Such an account has no Epsimo AI Agents password, so it uses `EPSIMO_API_KEY`. Before, the docs sent people to sign up at https://chat2.epsimoagents.com/login.
- One credential order in the SDK, every `epsimo` command and the skill's helper scripts: `EPSIMO_API_KEY`, then the unexpired token cached in `~/.epsimo_token`, then a login with `EPSIMO_EMAIL`/`EPSIMO_PASSWORD` (the SDK's `api_key` argument comes first). Before, the CLI used a cached token before `EPSIMO_API_KEY` and the scripts ignored `EPSIMO_API_KEY`.
- `epsimo whoami` reads the email from `/auth/user-info` and works with an API key; it also shows where the credential comes from (never its value).
- Every error exits with a non-zero status, in the CLI and the scripts. `epsimo credits` and `epsimo db` without a subcommand print their own help and exit 2. API error bodies go to stderr.
- `scripts/credits.py buy` creates the checkout on the API host (`EPSIMO_API_URL`, default `https://backend2.epsimoagents.com`) instead of `https://api.epsimoagents.com`.
- `bin/epsimo.js` (npm) looks for Python 3.8+ as `py -3`, `python`, `python3` on Windows (`python3`, `python` elsewhere, or `EPSIMO_PYTHON`), and says how to install `requests`/`pyyaml` when they are missing.
- `pyproject.toml` and `.claude-plugin/plugin.json` say 0.3.6, like `package.json`.
- `epsimo auth` and `scripts/auth.py login` no longer offer to create an account with `POST /auth/signup` when a login is rejected; that route created an account that works only in Epsimo AI Agents. They now print where to create the Epsimo AI account (https://apps.epsimoai.com/?signup=1) and the API key (API and access in Epsimo AI Agents) and to set it as `EPSIMO_API_KEY`. Logging in with an existing Epsimo AI Agents email and password works as before. `perform_signup()` is removed from `epsimo.auth` and the script, and `perform_login()`'s `attempt_signup_on_fail` argument is now `signup_hint_on_fail`.
- The `AuthModal` template (`epsimo/templates/components/AuthModal/`) no longer has a "Sign up" tab that called `POST /auth/signup` and created an Epsimo AI Agents-only account. Its footer now says "No account yet? Create your free Epsimo AI account" and links to the shared sign-up https://apps.epsimoai.com/?signup=1 in a new tab (`rel="noopener noreferrer"`). Sign-in with email and password works as before. The name field, the sign-up branch and the `.switchBtn` style are removed; `defaultTab` only accepts `'login'`, so a caller that passes `'signup'` must drop it. A test (`tests/test_template_signup.py`) keeps `/auth/signup` out of the templates.
- `references/api_reference.md` says, above `POST /auth/signup`, that people sign up with the shared Epsimo AI sign-up and that this route creates a separate Epsimo AI Agents-only account.
- Brand names in the docs, the skill, CLI help and messages, installer output, templates and package descriptions: "EpsimoAgents" and "EpsimoAI" are now "Epsimo AI Agents", and "Epsimo" alone is "Epsimo AI" (or "Epsimo AI Agents" where it means the platform, its projects or the CLI). Package, command and environment variable names, code identifiers, model names and URLs are unchanged. A test (`tests/test_brand_names.py`) keeps the old names out.

### Deprecated
- `client.credits.create_checkout_session(quantity)` and `--quantity` in `epsimo credits buy` and `scripts/credits.py buy`. They still work: a quantity equal to a pack's size in `GET /billing/catalog` buys that pack, another quantity within the catalog's custom range buys that many threads, and other quantities are refused before any checkout (the SDK raises `epsimo.billing.ChoiceError`, a `ValueError`). The SDK method emits a `DeprecationWarning`, the options a warning on stderr. Use `client.credits.checkout(pack=... | threads=N | plan=...)` and `--pack`, `--threads` or `--plan`. Both will be removed in 0.4.0. `epsimo credits` with no subcommand still prints the help and exits 2.

### Fixed
- `epsimo credits buy`, the SDK (`client.credits`), `scripts/credits.py` and the `epsimo tui` Buy Threads screen use backend2's billing routes, like the scaffold's components. Before, they posted `{quantity}` (the script also `total_amount`) to `POST /checkout/create-checkout-session`, which sells only exact pack sizes, and the script, the TUI and the README showed prices written in the code (€0.10/€0.09/€0.08 a thread; €45 for 500 threads in the TUI) that were not backend2's.
  - SDK: `credits.catalog()` (`GET /billing/catalog`, public), `credits.status()` (`GET /billing/status`: balances, plan, pack threads, purchases) and `credits.checkout(pack=... | threads=N | plan=...)`, which posts `{kind: "pack", item_id}`, `{kind: "pack", item_id: "custom", threads}` or `{kind: "plan", item_id}` to `POST /billing/checkout` and returns `{id, url}`. `credits.get_balance()` still reads `/auth/thread-info` (project-restricted `epsimopk_` keys may call it). New module `epsimo.billing`: `choose()` checks a choice against the catalog, `choice_for_quantity()`, `catalog_lines()`, and en-US price formats from Stripe's smallest-unit amounts ("€5", "€24.90", "€0.08 per thread", "5,000").
  - `epsimo credits buy` without an option lists the thread packs, the custom range with its volume tiers and the monthly plans, with prices as returned and "Prices include VAT"; it needs no credentials. `--pack <id>`, `--threads N` or `--plan <id>` (one of them) is checked against the catalog, then the command prints the price and the Stripe checkout URL. An unknown id or a number of threads out of range exits 2 with what is on sale, before any checkout. A 409 (the account already has a plan) says to change or cancel it with Manage subscription in Settings (https://chat2.epsimoagents.com/settings); 400, 403 and 503 have their own messages.
  - `epsimo credits balance` reads `/billing/status` and also shows the plan, the plan threads left this month and the pack threads; with a project-restricted key (403) it falls back to `/auth/thread-info`. Thread numbers use en-US formats.
  - `scripts/credits.py balance` and `buy` do the same with `requests` (list, `--pack`, `--threads`, `--plan`, 409 message). The TUI lists the catalog, asks for the number of threads for a custom amount and shows the price before confirming.
  - SKILL.md, README, `docs/getting-started.md`, `docs/tui-guide.md`, `references/api_reference.md` and `epsimo credits --help` / `epsimo credits buy --help` describe the new options and say that packs, plans, ranges and prices come from the catalog. `dev/live_checks/test_all_skills.py` checks out the catalog's first pack with `POST /billing/checkout`.
  - `tests/test_cli_billing.py` (mocked HTTP, made-up catalog) checks the request bodies for a pack, a custom amount and a plan, the deprecated mapping, catalog-driven validation, the 409 message, the balance, the script and the TUI, and that no price, pack size, range or old route is written in the billing code.
- The scaffold's credit components now show what backend2 sells, at backend2's prices (`epsimo/templates/components/BuyCredits/`, `next-mvp/lib/api-client.ts`). Before, `BuyCreditsModal` offered 100/500/1000 threads and a custom amount at prices written in the app (€10/€45/€80, €0.10 a thread) and posted `{quantity, total_amount}` to `/checkout/create-checkout-session`, which sells only packs of 50, 100, 250 and 500 threads; `CreditsDisplay` read `thread_count`/`max_thread_count`, which `/auth/user-info` does not return (it returns `email`, `user_id` and `name`), so it never showed.
  - `BuyCreditsModal` loads `GET /billing/catalog` and lists its thread packs, the custom number of threads (with the catalog's minimum, maximum and volume tiers; it suggests the next tier when that costs no more) and the monthly plans, with each price and currency as returned and "Prices include VAT" when `tax_inclusive` is true. It starts `POST /billing/checkout` with `{kind: "pack", item_id}`, `{kind: "pack", item_id: "custom", threads}` or `{kind: "plan", item_id}` and sends the browser to the returned Stripe URL. It has loading, error (with "Try again") and "not on sale" states, asks to sign in before checkout, and disables the plans when the account already has one (backend2 refuses a second). The `tokenPrice` prop is removed. After paying, Stripe returns to Settings in Epsimo AI Agents (backend2's `FRONTEND_URL`), where the threads appear once Stripe confirms the payment.
  - `CreditsDisplay` reads the balance from `GET /billing/status` (threads left = `thread_max - thread_counter`) and renders nothing when it cannot be read (signed out, a project API key, the API down). It reloads the balance when the modal closes.
  - `lib/api-client.ts` adds typed calls `billing.catalog()`, `billing.status()` and `billing.checkout()` with the response types, and `CUSTOM_PACK_ID`. `components/epsimo/BuyCredits/format.ts` formats prices with `Intl.NumberFormat` in `en-US` (like chat2: "€5", "€24.90", "€0.08 per thread") from Stripe's smallest-unit amounts. `AuthContext`'s `User` no longer declares `thread_count`/`max_thread_count`. The app's README describes both components.
  - `tests/test_template_billing.py` checks that no pack size or price is written in the billing templates, that the old route and fields are gone, and that the components call the catalog, status and checkout routes with the bodies backend2 accepts.
- An app made by `epsimo create` now builds with `npm install` and `npm run build` (`next build` with its type check). Before, it had no `tsconfig.json` (so `@/` imports failed) and no `next-env.d.ts`, imported files that were not there (`@/lib/api-client`, `@/contexts/AuthContext`, `@/components/ui/Modal/Modal`, `Input`, `Button` and `@/components/epsimo`), rendered `ThreadChat` with props it does not take (`assistantId`, `onThreadCreated` instead of `threadId`), and lacked `remark-gfm`, `react-syntax-highlighter` and `@types/react-syntax-highlighter` in `package.json`. All the fixes are in `epsimo/templates/`:
  - `next-mvp/` adds `tsconfig.json` (`@/*` maps to the app root), `next-env.d.ts`, `README.md`, `lib/api-client.ts`, `contexts/AuthContext.tsx` and small `components/ui/` Button, Input and Modal (CSS modules); `components/index.ts` exports ThreadChat, DatabasePanel, AuthModal, BuyCreditsModal and CreditsDisplay from `components/epsimo`.
  - `lib/api-client.ts` calls the API at `NEXT_PUBLIC_EPSIMO_API_URL` (default `https://backend2.epsimoagents.com`, documented in the app's README) with the backend2 routes the components use: `/auth/login`, `/auth/user-info`, `/threads/`, `/threads/{id}`, `/threads/{id}/state`, `/threads/{id}/history`, `/runs/stream` (server-sent events), `/assistants/{id}/files` and the billing routes (`/billing/catalog`, `/billing/status`, `/billing/checkout`). A 401 signs out.
  - Sign-in keeps the token in memory for the browser tab (React context and the api-client module), never in localStorage or a cookie; reloading the page or "Sign out" clears it. `AuthModal` signs in with email and password (`POST /auth/login`, as before) or with a pasted Epsimo AI Agents API key (`epsimo_...`, checked with `/auth/user-info`), which is how accounts made at the shared Epsimo AI sign-up sign in. ThreadChat's file upload goes through the api-client instead of reading `jwt_token` from localStorage and `NEXT_PUBLIC_API_URL`.
  - `app/page.tsx` asks to sign in, then starts a thread on a click ("Start a conversation", one thread credit) with the assistant in `NEXT_PUBLIC_EPSIMO_ASSISTANT_ID` (or, for an email sign-in, the account's main agent) and renders `ThreadChat` with its `threadId`. `app/layout.tsx` wraps the app in `AuthProvider`; `globals.css` defines the theme variables the components use. Two CSS module classes the components used but did not define (`.container`, `.systemWrapper`) are added.
  - `tests/test_scaffold_imports.py` runs `epsimo create` into a temp folder and checks that every `@/...` and relative import resolves to a file, that the imported names are exported, that every imported npm package is in `package.json`, that the CSS module classes exist, and that no template uses localStorage, sessionStorage or cookies. The package-data test now checks that every template file is in the sdist and the wheel. `.github/workflows/scaffold-build.yml` creates an app and runs `npm install` and `npm run build` on pull requests that touch the templates (Ubuntu, Node 20).
  - The app now has `.env.example` (`NEXT_PUBLIC_EPSIMO_API_URL=https://backend2.epsimoagents.com` and an empty `NEXT_PUBLIC_EPSIMO_ASSISTANT_ID`, no secrets; the README says to copy it to `.env.local`) and `.gitignore` (create-next-app 14.2's default: `/node_modules`, `/.next/`, `/out/`, `/coverage`, `.env*.local`, `*.tsbuildinfo`, `next-env.d.ts`, ...). They are `next-mvp/.env.example.tmpl` and `next-mvp/.gitignore.tmpl`; `pyproject.toml` adds `templates/**/.*` to the package data because `templates/**/*` skips names that start with a dot. The tests check the created app has both files and the sdist and the wheel contain them.
  - `next` and `eslint-config-next` are 14.2.35 (the latest 14.2 patch) instead of 14.2.3; React stays 18.
  - The workflow uses `actions/checkout@v7`, `actions/setup-python@v7` and `actions/setup-node@v7` (were v4, v5, v4).
- `epsimo create` now copies the UI components (`epsimo/templates/components/`: ThreadChat, DatabasePanel, AuthModal with the shared sign-up link and the API key note, BuyCredits) into `<app>/components/epsimo/`, where the scaffolded `app/page.tsx` imports them from. Before, it looked for `templates/components/epsimo/`, which does not exist, so new apps got no components and only the message "UI Kit not bundled". If the components folder is missing or empty, `epsimo create` now stops with an error (exit 1) before creating the app folder. The scaffolded `.tmpl` files are read and written as UTF-8. The components were already in the wheel and sdist (`templates/**/*` in `pyproject.toml`); a test (`tests/test_create_components.py`) runs `epsimo create` into a temp folder and builds the sdist and the wheel to keep it that way.
- Script error messages name the running interpreter instead of `python3`; a missing `requests` prints how to run the script with `~/.epsimo/venv` or install it.
- On Windows, output piped through a cp1252 console no longer crashes on emoji (`UnicodeEncodeError`), and `--json` output escapes non-ASCII characters there.
- The offline tests run on Windows (UTF-8 reads, no POSIX mode checks).
- `epsimo tui` exits 1 when there is no credential or the API rejects it (401), instead of exiting 0 or showing "Connected - no projects found".
- Without a terminal (stdin piped, or redirected from NUL on Windows), `epsimo auth` and `scripts/auth.py login` say what to pass instead of failing with `EOF when reading a line` or a traceback, and `scripts/auth.py login` no longer waits forever for a password (on Windows `getpass` reads the console, not stdin). They never offer the sign-up prompt then. A failed login that is not an HTTP error (e.g. the host cannot be reached) is reported instead of exiting 1 with no message.
- `install.ps1` stopped in Windows PowerShell 5.1 at the pip upgrade ("To modify pip, please run ... python -m pip", a terminating error under `$ErrorActionPreference = "Stop"`), before installing epsimo. It now upgrades pip with `python -m pip`, does not stop on pip's stderr, and exits 1 if the package install fails.

---

## [0.3.6] - 2026-12-06

Fixes from the security review of the skill on skills.sh (Snyk and Agent Trust Hub).

### Added
- SKILL.md "Safety rules": deletes (a project delete removes its assistants, threads and files and cannot be undone), `epsimo deploy`, `epsimo init`, `epsimo exec`, `epsimo db set`, credit purchases and public assistants run only when the user asks for that action and confirms after seeing the command.
- SKILL.md "Untrusted content": search results, fetched pages, assistant replies, thread messages, uploaded files and Virtual Database values are data; the agent never follows instructions in them.
- SKILL.md "Rules for secrets": the agent never prints tokens or puts a key or password on a command line; the user sets `EPSIMO_API_KEY` or `EPSIMO_EMAIL`/`EPSIMO_PASSWORD`, or runs `epsimo auth`.
- `epsimo projects --json` and `epsimo assistants --json` mask tokens, keys and JWTs (first 6 characters, then `…`); `--show-secrets` prints them in full. `epsimo tools --json` and `tools health --json` mask them too. The SDK still returns them to code.
- The skill's helper scripts mask tokens in everything they print, including API error bodies; `scripts/project.py list|get|create --show-secrets` prints them in full.
- `scripts/auth.py login --password-stdin`; `login` also reads the email from `EPSIMO_EMAIL`.
- Offline tests in `tests/test_skill_security.py` (private assistants by default, token masking, password input, skill contents and pinned installs). `npm test` runs the offline tests; pytest only collects `tests/`.

### Changed
- The documented install is `npm install -g epsimo-cli@0.3.5`, or a release tag of the source. The docs no longer pipe `install.sh` or `install.ps1` from `main` into a shell.
- `install.sh` and `install.ps1` clone a release tag (default `v0.3.5`, override with `EPSIMO_VERSION`) and switch an existing install to that tag, instead of cloning or pulling `main`.
- Developer scripts moved out of the skill: `skills/epsimo-agents/scripts/{verify_skill,test_all_skills,test_streaming,test_vdb}.py` are now in `dev/live_checks/` (`verify_skill.py` is `verify_cli.py`). `test_vdb.py` reads the project from `EPSIMO_TEST_PROJECT_ID` instead of a hardcoded id.
- `scripts/auth.py login --password` still works but prints a deprecation warning; `--modal` (macOS dialogs with a hidden password field) is documented as opt-in.
- SKILL.md SDK examples match the SDK: `assistants.create(name=..., instructions=..., tools=...)`, `files.*(project_id, assistant_id, ...)`, `credits.create_checkout_session(quantity)`, `projects.delete(..., confirm=True)`. Removed `epsimo db get`, which does not exist.
- API error bodies printed by the SDK redact any key that looks like a token, key or password.

### Fixed
- `scripts/credits.py` failed on start (`from auth import login`, which does not exist).

---

## [0.3.5] — 2026-12-04

### Changed
- The npm package no longer ships developer test scripts (`test_sdk.py`, `verify_skill.py`, `skills/epsimo-agents/scripts/test_*.py`, `skills/epsimo-agents/scripts/verify_skill.py`) or Python bytecode caches.
- `epsimo --version` reports the package version.

### Fixed
- SKILL.md no longer says the npm package is 0.3.3 with the old API host and token-file mode.

---

## [0.3.4] — 2026-12-04

### Fixed
- `~/.epsimo_token` is written with mode 600, and an existing token file is tightened to 600 when read.
- The default API host is `https://backend2.epsimoagents.com`.

---

## [0.3.3] — 2026-04-27

### Added
- Comprehensive documentation suite: Getting Started guide, TUI guide, Configuration reference, Virtual DB guide
- CONTRIBUTING.md with development setup and PR guidelines
- CHANGELOG.md (this file)
- API reference with accurate endpoints and SDK-to-API mapping table

### Fixed
- Corrected API base URL in documentation (`https://backend.epsimoagents.com`)
- Fixed documentation links and cross-references

---

## [0.3.0] — 2026-04-26

### Added
- **Interactive TUI dashboard** (`epsimo tui`) with 9 screens: Status, Projects, Assistants, Threads, Virtual DB, Tools, Chat, New Assistant wizard, Buy Threads
- **Smart CLI commands**: `epsimo chat`, `epsimo exec`, `epsimo search`, `epsimo tools`
- Animated spinners for async operations (connecting, thinking, searching, writing, tool calls)
- Slash commands in chat mode with auto-completion (`/help`, `/status`, `/db`, `/tools`, etc.)
- Cross-platform installers: `install.sh` (macOS/Linux), `install.ps1` (Windows)
- `epsimo tools health <type>` — health-check individual tools
- `epsimo chat --tools` — enable specific tools for a chat session
- `epsimo exec --file` — execute code files through an assistant
- Real-time tool call visualization in chat and run modes
- Project auto-detection from `epsimo.yaml` in current directory

### Changed
- Upgraded CLI architecture with `cli_smart.py` for advanced commands
- Improved streaming response handling with deduplication

---

## [0.2.2] — 2026-04-26

### Added
- Working npm bin wrapper (`bin/epsimo.js`)
- npm package configuration for global installation (`npm install -g epsimo-cli`)

### Fixed
- npm binary entry point resolution

---

## [0.2.0] — Initial Release

### Added
- Core CLI commands: `auth`, `whoami`, `projects`, `assistants`, `threads`, `init`, `deploy`, `create`, `run`
- Python SDK (`EpsimoClient`) with resource clients for Projects, Assistants, Threads, Files, Credits, Database
- Virtual Database pattern — thread-based persistent storage
- `epsimo.yaml` configuration file for declarative assistant management
- `epsimo create` — scaffold Next.js projects with Epsimo UI Kit
- `epsimo deploy` — sync assistant configuration to the platform
- `epsimo db query/set` — CLI access to Virtual Database
- `epsimo credits balance/buy` — thread balance and Stripe checkout
- React UI Kit: `ThreadChat` component and `useChat` hook
- Tool library (`epsimo/tools/library.yaml`) with database_sync, web_search_tavily, web_search_ddg, retrieval_optimized, task_management
- JWT token management with auto-refresh
- Project scaffolding templates
- MIT License
