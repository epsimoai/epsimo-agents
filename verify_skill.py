
import os
import sys
import argparse
import requests
import json
import time
# Make sure we can import from the skill's scripts/ directory
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "skills", "epsimo-agents"))
from scripts.auth import get_token, API_BASE_URL, PY, setup_stdio


def run_verification():
    """Create, check and delete a test project. Returns True when every step passed."""
    print("🚀 Starting Epsimo AI Agents Skill Verification")
    
    # Auth
    print("\n🔑 Verifying Authentication...")
    try:
        from scripts.auth import get_token
        # This will prompt if needed or use existing token
        token = get_token()
        print("✅ Authentication successful.")
    except Exception as e:
        print(f"❌ Authentication failed: {e}")
        print(f"Set EPSIMO_API_KEY, or run `{PY} skills/epsimo-agents/scripts/auth.py login` first.")
        return False

    # 3. Create Project
    print("\nPs Creating Test Project...")
    project_id = None
    ok = True
    try:
        headers = {"Authorization": f"Bearer {token}"}
        payload = {"name": "Skill Verification Project", "description": "Temporary project for verification"}
        resp = requests.post(f"{API_BASE_URL}/projects/", headers=headers, json=payload)
        resp.raise_for_status()
        project = resp.json()
        project_id = project['project_id']
        print(f"✅ Created project: {project['name']} ({project_id})")
    except Exception as e:
        print(f"❌ Project creation failed: {e}")
        return False

    try:
        # Get Project Token
        print("\n🎫 Getting Project Token...")
        resp = requests.get(f"{API_BASE_URL}/projects/{project_id}", headers=headers)
        resp.raise_for_status()
        data = resp.json()
        project_token = data.get('access_token') or data.get('token') or data.get('jwt_token')
        proj_headers = {"Authorization": f"Bearer {project_token}"}
        print("✅ Obtained project token.")

        # 4. Create Assistant
        print("\n🤖 Creating Test Assistant...")
        asst_payload = {
            "name": "Test Agent", 
            "config": {
                "configurable": {
                    "type": "agent",
                    "type==agent/agent_type": "GPT-6.1 Terra",  # a model label (epsimo/models.py)
                    "type==agent/system_message": "You are a test agent."
                }
            },
            "public": False
        }
        resp = requests.post(f"{API_BASE_URL}/assistants/", headers=proj_headers, json=asst_payload)
        resp.raise_for_status()
        assistant = resp.json()
        print(f"✅ Created assistant: {assistant['name']} ({assistant['assistant_id']})")

        # 5. Create Thread
        print("\n🧵 Creating Test Thread...")
        thread_payload = {
            "name": "Test Thread",
            "assistant_id": assistant['assistant_id'],
            "metadata": {
                "configurable": {},
                "type": "thread"
            },
            "configurable": {
                 "type": "agent"
            }
        }
        resp = requests.post(f"{API_BASE_URL}/threads/", headers=proj_headers, json=thread_payload)
        if not resp.ok:
            print(f"Error: {resp.text}")
        resp.raise_for_status()
        thread = resp.json()
        print(f"✅ Created thread: {thread['name']} ({thread['thread_id']})")
        
        # 6. List Items (Verification)
        print("\n📋 Verifying Lists...")
        # Check Project List
        resp = requests.get(f"{API_BASE_URL}/projects/", headers=headers)
        projects = resp.json()
        if any(p['project_id'] == project_id for p in projects):
             print("✅ Project found in list.")
        else:
             print("❌ Project NOT found in list.")
             ok = False
             
    except Exception as e:
        print(f"❌ Verification steps failed: {e}")
        import traceback
        traceback.print_exc()
        ok = False
    finally:
        # 7. Cleanup
        if project_id:
            print("\n🧹 Cleaning up...")
            try:
                # Need to use main token for this, but switch context usually
                # Delete project
                # Using main token 
                del_url = f"{API_BASE_URL}/projects/{project_id}?confirm=true"
                resp = requests.delete(del_url, headers=headers)
                if resp.status_code in [200, 204]:
                    print("✅ Project deleted.")
                else:
                    print(f"⚠️ Failed to delete project: {resp.status_code} {resp.text}")
            except Exception as e:
                print(f"⚠️ Cleanup failed: {e}")

    print("\n✨ Verification Complete." if ok else "\n❌ Verification failed.")
    return ok

if __name__ == "__main__":
    setup_stdio()
    sys.exit(0 if run_verification() else 1)
