"""Signing in: API keys, and Microsoft work accounts (MSAL, delegated: the AI acts as you).

Microsoft sign-in needs an app registration in your organisation's Microsoft Entra ID, made once
by IT: a public client ("mobile and desktop") with the redirect http://localhost, and the
delegated permissions of what you use:
    Azure OpenAI / Foundry:   Azure Cognitive Services, user_impersonation
    Microsoft 365 Copilot:    Sites.Read.All, Mail.Read, People.Read.All,
                              OnlineMeetingTranscript.Read.All, Chat.Read, ChannelMessage.Read.All,
                              ExternalItem.Read.All (what Microsoft requires for its Chat API)
Its tenant and application (client) ID go in the Assistant's settings. Tokens are kept in the
computer's password store and renewed silently; sign-in itself happens in your browser (device
code), so recap never sees your password.
"""

from __future__ import annotations

from collections.abc import Callable

from recap.ai.config import AISettings
from recap.ai.providers import PROVIDERS, secret_name
from recap.errors import RecapError
from recap.secrets import delete_secret, get_secret, set_secret

CACHE_SECRET = "ai-microsoft-token-cache"
COPILOT_SCOPES = [
    "Sites.Read.All",
    "Mail.Read",
    "People.Read.All",
    "OnlineMeetingTranscript.Read.All",
    "Chat.Read",
    "ChannelMessage.Read.All",
    "ExternalItem.Read.All",
]
AZURE_SCOPES = ["https://cognitiveservices.azure.com/.default"]


def save_api_key(provider: str, key: str) -> str:
    if PROVIDERS[provider].login not in ("api_key", "api_key_or_microsoft"):
        raise RecapError(f"{PROVIDERS[provider].label} does not use an API key")
    if not key.strip():
        raise RecapError("the key is empty")
    return set_secret(secret_name(provider), key.strip())


def logout(provider: str) -> None:
    delete_secret(secret_name(provider))
    if PROVIDERS[provider].login in ("microsoft", "api_key_or_microsoft"):
        delete_secret(CACHE_SECRET)


def signed_in(s: AISettings) -> str | None:
    """How the provider is signed in ("API key", "Microsoft: name"), or None."""
    p = PROVIDERS[s.provider]
    if p.login == "none":
        return "no sign-in needed"
    if p.login == "model":
        from recap.ai import local

        try:
            return "model installed" if local.find_model() else None
        except RecapError:
            return None
    if p.login == "env":
        return "environment variables"
    if get_secret(secret_name(s.provider)):
        return "API key"
    if p.login in ("microsoft", "api_key_or_microsoft") and s.client_id:
        acc = _app(s).get_accounts()
        if acc:
            return f"Microsoft: {acc[0].get('username')}"
    return None


def _app(s: AISettings):
    import msal

    if not s.client_id or not s.tenant:
        raise RecapError(
            "Microsoft sign-in needs your organisation's tenant and the app (client) ID that IT "
            "registered for recap (Assistant > Settings)."
        )
    cache = msal.SerializableTokenCache()
    saved = get_secret(CACHE_SECRET)
    if saved:
        cache.deserialize(saved)
    app = msal.PublicClientApplication(
        s.client_id, authority=f"https://login.microsoftonline.com/{s.tenant}", token_cache=cache
    )
    app._recap_cache = cache
    return app


def _keep(app) -> None:
    if app._recap_cache.has_state_changed:
        set_secret(CACHE_SECRET, app._recap_cache.serialize())


def scopes_for(s: AISettings) -> list[str]:
    return COPILOT_SCOPES if s.provider == "copilot" else AZURE_SCOPES


def microsoft_login(s: AISettings, show: Callable[[str], None]) -> str:
    """Device-code sign-in: show(message) tells the person the code and the page to open.
    Blocks until they finish (or it times out). Returns the account name."""
    app = _app(s)
    flow = app.initiate_device_flow(scopes=scopes_for(s))
    if "user_code" not in flow:
        raise RecapError(f"Microsoft sign-in could not start: {flow.get('error_description', flow)}")
    show(flow["message"])
    result = app.acquire_token_by_device_flow(flow)
    _keep(app)
    if "access_token" not in result:
        raise RecapError(f"Microsoft sign-in failed: {result.get('error_description', result.get('error'))}")
    return result.get("id_token_claims", {}).get("preferred_username", "signed in")


def microsoft_token(s: AISettings, scopes: list[str] | None = None) -> str:
    """A current access token, renewed silently (RecapError if a sign-in is needed)."""
    app = _app(s)
    accounts = app.get_accounts()
    result = app.acquire_token_silent(scopes or scopes_for(s), account=accounts[0]) if accounts else None
    _keep(app)
    if not result or "access_token" not in result:
        raise RecapError("Sign in with your Microsoft account first (Assistant > Sign in, or `recap ai login`).")
    return result["access_token"]
