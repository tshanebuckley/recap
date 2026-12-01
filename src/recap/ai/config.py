"""The assistant's settings for this person on this computer, and what the AI may see.

Saved in recap's user settings file (section `ai:`); secrets (API keys, Microsoft sign-in) in
the computer's password store (recap.secrets).

Data policy, asked the first time the assistant is used (default: numbers only):
    numbers    counts, settings, per-image and per-nucleus statistics, file names. Never pixels.
    previews   also a small, downscaled picture of an image, each time the person allows it.
    anything   images may be sent to the AI provider.
The policy is enforced by recap's tools (recap.ai.tools), not by asking the AI to behave.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from recap.fiji import load_settings, save_settings

Policy = Literal["numbers", "previews", "anything"]
POLICY_TEXT = {
    "numbers": "Numbers only: counts, settings and statistics; never the images",
    "previews": "Numbers, and a small preview picture of an image when you allow it each time",
    "anything": "Anything, including full images",
}


class AISettings(BaseModel):
    provider: str = "local"  # the built-in model: works offline, nothing leaves the computer
    model: str = ""  # empty: the provider's default
    endpoint: str = ""  # Azure OpenAI / Foundry: https://<resource>.openai.azure.com (or .../openai/v1)
    api_version: str = ""  # Azure OpenAI only, if the endpoint needs it
    tenant: str = ""  # Microsoft sign-in: the organisation's tenant (e.g. upmc.edu or its ID)
    client_id: str = ""  # Microsoft sign-in: the app registration IT made for recap
    policy: Policy | None = None  # None: not chosen yet (asked on first use)
    extra: dict[str, str] = Field(default_factory=dict)


def load() -> AISettings:
    return AISettings.model_validate(load_settings().get("ai") or {})


def save(s: AISettings) -> None:
    d = load_settings()
    d["ai"] = s.model_dump(exclude_defaults=True)
    save_settings(d)
