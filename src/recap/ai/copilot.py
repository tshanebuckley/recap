"""Microsoft 365 Copilot as a Pydantic AI model (preview).

Copilot is reached through Microsoft Graph's Copilot Chat API (beta) with your work account. That
API answers in text only and has no tool calling, so recap describes its tools in the message and
asks Copilot to reply with a block like

    ```recap-tool
    {"tool": "image_summary", "args": {"image": "day79_01.tif"}}
    ```

when it wants one; recap runs the tool and sends the result back. Each request is a fresh Copilot
conversation holding the whole exchange so far (the API's conversations cannot take instructions).
Web grounding is switched off for every message; Copilot's grounding in your organisation's data
(mail, files) cannot be switched off by an app, so its answers may draw on them.
"""

from __future__ import annotations

import json
import re
import uuid
from datetime import datetime

import httpx
from pydantic_ai.messages import (
    ModelMessage,
    ModelRequest,
    ModelResponse,
    RetryPromptPart,
    SystemPromptPart,
    TextPart,
    ToolCallPart,
    ToolReturnPart,
    UserPromptPart,
)
from pydantic_ai.models import Model, ModelRequestParameters

from recap.ai.config import AISettings
from recap.errors import RecapError

GRAPH = "https://graph.microsoft.com/beta/copilot/conversations"
TOOL_BLOCK = re.compile(r"```recap-tool\s*\n(.*?)\n```", re.S)
MAX_RESULT = 6000  # characters of one tool result sent back


TEXT_ONLY_SKIPS = {"image_preview"}  # tools whose results Copilot's text-only API cannot take


class M365CopilotModel(Model):
    def __init__(self, settings: AISettings, transport: httpx.AsyncBaseTransport | None = None, token=None):
        super().__init__()
        self.ai_settings = settings
        self._transport = transport
        self._token = token  # (tests) a function returning a token

    @property
    def model_name(self) -> str:
        return "m365-copilot"

    @property
    def system(self) -> str:
        return "microsoft-365-copilot"

    async def request(
        self, messages: list[ModelMessage], model_settings, params: ModelRequestParameters
    ) -> ModelResponse:
        text = self.prompt(messages, params)
        reply = await self._chat(text)
        return self.parse(reply)

    # ---- the text protocol ------------------------------------------------------------------------
    def prompt(self, messages: list[ModelMessage], params: ModelRequestParameters) -> str:
        parts = []
        instr = [getattr(m, "instructions", None) for m in messages if isinstance(m, ModelRequest)]
        if any(instr):
            parts.append("INSTRUCTIONS\n" + next(i for i in reversed(instr) if i))
        tools = [t for t in params.function_tools if t.name not in TEXT_ONLY_SKIPS]  # (it cannot see pictures)
        if tools:
            catalog = "\n".join(
                f"- {t.name}: {t.description or ''}\n  arguments (JSON schema): {json.dumps(t.parameters_json_schema)}"
                for t in tools
            )
            parts.append(
                "TOOLS\nYou cannot call tools directly. To use one, reply with ONLY one or more blocks exactly "
                'like this, and nothing else:\n```recap-tool\n{"tool": "NAME", "args": {...}}\n```\n'
                "recap runs them and sends back the results. When you have what you need, answer normally "
                "(no block). Available tools:\n" + catalog
            )
        convo = []
        for m in messages:
            if isinstance(m, ModelRequest):
                for p in m.parts:
                    if isinstance(p, SystemPromptPart):
                        parts.insert(0, "INSTRUCTIONS\n" + p.content)
                    elif isinstance(p, UserPromptPart):
                        content = (
                            p.content
                            if isinstance(p.content, str)
                            else " ".join(c for c in p.content if isinstance(c, str))
                        )
                        convo.append(f"USER: {content}")
                    elif isinstance(p, ToolReturnPart):
                        result = p.model_response_str()
                        convo.append(f"TOOL RESULT {p.tool_name}: {result[:MAX_RESULT]}")
                    elif isinstance(p, RetryPromptPart):
                        convo.append(f"TOOL ERROR {p.tool_name or ''}: {p.model_response()}")
            elif isinstance(m, ModelResponse):
                for p in m.parts:
                    if isinstance(p, TextPart):
                        convo.append(f"ASSISTANT: {p.content}")
                    elif isinstance(p, ToolCallPart):
                        convo.append(f"ASSISTANT asked for tool {p.tool_name} with {p.args_as_json_str()}")
        parts.append("CONVERSATION SO FAR\n" + "\n".join(convo) + "\n\nReply as the ASSISTANT.")
        return "\n\n".join(parts)

    def parse(self, reply: str) -> ModelResponse:
        calls = []
        for block in TOOL_BLOCK.findall(reply):
            try:
                d = json.loads(block)
                calls.append(
                    ToolCallPart(d["tool"], d.get("args") or {}, tool_call_id=f"copilot-{uuid.uuid4().hex[:12]}")
                )
            except (json.JSONDecodeError, KeyError, TypeError):
                return ModelResponse(parts=[TextPart(reply)], model_name=self.model_name)
        parts = calls or [TextPart(reply)]
        return ModelResponse(parts=parts, model_name=self.model_name, timestamp=datetime.now().astimezone())

    # ---- Microsoft Graph ----------------------------------------------------------------------------
    async def _chat(self, text: str) -> str:
        if self._token is not None:
            token = self._token()
        else:
            from recap.ai.auth import microsoft_token

            token = microsoft_token(self.ai_settings)
        headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
        tz = datetime.now().astimezone().tzinfo
        body = {
            "message": {"text": text},
            "locationHint": {"timeZone": getattr(tz, "key", None) or "UTC"},
            "contextualResources": {"webContext": {"isWebEnabled": False}},
        }
        async with httpx.AsyncClient(transport=self._transport, timeout=120) as client:
            r = await client.post(GRAPH, headers=headers, json={})
            _check(r, "start a Copilot conversation")
            cid = r.json()["id"]
            r = await client.post(f"{GRAPH}/{cid}/chat", headers=headers, json=body)
            _check(r, "chat with Copilot")
        msgs = r.json().get("messages") or []
        replies = [m.get("text", "") for m in msgs if m.get("text") and m.get("text") != text]
        if not replies:
            raise RecapError("Copilot sent no answer")
        return replies[-1]


def _check(r: httpx.Response, what: str) -> None:
    if r.status_code == 401 or r.status_code == 403:
        raise RecapError(
            f"Microsoft refused to {what} ({r.status_code}): sign in again, and check that you have a "
            "Microsoft 365 Copilot licence and that IT approved recap's permissions."
        )
    if r.status_code >= 400:
        raise RecapError(f"could not {what}: {r.status_code} {r.text[:300]}")
