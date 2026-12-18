import copy

from ..models import AGENT_TYPE_KEY, DEFAULT_MODEL, resolve

SYSTEM_MESSAGE_KEY = "type==agent/system_message"
TOOLS_KEY = "type==agent/tools"

# What `epsimo deploy` sends for an existing assistant: each epsimo.yaml field it manages and the
# key it writes (in config.configurable, except name). Only the fields an assistant in epsimo.yaml
# sets are sent, plus "type": "agent"; everything else saved on the assistant is kept.
DEPLOY_MANAGED_KEYS = {
    "name": "name",
    "model": AGENT_TYPE_KEY,
    "instructions": SYSTEM_MESSAGE_KEY,
    "tools": TOOLS_KEY,
}


def merge_payload(saved, payload):
    """The body for ``PUT /assistants/{id}``: ``payload`` merged into the ``saved`` assistant.

    backend2's PUT stores the config it receives as the whole new config, so anything left out is
    lost. Here every key of ``payload["config"]["configurable"]`` and of ``payload["config"]``
    replaces the saved value; every other saved key stays (access mode, public token and credit
    limit, tools, an OpenAI account, ``config.metadata``...). ``name``, ``public`` and
    ``metadata`` are taken from ``payload`` when it has them (not None), else from ``saved``.
    Lists such as the tools are replaced, not merged. Neither argument is modified."""
    saved = saved or {}
    payload = payload or {}
    saved_config = saved.get("config") if isinstance(saved.get("config"), dict) else {}
    new_config = payload.get("config") or {}
    config = copy.deepcopy(saved_config)
    for key, value in new_config.items():
        if key != "configurable":
            config[key] = copy.deepcopy(value)
    configurable = config.get("configurable") if isinstance(config.get("configurable"), dict) else {}
    configurable.update(copy.deepcopy(new_config.get("configurable") or {}))
    config["configurable"] = configurable

    merged = {k: copy.deepcopy(v) for k, v in payload.items() if k not in ("config", "metadata", "public", "name")}
    merged["name"] = payload.get("name") or saved.get("name")
    merged["config"] = config
    merged["public"] = payload["public"] if payload.get("public") is not None else bool(saved.get("public", False))
    # backend2 stores `metadata` as config.metadata, and keeps the config's own copy when it is
    # left out. Send it only when there is one, never an empty {} that would wipe it.
    if payload.get("metadata") is not None:
        merged["metadata"] = copy.deepcopy(payload["metadata"])
        config["metadata"] = copy.deepcopy(payload["metadata"])
    elif isinstance(config.get("metadata"), dict):
        merged["metadata"] = copy.deepcopy(config["metadata"])
    return merged


class Assistants:
    def __init__(self, client):
        self.client = client

    def list(self, project_id):
        """List assistants in a project."""
        headers = self.client.get_project_headers(project_id)
        return self.client.request("GET", "/assistants/", headers=headers)

    def resolve_model(self, model):
        """The canonical model label for ``model`` (any case). Raises epsimo.models.UnknownModelError,
        which lists the valid labels, for any other name."""
        return resolve(model, self.client.models.list())

    def _prepare_payload(self, name, model=None, instructions=None, tools=None, public=None):
        """Prepare assistant payload with platform-specific normalization.

        ``model`` goes to ``type==agent/agent_type`` as its canonical label, ``instructions`` to
        ``type==agent/system_message`` and ``tools`` to ``type==agent/tools``. A field given as
        None is left out (for an update, `merge_payload` then keeps the saved value; `create`
        fills in its defaults), and so is ``public``. No ``metadata`` is sent."""
        import os
        
        agent_type = None if model is None else self.resolve_model(model)
        final_tools = []
        if tools:
            for t in tools:
                if isinstance(t, str):
                    t_lower = t.lower()
                    if t_lower in ["retrieval", "retriever"]:
                        final_tools.append({
                            "id": f"retrieval-{os.urandom(4).hex()}",
                            "name": "Retrieval",
                            "type": "retrieval",
                            "description": "Look up information in uploaded files.",
                            "config": {}
                        })
                    elif t_lower in ["search_tavily", "tavily"]:
                        final_tools.append({
                            "id": f"search_tavily-{os.urandom(4).hex()}",
                            "name": "Search (Tavily)",
                            "type": "search_tavily",
                            "description": "Uses the Tavily search engine. Includes sources in the response.",
                            "config": {}
                        })
                    else:
                        final_tools.append({
                            "id": f"{t_lower}-{os.urandom(4).hex()}",
                            "name": t,
                            "type": t_lower,
                            "description": "",
                            "config": {}
                        })
                else:
                    if isinstance(t, dict):
                        t_lower = t.get("type", "").lower()
                        normalized_tool = {
                            "id": f"{t_lower}-{os.urandom(4).hex()}",
                            "name": t.get("name") or t.get("type", "Unknown Tool"),
                            "type": t_lower,
                            "description": t.get("description", ""),
                            "config": t.get("config", {})
                        }
                        
                        # Add defaults if missing for standard types
                        if t_lower in ["retrieval", "retriever"] and not normalized_tool["description"]:
                            normalized_tool["name"] = "Retrieval"
                            normalized_tool["description"] = "Look up information in uploaded files."
                        elif t_lower in ["search_tavily", "tavily"] and not normalized_tool["description"]:
                            normalized_tool["name"] = "Search (Tavily)"
                            normalized_tool["description"] = "Uses the Tavily search engine. Includes sources in the response."
                            
                        # Keep any extra keys the user might have provided (like max_results)
                        for k, v in t.items():
                             if k not in normalized_tool and k != "type":
                                  normalized_tool["config"][k] = v
                                  
                        final_tools.append(normalized_tool)
        configurable = {"type": "agent"}
        if instructions is not None:
            configurable[SYSTEM_MESSAGE_KEY] = instructions
        if tools is not None:
            configurable[TOOLS_KEY] = final_tools
        if agent_type is not None:
            configurable[AGENT_TYPE_KEY] = agent_type

        payload = {
            "name": name,
            "config": {
                "configurable": configurable
            },
            "tags": [],
        }
        if public is not None:
            payload["public"] = bool(public)
        return payload

    def create(self, project_id, name, model=DEFAULT_MODEL, instructions="", tools=None, public=False):
        """Create a new assistant running ``model`` (a model label, default GPT-6.1 Terra)."""
        payload = self._prepare_payload(name, model or DEFAULT_MODEL, instructions or "", tools or [],
                                        bool(public))
        headers = self.client.get_project_headers(project_id)
        return self.client.request("POST", "/assistants/", json=payload, headers=headers)

    def get(self, project_id, assistant_id):
        """Get assistant details."""
        headers = self.client.get_project_headers(project_id)
        return self.client.request("GET", f"/assistants/{assistant_id}", headers=headers)

    def update(self, project_id, assistant_id, payload, merge=True, saved=None):
        """Update assistant settings.

        backend2 replaces the whole config with the one it receives. With ``merge=True`` (the
        default) the saved assistant is read first (or ``saved`` is used, when the caller already
        read it) and ``payload`` is merged into it (see `merge_payload`): the keys ``payload`` has
        win, every other saved setting and the metadata stay. ``merge=False`` sends ``payload``
        as it is, replacing the saved config."""
        if merge:
            if saved is None:
                saved = self.get(project_id, assistant_id) or {}
            payload = merge_payload(saved, payload)
        headers = self.client.get_project_headers(project_id)
        return self.client.request("PUT", f"/assistants/{assistant_id}", json=payload, headers=headers)

    def delete(self, project_id, assistant_id):
        """Delete an assistant."""
        headers = self.client.get_project_headers(project_id)
        return self.client.request("DELETE", f"/assistants/{assistant_id}", headers=headers)
