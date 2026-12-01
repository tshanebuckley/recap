"""Which AI the assistant uses, and how recap signs in to it (Pydantic AI models).

local         The built-in model (the default): an open model (Qwen3.5-4B, Apache 2.0) that runs
              on this computer with llama.cpp. No account, no internet, nothing leaves the
              computer; slower and less capable than the large online models (see local.py).
claude        Claude, with an Anthropic API key (console.anthropic.com, or one your university
              provides). Claude.ai subscriptions (Pro, Team, Education) cannot be used by other
              apps: Anthropic does not allow it.
azure         Azure OpenAI / Microsoft Foundry: models your organisation deploys (GPT, and
              Claude in Foundry). Microsoft sign-in (your work account) or an API key.
copilot       Microsoft 365 Copilot, with your work account (needs a Copilot licence and an
              app registration approved by your IT). Preview: Copilot answers in text only and
              cannot use tools itself, so recap runs the tools it asks for (see copilot.py).
openai        OpenAI, with an API key.
gemini        Google Gemini, with an API key.
ollama        A model running on this computer (ollama.com): no account, works offline, and
              nothing leaves the computer.
other         Any model Pydantic AI supports, named as provider:model, with that provider's
              usual environment variables.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

from recap.ai.config import AISettings
from recap.errors import RecapError
from recap.secrets import get_secret


@dataclass(frozen=True)
class Provider:
    id: str
    label: str
    login: str  # "api_key", "microsoft", "api_key_or_microsoft", "model" (the built-in one), "none", "env"
    default_model: str
    tools: bool = True  # can the model call tools itself
    help: str = ""


PROVIDERS = {
    p.id: p
    for p in (
        Provider(
            "local",
            "Built-in model (on this computer, offline)",
            "model",
            "qwen3.5-4b",
            help="An open model (Qwen3.5-4B, Apache 2.0) that runs on this computer: no account, no "
            "internet, nothing leaves the computer. Slower than the online AIs (an answer can take a "
            "minute on an ordinary PC) and it makes more mistakes. Needs its 3 GB model file once "
            "(Set up the model...).",
        ),
        Provider(
            "claude",
            "Claude (Anthropic API key)",
            "api_key",
            "claude-sonnet-5-5",
            help="An Anthropic API key (console.anthropic.com, or from your university). Claude.ai "
            "subscriptions cannot be used by other apps.",
        ),
        Provider(
            "azure",
            "Azure OpenAI / Microsoft Foundry",
            "api_key_or_microsoft",
            "",
            help="Your organisation's endpoint and deployment name; sign in with your work account, "
            "or an API key from the Azure portal.",
        ),
        Provider(
            "copilot",
            "Microsoft 365 Copilot (preview)",
            "microsoft",
            "copilot",
            tools=False,
            help="Your work account with a Microsoft 365 Copilot licence. Your IT must register recap "
            "and approve its permissions once (tenant and app ID below).",
        ),
        Provider("openai", "OpenAI (API key)", "api_key", "gpt-5.2"),
        Provider(
            "gemini", "Google Gemini (API key)", "api_key", "", help="Give the model name (from Google AI Studio)."
        ),
        Provider(
            "ollama",
            "Ollama (on this computer, offline)",
            "none",
            "llama3.3",
            help="Runs a model on this computer: install Ollama (ollama.com) and `ollama pull MODEL`.",
        ),
        Provider(
            "other",
            "Other (Pydantic AI model name)",
            "env",
            "",
            help="provider:model, e.g. bedrock:anthropic.claude-sonnet-5-5, with that provider's "
            "environment variables.",
        ),
    )
}


def secret_name(provider: str) -> str:
    return f"ai-{provider}-key"


def build_model(s: AISettings):
    """A Pydantic AI model for the settings (raises RecapError with what is missing)."""
    p = PROVIDERS.get(s.provider)
    if p is None:
        raise RecapError(f"unknown AI provider {s.provider!r}; choose one of {', '.join(PROVIDERS)}")
    name = s.model or p.default_model
    if s.provider == "local":
        from recap.ai import local

        ctx = int(s.extra.get("context", local.CONTEXT))
        return local.build_model(ctx)
    key = get_secret(secret_name(s.provider))
    if s.provider == "claude":
        from pydantic_ai.models.anthropic import AnthropicModel
        from pydantic_ai.providers.anthropic import AnthropicProvider

        key = key or os.environ.get("ANTHROPIC_API_KEY")
        if not key:
            raise RecapError("Claude needs an Anthropic API key: Assistant > Sign in (or `recap ai login claude`).")
        return AnthropicModel(name, provider=AnthropicProvider(api_key=key))
    if s.provider in ("openai", "ollama"):
        from pydantic_ai.models.openai import OpenAIChatModel
        from pydantic_ai.providers.openai import OpenAIProvider

        if s.provider == "ollama":
            base = s.endpoint or "http://localhost:11434/v1"
            return OpenAIChatModel(name, provider=OpenAIProvider(base_url=base, api_key="ollama"))
        key = key or os.environ.get("OPENAI_API_KEY")
        if not key:
            raise RecapError("OpenAI needs an API key: `recap ai login openai`.")
        return OpenAIChatModel(name, provider=OpenAIProvider(api_key=key))
    if s.provider == "gemini":
        try:
            from pydantic_ai.models.google import GoogleModel
            from pydantic_ai.providers.google import GoogleProvider
        except ImportError as e:
            raise RecapError("Gemini support is not installed in this recap (google-genai)") from e
        if not name:
            raise RecapError("Gemini: give the model name (Assistant > Settings, or `recap ai setup --model`).")

        key = key or os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
        if not key:
            raise RecapError("Gemini needs an API key: `recap ai login gemini`.")
        return GoogleModel(name, provider=GoogleProvider(api_key=key))
    if s.provider == "azure":
        from openai import AsyncAzureOpenAI, AsyncOpenAI
        from pydantic_ai.models.openai import OpenAIChatModel
        from pydantic_ai.providers.openai import OpenAIProvider

        if not s.endpoint or not name:
            raise RecapError("Azure needs its endpoint and the deployment name (from your IT or the Azure portal).")
        if key:
            auth = {"api_key": key}
        else:
            from recap.ai.auth import microsoft_token

            scope = "https://cognitiveservices.azure.com/.default"
            auth = {"azure_ad_token_provider": lambda: microsoft_token(s, [scope])}
        if "/openai/v1" in s.endpoint:  # the v1 endpoint: a plain OpenAI client
            token = auth.get("api_key") or auth["azure_ad_token_provider"]()
            client = AsyncOpenAI(base_url=s.endpoint.rstrip("/") + "/", api_key=token)
        else:
            client = AsyncAzureOpenAI(
                azure_endpoint=s.endpoint, api_version=s.api_version or "2025-04-01-preview", **auth
            )
        return OpenAIChatModel(name, provider=OpenAIProvider(openai_client=client))
    if s.provider == "copilot":
        from recap.ai.copilot import M365CopilotModel

        return M365CopilotModel(s)
    if s.provider == "other":
        if ":" not in name:
            raise RecapError("Other: give the model as provider:model (e.g. bedrock:anthropic.claude-sonnet-5-5).")
        return name  # Pydantic AI resolves it, with the provider's environment variables
    raise RecapError(f"provider {s.provider} is not set up")
