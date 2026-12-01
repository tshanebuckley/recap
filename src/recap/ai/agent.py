"""recap's assistant: a Pydantic AI agent with recap's tools and the skills of recap and of the
workspace's modules (Pydantic AI Harness `Skills`: the model sees each skill's name and
description, and loads its SKILL.md when it needs it).

A Session is one conversation in one workspace. It asks the person (approve) before any tool
that changes the workspace, and keeps the conversation in recap-data/ai/sessions/ so it can be
continued.
"""

from __future__ import annotations

import datetime as dt
import os
import shutil
from collections.abc import Callable
from pathlib import Path

from recap.ai.config import POLICY_TEXT, AISettings
from recap.ai.tools import Deps, toolset
from recap.errors import RecapError

os.environ.setdefault("PYDANTIC_AI_NO_BANNER", "1")  # (recap's own start-up lines say what matters)
SKILLS_DIR = Path(__file__).parent / "skills"

INSTRUCTIONS = """\
You are the assistant inside recap, a desktop program that counts HSV-1 infected nuclei in
fluorescence microscopy images (DAPI + ICP8) for a research lab. You help lab members understand
their counts, check them, choose settings, and add image processing by writing recap modules.

Load the recap-basics skill before answering about a workspace. Use the tools for every number.
Workspace: {workspace}. Images: {n_images}. Counting module: {pipeline}.
Data policy (what you may see): {policy}.
Answer in the person's language, briefly, with image names and numbers.
"""


def gather_skills(ws) -> Path:
    """recap's skills and those of the workspace's modules, in one folder for this session
    (recap-data/ai/skills/; module skills named <module>-<skill>)."""
    from recap.modules.manager import ModuleManager

    out = ws.data / "ai" / "skills"
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    for d in SKILLS_DIR.iterdir():
        if (d / "SKILL.md").is_file():
            shutil.copytree(d, out / d.name)
    try:
        mods = ModuleManager(ws.root).load_all()
    except RecapError:
        mods = {}
    for name, mod in mods.items():
        sd = mod.skills_dir()
        for d in sorted(sd.iterdir()) if sd else []:
            if (d / "SKILL.md").is_file():
                target = out / f"{name}-{d.name}"[:64].rstrip("-")  # (Agent Skills names: single hyphens, <= 64)
                shutil.copytree(d, target)
                text = (target / "SKILL.md").read_text(encoding="utf-8")
                (target / "SKILL.md").write_text(
                    text.replace(f"name: {d.name}\n", f"name: {target.name}\n", 1), encoding="utf-8"
                )
    return out


def build_agent(model, ws, settings: AISettings):
    from pydantic_ai import Agent, DeferredToolRequests
    from pydantic_ai_harness import Skills

    from recap.modules.manager import ModuleManager

    skills = gather_skills(ws)
    instructions = INSTRUCTIONS.format(
        workspace=ws.root.name,
        n_images=len(ws.status()),
        pipeline=ModuleManager(ws.root).spec().pipeline,
        policy=POLICY_TEXT[settings.policy or "numbers"],
    )
    return Agent(
        model,
        deps_type=Deps,
        output_type=[str, DeferredToolRequests],
        instructions=instructions,
        toolsets=[toolset],
        capabilities=[Skills(skills.name, workspace=_skill_files(skills.parent), duplicate_names="error")],
        retries=2,
    )


def _skill_files(folder: Path):
    """Where Skills reads the skill files (it only reads them): Pydantic AI's backend for this
    system, since LocalWorkspaceBackend refuses to start on Windows."""
    from pydantic_ai.workspaces import LocalWorkspaceBackend, WindowsWorkspaceBackend

    return WindowsWorkspaceBackend(folder) if os.name == "nt" else LocalWorkspaceBackend(folder)


class Session:
    """One conversation. Questions for the person, each -> bool: approve(tool, args) before a change;
    allow_preview(image) (policy "previews"); decide_draft(name, title, what, changes_module) when
    the assistant starts a module: enable it automatically when its tests pass?"""

    def __init__(
        self,
        ws,
        settings: AISettings,
        approve: Callable[[str, dict], bool],
        allow_preview: Callable[[str], bool] = lambda image: False,
        model=None,
        who: str | None = None,
        decide_draft: Callable[[str, str, str, str | None], bool] = lambda *a: False,
    ):
        from recap.ai.providers import build_model

        if settings.policy is None:
            raise RecapError(
                "Choose what the AI may see first (the data policy): Assistant window, or `recap ai policy`."
            )
        self.ws, self.settings, self.approve = ws, settings, approve
        self.model = model if model is not None else build_model(settings)
        self.agent = build_agent(self.model, ws, settings)
        self.deps = Deps(ws, settings.policy, allow_preview, who, decide_draft)
        self.history: list = []
        self.id = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
        self.events: list[str] = []  # tool calls, for people (the app shows them)

    def send(self, text: str) -> str:
        """Send a message; runs tools (asking approval where needed) until the AI answers."""
        from pydantic_ai import DeferredToolRequests, DeferredToolResults, ToolDenied

        prompt, results = text, None
        for _ in range(20):  # (each round: the AI asked for approvals; the person answered)
            res = self.agent.run_sync(
                prompt, message_history=self.history, deps=self.deps, deferred_tool_results=results
            )
            self.history = res.all_messages()
            self._note_tools(res.new_messages())
            if not isinstance(res.output, DeferredToolRequests):
                self.save()
                return res.output
            approvals = {}
            for call in res.output.approvals:
                ok = self.approve(call.tool_name, call.args_as_dict())
                self.events.append(f"{call.tool_name}: {'approved' if ok else 'declined'} by the person")
                approvals[call.tool_call_id] = True if ok else ToolDenied("The person declined this.")
            prompt, results = None, DeferredToolResults(approvals=approvals)
        raise RecapError("the assistant kept asking for approvals; stopped")

    def _note_tools(self, messages) -> None:
        from pydantic_ai.messages import ModelResponse, ToolCallPart

        for m in messages:
            if isinstance(m, ModelResponse):
                for p in m.parts:
                    if isinstance(p, ToolCallPart):
                        self.events.append(f"{p.tool_name}({p.args_as_json_str()[:200]})")

    def save(self) -> Path:
        from pydantic_ai.messages import ModelMessagesTypeAdapter

        folder = self.ws.data / "ai" / "sessions"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{self.id}.json"
        path.write_bytes(ModelMessagesTypeAdapter.dump_json(self.history, indent=1))
        return path
