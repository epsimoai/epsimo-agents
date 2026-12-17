# Contributing to Epsimo AI Agents CLI

Thanks for your interest in contributing! This guide covers how to set up the project, make changes, and submit them.

---

## Getting Started

### 1. Fork and clone

```bash
git clone https://github.com/<your-username>/epsimo-agents.git
cd epsimo-agents
```

### 2. Set up the development environment

```bash
python3 -m venv venv
source venv/bin/activate
pip install -e .
```

### 3. Verify the installation

```bash
epsimo --version
python3 -m pytest tests
```

---

## Project Structure

```
epsimo-agents/
├── epsimo/              # Core package
│   ├── cli.py           # CLI entry point (argparse)
│   ├── cli_smart.py     # Smart commands (chat, exec, search, tools)
│   ├── tui.py           # Interactive TUI dashboard
│   ├── client.py        # SDK client
│   ├── auth.py          # Authentication
│   └── resources/       # Resource-specific SDK clients
├── skills/epsimo-agents/ # Agent skill: SKILL.md, scripts/, references/
├── docs/                # Documentation
├── tests/               # Offline unit tests
└── dev/live_checks/     # Live checks against the API (not shipped)
```

---

## Making Changes

### Code style

- Follow existing patterns in the codebase
- Use type hints where practical
- Keep functions focused and small
- Add docstrings to public functions

### Commit messages

Use clear, descriptive commit messages:

```
feat: add /export slash command to TUI chat
fix: handle expired token in streaming responses
docs: add Virtual DB seeding examples
```

Prefixes: `feat:`, `fix:`, `docs:`, `refactor:`, `test:`, `chore:`

---

## Testing

Run the test suite before submitting:

```bash
# Offline unit tests (no account needed)
python3 -m pytest tests        # or: npm test

# Live checks against the API (require authentication; they create and delete
# real projects, assistants and threads in your account)
python3 verify_skill.py
python3 dev/live_checks/verify_cli.py
python3 dev/live_checks/test_all_skills.py
python3 dev/live_checks/test_streaming.py
EPSIMO_TEST_PROJECT_ID=<project id> python3 dev/live_checks/test_vdb.py
```

Keep developer scripts out of `skills/epsimo-agents/`: everything in that folder is installed with the skill.

---

## Submitting Changes

1. Create a feature branch: `git checkout -b feat/my-feature`
2. Make your changes and test them
3. Commit with a clear message
4. Push to your fork: `git push origin feat/my-feature`
5. Open a Pull Request on [GitHub](https://github.com/epsimoai/epsimo-agents/pulls)

### PR guidelines

- Describe what the change does and why
- Reference any related issues
- Keep PRs focused — one feature or fix per PR
- Update documentation if your change affects user-facing behavior

---

## Reporting Issues

Open an issue on [GitHub](https://github.com/epsimoai/epsimo-agents/issues) with:

- What you expected to happen
- What actually happened
- Steps to reproduce
- Your environment (OS, Python version, CLI version)

---

## License

By contributing, you agree that your contributions will be licensed under the [MIT License](LICENSE).
