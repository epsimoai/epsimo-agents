import os
import sys
import requests
from .auth import get_token
from .resources.projects import Projects
from .resources.assistants import Assistants
from .resources.threads import Threads
from .resources.files import Files
from .resources.credits import Credits
from .resources.db import Database
from .models import Models
from .redact import is_secret_key, mask_secrets


def _redact(value):
    """Replace token, key and password fields in an API error body before printing it."""
    if isinstance(value, dict):
        return {k: ("[redacted]" if is_secret_key(k) else _redact(v)) for k, v in value.items()}
    if isinstance(value, list):
        return [_redact(v) for v in value]
    return mask_secrets(value)


class EpsimoClient:
    def __init__(self, api_key=None, base_url=None):
        # Credential order: the api_key argument, then EPSIMO_API_KEY, then the token cached
        # by `epsimo auth`, then a login with EPSIMO_EMAIL/EPSIMO_PASSWORD (see auth.get_token).
        # API keys (epsimo_...) and login JWTs are both sent as a Bearer token.
        self.api_key = api_key or get_token()
        self.base_url = base_url or os.environ.get("EPSIMO_API_URL", "https://backend2.epsimoagents.com")

        self._session = requests.Session()
        if self.api_key:
            self._session.headers.update({"Authorization": f"Bearer {self.api_key}"})
            
        self.projects = Projects(self)
        self.assistants = Assistants(self)
        self.threads = Threads(self)
        self.files = Files(self)
        self.credits = Credits(self)
        self.db = Database(self)
        self.models = Models(self)

    def request(self, method, path, quiet=False, **kwargs):
        """Call the API and return the JSON body. Raises requests.HTTPError on 4xx/5xx.

        The error body is printed to stderr (secrets redacted) unless quiet=True.
        """
        url = f"{self.base_url}{path}"
        response = self._session.request(method, url, **kwargs)
        if not response.ok:
            if not quiet:
                try:
                    import json
                    print(f"❌ API Error ({response.status_code}): {json.dumps(_redact(response.json()), indent=2)}",
                          file=sys.stderr)
                except Exception:
                    print(f"❌ API Error ({response.status_code}): {_redact(response.text)}", file=sys.stderr)
            response.raise_for_status()
        if response.status_code == 204:
            return None
        return response.json()

    def get_project_headers(self, project_id):
        """Fetch/Construct headers including project-specific token."""
        # Using the clean client.projects access
        resp = self.projects.get(project_id)
        token = resp.get("access_token") or resp.get("token") or resp.get("jwt_token")
        
        if not token:
             # Just a warning or error?
             print(f"Warning: No specific token found for project {project_id}")
             
        return {"Authorization": f"Bearer {token}"}
