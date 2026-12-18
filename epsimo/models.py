"""The model an assistant runs, as the label backend2 stores and bills.

An assistant's model is the label in ``config.configurable["type==agent/agent_type"]``
(e.g. "GPT-6.1 Terra"). backend2 runs the model of a current label and prices each thread under
the stored label, so a label it does not know (such as "agent", which the SDK used to send) runs
the default model but is billed at the price for a model with no price set.

Where the list of labels comes from:
- ``client.models.list()`` reads it from backend2 ``GET /runs/config_schema`` (public, the list the
  model picker of Epsimo AI Agents shows): the enum of ``type==agent/agent_type``.
- If that call fails or its answer has no labels, ``BUNDLED`` is used. It is a copy of backend2
  ``app/models.py`` ``CURRENT`` (= the keys of ``BY_LABEL``) at commit ``BACKEND2_COMMIT``;
  ``tests/test_models.py`` compares the two when a backend2 checkout is available.

Labels are matched case-insensitively and always sent in their canonical spelling. Any other
name (retired labels such as "GPT 4o", provider ids such as "gpt-4o", "agent") is refused with
the list of valid labels, because backend2 would bill it under a label that may have no price.

skills/epsimo-agents/scripts/model_labels.py is a copy of this file for the skill's helper
scripts (they run without the epsimo package); tests/test_models.py keeps the two identical.
"""

AGENT_TYPE_KEY = "type==agent/agent_type"
DEFAULT_MODEL = "GPT-6.1 Terra"  # backend2 app/models.py DEFAULT_LABEL
LEGACY_LABEL = "agent"  # what the SDK, `epsimo deploy` and the TUI sent up to 0.3.7

# backend2 thierryteisseire/epsimoagents-backend2, app/models.py, CURRENT (picker order).
BACKEND2_COMMIT = "daa77c4"
BACKEND2_PATH = "app/models.py"
BUNDLED = (
    ("GPT-6.1 Terra", "OpenAI"),
    ("GPT-6 Luna", "OpenAI"),
    ("Claude Fable 5.2", "Anthropic"),
    ("Claude Opus 5.5", "Anthropic"),
    ("Claude Sonnet 5.5", "Anthropic"),
    ("Claude Haiku 5.5", "Anthropic"),
    ("Claude Opus 4.6 (Bedrock)", "Amazon Bedrock"),
    ("Claude Sonnet 4.6 (Bedrock)", "Amazon Bedrock"),
    ("Claude Haiku 4.5 (Bedrock)", "Amazon Bedrock"),
    ("Amazon Nova Pro (Bedrock)", "Amazon Bedrock"),
    ("Amazon Nova 2 Lite (Bedrock)", "Amazon Bedrock"),
    ("Kimi K3.1 (Bedrock)", "Amazon Bedrock"),
    ("GLM 5 (Bedrock)", "Amazon Bedrock"),
    ("Mistral Large 3 (Bedrock)", "Amazon Bedrock"),
    ("DeepSeek V3.2 (Bedrock)", "Amazon Bedrock"),
    ("Grok 4.7", "xAI"),
    ("Groq GPT-OSS 120B", "Groq"),
    ("Groq GPT-OSS 20B", "Groq"),
    ("DeepSeek V4 Flash", "DeepSeek"),
    ("DeepSeek V4 Pro", "DeepSeek"),
    ("Epsimo LLM AI", "Epsimo AI"),
    ("Epsimo LLM AI (JSON)", "Epsimo AI"),
    ("Epsimo LLM AI (Small)", "Epsimo AI"),
    ("Epsimo LLM AI (Big)", "Epsimo AI"),
)
LABELS = tuple(label for label, _ in BUNDLED)
PROVIDERS = dict(BUNDLED)


class UnknownModelError(ValueError):
    """The model name is not one of the labels backend2 offers."""

    def __init__(self, name, labels):
        self.name = name
        self.labels = list(labels)
        super().__init__(
            f"Unknown model {name!r}. Use one of these model labels: {', '.join(self.labels)}"
        )


def resolve(name, labels=LABELS):
    """The canonical label for ``name`` (case and surrounding spaces ignored).

    Raises UnknownModelError, listing ``labels``, when no label matches."""
    wanted = str(name if name is not None else "").strip().casefold()
    for label in labels:
        if label.casefold() == wanted:
            return label
    raise UnknownModelError(name, labels)


def labels_from_config_schema(schema):
    """The model labels in backend2's ``GET /runs/config_schema`` answer (a JSON schema), in order.

    The property ``type==agent/agent_type`` has the labels as an enum, either inline or through a
    ``$ref`` / ``allOf`` / ``anyOf`` to a definition (``$defs`` or ``definitions``). Returns [] when
    none is found."""
    if not isinstance(schema, dict):
        return []
    defs = {}
    for key in ("$defs", "definitions"):
        if isinstance(schema.get(key), dict):
            defs.update(schema[key])

    def enum_of(node, seen=()):
        if not isinstance(node, dict):
            return []
        if isinstance(node.get("enum"), list):
            return [v for v in node["enum"] if isinstance(v, str) and v.strip()]
        ref = node.get("$ref")
        if isinstance(ref, str) and ref not in seen:
            return enum_of(defs.get(ref.rsplit("/", 1)[-1]), seen + (ref,))
        for key in ("allOf", "anyOf", "oneOf"):
            for sub in node.get(key) or []:
                found = enum_of(sub, seen)
                if found:
                    return found
        return []

    def find(node):
        if isinstance(node, dict):
            props = node.get("properties")
            if isinstance(props, dict) and AGENT_TYPE_KEY in props:
                found = enum_of(props[AGENT_TYPE_KEY])
                if found:
                    return found
            for value in node.values():
                found = find(value)
                if found:
                    return found
        elif isinstance(node, list):
            for value in node:
                found = find(value)
                if found:
                    return found
        return []

    labels = find(schema)
    return list(dict.fromkeys(labels))  # drop duplicates, keep order


def stored_model(assistant):
    """The model label saved on an assistant returned by the API (None when there is none)."""
    config = (assistant or {}).get("config") or {}
    return (config.get("configurable") or {}).get(AGENT_TYPE_KEY)


def model_to_keep(stored):
    """The label an update sends back when no model was asked for.

    backend2's ``PUT /assistants/{id}`` stores the config it is given, so leaving the field out
    would reset the assistant to the default model. The stored label is kept as it is (the user
    may have chosen it in the app), except an empty one or "agent": those already run the default
    model, and "GPT-6.1 Terra" bills them at its own price."""
    value = str(stored or "").strip()
    if not value or value.casefold() == LEGACY_LABEL:
        return DEFAULT_MODEL
    return stored


def provider_groups(labels):
    """``labels`` grouped by provider for a menu: [(provider, [label, ...]), ...] in first-seen
    order. Labels missing from BUNDLED (added to backend2 after this release) go under "Other"."""
    groups = {}
    for label in labels:
        groups.setdefault(PROVIDERS.get(label, "Other"), []).append(label)
    return list(groups.items())


class Models:
    """``client.models``: the model labels backend2 offers (one call per client, then cached)."""

    def __init__(self, client):
        self.client = client
        self._labels = None

    def list(self):
        """The current model labels, from ``GET /runs/config_schema``, else the bundled list."""
        if self._labels is None:
            labels = []
            try:
                labels = labels_from_config_schema(
                    self.client.request("GET", "/runs/config_schema", quiet=True, timeout=15))
            except Exception:
                labels = []
            self._labels = labels or list(LABELS)
        return list(self._labels)

    def resolve(self, name):
        """The canonical label for ``name``; UnknownModelError (with the valid labels) otherwise."""
        return resolve(name, self.list())
