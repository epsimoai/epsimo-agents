
import os
import sys
import argparse
import json
from auth import get_token, get_project_token, API_BASE_URL, run_cli
import requests  # imported after auth, which explains how to install it if missing
from redact import print_json, safe_text
from model_labels import AGENT_TYPE_KEY, DEFAULT_MODEL, LABELS, labels_from_config_schema, resolve

# The keys of config.configurable backend2's agent reads (app/agent.py configurable fields,
# prefixed with the bot type "agent"), next to AGENT_TYPE_KEY for the model.
SYSTEM_MESSAGE_KEY = "type==agent/system_message"
TOOLS_KEY = "type==agent/tools"


def model_labels():
    """The model labels backend2 offers (GET /runs/config_schema, public), else the bundled list."""
    try:
        response = requests.get(f"{API_BASE_URL}/runs/config_schema", timeout=15)
        if response.ok:
            labels = labels_from_config_schema(response.json())
            if labels:
                return labels
    except Exception:
        pass
    return list(LABELS)


def model_label(model):
    """The canonical label for --model (any case). Raises ValueError listing the valid labels
    otherwise (run_cli prints it and exits 1)."""
    return resolve(model, model_labels())


def build_tools(tools):
    """The ``type==agent/tools`` list for tool names such as Retrieval, DuckDuckGo or Tavily."""
    # Construct tools list similar to frontend
    final_tools = []
    if tools:
        for t_name in tools:
            t_lower = t_name.lower()
            if t_lower == "retrieval" or t_lower == "retriever":
                final_tools.append({
                    "id": f"retrieval-{os.urandom(4).hex()}",
                    "name": "Retrieval",
                    "type": "retrieval",
                    "description": "Look up information in uploaded files.",
                    "config": {}
                })
            elif "duckduckgo" in t_lower or "ddg" in t_lower:
                final_tools.append({
                    "id": f"ddg_search-{os.urandom(4).hex()}",
                    "name": "DuckDuckGo Search",
                    "type": "ddg_search",
                    "description": "Uses the DuckDuckGo search engine to find information on the web.",
                    "config": {}
                })
            elif "tavily" in t_lower:
                final_tools.append({
                    "id": f"search_tavily-{os.urandom(4).hex()}",
                    "name": "Search (Tavily)",
                    "type": "search_tavily",
                    "description": "Uses the Tavily search engine. Includes sources in the response.",
                    "config": {}
                })
            else:
                 # Generic fallback
                 final_tools.append({
                    "id": f"{t_name}-{os.urandom(4).hex()}",
                    "name": t_name,
                    "type": t_name,
                    "description": "",
                    "config": {}
                })
    return final_tools


def create_assistant(project_id, name, instructions, model=DEFAULT_MODEL, tools=None, public=False):
    """Create an assistant. It is private unless public=True (the --public flag)."""
    agent_type = model_label(model or DEFAULT_MODEL)
    token = get_token()
    
    # Get project specific token
    project_token = get_project_token(project_id)
    
    headers = {"Authorization": f"Bearer {project_token}"}

    # New config structure based on AssistantModal.tsx
    configurable = {
        "type": "agent",
        AGENT_TYPE_KEY: agent_type,
        SYSTEM_MESSAGE_KEY: instructions,
        TOOLS_KEY: build_tools(tools)
    }
    
    payload = {
        "name": name,
        "config": {
            "configurable": configurable
        },
        "public": bool(public)
    }
    
    response = requests.post(f"{API_BASE_URL}/assistants/", headers=headers, json=payload)
    if not response.ok:
        print(f"Error: {safe_text(response.text)}")
    response.raise_for_status()
    print_json(response.json())

def list_assistants(project_id):
    token = get_token()
    
    # Get project specific token
    auth_headers = {"Authorization": f"Bearer {token}"}
    proj_resp = requests.get(f"{API_BASE_URL}/projects/{project_id}", headers=auth_headers)
    proj_resp.raise_for_status()
    data = proj_resp.json()
    project_token = data.get('access_token') or data.get('token') or data.get('jwt_token')

    headers = {"Authorization": f"Bearer {project_token}"}
    response = requests.get(f"{API_BASE_URL}/assistants/", headers=headers)
    response.raise_for_status()
    print_json(response.json())

def update_assistant(project_id, assistant_id, name=None, instructions=None, model=None, tools=None):
    agent_type = model_label(model) if model else None
    token = get_token()
    
    # Get project specific token
    auth_headers = {"Authorization": f"Bearer {token}"}
    proj_resp = requests.get(f"{API_BASE_URL}/projects/{project_id}", headers=auth_headers)
    proj_resp.raise_for_status()
    data = proj_resp.json()
    project_token = data.get('access_token') or data.get('token') or data.get('jwt_token')
    
    headers = {"Authorization": f"Bearer {project_token}"}
    
    # backend2's PUT stores the config it receives as the whole new config: start from the saved
    # one and change only what was asked, so every other setting (access mode, public token and
    # limits, tools when --tools is not given, config.metadata...) stays.
    existing_resp = requests.get(f"{API_BASE_URL}/assistants/{assistant_id}", headers=headers)
    existing_resp.raise_for_status()
    existing_data = existing_resp.json() or {}

    config = existing_data.get("config") if isinstance(existing_data.get("config"), dict) else {}
    configurable = config.get("configurable") if isinstance(config.get("configurable"), dict) else {}
    config["configurable"] = configurable
    if instructions is not None or tools is not None:
        # The instructions and tools keys below are those of the "agent" bot type.
        configurable.setdefault("type", "agent")
    if instructions is not None:
        configurable[SYSTEM_MESSAGE_KEY] = instructions
    if model:
        # Without --model the saved model is sent back unchanged.
        configurable[AGENT_TYPE_KEY] = agent_type
    if tools is not None:
        configurable[TOOLS_KEY] = build_tools(tools)

    payload = {
        "name": name if name else existing_data.get("name"),
        "config": config,
        "public": existing_data.get("public", False)
    }
    
    response = requests.put(f"{API_BASE_URL}/assistants/{assistant_id}", headers=headers, json=payload)
    response.raise_for_status()
    print_json(response.json())

def main():
    parser = argparse.ArgumentParser(description="Manage Epsimo AI Agents assistants")
    subparsers = parser.add_subparsers(dest="command", required=True)

    # List
    list_parser = subparsers.add_parser("list", help="List assistants in a project")
    list_parser.add_argument("--project-id", required=True, help="Project ID")

    # Create
    create_parser = subparsers.add_parser("create", help="Create a new assistant")
    create_parser.add_argument("--project-id", required=True, help="Project ID")
    create_parser.add_argument("--name", required=True, help="Assistant name")
    create_parser.add_argument("--instructions", required=True, help="System instructions")
    create_parser.add_argument("--model", default=DEFAULT_MODEL,
                               help=f"Model label, any case (default: {DEFAULT_MODEL})")
    create_parser.add_argument("--tools", nargs="*", help="List of tools to enable (e.g. Retrieval DuckDuckGo)")
    create_parser.add_argument("--public", action="store_true", help="Make the assistant public: anyone with its link or id can use it. Default: private. Use only when the user asks for a public assistant.")

    # Update
    update_parser = subparsers.add_parser("update", help="Update an existing assistant")
    update_parser.add_argument("--project-id", required=True, help="Project ID")
    update_parser.add_argument("--assistant-id", required=True, help="Assistant ID")
    update_parser.add_argument("--name", help="New assistant name")
    update_parser.add_argument("--instructions", help="New system instructions (default: keep the current ones)")
    update_parser.add_argument("--model", help="New model label, any case (default: keep the current model)")
    update_parser.add_argument("--tools", nargs="*",
                               help="New list of tools, replacing the current list (default: keep the current tools)")

    args = parser.parse_args()

    if args.command == "list":
        list_assistants(args.project_id)
    elif args.command == "create":
        create_assistant(args.project_id, args.name, args.instructions, args.model, tools=args.tools, public=args.public)
    elif args.command == "update":
        update_assistant(args.project_id, args.assistant_id, args.name, args.instructions, args.model, tools=args.tools)

if __name__ == "__main__":
    run_cli(main)
