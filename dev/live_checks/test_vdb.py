"""Live check of the Virtual Database against the Epsimo AI Agents API (developer use).

Run from the repository root: EPSIMO_TEST_PROJECT_ID=<id> python3 dev/live_checks/test_vdb.py
"""
import sys
import os
import json

# Repository root, to import the epsimo package
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from epsimo import EpsimoClient
from epsimo.auth import get_token

def test_vdb():
    print("🧪 Testing Virtual Database via Threads...")
    
    # Needs a real project (with at least one assistant) in the signed-in account
    PROJECT_ID = os.environ.get("EPSIMO_TEST_PROJECT_ID")
    if not PROJECT_ID:
        print("Set EPSIMO_TEST_PROJECT_ID to a project that has an assistant.")
        return
    
    try:
        token = get_token()
        client = EpsimoClient(api_key=token)
        
        # 1. Create a fresh thread for DB testing
        print("Creating fresh DB thread...")
        # Get an assistant first
        assistants = client.assistants.list(PROJECT_ID)
        if not assistants:
            print("❌ No assistants found in project.")
            return
        
        asst_id = assistants[0]["assistant_id"]
        thread = client.threads.create(PROJECT_ID, "Virtual DB Test", asst_id)
        thread_id = thread["thread_id"]
        print(f"✅ Thread Created: {thread_id}")
        
        # 2. Set some structured data
        print("Setting data in DB...")
        db_data = {
            "user_settings": {
                "theme": "dark",
                "notifications": True
            },
            "last_login": "2026-02-03",
            "active_session": True
        }
        
        client.threads.set_state(PROJECT_ID, thread_id, db_data)
        print("✅ Data persisted.")
        
        # 3. Retrieve and verify
        print("Querying DB...")
        state = client.threads.get_state(PROJECT_ID, thread_id)
        values = state.get("values", {})
        
        print("\n=== Virtual DB Content ===")
        print(json.dumps(values, indent=2))
        
        if values.get("user_settings", {}).get("theme") == "dark":
            print("\n🎉 SUCCESS: Virtual Database is working correctly!")
        else:
            print("\n❌ FAILURE: Data mismatch or not found.")
            
    except Exception as e:
        print(f"❌ Test Failed: {e}")

if __name__ == "__main__":
    test_vdb()
