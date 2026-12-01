"""GitHub: where modules are shared. Fetching uses git over HTTPS (vcs.py); publishing also
creates the repository through GitHub's REST API.

A token is needed for private repositories and for publishing. recap looks, in order, for:
GITHUB_TOKEN or GH_TOKEN, the token saved with `recap modules github-login` (in the computer's
password store), and the GitHub CLI's (`gh auth token`).
"""

from __future__ import annotations

import os
import shutil
import subprocess

from recap.errors import RecapError

API = "https://api.github.com"
SECRET = "github-token"


def url(repo: str) -> str:
    return f"https://github.com/{repo}.git"


def token() -> str | None:
    for var in ("GITHUB_TOKEN", "GH_TOKEN"):
        if os.environ.get(var):
            return os.environ[var]
    from recap.secrets import get_secret

    saved = get_secret(SECRET)
    if saved:
        return saved
    gh = shutil.which("gh")
    if gh:
        try:
            out = subprocess.run([gh, "auth", "token"], capture_output=True, text=True, timeout=10)
            if out.returncode == 0 and out.stdout.strip():
                return out.stdout.strip()
        except (OSError, subprocess.SubprocessError):
            pass
    return None


def save_token(value: str) -> None:
    from recap.secrets import set_secret

    user = whoami(value)
    set_secret(SECRET, value)
    return user


def whoami(tok: str) -> str:
    r = _request("GET", "/user", tok)
    return r["login"]


def ensure_repo(repo: str, tok: str, description: str = "", private: bool = True) -> str:
    """Create owner/repo if it does not exist (owner: you or an organization you belong to)."""
    owner, name = repo.split("/", 1)
    try:
        _request("GET", f"/repos/{repo}", tok)
        return "exists"
    except RecapError as e:
        if "404" not in str(e):
            raise
    body = {"name": name, "description": description, "private": private, "auto_init": False}
    me = whoami(tok)
    _request("POST", "/user/repos" if owner == me else f"/orgs/{owner}/repos", tok, body)
    return "created"


def _request(method: str, path: str, tok: str, body: dict | None = None) -> dict:
    import httpx

    headers = {
        "Authorization": f"Bearer {tok}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    try:
        r = httpx.request(method, API + path, headers=headers, json=body, timeout=30)
    except httpx.HTTPError as e:
        raise RecapError(f"could not reach GitHub: {e}") from e
    if r.status_code >= 400:
        msg = (
            r.json().get("message", r.text)
            if r.headers.get("content-type", "").startswith("application/json")
            else r.text
        )
        raise RecapError(f"GitHub said {r.status_code} for {method} {path}: {msg}")
    return r.json() if r.content else {}
