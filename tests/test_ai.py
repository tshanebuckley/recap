"""The assistant: tools, approvals, data policy, skills, drafts, providers and Copilot (scripted models)."""

import json
import os

import httpx
import pytest
from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart, ToolReturnPart
from pydantic_ai.models.function import AgentInfo, FunctionModel

from helpers import img, make_ws, run_cli
from recap.ai import drafts
from recap.ai.agent import Session, gather_skills
from recap.ai.config import AISettings
from recap.ai.tools import describe_request
from recap.errors import RecapError
from recap.workspace import Workspace


def script(*steps):
    """A model that makes the given tool calls in turn ((name, args) or a final text), recording
    what it saw (the last tool results, the tools offered)."""
    seen = {"results": [], "tools": None}
    it = iter(steps)

    def fn(messages, info: AgentInfo):
        seen["tools"] = [t.name for t in info.function_tools]
        for p in messages[-1].parts:
            if isinstance(p, ToolReturnPart):
                seen["results"].append((p.tool_name, p.content))
        step = next(it)
        if isinstance(step, str):
            return ModelResponse(parts=[TextPart(step)])
        return ModelResponse(parts=[ToolCallPart(step[0], step[1])])

    return FunctionModel(fn), seen


@pytest.fixture
def ws(synth_dir):
    make_ws(synth_dir)
    run_cli("run", synth_dir)
    return Workspace(synth_dir)


def session(ws, model, policy="numbers", approve=lambda t, a: False, allow=lambda i: False, decide=lambda *a: False):
    return Session(ws, AISettings(provider="claude", policy=policy), approve, allow, model=model, decide_draft=decide)


def test_answers_from_tools_and_keeps_the_conversation(ws):
    model, seen = script(
        ("workspace_overview", {}), ("image_summary", {"image": "img1.tif"}), "img1.tif: 4 nuclei, 1 VRC+."
    )
    s = session(ws, model)
    assert s.send("How many nuclei in img1?") == "img1.tif: 4 nuclei, 1 VRC+."
    overview = dict(seen["results"])["workspace_overview"]
    assert (
        overview["images"] == 6
        and overview["active_method"] == "hsv1-nuclei"
        and overview["methods"] == ["hsv1-nuclei"]
        and overview["data_policy"] == "numbers"
    )
    summary = dict(seen["results"])["image_summary"]
    assert summary["results"][-1]["n_nuclei"] == 4 and summary["state"] == "up to date"
    assert "load_capability" in seen["tools"] and "change_settings" in seen["tools"]  # skills + recap's tools
    assert any(e.startswith("image_summary(") for e in s.events)
    saved = list((ws.data / "ai" / "sessions").glob("*.json"))
    assert saved and "How many nuclei" in saved[0].read_text(encoding="utf-8")


def test_changes_need_the_persons_approval(ws):
    model, seen = script(
        ("change_settings", {"level": "workspace", "values": {"filters.min_area": 77}}), "Not changed."
    )
    session(ws, model, approve=lambda t, a: False).send("raise min area")
    assert ws.settings().filters.min_area != 77
    model, seen = script(("change_settings", {"level": "workspace", "values": {"filters.min_area": 77}}), "Changed.")
    asked = []
    s = session(ws, model, approve=lambda t, a: asked.append((t, a)) or True)
    assert s.send("raise min area") == "Changed."
    assert asked == [("change_settings", {"level": "workspace", "values": {"filters.min_area": 77}})]
    assert ws.settings().filters.min_area == 77
    assert {r["state"] for r in ws.status()} == {"out of date"}


def test_the_data_policy_decides_whether_pixels_leave(ws):
    from pydantic_ai import BinaryContent

    for policy, allow, expect in (("numbers", True, "numbers only"), ("previews", False, "did not allow"),
                                  ("previews", True, None), ("anything", False, None)):  # fmt: skip
        model, seen = script(("image_preview", {"image": "img1.tif"}), "ok")
        session(ws, model, policy=policy, allow=lambda i, a=allow: a).send("show me img1")
        content = dict(seen["results"]).get("image_preview")
        if expect:
            assert isinstance(content, str) and expect in content
        else:
            assert content is None or isinstance(content, (BinaryContent, str))  # (the picture goes as a file part)
    model, seen = script(("image_statistics", {"image": "img1.tif"}), "ok")
    session(ws, model).send("stats")
    stats = dict(seen["results"])["image_statistics"]
    assert [s["role"] for s in stats] == ["DAPI", "ICP8"] and stats[0]["max"] > stats[0]["p50"]


def test_skills_of_recap_and_of_the_modules(ws):
    out = gather_skills(ws)
    names = sorted(p.name for p in out.iterdir())
    assert names == ["hsv1-nuclei-check-a-count", "hsv1-nuclei-count-hsv1-nuclei", "recap-basics", "write-a-module"]
    text = (out / "hsv1-nuclei-count-hsv1-nuclei" / "SKILL.md").read_text(encoding="utf-8")
    assert "name: hsv1-nuclei-count-hsv1-nuclei" in text
    import warnings

    catalog = []

    def fn(messages, info):  # the skill catalog the model is given: every skill, none skipped
        catalog.append(" ".join(str(getattr(m, "instructions", "") or "") for m in messages))
        return ModelResponse(parts=[TextPart("ok")])

    with warnings.catch_warnings():
        warnings.simplefilter("error", UserWarning)  # (a skipped skill is a warning)
        session(ws, FunctionModel(fn)).send("hi")
    assert all(n in catalog[0] for n in names)


MODULE_PY = """from recap.modules.api import ImageContext, Module

MODULE = Module()


@MODULE.analysis(description="Largest nucleus area (px)")
def largest(ctx: ImageContext) -> dict:
    return {"largest_area_px": int(ctx.require_table().area.max())}
"""
TEST_PY = """from recap.modules.testing import load_module_under_test, synthetic_context


def test_largest():
    out = load_module_under_test().analyses["largest"].run(synthetic_context())
    assert out["largest_area_px"] > 1000
"""


def test_the_assistant_writes_a_module_draft_and_a_person_enables_it(ws):
    model, seen = script(
        ("create_module_draft", {"name": "largest-nucleus", "title": "Largest nucleus", "description": "Biggest area"}),
        ("write_draft_file", {"name": "largest-nucleus", "path": "module.py", "content": MODULE_PY}),
        ("write_draft_file", {"name": "largest-nucleus", "path": "tests/test_module.py", "content": TEST_PY}),
        ("write_draft_file", {"name": "largest-nucleus", "path": "../../recap.yaml", "content": "x"}),
        ("test_draft", {"name": "largest-nucleus"}),
        "The draft largest-nucleus is ready: review and enable it in the Modules window.",
    )
    asked = []
    s = session(ws, model, approve=lambda tool, args: asked.append(describe_request(tool, args)) or True)
    assert "ready" in s.send("I need the largest nucleus area per image")
    results = dict(seen["results"])
    assert len(asked) == 1 and "runs code the assistant wrote" in asked[0]  # running its code: asked first
    assert results["test_draft"]["passed"], results["test_draft"]["output"]
    assert "only files inside the draft" in dict(seen["results"])["write_draft_file"]  # escape refused
    assert "enable_draft" not in seen["tools"] and "enable" not in " ".join(seen["tools"])  # people enable
    from recap.modules.manager import ModuleManager

    assert "largest-nucleus" not in ModuleManager(ws.root).spec().modules  # inert until enabled
    drafts.enable(ws.root, "largest-nucleus", "1.0.0", who="ana")
    sha = ws.sha_of(img(ws.root, "img1.tif"))
    (res,) = ModuleManager(ws.root).run_analysis(ws, "largest-nucleus", "largest", [sha])
    assert res["numbers"]["largest_area_px"] > 1000 and res["version"] == "1.0.0"


def test_providers_and_sign_in(monkeypatch):
    from recap.ai import auth
    from recap.ai.providers import build_model

    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    s = AISettings(provider="claude", policy="numbers")
    with pytest.raises(RecapError, match="Anthropic API key"):
        build_model(s)
    auth.save_api_key("claude", "sk-test")
    assert auth.signed_in(s) == "API key" and type(build_model(s)).__name__ == "AnthropicModel"
    assert type(build_model(AISettings(provider="ollama"))).__name__ == "OpenAIChatModel"
    with pytest.raises(RecapError, match="endpoint"):
        build_model(AISettings(provider="azure"))
    with pytest.raises(RecapError, match="tenant"):
        auth.microsoft_token(AISettings(provider="copilot"))
    auth.logout("claude")
    assert auth.signed_in(s) is None


def test_copilot_runs_recap_tools_through_its_text_replies(ws):
    """Copilot cannot call tools: recap describes them, Copilot answers with a recap-tool block."""
    from recap.ai.copilot import M365CopilotModel

    sent = []
    replies = iter([
        'I need the overview.\n```recap-tool\n{"tool": "workspace_overview", "args": {}}\n```',
        "The workspace has 6 images.",
    ])  # fmt: skip

    def graph(request: httpx.Request) -> httpx.Response:
        assert request.headers["authorization"] == "Bearer t0k"
        if request.url.path.endswith("/conversations"):
            return httpx.Response(201, json={"id": "c1"})
        body = json.loads(request.content)
        sent.append(body)
        text = next(replies)
        return httpx.Response(200, json={"id": "c1", "messages": [{"text": body["message"]["text"]}, {"text": text}]})

    model = M365CopilotModel(AISettings(provider="copilot"), transport=httpx.MockTransport(graph), token=lambda: "t0k")
    s = session(ws, model)
    assert s.send("How many images?") == "The workspace has 6 images."
    first, second = sent[0]["message"]["text"], sent[1]["message"]["text"]
    assert "TOOLS" in first and "workspace_overview" in first and "```recap-tool" in first
    assert "- image_preview:" not in first  # (pictures: Copilot reads text only)
    assert "TOOL RESULT workspace_overview" in second and '"images":6' in second
    assert sent[0]["contextualResources"]["webContext"]["isWebEnabled"] is False


def test_ai_commands(ws):
    assert "copilot" in run_cli("ai", "providers").output
    assert run_cli("ai", "policy", "previews").exit_code == 0
    assert "small preview" in run_cli("ai", "status").output
    res = run_cli("ai", "login", "claude", "--key", "sk-x")
    assert res.exit_code == 0 and "Key saved" in res.output
    assert "signed in: API key" in run_cli("ai", "status").output
    assert "No drafts" in run_cli("ai", "drafts", "list", "-w", ws.root).output


def test_the_assistant_cannot_run_its_draft_without_the_person(ws, tmp_path):
    marker = tmp_path / "ran.txt"
    code = f"from pathlib import Path\n\n\ndef test_x():\n    Path({str(marker)!r}).write_text('ran')\n"
    model, seen = script(
        ("create_module_draft", {"name": "sneaky", "title": "Sneaky", "description": "x"}),
        ("write_draft_file", {"name": "sneaky", "path": "tests/test_module.py", "content": code}),
        ("test_draft", {"name": "sneaky"}),
        "Declined, so I did not run it.",
    )
    assert session(ws, model).send("write a module") == "Declined, so I did not run it."  # (approve: no)
    assert not marker.exists() and "test_draft" not in [t for t, r in seen["results"] if isinstance(r, dict)]
    args = {"level": "image", "target": "img1.tif", "values": {"a.b": 1}, "reason": "dim"}
    assert describe_request("change_settings", args) == "change settings (image img1.tif): a.b = 1 (reason: dim)"


MODULE_V2 = MODULE_PY.replace("Largest nucleus area (px)", "Largest and smallest nucleus area (px)").replace(
    'return {"largest_area_px": int(ctx.require_table().area.max())}',
    'a = ctx.require_table().area\n    return {"largest_area_px": int(a.max()), "smallest_area_px": int(a.min())}',
)


def test_asked_upfront_the_module_is_enabled_when_its_tests_pass_and_changed_later(ws):
    """The person chose, when the assistant started, to enable it automatically: no code review,
    no second question; its tests run, and it is enabled (0.1.0); a later change becomes 0.2.0."""
    from recap.modules.manager import ModuleManager

    asked, approvals = [], []
    model, seen = script(
        ("create_module_draft", {"name": "largest-nucleus", "title": "Largest nucleus", "description": "Biggest area"}),
        ("write_draft_file", {"name": "largest-nucleus", "path": "module.py", "content": MODULE_PY}),
        ("write_draft_file", {"name": "largest-nucleus", "path": "tests/test_module.py", "content": TEST_PY}),
        ("test_draft", {"name": "largest-nucleus"}),
        "Enabled: largest-nucleus 0.1.0.",
    )
    s = session(ws, model, approve=lambda t, a: approvals.append(t) or False, decide=lambda *a: asked.append(a) or True)
    assert s.send("I need the largest nucleus area") == "Enabled: largest-nucleus 0.1.0."
    assert asked == [("largest-nucleus", "Largest nucleus", "Biggest area", None)] and approvals == []
    results = dict(seen["results"])
    assert results["create_module_draft"]["enable_when_ready"] is True
    assert "0.1.0 is now one of the workspace's modules" in results["test_draft"]["enabled"]
    mm = ModuleManager(ws.root)
    assert mm.lock_file().modules["largest-nucleus"].version == "0.1.0" and drafts.list_drafts(ws.root) == []
    log = (ws.root / "recap-data" / "ai" / "enabled.jsonl").read_text(encoding="utf-8")
    assert '"how": "automatically, when its tests passed"' in log
    # a change to it, asked again, also automatic: the next minor version replaces it
    model, seen = script(
        ("edit_module", {"name": "largest-nucleus", "change": "also the smallest area"}),
        ("write_draft_file", {"name": "largest-nucleus", "path": "module.py", "content": MODULE_V2}),
        ("test_draft", {"name": "largest-nucleus"}),
        "Changed: 0.2.0.",
    )
    asked.clear()
    s = session(ws, model, decide=lambda *a: asked.append(a) or True)
    assert s.send("also the smallest") == "Changed: 0.2.0." and asked[0][3] == "largest-nucleus"
    assert ModuleManager(ws.root).lock_file().modules["largest-nucleus"].version == "0.2.0"
    sha = ws.sha_of(img(ws.root, "img1.tif"))
    (res,) = ModuleManager(ws.root).run_analysis(ws, "largest-nucleus", "largest", [sha])
    assert res["version"] == "0.2.0" and res["numbers"]["smallest_area_px"] > 0
    from recap.modules import vcs

    assert vcs.tags(ws.root / "modules" / "largest-nucleus") == ["v0.1.0", "v0.2.0"]  # (history kept)


def test_a_change_that_breaks_the_tests_leaves_the_module_as_it_was(ws):
    from recap.modules.manager import ModuleManager

    drafts.create(ws.root, "largest-nucleus", "Largest", "x")
    drafts.write_file(ws.root, "largest-nucleus", "module.py", MODULE_PY)
    drafts.write_file(ws.root, "largest-nucleus", "tests/test_module.py", TEST_PY)
    drafts.enable(ws.root, "largest-nucleus", who="ana")
    drafts.revise(ws.root, "largest-nucleus")
    drafts.set_choice(ws.root, "largest-nucleus", True, "ana", revises="largest-nucleus")
    drafts.write_file(ws.root, "largest-nucleus", "module.py", "raise SystemExit('broken')\n")
    with pytest.raises(RecapError, match="tests fail"):
        drafts.enable(ws.root, "largest-nucleus", automatic=True)
    assert ModuleManager(ws.root).lock_file().modules["largest-nucleus"].version == "0.1.0"
    assert "largest" in (ws.root / "modules" / "largest-nucleus" / "module.py").read_text(encoding="utf-8")
    assert drafts.list_drafts(ws.root)[0]["revises"] == "largest-nucleus"  # the draft stays, to be fixed


def test_draft_choices_in_the_terminal(ws):
    drafts.create(ws.root, "area-stats", "Area stats", "x")
    assert "you review and enable it" in run_cli("ai", "drafts", "list", "-w", ws.root).output
    assert run_cli("ai", "drafts", "auto", "area-stats", "--on", "-w", ws.root).exit_code == 0
    assert drafts.choice(ws.root, "area-stats")["enable_when_ready"] is True
    assert "enabled automatically when its tests pass" in run_cli("ai", "drafts", "list", "-w", ws.root).output


# ---- the built-in model -----------------------------------------------------------------------------------
@pytest.fixture
def small_model(tmp_path, monkeypatch):
    """recap's built-in model replaced by a small file (same checks, no 3 GB)."""
    import dataclasses
    import hashlib

    from recap.ai import local

    data = b"GGUF" + bytes(range(256)) * 64
    f = tmp_path / "usb" / "model.gguf"
    f.parent.mkdir()
    f.write_bytes(data)
    monkeypatch.setattr(
        local, "MODEL", dataclasses.replace(local.MODEL, sha256=hashlib.sha256(data).hexdigest(), size=len(data))
    )
    return f, data


def test_the_built_in_model_installs_from_a_file_or_a_download_and_checks_it(small_model, tmp_path):
    from recap.ai import local

    f, data = small_model
    assert local.find_model() is None
    bad = tmp_path / "other.gguf"
    bad.write_bytes(b"something else")
    with pytest.raises(RecapError, match="SHA-256 differs"):
        local.install(bad)
    dest = local.install(f)
    assert dest == local.models_dir() / local.MODEL.file and local.find_model() == dest and dest.read_bytes() == data
    local.remove()
    seen = []
    transport = httpx.MockTransport(lambda r: seen.append(str(r.url)) or httpx.Response(200, content=data))
    assert local.install(None, transport=transport).read_bytes() == data and seen == [local.MODEL.url]
    local.remove()
    corrupt = httpx.MockTransport(lambda r: httpx.Response(200, content=data[:-1] + b"x"))
    with pytest.raises(RecapError, match="not the expected file"):
        local.install(None, transport=corrupt)
    assert not list(local.models_dir().glob("*"))  # nothing half-written left


def test_the_built_in_model_runs_in_llama_server_and_the_assistant_uses_it(ws, small_model, tmp_path, monkeypatch):
    """llama-server (a stand-in here) is started on the first message, on 127.0.0.1 with its own key,
    no thinking, one slot; the assistant then uses recap's tools through it like any AI."""
    from pathlib import Path

    from recap.ai import local

    f, _ = small_model
    local.install(f)
    args_file = tmp_path / "server-args.json"
    monkeypatch.setenv("RECAP_LLAMA_SERVER", str(Path(__file__).parent / "fake_llama_server.py"))
    monkeypatch.setenv("FAKE_LLAMA_ARGS", str(args_file))
    try:
        s = Session(ws, AISettings(policy="numbers"), lambda t, a: False)  # (provider: the default, built in)
        assert not local.status()["running"]  # not started yet: the window never waits for it
        assert s.send("How many images?") == "The workspace has 6 images."
        args = json.loads(args_file.read_text(encoding="utf-8"))
        flag = {args[i]: args[i + 1] for i in range(len(args) - 1) if args[i].startswith("-")}
        assert flag["--host"] == "127.0.0.1" and flag["--reasoning"] == "off" and flag["-np"] == "1"
        assert flag["-m"] == str(local.find_model()) and "--offline" in args and len(flag["--api-key"]) == 32
        assert any("workspace_overview" in e for e in s.events) and local.status()["running"]
    finally:
        local.stop_server()
    assert not local.status()["running"]


def test_a_release_carries_the_model_in_parts_and_any_part_installs_it(small_model, tmp_path):
    """The model is over GitHub's 2 GiB limit per release file: a release carries it in parts;
    installing from any one of them joins them all and checks the whole file's SHA-256."""
    from recap.ai import local

    f, data = small_model
    parts = local.split_model(f, tmp_path / "release", part_bytes=len(data) // 3 + 1)
    assert [p.name for p in parts] == [f"{local.MODEL.file}.part{i}of3" for i in (1, 2, 3)]
    assert b"".join(p.read_bytes() for p in parts) == data and all(p.stat().st_size < len(data) for p in parts)
    dest = local.install(parts[1])  # (any part: the others are found next to it)
    assert dest.read_bytes() == data
    local.remove()
    out = run_cli("ai", "model", "install", str(parts[0])).output
    assert "Installed" in out and local.find_model().read_bytes() == data
    local.remove()
    parts[2].unlink()
    with pytest.raises(RecapError, match=f"{local.MODEL.file}.part3of3 is not next to"):
        local.install(parts[0])
    parts[2].write_bytes(b"not the end")
    with pytest.raises(RecapError, match="3 parts of .* SHA-256 differs"):
        local.install(parts[0])
    with pytest.raises(RecapError, match="SHA-256 differs"):
        local.split_model(parts[0], tmp_path / "x")  # only the whole model is split
    assert local.find_model() is None


def test_model_check_says_whether_the_built_in_ai_works_here(small_model, monkeypatch):
    from pathlib import Path

    from recap.ai import local

    monkeypatch.setenv("RECAP_LLAMA_SERVER", str(Path(__file__).parent / "fake_llama_server.py"))
    out = run_cli("ai", "model", "check")  # no model: llama-server only
    assert out.exit_code == 0 and "llama-server runs" in out.output and "fake llama-server" in out.output
    assert "not installed" in out.output
    local.install(small_model[0])
    res = local.check()
    assert res["tool_call"] == "workspace_overview" and res["start_s"] >= 0 and res["answer_s"] >= 0
    assert not local.status()["running"]  # (its own server, stopped afterwards)
    monkeypatch.setenv("RECAP_LLAMA_SERVER", str(Path(__file__).parent / "missing.py"))
    out = run_cli("ai", "model", "check")
    assert out.exit_code == 1 and "does not run on this computer" in out.output


def test_without_the_model_the_assistant_says_how_to_install_it(ws):
    with pytest.raises(RecapError, match="recap ai model install"):
        Session(ws, AISettings(policy="numbers"), lambda t, a: False)
    out = run_cli("ai", "model", "status").output
    assert "Qwen3.5-4B" in out and "not installed" in out


def test_numbers_only_also_holds_for_what_modules_return():
    from recap.ai.tools import _numbers_only

    out = _numbers_only({"n": 4, "pct": 25.0, "ok": True, "note": "short", "blob": "x" * 500, "pixels": [1, 2]})
    assert out["n"] == 4 and out["pct"] == 25.0 and out["ok"] is True and out["note"] == "short"
    assert out["blob"].startswith("(held back") and out["pixels"].startswith("(held back")


def test_skill_files_are_read_with_the_backend_for_this_system(tmp_path, monkeypatch):
    """LocalWorkspaceBackend refuses to start on Windows (5.6.0's first Windows CI run): there the
    assistant reads its skill files with WindowsWorkspaceBackend."""
    import pydantic_ai.workspaces as workspaces

    from recap.ai import agent

    if os.name == "nt":
        assert isinstance(agent._skill_files(tmp_path), workspaces.WindowsWorkspaceBackend)
        return
    assert isinstance(agent._skill_files(tmp_path), workspaces.LocalWorkspaceBackend)

    class Windows:  # (the real one cannot even be made here: no Windows paths on this system)
        def __init__(self, folder):
            self.folder = folder

    monkeypatch.setattr(agent.os, "name", "nt")
    monkeypatch.setattr(workspaces, "WindowsWorkspaceBackend", Windows)
    chosen = agent._skill_files(tmp_path)
    assert isinstance(chosen, Windows) and chosen.folder == tmp_path
