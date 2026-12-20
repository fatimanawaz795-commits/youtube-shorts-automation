"""OAuth for YouTube. Only READ-ONLY scopes are ever requested.

Credentials come from the YOUTUBE_TOKEN_JSON environment variable (a GitHub
secret in Actions) or, locally, from a git-ignored token.json file. Secret
values are never printed or logged.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from .errors import AuthError

# Read-only on purpose. There is no scope here that can upload, edit or delete.
SCOPES = (
    "https://www.googleapis.com/auth/youtube.readonly",
    "https://www.googleapis.com/auth/yt-analytics.readonly",
)
TOKEN_ENV = "YOUTUBE_TOKEN_JSON"
DEFAULT_TOKEN_FILE = Path("token.json")
DEFAULT_CLIENT_SECRET_FILE = Path("client_secret.json")


def _token_info() -> dict[str, Any]:
    raw = os.environ.get(TOKEN_ENV, "").strip()
    source = f"the {TOKEN_ENV} secret"
    if not raw and DEFAULT_TOKEN_FILE.exists():
        raw = DEFAULT_TOKEN_FILE.read_text(encoding="utf-8")
        source = str(DEFAULT_TOKEN_FILE)
    if not raw:
        raise AuthError(
            f"No YouTube credentials found. Set {TOKEN_ENV} (GitHub secret) or run "
            "`python -m channel_manager authorize` locally. See docs/SETUP.md."
        )
    try:
        info = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise AuthError(f"{source} is not valid JSON. Re-run `authorize` and paste the whole file.") from exc
    missing = [k for k in ("client_id", "client_secret", "refresh_token") if not info.get(k)]
    if missing:
        raise AuthError(f"{source} is missing: {', '.join(missing)}. Re-run `authorize`.")
    return info


def granted_scopes(info: dict[str, Any]) -> set[str]:
    scopes = info.get("scopes") or info.get("scope") or []
    if isinstance(scopes, str):
        scopes = scopes.split()
    return set(scopes)


def load_credentials() -> Any:
    from google.oauth2.credentials import Credentials

    info = _token_info()
    granted = granted_scopes(info)
    if granted:
        missing = [s for s in SCOPES if s not in granted]
        if missing:
            raise AuthError(
                "The saved token does not include the required read-only scopes "
                f"({', '.join(s.rsplit('/', 1)[-1] for s in missing)}). Tokens from the old upload "
                "pipeline cannot be reused. Re-run `python -m channel_manager authorize`."
            )
    info = {**info, "token_uri": info.get("token_uri", "https://oauth2.googleapis.com/token")}
    return Credentials.from_authorized_user_info(info, scopes=list(SCOPES))


def authorize_locally(
    client_secret_file: Path = DEFAULT_CLIENT_SECRET_FILE, token_file: Path = DEFAULT_TOKEN_FILE
) -> Path:
    """Run the browser consent flow on the owner's own computer."""
    from google_auth_oauthlib.flow import InstalledAppFlow

    if not client_secret_file.exists():
        raise AuthError(
            f"{client_secret_file} not found. Download your OAuth 'Desktop app' client JSON from "
            "Google Cloud Console and save it there (it is git-ignored). See docs/SETUP.md."
        )
    flow = InstalledAppFlow.from_client_secrets_file(str(client_secret_file), list(SCOPES))
    credentials = flow.run_local_server(port=0, prompt="consent", access_type="offline")
    if not credentials.refresh_token:
        raise AuthError("Google did not return a refresh token. Remove the app at myaccount.google.com/permissions and retry.")
    token_file.write_text(credentials.to_json(), encoding="utf-8")
    try:
        token_file.chmod(0o600)
    except OSError:
        pass
    return token_file
