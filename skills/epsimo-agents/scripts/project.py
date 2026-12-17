
import os
import sys
import argparse
import json
from auth import get_token, API_BASE_URL, run_cli
import requests  # imported after auth, which explains how to install it if missing
from redact import print_json, safe_text

def list_projects(show_secrets=False):
    token = get_token()
    headers = {"Authorization": f"Bearer {token}"}
    response = requests.get(f"{API_BASE_URL}/projects/", headers=headers)
    response.raise_for_status()
    print_json(response.json(), show_secrets)

def create_project(name, description, show_secrets=False):
    token = get_token()
    headers = {"Authorization": f"Bearer {token}"}
    payload = {"name": name, "description": description}
    response = requests.post(f"{API_BASE_URL}/projects/", headers=headers, json=payload)
    if not response.ok:
        print(f"Error {response.status_code}: {safe_text(response.text)}")
    response.raise_for_status()
    print_json(response.json(), show_secrets)

def get_project(project_id, show_secrets=False):
    token = get_token()
    headers = {"Authorization": f"Bearer {token}"}
    response = requests.get(f"{API_BASE_URL}/projects/{project_id}", headers=headers)
    response.raise_for_status()
    print_json(response.json(), show_secrets)

def main():
    parser = argparse.ArgumentParser(description="Manage Epsimo AI Agents projects")
    # Project responses carry project access tokens; they are masked unless --show-secrets is given.
    secrets = argparse.ArgumentParser(add_help=False)
    secrets.add_argument("--show-secrets", action="store_true",
        help="Print project access tokens in full (default: masked). Use only when the user asks to see a token.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    # List
    subparsers.add_parser("list", help="List all projects", parents=[secrets])

    # Get
    get_parser = subparsers.add_parser("get", help="Get project details", parents=[secrets])
    get_parser.add_argument("--id", required=True, help="Project ID")

    # Create
    create_parser = subparsers.add_parser("create", help="Create a new project", parents=[secrets])
    create_parser.add_argument("--name", required=True, help="Project name")
    create_parser.add_argument("--description", help="Project description", default="My AI Project")

    args = parser.parse_args()

    if args.command == "list":
        list_projects(args.show_secrets)
    elif args.command == "get":
        get_project(args.id, args.show_secrets)
    elif args.command == "create":
        create_project(args.name, args.description, args.show_secrets)

if __name__ == "__main__":
    run_cli(main)
